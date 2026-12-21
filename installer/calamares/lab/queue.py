"""Run reviewed storage and startup jobs from the installation media."""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from apps import appbridge, maintenance, diagnostics
from installer.calamares.lab.journal import Transaction
from installer.calamares.lab import payload
from installer.assessment import startup, reconnect
from installer.assessment.live import ENVIRONMENT, GUID, MAX_RESULT, mounted_volume
from installer.assessment.ntfs import CHECK_TIMEOUT
from installer.assessment.runtime import (
    DESTINATION, HEALTH_MESSAGES, folder_layout, validate_configuration, verified_volume,
)
from installer.assessment.windows import EvidenceError, FOLDERS, is_amd64_pe, is_directory
from installer.calamares.handoff import mount_handoff

PROJECT = Path("/opt/debian-move-lab")
LAB = Path("/run/debian-move-lab")
LIVE_MEDIUM = Path("/run/live/medium")
RUN_NOTE = LAB / "approval.json"
ORIGINAL_WINDOWS = LAB / "original-windows.dat"
COMPLETION = LAB / "finished.json"
CLI = PROJECT / "bin/debian-move"
HARDWARE_MEDIA = PROJECT / "hardware-existing-space"
DISK = "/dev/sda"
EFI_TOOL = "/usr/bin/efibootmgr"
WINDOWS_LOADER = "\\EFI\\Microsoft\\Boot\\bootmgfw.efi"
DEBIAN_LOADER = "\\EFI\\debian\\grubx64.efi"
WINDOWS_MENU_HELPER = "debian-move-windows.efi"
GRUB_SELECTION_SLICES = ("selection_c.png", "selection_w.png", "move-logo.png")
# All supported installs use UEFI. Leave display programming to its firmware so
# the kernel sees the same framebuffer as GRUB, including with nomodeset.
GRUB_DEFAULTS = (
    "GRUB_DISTRIBUTOR=Debian\nGRUB_TIMEOUT_STYLE=menu\n"
    "GRUB_TIMEOUT=15\nGRUB_DISABLE_OS_PROBER=true\n"
    "GRUB_VIDEO_BACKEND=efi_gop\n"
    "GRUB_GFXMODE=1280x800x32,1280x720x32,1024x768x32,auto\n"
    "GRUB_THEME=/boot/grub/themes/debian-move/theme.txt\n"
)
BOOT_ORDER = re.compile(r"^BootOrder: ([0-9A-Fa-f]{4}(?:,[0-9A-Fa-f]{4})*)$", re.MULTILINE)
EFI_VARIABLES = Path("/sys/firmware/efi/efivars")
EFI_GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
WINDOWS_FILES = (
    "EFI/Microsoft/Boot/bootmgfw.efi",
    "EFI/Microsoft/Boot/BCD",
    "EFI/BOOT/BOOTX64.EFI",
)


