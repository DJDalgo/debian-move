"""Collect a read-only Windows and GPT assessment inside a private mount namespace."""

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from installer.assessment import history, preflight
from installer.assessment.folders import DRIVE, allowed_folder, browse_folders, checked_folder, valid_profile
from installer.assessment.ntfs import ResizeRefused, minimum_size, simulate_resize
from installer.assessment.windows import EvidenceError, inspect_windows, verify_efi

EFI_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
BASIC_DATA = "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"
DISK_NAME = re.compile(r"(?:sd[a-z]+|nvme[0-9]+n[0-9]+|vd[a-z]+)")
DEVICE_NAME = re.compile(r"[a-z0-9]+")
GUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
MAX_RESULT = 8 * 1024 * 1024
ENVIRONMENT = {"PATH": "/usr/sbin:/usr/bin", "LC_ALL": "C.UTF-8"}
PROJECT = Path(__file__).resolve().parents[2]
EFI_GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
NTFS_CHECK = "/opt/debian-move-lab/bin/debian-move-ntfs-check"


def command(arguments, timeout=30, *, payload=None, **options):
    input_options = {"stdin": subprocess.DEVNULL} if payload is None else {"input": payload}
    options.setdefault("stderr", subprocess.DEVNULL)
    try:
        return subprocess.run(arguments, env=ENVIRONMENT, check=True, timeout=timeout,
                              **input_options, **options)
    except (OSError, subprocess.SubprocessError) as error:
        raise EvidenceError("A read-only storage check could not be completed.") from error


def command_json(arguments, **options):
    output = command(arguments, stdout=subprocess.PIPE, **options).stdout
    if len(output) > MAX_RESULT:
        raise EvidenceError("The storage assessment is too large.")
    return json.loads(output)


def secure_boot():
    variables = Path("/sys/firmware/efi/efivars")
    try:
        with (variables / f"SecureBoot-{EFI_GLOBAL}").open("rb") as variable:
            value = variable.read(6)
    except FileNotFoundError:
        # Missing SecureBoot is distinguishable from an unavailable EFI variable store.
        try:
            with (variables / f"BootCurrent-{EFI_GLOBAL}").open("rb") as current:
                return "unsupported" if len(current.read(7)) == 6 else "unknown"
        except OSError:
            return "unknown"
    except OSError:
        return "unknown"
    if len(value) == 5 and value[4] in (0, 1):
        return "enabled" if value[4] else "disabled"
    return "unknown"


def device_path(device):
    name = device["kernel_name"]
    if not DEVICE_NAME.fullmatch(name):
        raise EvidenceError("Unexpected Linux device name.")
    path = Path("/dev") / name
    reported = device["identifiers"]["device_path"]
    if str(path) != reported or not stat.S_ISBLK(path.stat().st_mode):
        raise EvidenceError("A storage device changed during the check.")
    return path


def partition_path(device, uuid):
    path = device_path(device)
    if not GUID.fullmatch(uuid) or os.stat(f"/dev/disk/by-partuuid/{uuid}").st_rdev != path.stat().st_rdev:
        raise EvidenceError("A partition identifier changed during the check.")
    return path