def run(argv, *, payload=None, timeout=30):
    try:
        process = subprocess.run(argv, input=payload, cwd=PROJECT, env=ENVIRONMENT,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 check=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        raise EvidenceError(f"The installer could not complete {Path(argv[0]).name}.") from error
    if len(process.stdout) > MAX_RESULT:
        raise EvidenceError("An installer lab record is too large.")
    return process.stdout


def require_lab():
    if (
        os.geteuid() != 0 or Path("/sys/class/dmi/id/sys_vendor").read_text().strip() != "QEMU"
        or run(["/usr/bin/lsblk", "-dn", "-o", "SERIAL", DISK]).strip() != b"MOVELABGENUINE"
        or run(["/usr/bin/lsblk", "-bdn", "-o", "SIZE", DISK]).strip() != b"120259084288"
    ):
        raise EvidenceError("The disposable Windows VM disk was not found.")
    verify_state_directory()
    verify_live_media()


def verify_state_directory():
    info = LAB.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        raise EvidenceError("The installer state directory must be private to root.")


def verify_live_media():
    media_source = LIVE_MEDIUM / "live/filesystem.squashfs"
    if (run(["/usr/bin/findmnt", "-n", "-o", "FSTYPE", "/"]).strip() != b"overlay"
            or run(["/usr/bin/findmnt", "-n", "-M", LIVE_MEDIUM, "-o", "FSTYPE"]).strip() != b"iso9660"
            or not os.statvfs(LIVE_MEDIUM).f_flag & os.ST_RDONLY
            or not media_source.is_file() or (LAB / "debian.squashfs").resolve() != media_source):
        raise EvidenceError("Start this installer from its bootable USB media.")


def verify_install_payload():
    """Read the whole installation image before changing any partition."""
    try:
        expected = (PROJECT / "filesystem.sha256").read_text(encoding="ascii").strip()
        if not re.fullmatch(r"[a-f0-9]{64}", expected):
            raise ValueError("Invalid media checksum")
        with (LAB / "debian.squashfs").open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError("Media checksum mismatch")
    except (OSError, ValueError) as error:
        raise EvidenceError("The Debian image on the USB failed its read check. "
                            "Verify the ISO checksum and flash another USB stick before retrying.") from error


def installer_mode():
    if not HARDWARE_MEDIA.exists():
        require_lab()
        return "lab_media"
    info = HARDWARE_MEDIA.lstat()
    if (os.geteuid() != 0 or not stat.S_ISREG(info.st_mode) or info.st_uid != 0
            or info.st_mode & 0o022 or not EFI_VARIABLES.is_dir()):
        raise EvidenceError("This installer requires its hardware USB and an x86-64 UEFI startup.")
    verify_state_directory()
    verify_live_media()
    return "hardware"


def verify_startup_space(partition, target):
    link = Path("/dev/disk/by-partuuid") / partition
    target.check_partition(partition, link.resolve(strict=True))
    with mounted_volume(link, "vfat") as descriptor:
        info = os.fstatvfs(descriptor)
        if is_directory(descriptor, ("EFI", "debian")) or info.f_bavail * info.f_frsize < 16 * 1024 ** 2:
            raise EvidenceError("The Windows startup partition needs 16 MiB free and no existing Debian bootloader.")


def reviewed_note():
    descriptor = os.open(RUN_NOTE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as source:
        info = os.fstat(source.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                or info.st_mode & 0o077 or not 0 < info.st_size <= MAX_RESULT):
            raise EvidenceError("The reviewed lab proposal must be private to root.")
        payload = source.read(MAX_RESULT + 1)
    if len(payload) > MAX_RESULT:
        raise EvidenceError("The reviewed lab proposal is too large.")
    note = json.loads(payload)
    proposal = note.get("proposal")
    if note.get("backup_acknowledged") is not True or not proposal or not proposal.get("plan"):
        raise EvidenceError("The installer lab requires an explicitly reviewed proposal and backup acknowledgement.")
    return note, hashlib.sha256(payload).hexdigest()


def assessment(verify=None, *, check_resize=False, geometry_only=False):
    arguments = [
        "/usr/bin/unshare", "--mount", "--propagation", "private", "--",
        "/usr/bin/python3", "-m", "installer.assessment.live", "--cli", CLI,
    ]
    if verify is not None:
        arguments.append("--verify-folders")
    if check_resize:
        arguments.append("--resize-limits")
    if geometry_only:
        arguments.append("--geometry-only")
    payload = json.dumps(verify).encode() if verify is not None else None
    return json.loads(run(arguments, payload=payload, timeout=CHECK_TIMEOUT + 240 if check_resize else 120))


def selected_folders(note, report):
    selection = note.get("share")
    if selection is None:
        return
    if (not isinstance(selection, dict) or set(selection) != {"profile", "folders"}
            or not isinstance(selection["folders"], list) or not selection["folders"]
            or not all(isinstance(folder, str) for folder in selection["folders"])
            or len(set(selection["folders"])) != len(selection["folders"])):
        raise EvidenceError("The selected Windows folders have an invalid format.")
    if not any(profile["path"] == selection["profile"]
               and set(selection["folders"]) <= set(profile["folders"]) for profile in report["profiles"]):
        raise EvidenceError("The selected Windows folders are no longer available.")


def folder_requests(note):
    selection = note.get("share")
    if not isinstance(selection, dict) or "mode" not in selection:
        return None
    if (set(selection) - {"map_home", "identities"} != {"profile", "mode", "access", "folders"}
            or type(selection.get("map_home", False)) is not bool
            or selection["mode"] not in ("move", "dual_boot")
            or selection["access"] not in ("read_only", "read_write")
            or not isinstance(selection["folders"], list) or not 1 <= len(selection["folders"]) <= 64
            or not all(isinstance(folder, dict) and set(folder) == {"drive", "path"}
                       for folder in selection["folders"])):
        raise EvidenceError("The selected Windows folders have an invalid format.")
    return [{**folder, "profile": selection["profile"]} for folder in selection["folders"]]


def sharing_record(note, report, requests):
    if requests is None:
        selected_folders(note, report)
        return None
    drives = {drive["letter"]: drive for drive in report["drives"]}
    system = next((drive for drive in drives.values() if drive["system"]), None)
    if system is None:
        raise EvidenceError("The Windows startup drive for the selected folders could not be confirmed.")
    identifiers = ("partition_uuid", "filesystem_uuid")
    volumes = {}
    for request in requests:
        letter = request["drive"]
        drive = drives.get(letter)
        if drive is None:
            raise EvidenceError("A selected Windows drive is no longer available.")
        volume = volumes.setdefault(letter, {"letter": letter, "folders": [],
                                              **{key: drive[key] for key in identifiers}})
        volume["folders"].append(request["path"])
    record = {"schema_version": 2, "system": {key: system[key] for key in identifiers},
              "volumes": list(volumes.values()), **{key: note["share"][key]
                                                   for key in ("profile", "mode", "access")}}
    # A drive letter can be reassigned to another physical disk between review and execution.
    expected = {key: {field: value[field] for field in identifiers} for key, value in volumes.items()}
    if "identities" in note["share"] or any(key != system["letter"] for key in volumes):
        if expected != note["share"].get("identities"):
            raise EvidenceError("A selected Windows drive changed. Check the folders and review the plan again.")
    validate_configuration(dict(record, uid=1000))
    return record


def prepare():
    mode = installer_mode()
    note, digest = reviewed_note()
    proposal = note["proposal"]
    plan = proposal["plan"]
    shrink = plan.get("windows_shrink") is not None
    if shrink and (mode != "hardware" or note.get("resize_checked") is not True
                   or note.get("resize_acknowledged") is not True):
        raise EvidenceError("The Windows resize must be checked and explicitly approved.")
    size = plan["capacity_gib"]
    if type(size) is not int or size < 32 or (mode != "hardware" and size > 112):
        raise EvidenceError("The proposal has an invalid Debian capacity.")
    verify_install_payload()
    requests = folder_requests(note)
    report = assessment(requests, check_resize=note.get("resize_checked") is True)
    current = json.loads(run([CLI, "propose", "--evidence", "-", "--size-gib", str(size)],
                             payload=json.dumps(report["evidence"]).encode()))
    if current != proposal or current["blocker"] is not None or (
        mode != "hardware" and plan["preserve"]["name"] != "sda"
    ):
        raise EvidenceError("The current disk layout differs from the reviewed proposal.")
    sharing = sharing_record(note, report, requests)
    if sharing:
        selected_profile = next((p for p in report["profiles"] if p["path"] == sharing["profile"]), {})
        appbridge.atomic_record(LAB / "locations.json", selected_profile.get("locations", {}), None, private=True)
    appbridge.verify_selection(note, report)
    approved_names = {row["windows_name"] for row in (note.get("appbridge") or {}).get("apps", [])}
    appbridge.atomic_record(LAB / "inventory.json", {
        "detected": len(report["apps"]),
        "manual": [row["windows_name"] for row in report["apps"]
                   if row["windows_name"] not in approved_names and not row.get("package")],
    }, None, private=True)
    require_windows_firmware(plan["windows"]["efi_uuid"])
    ORIGINAL_WINDOWS.write_bytes(startup.pin_windows(plan["windows"]["efi_uuid"]))
    if not all(Path(__file__).with_name(name).is_file()
               for name in ("grub-theme.txt", *GRUB_SELECTION_SLICES)):
        raise EvidenceError("The operating-system selection screen is missing from this build.")
    grub_packages()
    windows_menu_helper()
    run(["/usr/bin/rsync", "--version"])
    run(["/usr/bin/unsquashfs", "-stat", LAB / "debian.squashfs"])
    filesystems = Path("/proc/filesystems").read_text().split()
    if "squashfs" not in filesystems:
        raise EvidenceError("The builder must load its squashfs kernel module before installing.")
    system = plan["windows"]["system_uuid"]
    if not GUID.fullmatch(system):
        raise EvidenceError("The Windows volume could not be identified.")
    volume = next(part for part in plan["preserve"]["partitions"] if part["uuid"] == system)
    device = verified_volume({"partition_uuid": system, "filesystem_uuid": volume["filesystem_uuid"]})
    verify_ntfs(device)
    from installer.calamares.lab.gpt import allocate_debian
    from installer.calamares.lab.target import InstallDisk

    target = InstallDisk.identify(plan["preserve"], run)
    target.check_partition(system, device)
    verify_startup_space(plan["windows"]["efi_uuid"], target)
    from installer.calamares.lab.resize import ntfs_size, resize_windows
    from installer.calamares.lab.gpt import verified_geometry
    from installer.assessment import region

    preserved = plan["preserve"]
    verified_geometry(preserved, target.path)
    if not shrink:
        observed = region.inspect_gap(plan)
        if observed["kind"] != "empty" and not region.consent_matches(observed, note.get("signature")):
            raise EvidenceError("The old filesystem was not reviewed for this exact region. Scan again.")
    if not shrink and (note.get("signature") or {}).get("kind") == "ext_after_resize":
        raise EvidenceError("Only a reviewed resize can use conditional signature approval.")
    actual = ntfs_size(device, preserved["sector_bytes"], volume["sectors"] * preserved["sector_bytes"])
    transaction = Transaction.begin(target, note, digest, actual)
    resized = None
    if shrink:
        resized = resize_windows(plan, target, device, transaction)
    else:
        verify_ntfs(device)
        transaction.update("prepared")
    if mode == "lab_media":
        require_lab()
    try:
        allocate_debian(plan, target=target, preserved_partitions=resized, transaction=transaction,
                        consent=note.get("signature"))
        run(["/usr/bin/udevadm", "settle"])
        post = assessment(geometry_only=True)["evidence"]
        # Never remount Windows after a shrink. The Rust handoff still matches every
        # preserved partition, identity, size and the new ext4 partition.
        post["windows"] = report["evidence"]["windows"]
        if not shrink:
            verify_ntfs(device)
        transaction.update("copying")
        diagnostics.record("image", "started", device="target")
    except (OSError, EvidenceError) as error:
        transaction.fail("allocation")
        raise error
    return digest, mount_handoff(proposal, post), sharing


def verify_ntfs(device):
    try:
        result = subprocess.run([PROJECT / "bin/debian-move-ntfs-check", device], env=ENVIRONMENT,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=90, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise EvidenceError(HEALTH_MESSAGES[2]) from error
    if result.returncode:
        reason = HEALTH_MESSAGES.get(result.returncode, HEALTH_MESSAGES[2])
        raise EvidenceError(reason + " Start Windows, finish any disk check, save your work and run "
                            "shutdown /s /t 0 before starting setup again.")


def installation_root(value, partitions):
    if not isinstance(value, str) or not partitions or [p["mountPoint"] for p in partitions] != ["/", "/boot/efi"]:
        raise EvidenceError("Calamares did not mount the new Debian system.")
    root = Path(value)
    if root.parent != Path("/tmp") or not root.name.startswith("calamares-root-"):
        raise EvidenceError("Calamares provided an unexpected mount directory.")
    for mount in partitions:
        target = root / mount["mountPoint"].lstrip("/")
        actual = run(["/usr/bin/findmnt", "-n", "-o", "MAJ:MIN", "-M", target]).decode().strip()
        expected = Path(mount["device"]).stat().st_rdev
        if actual != f"{os.major(expected)}:{os.minor(expected)}":
            raise EvidenceError("The Debian or EFI mount differs from the approved device.")
    return root


def signatures(root):
    hashes = {}
    for path in WINDOWS_FILES:
        try:
            with (root / "boot/efi" / path).open("rb") as stream:
                hashes[path] = hashlib.file_digest(stream, "sha256").hexdigest()
        except FileNotFoundError:
            if path != WINDOWS_FILES[-1]:
                raise EvidenceError("The Windows startup files are unavailable.")
    return hashes


def grub_packages():
    packages = []
    for name in ("grub2-common", "grub-efi-amd64-unsigned", "grub-efi-amd64-bin"):
        matches = list((LAB / "packages").glob(f"{name}_*.deb"))
        if len(matches) != 1 or not matches[0].is_file():
            raise EvidenceError("An offline GRUB package is missing from the installer lab.")
        packages.append(matches[0])
    return packages


def windows_menu_entry(entry):
    title = "menuentry 'Windows Boot Manager'"
    direct_loader = "chainloader /EFI/Microsoft/Boot/bootmgfw.efi"
    if entry.count(title) != 1 or entry.count(direct_loader) != 1:
        raise EvidenceError("The reviewed Windows startup menu entry is invalid.")
    return entry.replace(title, f"{title} --hotkey=w").replace(
        direct_loader, f"chainloader /EFI/debian/{WINDOWS_MENU_HELPER}"
    )


def windows_menu_helper():
    source = PROJECT / "bin" / WINDOWS_MENU_HELPER
    if not source.exists():
        raise EvidenceError("The Windows startup helper is unavailable in this build.")
    with source.open("rb") as executable:
        if not is_amd64_pe(executable, efi_application=True):
            raise EvidenceError("The native Windows startup helper is invalid.")
    return source


def install_grub_packages(root):
    with tempfile.TemporaryDirectory(dir=root / "tmp", prefix="move-grub-") as work:
        names = []
        for package in grub_packages():
            target = Path(work) / package.name
            shutil.copyfile(package, target)
            names.append("/" + str(target.relative_to(root)))
        run(["/usr/sbin/chroot", root, "/usr/bin/dpkg", "--install", *names], timeout=None)
        if maintenance.audit(root, check=False):
            raise EvidenceError("The Debian boot packages did not finish configuring. Export diagnostics before restarting.")


def installed_account(root, username):
    if not isinstance(username, str) or not re.fullmatch(r"[a-z_][a-z0-9_-]*", username):
        raise EvidenceError("Calamares did not create an expected Debian account.")
    record = run(["/usr/sbin/chroot", root, "/usr/bin/getent", "passwd", username])
    account = record.decode().strip().split(":")
    if len(account) != 7 or account[0] != username or account[5] != f"/home/{username}":
        raise EvidenceError("The new Debian account does not have the expected home directory.")
    return account


def map_home_folders(home, config, uid, gid, locations=None):
    mapped = []
    locations = locations or {}
    for volume, paths in folder_layout(config):
        is_system = volume["partition_uuid"] == config["system"]["partition_uuid"]
        for parts, label in paths:
            standard = next((name for name, value in locations.items() if name in FOLDERS
                             and value == {"drive": volume["letter"], "path": parts}), None)
            if not standard and not locations and is_system and parts[:-1] == config["profile"] and parts[-1] in FOLDERS:
                standard = parts[-1]
            if not standard:
                continue
            link = home / standard
            try:
                # Never replace a populated folder, a regular file, or an existing link.
                if link.exists() and not link.is_symlink() and link.is_dir() and not any(link.iterdir()):
                    link.rmdir()
                link.symlink_to(DESTINATION / label, target_is_directory=True)
            except FileExistsError:
                continue
            os.chown(link, uid, gid, follow_symlinks=False)
            mapped.append(standard)
    if mapped:
        # Tell GNOME which folders were linked even on localized desktops.
        config_dir = appbridge.user_directory(home, (".config",), uid, gid)
        settings = config_dir / "user-dirs.dirs"
        keys = {"Downloads": "DOWNLOAD", "Desktop": "DESKTOP", "Documents": "DOCUMENTS",
                "Music": "MUSIC", "Pictures": "PICTURES", "Videos": "VIDEOS"}
        try:
            with settings.open("x", encoding="utf-8") as output:
                for name in mapped:
                    output.write(f'XDG_{keys[name]}_DIR="$HOME/{name}"\n')
                os.fchmod(output.fileno(), 0o600)
                os.fchown(output.fileno(), uid, gid)
        except FileExistsError:
            pass


def install_sharing(root, note, username, sharing):
    if note.get("share") is None:
        return
    account = installed_account(root, username)
    if sharing is None:
        plan = note["proposal"]["plan"]
        system = plan["windows"]["system_uuid"]
        volume = next(part for part in plan["preserve"]["partitions"] if part["uuid"] == system)
        sharing = {"schema_version": 1, "partition_uuid": system,
                   "filesystem_uuid": volume["filesystem_uuid"], **note["share"]}
    config = validate_configuration(dict(sharing, uid=int(account[2])))
    directory = root / "etc/debian-move"
    directory.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(directory / "sharing.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(config, stream)
    identities = [config] if config["schema_version"] == 1 else [config["system"], *config["volumes"]]
    rules = reconnect.rules(identities)
    rules_path = root / "etc/udev/rules.d"
    rules_path.mkdir(parents=True, exist_ok=True)
    payload.write_config(rules_path / "99-debian-move-ntfs.rules", rules)
    service = "debian-move-share.service"
    payload.install(PROJECT / "installer/assessment" / service, root / "usr/lib/systemd/system" / service)
    run(["/usr/bin/systemctl", "--root", root, "enable", service])
    home = root / account[5].lstrip("/")
    link = home / "Windows Files"
    link.symlink_to(DESTINATION, target_is_directory=True)
    os.chown(link, int(account[2]), int(account[3]), follow_symlinks=False)
    if config["schema_version"] == 2 and note["share"].get("map_home"):
        map_home_folders(home, config, int(account[2]), int(account[3]),
                         json.loads((LAB / "locations.json").read_text()))


def install_appbridge(root, approval_digest, username):
    note, digest = reviewed_note()
    if digest != approval_digest:
        raise EvidenceError("The reviewed setup changed while Calamares was running.")
    transaction = Transaction.mounted(root, note, digest)
    needs_windows = transaction.value["verify_windows"]
    selection = appbridge.selection(note) or {"apps": [], "gaming": False, "data": False, "profile": None}
    packages = {row["package"] for row in selection["apps"]}
    if selection["gaming"]:
        packages.add("steam-installer")
    account = installed_account(root, username)
    home = root / account[5].lstrip("/")
    uid, gid = int(account[2]), int(account[3])
    entry = home.lstat()
    if not stat.S_ISDIR(entry.st_mode) or entry.st_uid != uid or uid < 1000 or gid == 0:
        raise EvidenceError("The Debian home directory could not be verified for AppBridge.")

    resources = PROJECT / "installer/calamares/lab"
    launcher = root / "usr/bin/debian-move-appbridge"
    payload.install(resources / launcher.name, launcher, 0o755)
    for name in ("usr/share/applications/debian-move-appbridge.desktop",
                 "etc/xdg/autostart/debian-move-welcome.desktop",
                 "etc/xdg/autostart/debian-move-power-session.desktop"):
        payload.install(resources / Path(name).name, root / name)

    units = root / "usr/lib/systemd/system"
    for unit in payload.UNITS:
        payload.install(resources / unit, units / unit)
    run(["/usr/bin/systemctl", "--root", root, "enable", "debian-move-power.service"])
    present = appbridge.confirm_installed(packages, root)
    issue = maintenance.audit(root, check=False)
    offline = PROJECT / "packages"
    results = {}
    for package in sorted(packages):
        if package in present:
            results[package] = "installed"
        elif not issue and not package.startswith("flatpak:") and any(offline.glob(f"{package}_*.deb")):
            results[package] = appbridge.provision(root, package, offline)
            issue = maintenance.audit(root, check=False)
        else:
            results[package] = "pending"

    transfers = {}
    plan = note["proposal"]["plan"]
    folders = note.get("share") is not None
    deferred = False
    if appbridge.pending_transfers(selection):
        system = plan["windows"]["system_uuid"]
        volume = next(part for part in plan["preserve"]["partitions"] if part["uuid"] == system)
        identity = {"partition_uuid": system, "filesystem_uuid": volume["filesystem_uuid"]}
        deferred = bool(plan.get("windows_shrink"))
        if not deferred:
            try:
                device = verified_volume(identity)
                run([PROJECT / "bin/debian-move-ntfs-check", device], timeout=90)
                from apps.deferred import as_account
                with mounted_volume(device, "ntfs", uid=uid, gid=gid) as source:
                    transfers = as_account(source, home, uid, gid, account[5], selection)
                    deferred = any(state not in appbridge.imports.DONE for state in transfers.values())
            except (EvidenceError, OSError, ValueError, subprocess.SubprocessError):
                deferred = True
        if deferred:
            # ntfsresize can leave the Windows volume due for a Windows check.
            # Do not open it until an independent clean-state check succeeds.
            directory = root / "etc/debian-move"
            directory.mkdir(mode=0o700, exist_ok=True)
            appbridge.atomic_record(directory / "import.json", {
                "uid": uid, "identity": identity, "appbridge": selection,
            }, None, private=True)
            if not transfers:
                transfers = appbridge.pending_transfers(selection)
            appbridge.atomic_record(root / appbridge.TRANSFERS.relative_to("/"), transfers, gid)
            if not folders:
                rules_path = root / "etc/udev/rules.d"
                rules_path.mkdir(parents=True, exist_ok=True)
                payload.write_config(rules_path / "99-debian-move-ntfs.rules", reconnect.rules([identity]))
                run(["/usr/bin/systemctl", "--root", root, "enable", "debian-move-import.service"])

    if folders or deferred:
        payload.install(PROJECT / "installer/assessment" / reconnect.TRIGGER, units / reconnect.TRIGGER)
        payload.write_config(units / "debian-move-reconnect.path", reconnect.path_unit(uid))
        run(["/usr/bin/systemctl", "--root", root, "enable", "debian-move-reconnect.path"])

    mapped = sorted((home / name).readlink().name for name in FOLDERS if (home / name).is_symlink()
                    and (home / name).readlink().parent == DESTINATION)
    appbridge.write_report(root, results, transfers, rows=selection["apps"], gid=gid,
                           folders=folders, mapped=mapped, uid=uid, issue=issue,
                           inventory=json.loads((LAB / "inventory.json").read_text()), verify_windows=needs_windows)
    if issue or any(status != "installed" for status in results.values()):
        dispatcher = root / "etc/NetworkManager/dispatcher.d/90-debian-move-appbridge"
        dispatcher.parent.mkdir(parents=True, exist_ok=True)
        payload.install(resources / "debian-move-appbridge-online", dispatcher, 0o755)
        run(["/usr/bin/systemctl", "--root", root, "enable", "debian-move-appbridge.timer"])
    if needs_windows:
        system = plan["windows"]["system_uuid"]
        windows_volume = next(part for part in plan["preserve"]["partitions"] if part["uuid"] == system)
        appbridge.atomic_record(root / "etc/debian-move/verification.json", {
            "partition_uuid": system, "filesystem_uuid": windows_volume["filesystem_uuid"],
            "uid": uid, "reason": "post_resize"}, None, private=True)
    transaction.update("apps")
    appbridge.atomic_record(root / "var/lib/debian-move/installation.json",
                            transaction.value, None, private=True)


def install_basic_graphics_entry(root, use_by_default):
    root_id = run(["/usr/bin/findmnt", "-n", "-o", "UUID", "-M", root]).decode().strip()
    if not GUID.fullmatch(root_id):
        raise EvidenceError("The Debian filesystem could not be identified for the basic graphics entry.")
    script = root / "etc/grub.d/13_debian_move_basic_graphics"
    script.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        "versions=$(/usr/bin/linux-version list | /usr/bin/linux-version sort --reverse)\n"
        "for version in $versions; do\n"
        "    case $version in ''|*[!0-9A-Za-z.+~-]*) continue ;; esac\n"
        "    test -f \"/boot/vmlinuz-$version\" && test -f \"/boot/initrd.img-$version\" || continue\n"
        "    cat <<EOF\n"
        "menuentry 'Debian (basic graphics)' --class debian --id debian-move-basic-graphics {\n"
        "    load_video\n"
        "    set gfxpayload=keep\n"
        "    insmod gzio\n"
        f"    search --no-floppy --fs-uuid --set=root {root_id}\n"
        f"    linux /boot/vmlinuz-$version root=UUID={root_id} ro nomodeset\n"
        "    initrd /boot/initrd.img-$version\n"
        "}\n"
        "EOF\n"
        "    exit 0\n"
        "done\n"
        "echo 'Debian Move: no installed kernel and initramfs pair found.' >&2\n"
        "exit 1\n"
    )
    script.chmod(0o755)
    if use_by_default:
        (root / "etc/default/grub.d/98-debian-move-basic-graphics.cfg").write_text(
            "GRUB_DEFAULT=debian-move-basic-graphics\n"
        )


def configure(root, approval_digest, username, sharing):
    before = signatures(root)
    if (root / "boot/efi/EFI/debian").exists():
        raise EvidenceError("An existing Debian EFI directory is already present.")
    note, digest = reviewed_note()
    if digest != approval_digest:
        raise EvidenceError("The reviewed setup changed while Calamares was running.")
    transaction = Transaction.mounted(root, note, digest)
    transaction.update("copied")
    diagnostics.record("image", "ok", device="target")
    install_grub_packages(root)
    library = root / "usr/lib/debian-move"
    for filename in payload.ASSESSMENT:
        relative = Path("installer/assessment") / filename
        payload.install(PROJECT / relative, library / relative)
    for name in payload.APPBRIDGE:
        module = Path("apps") / name
        payload.install(PROJECT / module, library / module)
    for source in Path("/usr/lib/debian-move").glob("*.qml"):
        payload.install(source, library / source.name)
    payload.install("/usr/lib/debian-move/debian-move-welcome", library / "debian-move-welcome", 0o755)
    for name, destination in (("debian-move-ntfs-check", library / "debian-move-ntfs-check"),
                              ("debian-move", root / "usr/bin/debian-move")):
        payload.install(PROJECT / "bin" / name, destination, 0o755)
    install_sharing(root, note, username, sharing)
    (root / "etc/xdg/autostart/debian-move.desktop").unlink(missing_ok=True)
    (root / "etc/polkit-1/rules.d/50-debian-move-assessment.rules").unlink(missing_ok=True)
    live_dconf = root / "etc/dconf/db/local.d/00-debian-move"
    if live_dconf.is_file():
        installed_settings, _, _ = live_dconf.read_text().partition("[org/gnome/shell]")
        live_dconf.write_text(installed_settings)
        run(["/usr/sbin/chroot", root, "/usr/bin/dconf", "update"])
    live_prompt = root / "etc/debian_chroot"
    if live_prompt.is_file() and live_prompt.read_text().strip() == "live":
        live_prompt.unlink()
    defaults = root / "etc/default/grub.d"
    defaults.mkdir(exist_ok=True)
    theme = root / "boot/grub/themes/debian-move"
    theme.mkdir(parents=True, exist_ok=True)
    payload.install(Path(__file__).with_name("grub-theme.txt"), theme / "theme.txt")
    for slice_name in GRUB_SELECTION_SLICES:
        payload.install(Path(__file__).with_name(slice_name), theme / slice_name)
    (defaults / "99-debian-move.cfg").write_text(GRUB_DEFAULTS)
    install_basic_graphics_entry(root, note.get("basic_graphics", False))
    script = root / "etc/grub.d/12_debian_move_windows"
    source = windows_menu_helper()
    destination = root / "boot/efi/EFI/debian"
    destination.mkdir(exist_ok=True)
    shutil.copyfile(source, destination / WINDOWS_MENU_HELPER)
    esp = note["proposal"]["plan"]["windows"]["efi_uuid"]
    pin = ORIGINAL_WINDOWS.read_bytes()
    if startup.pin_windows(esp) != pin:
        raise EvidenceError("The original Windows firmware entry changed during setup.")
    (destination / startup.PIN_FILE).write_bytes(pin)
    config = root / "etc/debian-move"
    config.mkdir(exist_ok=True, mode=0o700)
    appbridge.atomic_record(config / "startup.json", {
        "esp": esp, "pin": hashlib.sha256(pin).hexdigest(),
    }, None, private=True)
    launcher = root / "usr/bin/debian-move-startup"
    payload.install(PROJECT / "installer/calamares/lab" / launcher.name, launcher, 0o755)
    unit = "debian-move-startup.service"
    payload.install(PROJECT / "installer/assessment" / unit, root / "usr/lib/systemd/system" / unit)
    run(["/usr/bin/systemctl", "--root", root, "enable", unit])
    entry = windows_menu_entry(note["proposal"]["plan"]["windows_grub_entry"])
    script.write_text("#!/bin/sh\nexec tail -n +3 \"$0\"\n" + entry)
    script.chmod(0o755)
    transaction.update("bootloader", bootloader="debian", original_windows=hashlib.sha256(pin).hexdigest())
    return before


def firmware_options(entries, esp_uuid, loader):
    order = BOOT_ORDER.search(entries)
    if not order:
        return []
    lines = entries.casefold().splitlines()
    return [number for number in order[1].upper().split(",")
            if any(line.startswith(f"boot{number.lower()}*")
                   and f",gpt,{esp_uuid.casefold()}," in line
                   and f"file({loader.casefold()})" in line for line in lines)]


def firmware_has(entries, esp_uuid, loader):
    return bool(firmware_options(entries, esp_uuid, loader))


def windows_optional_data(variable):
    # efivarfs prepends four bytes of variable attributes to an EFI_LOAD_OPTION.
    if not 12 <= len(variable) <= 4096 or not variable[4] & 1:
        return False
    path_length = int.from_bytes(variable[8:10], "little")
    for offset in range(10, len(variable) - 1, 2):
        if variable[offset:offset + 2] == b"\0\0":
            optional = offset + 2 + path_length
            return path_length >= 4 and variable[optional:].startswith(b"WINDOWS\0")
    return False


def require_windows_firmware(esp_uuid, entries=None):
    if entries is None:
        entries = run([EFI_TOOL, "-v"]).decode()
    for number in firmware_options(entries, esp_uuid, WINDOWS_LOADER):
        try:
            with (EFI_VARIABLES / f"Boot{number}-{EFI_GLOBAL}").open("rb") as source:
                if windows_optional_data(source.read(4097)):
                    return
        except FileNotFoundError:
            continue
    raise EvidenceError("Start Windows through its original firmware entry before installing Debian.")


def verify(root, before, esp):
    if before != signatures(root):
        raise EvidenceError("An existing Windows startup file changed.")
    if not (root / "boot/efi/EFI/debian/grubx64.efi").is_file():
        raise EvidenceError("The Debian EFI loader was not installed.")
    config = root / "boot/grub/grub.cfg"
    run(["/usr/bin/grub-script-check", config])
    config_text = config.read_text()
    if "menuentry 'Windows Boot Manager'" not in config_text:
        raise EvidenceError("The startup menu is missing Windows Boot Manager.")
    if "menuentry 'Debian (basic graphics)'" not in config_text or " ro nomodeset" not in config_text:
        raise EvidenceError("The startup menu is missing the basic graphics option.")
    theme_path = "boot/grub/themes/debian-move/theme.txt"
    if (theme_path not in config_text or not (root / theme_path).is_file()
            or not all((root / theme_path).with_name(name).is_file() for name in GRUB_SELECTION_SLICES)):
        raise EvidenceError("The operating-system selection screen was not installed.")
    source = windows_menu_helper()
    helper = root / "boot/efi/EFI/debian" / WINDOWS_MENU_HELPER
    if (not helper.is_file() or helper.read_bytes() != source.read_bytes()
            or f"chainloader /EFI/debian/{WINDOWS_MENU_HELPER}" not in config_text):
        raise EvidenceError("The native Windows startup helper was not installed correctly.")
    entries = run([EFI_TOOL, "-v"]).decode()
    esp_uuid = esp["partuuid"]
    debian = firmware_options(entries, esp_uuid, DEBIAN_LOADER)
    if not debian:
        raise EvidenceError("UEFI does not list the Debian loader on the reviewed startup partition.")
    first = BOOT_ORDER.search(entries)[1].split(",")[0]
    if first.upper() != debian[0]:
        raise EvidenceError("The Debian startup menu is not first in the firmware order.")
    require_windows_firmware(esp_uuid, entries)
    pin = (helper.parent / startup.PIN_FILE).read_bytes()
    if (pin != ORIGINAL_WINDOWS.read_bytes()
            or startup.identify(*startup.records(esp_uuid), pin)[0] != "ready"):
        raise EvidenceError("The installed menu could not verify the original Windows boot option.")
    note, approval = reviewed_note()
    transaction = Transaction.mounted(root, note, approval)
    transaction.update("verified")
    diagnostics.record("bootloader", "ok", device="efi")


def schedule_restart(mount_point, approval_digest=None):
    if approval_digest is not None and reviewed_note()[1] != approval_digest:
        raise EvidenceError("The reviewed setup changed before restarting.")
    if not isinstance(mount_point, str) or not re.fullmatch(r"/tmp/calamares-root-[A-Za-z0-9._-]+", mount_point):
        raise EvidenceError("The completed installation mount could not be verified.")
    targets = run(["/usr/bin/findmnt", "--kernel", "--list", "--noheadings", "--output", "TARGET"])
    root = os.fsencode(mount_point)
    if any(target == root or target.startswith(root + b"/") for target in targets.splitlines()):
        raise EvidenceError("Debian setup could not finish unmounting the installed system.")
    # Defer the choice to the unprivileged finish screen. The private verified
    # marker is the only authority for a one-time Windows handoff.
    if approval_digest is not None:
        note, _ = reviewed_note()
        value = Transaction.finish(note, approval_digest)
        appbridge.atomic_record(COMPLETION, {
            "approval": approval_digest, "restarting": False, "esp": value["esp"],
            "windows_check": value["verify_windows"], "pin": value["original_windows"],
            "once_attempted": False, "automatic": note.get("windows_first") is True,
        }, None, private=True)
        diagnostics.record("complete", "ok")
        return
    restart_after_delay()


def restart_after_delay():
    run(["/usr/bin/systemd-run", "--quiet", "--on-active=4s", "--timer-property=AccuracySec=1s",
         "--unit=debian-move-restart", "/usr/bin/systemctl", "reboot"])


def finish_request(windows):
    installer_mode()
    verify_state_directory()
    marker = json.loads(COMPLETION.read_text(encoding="utf-8"))
    if marker.get("restarting") is not False or type(windows) is not bool:
        raise EvidenceError("Setup already requested a restart.")
    if windows:
        if marker["windows_check"] is not True or marker["once_attempted"] is not False:
            raise EvidenceError("Choose Windows in the startup menu.")
        pin = ORIGINAL_WINDOWS.read_bytes()
        if hashlib.sha256(pin).hexdigest() != marker["pin"]:
            raise EvidenceError("The Windows startup reference changed.")
        marker["once_attempted"] = True
        appbridge.atomic_record(COMPLETION, marker, None, private=True)
        try:
            startup.select_windows_once(marker["esp"], pin)
            diagnostics.record("handoff", "boot_next", device="efi")
        except (OSError, EvidenceError, subprocess.SubprocessError, ValueError):
            diagnostics.record("handoff", "manual_boot", device="efi")
            return {"manual": True, "restarting": False}
    restart_after_delay()
    marker["restarting"] = True
    appbridge.atomic_record(COMPLETION, marker, None, private=True)
    return {"manual": False, "restarting": True}