def gpt_disk(device):
    path = device_path(device)
    command(["/usr/sbin/sfdisk", "--verify", str(path)], stdout=subprocess.DEVNULL)
    table = command_json(["/usr/sbin/sfdisk", "--json", str(path)])["partitiontable"]
    uuid = table["id"].lower()
    sector = table["sectorsize"]
    if (
        table["label"] != "gpt" or table["unit"] != "sectors" or sector not in (512, 4096)
        or sector != device["logical_sector_bytes"] or device["size_bytes"] % sector
        or uuid != (device["identifiers"]["partition_table_uuid"] or "").lower()
        or not GUID.fullmatch(uuid)
    ):
        raise EvidenceError("The Windows drive layout could not be verified.")
    children = {child["identifiers"]["device_path"]: child for child in device["children"]}
    if len(children) != len(device["children"]) or len(children) != len(table["partitions"]):
        raise EvidenceError("The disk inventory changed during the check.")
    partitions = []
    paths = {}
    for raw in table["partitions"]:
        child = children.get(raw["node"])
        part_id = raw["uuid"].lower()
        part_type = raw["type"].lower()
        if (
            not child or child["kind"] != "partition" or child["mounted"] is None
            or child["children"] or child["partition_type"] != part_type
            or (child["identifiers"]["partition_uuid"] or "").lower() != part_id
            or child["geometry"] != {"start_bytes": raw["start"] * sector,
                                     "length_bytes": raw["size"] * sector}
        ):
            raise EvidenceError("The partition layout changed during the check.")
        paths[part_id] = partition_path(child, part_id)
        holders = Path("/sys/class/block") / child["kernel_name"] / "holders"
        partitions.append({
            "uuid": part_id, "type_uuid": part_type, "start_lba": raw["start"],
            "sectors": raw["size"], "filesystem": child["filesystem"],
            "filesystem_uuid": child["identifiers"]["filesystem_uuid"],
            "in_use": child["mounted"] or any(holders.iterdir()),
        })
    return ({
        "uuid": uuid, "name": device["kernel_name"], "sector_bytes": sector,
        "total_sectors": device["size_bytes"] // sector, "first_usable_lba": table["firstlba"],
        "last_usable_lba": table["lastlba"], "writable": not device["read_only"],
        "removable": device["removable"], "partitions": partitions,
    }, paths)


@contextmanager
def mounted_volume(device, filesystem, uid=65534, gid=65534, *, writable=False):
    # Never recursively clean up a mount point. If unmount fails or a mount
    # command times out, it could still expose the entire Windows volume.
    private = Path(tempfile.mkdtemp(prefix="debian-move-volume-", dir="/run"))
    mountpoint = private / "source"
    try:
        mountpoint.mkdir(mode=0o700)
        mode = "rw" if writable else "ro"
        options = f"{mode},nosuid,nodev,noexec,uid={uid},gid={gid},fmask=0177,dmask=0077"
        if filesystem == "ntfs":
            # Count real hard links on every mount. The ntfs-3g default also
            # counts Windows 8.3 aliases, making a single settings.json file
            # look like two hard links to the read-only import worker.
            options += ",norecover,posix_nlink"
            if writable:
                options += (",windows_names,streams_interface=none,noatime,"
                            "no_def_opts,allow_other,default_permissions,usermapping=/dev/null")
            args = ["/usr/bin/ntfs-3g", "-o", options, str(device), str(mountpoint)]
        else:
            if writable:
                raise EvidenceError("Writable sharing is available for verified NTFS only.")
            args = ["/usr/bin/mount", "-t", "vfat", "-o", options, str(device), str(mountpoint)]
        command(args, stdout=subprocess.DEVNULL)
        try:
            fd = os.open(mountpoint, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                if bool(os.fstatvfs(fd).f_flag & os.ST_RDONLY) == writable:
                    raise EvidenceError("The Windows drive could not be mounted with the selected access.")
                yield fd
            finally:
                os.close(fd)
        finally:
            command(["/usr/bin/umount", mountpoint], stdout=subprocess.DEVNULL)
    finally:
        # rmdir cannot descend into a mounted volume or delete nonempty paths.
        try:
            mountpoint.rmdir()
            private.rmdir()
        except OSError:
            pass


def inspect_partition(device, filesystem, request=None):
    with mounted_volume(device, filesystem) as fd:
        arguments = ["/usr/bin/python3", "-m", "installer.assessment.live", "--reader", filesystem,
                     "--fd", str(fd)]
        if request is not None:
            arguments.append("--read-folder")
        return command_json(
            arguments,
            cwd=PROJECT, user=65534, group=65534, extra_groups=[], pass_fds=(fd,),
            payload=json.dumps(request, ensure_ascii=True).encode("ascii") if request is not None else None,
        )


def inspect_disk(disk, paths):
    if any(partition["in_use"] for partition in disk["partitions"]):
        raise EvidenceError("The Windows drive is in use. Close other applications and rescan.")
    efis = [
        partition["uuid"] for partition in disk["partitions"]
        if partition["type_uuid"] == EFI_TYPE and partition["filesystem"] == "vfat"
        and inspect_partition(paths[partition["uuid"]], "vfat")
    ]
    found = []
    for partition in disk["partitions"]:
        if partition["type_uuid"] != BASIC_DATA or partition["filesystem"] != "ntfs":
            continue
        windows = inspect_partition(paths[partition["uuid"]], "ntfs")
        if windows:
            if len(efis) != 1:
                raise EvidenceError("The Windows startup partition could not be identified uniquely.")
            found.append(({
                "disk_uuid": disk["uuid"], "system_uuid": partition["uuid"], "efi_uuid": efis[0],
                "release": windows["release"],
            }, windows))
    return found


def verified_drives(disks, windows, details):
    system = windows["system_uuid"]
    system_letter = details["drive_letter"]
    letters = {system_letter: system}
    candidates = details["mounted_letters"]
    if candidates.get(system_letter) == system:
        for letter, uuid in candidates.items():
            if letter != system_letter and uuid != system and list(candidates.values()).count(uuid) == 1:
                letters[letter] = uuid
    drives = []
    for letter, uuid in sorted(letters.items()):
        matches = [p for disk in disks for p in disk["partitions"] if p["uuid"] == uuid]
        if len(matches) != 1:
            continue
        part = matches[0]
        if (part["type_uuid"] != BASIC_DATA or part["filesystem"] != "ntfs" or part["in_use"]
                or not re.fullmatch(r"[0-9A-Fa-f]{16}", part["filesystem_uuid"] or "")):
            continue
        drives.append({"letter": letter, "partition_uuid": uuid,
                       "filesystem_uuid": part["filesystem_uuid"], "system": uuid == system})
    return drives


def folder_location(value, drives, profiles, verify=False):
    if not isinstance(value, dict) or set(value) != {"drive", "path", "profile"}:
        raise EvidenceError("Choose a Windows drive and folder.")
    if not isinstance(value["drive"], str) or not DRIVE.fullmatch(value["drive"]):
        raise EvidenceError("Choose an available Windows drive.")
    drive = next((d for d in drives if d["letter"] == value["drive"]), None)
    profile = value["profile"]
    if (drive is None or (profile is not None and (not valid_profile(profile)
            or not any(p["path"] == profile for p in profiles)))):
        raise EvidenceError("This Windows drive or account can no longer be verified.")
    if not allowed_folder(value["path"], profile if drive["system"] else None, browse=not verify):
        raise EvidenceError("This Windows folder is protected or outside the selected account.")
    return drive["partition_uuid"], {"path": value["path"], "profile": profile if drive["system"] else None}


def folder_reader(fd, request):
    if "paths" in request:
        for path in request["paths"]:
            with checked_folder(fd, path, check_attributes=True):
                pass
        return True
    return {"folders": browse_folders(fd, request["path"], request["profile"])}


def checked_resize_device(uuid, paths):
    path = paths[uuid]
    if not GUID.fullmatch(uuid) or Path(f"/dev/disk/by-partuuid/{uuid}").resolve(strict=True) != path:
        raise ResizeRefused("R11")
    try:
        result = subprocess.run([NTFS_CHECK, path], env=ENVIRONMENT, timeout=90, check=False,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        raise ResizeRefused("R15") from None
    if result.returncode:
        codes = {3: "R02", 4: "R12", 5: "R13", 6: "R14"}
        raise ResizeRefused(codes.get(result.returncode, "R15"))
    return path


def resize_limits(evidence, paths):
    if not evidence["layout_complete"] or len(evidence["windows"]) != 1:
        raise EvidenceError("The resize check requires one verified Windows installation.")
    windows = evidence["windows"][0]
    disks = [disk for disk in evidence["disks"] if disk["uuid"] == windows["disk_uuid"]]
    if len(disks) != 1:
        raise EvidenceError("The Windows drive is ambiguous.")
    disk = disks[0]
    matching = [part for part in disk["partitions"] if part["uuid"] == windows["system_uuid"]]
    if (len(matching) != 1 or not disk["writable"] or disk["removable"]
            or disk["sector_bytes"] not in (512, 4096) or any(p["in_use"] for p in disk["partitions"])):
        raise EvidenceError("The Windows drive is in use or its layout could not be verified.")
    part = matching[0]
    if part["type_uuid"] != BASIC_DATA or part["filesystem"] != "ntfs" or not part["filesystem_uuid"]:
        raise EvidenceError("The resize check requires an unencrypted Windows NTFS volume.")
    path = checked_resize_device(part["uuid"], paths)
    device_bytes = disk["sector_bytes"] * part["sectors"]
    return {"partition_uuid": part["uuid"], "filesystem_uuid": part["filesystem_uuid"],
            "disk_uuid": disk["uuid"], "device_bytes": device_bytes,
            "minimum_bytes": minimum_size(path, device_bytes)}


def check_size(cli, evidence, paths, capacity):
    """Use only Move Core geometry computed from the current, privileged scan."""
    if type(capacity) is not int or not 32 <= capacity <= 2**31 - 1:
        raise ResizeRefused("R09")
    limits = evidence.get("ntfs_resize")
    if not limits:
        raise ResizeRefused("R11")
    payload = json.dumps(evidence).encode()

    def propose(size):
        proposal = command_json([cli, "propose", "--evidence", "-", "--size-gib", str(size)], payload=payload)
        plan = proposal.get("plan")
        if (not plan or proposal.get("blocker") is not None or proposal.get("source") != "live"
                or plan["capacity_gib"] != size or plan["preserve"]["uuid"] != limits["disk_uuid"]):
            raise ResizeRefused("R11")
        return proposal

    def simulate(plan):
        shrink = plan["windows_shrink"]
        sector = plan["preserve"]["sector_bytes"]
        if (not shrink or shrink["partition_uuid"] != limits["partition_uuid"]
                or shrink["original_sectors"] * sector != limits["device_bytes"]):
            raise ResizeRefused("R11")
        device = checked_resize_device(limits["partition_uuid"], paths)
        simulate_resize(device, limits["device_bytes"], shrink["new_sectors"] * sector, sector)

    proposed = propose(capacity)
    try:
        simulate(proposed["plan"])
    except ResizeRefused as error:
        # Offer one conservative alternative only for a size-specific refusal.
        # It is a suggestion, never a substitution for the requested plan.
        if error.code not in ("R04", "R05") or capacity == 32:
            raise
        smaller = max(32, capacity * 3 // 4)
        other = propose(smaller)["plan"]
        if other["windows_shrink"]:
            simulate(other)
        return {"proposal": None, "problem": str(error), "alternative_gib": smaller}
    return {"proposal": proposed, "problem": "", "alternative_gib": 0}


def assess(cli, browse=None, verify=None, check_resize=False, geometry_only=False, capacity=None):
    if os.geteuid() != 0 or os.readlink("/proc/self/ns/mnt") == os.readlink("/proc/1/ns/mnt"):
        raise EvidenceError("Start the read-only assessment in its private mount namespace.")
    report = command_json([cli, "scan", "--live", "--json", "--include-identifiers"])
    if report["source"] != "live" or report["schema_version"] != 1:
        raise EvidenceError("The storage inventory is incompatible.")
    evidence = {
        "schema_version": 1, "source": "live", "firmware": report["firmware"],
        "secure_boot": secure_boot(), "layout_complete": True, "disks": [], "windows": [],
    }
    inspections = []
    all_paths = {}
    problems, findings = [], []
    recovery = None
    for device in report["devices"]:
        if (
            device["kind"] != "disk" or device["removable"] or device["read_only"]
            or device["transport"] == "usb" or not DISK_NAME.fullmatch(device["kernel_name"])
        ):
            continue
        if device["partition_table"] != "gpt":
            if device["children"]:
                findings.append(preflight.finding("layout", "A drive uses an unsupported partition layout.",
                                                   "Use a basic GPT drive.", device="target"))
            continue
        if any(child["filesystem"] == "bitlocker" for child in device["children"]):
            findings.append(preflight.finding("encrypted", "Windows storage is encrypted.",
                                               "Review BitLocker or Device Encryption in Windows."))
            continue
        try:
            disk, paths = gpt_disk(device)
            evidence["disks"].append(disk)
            all_paths.update(paths)
            if geometry_only or not any(p["filesystem"] == "ntfs" and p["type_uuid"] == BASIC_DATA
                                        for p in disk["partitions"]):
                continue
            for windows, windows_details in inspect_disk(disk, paths):
                evidence["windows"].append(windows)
                inspections.append(windows_details)
                findings.extend(preflight.disk_findings(disk))
                findings.extend(preflight.policy_findings(windows_details.get("policy", {})))
                if Path(NTFS_CHECK).is_file():
                    findings.append(preflight.ntfs_finding(paths[windows["system_uuid"]], NTFS_CHECK))
                with mounted_volume(paths[windows["efi_uuid"]], "vfat") as fd:
                    esp = Path(f"/proc/self/fd/{fd}")
                    if (esp / "EFI/debian").exists():
                        findings.append(preflight.finding("existing_loader", "A Debian startup folder already exists.",
                                                      "Check the existing system. Setup will not replace its loader.",
                                                      device="efi"))
                    info = os.fstatvfs(fd)
                    if info.f_bavail * info.f_frsize < 20 * 1024**2:
                        findings.append(preflight.finding("esp_space", "The startup partition has less than 20 MiB free.",
                                                          "Review the startup partition in Windows.", device="efi"))
                    recovery = history.recovery(history.read(esp), disk, windows)
        except (EvidenceError, OSError, KeyError, TypeError, ValueError) as error:
            problems.append(str(error) if isinstance(error, EvidenceError)
                            else "A drive could not be verified safely.")
    findings.extend(preflight.finding("storage", message, "Review this drive before continuing.", device="target")
                    for message in problems)
    problems = preflight.blocking(findings)
    evidence["layout_complete"] = not problems
    details = inspections[0] if len(inspections) == 1 else {}
    profiles = details.get("profiles", [])
    drives = verified_drives(evidence["disks"], evidence["windows"][0], details) if details and not problems else []
    available = {drive["letter"] for drive in drives}
    for profile in profiles:
        for name, location in list(profile.get("locations", {}).items()):
            if location["drive"] not in available:
                profile["unavailable"].append(name)
                profile["folders"].remove(name)
                del profile["locations"][name]
    if browse is not None:
        uuid, request = folder_location(browse, drives, profiles)
        return inspect_partition(all_paths[uuid], "ntfs", request)
    if verify is not None:
        if not isinstance(verify, list) or not 1 <= len(verify) <= 64:
            raise EvidenceError("Choose up to 64 Windows folders.")
        folders = {}
        for selection in verify:
            uuid, request = folder_location(selection, drives, profiles, verify=True)
            folders.setdefault(uuid, []).append(request["path"])
        for uuid, paths in folders.items():
            if inspect_partition(all_paths[uuid], "ntfs", {"paths": paths}) is not True:
                raise EvidenceError("A selected Windows folder could not be verified.")
    if capacity is not None:
        evidence["ntfs_resize"] = resize_limits(evidence, all_paths)
        return check_size(cli, evidence, all_paths, capacity)
    if check_resize and not recovery:
        try:
            evidence["ntfs_resize"] = resize_limits(evidence, all_paths)
        except (EvidenceError, OSError, KeyError) as error:
            problems.append(str(error) if isinstance(error, EvidenceError)
                            else "The Windows resize limits could not be verified.")
    apps = details.get("apps", [])
    if apps:
        from apps.appbridge import data_title
        for app in apps:
            app["data_title"] = data_title(app) if app["package"] else ""
    return {"evidence": evidence, "profiles": profiles, "apps": apps,
            "drives": drives, "problems": problems, "findings": findings, "recovery": recovery}


def read_request():
    payload = sys.stdin.buffer.read(64 * 1024 + 1)
    if len(payload) > 64 * 1024:
        raise EvidenceError("The Windows folder request is too large.")
    selection = json.loads(payload)
    if selection is None:
        raise EvidenceError("Choose a Windows drive and folder.")
    return selection


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="/usr/bin/debian-move")
    parser.add_argument("--reader", choices=("ntfs", "vfat"))
    parser.add_argument("--fd", type=int)
    parser.add_argument("--read-folder", action="store_true")
    request = parser.add_mutually_exclusive_group()
    request.add_argument("--browse", action="store_true")
    request.add_argument("--verify-folders", action="store_true")
    request.add_argument("--geometry-only", action="store_true")
    request.add_argument("--check-size", action="store_true")
    request.add_argument("--check-region", action="store_true")
    parser.add_argument("--resize-limits", action="store_true")
    args = parser.parse_args()
    try:
        if args.reader:
            if os.geteuid() == 0 or args.fd is None or not os.fstatvfs(args.fd).f_flag & os.ST_RDONLY:
                raise EvidenceError("The filesystem reader requires a read-only volume descriptor.")
            if args.reader == "vfat":
                result = verify_efi(args.fd)
            elif args.read_folder:
                result = folder_reader(args.fd, read_request())
            else:
                result = inspect_windows(args.fd)
        elif args.check_region:
            from installer.assessment.region import inspect_gap
            capacity = read_request()
            if type(capacity) is not int or not 32 <= capacity < 2**31:
                raise EvidenceError("The region size is invalid.")
            try:
                fresh = assess(args.cli)["evidence"]
                chosen = command_json([args.cli, "propose", "--evidence", "-", "--size-gib", str(capacity)],
                                      payload=json.dumps(fresh).encode())
                if not chosen.get("plan") or chosen.get("blocker") or chosen.get("source") != "live":
                    raise EvidenceError("The selected free space changed. Scan again.")
                result = {"region": inspect_gap(chosen["plan"]), "problem": ""}
            except EvidenceError as error:
                result = {"region": None, "problem": str(error)}
        elif args.check_size:
            try:
                capacity = read_request()
                if type(capacity) is not int or not 32 <= capacity <= 2**31 - 1:
                    raise ResizeRefused("R09")
                result = assess(args.cli, capacity=capacity)
            except EvidenceError as error:
                result = {"proposal": None, "problem": str(error), "alternative_gib": 0}
        elif args.browse or args.verify_folders:
            selection = read_request()
            result = (assess(args.cli, browse=selection) if args.browse
                      else assess(args.cli, verify=selection, check_resize=args.resize_limits))
        else:
            result = assess(args.cli, check_resize=args.resize_limits, geometry_only=args.geometry_only)
        if not args.reader:
            from apps import diagnostics
            diagnostics.record("resize_check" if args.check_size else "region" if args.check_region else "assessment",
                               "blocked" if result.get("problems") or result.get("problem") else "ok")
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except (EvidenceError, OSError, ValueError, KeyError, TypeError) as error:
        print(str(error) if isinstance(error, EvidenceError)
              else "The read-only assessment could not be completed.", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
