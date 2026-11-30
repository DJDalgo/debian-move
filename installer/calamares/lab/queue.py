"""Run the reviewed storage and startup jobs only in the tagged Calamares lab."""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from installer.assessment.live import ENVIRONMENT, GUID, MAX_RESULT
from installer.assessment.runtime import validate_configuration
from installer.assessment.windows import EvidenceError, is_amd64_pe
from installer.calamares.handoff import mount_handoff

PROJECT = Path("/opt/debian-move-lab")
LAB = Path("/run/debian-move-lab")
LIVE_MEDIUM = Path("/run/live/medium")
RUN_NOTE = LAB / "approval.json"
CLI = PROJECT / "bin/debian-move"
DISK = "/dev/sda"
EFI_TOOL = "/usr/bin/efibootmgr"
WINDOWS_LOADER = "\\EFI\\Microsoft\\Boot\\bootmgfw.efi"
DEBIAN_LOADER = "\\EFI\\debian\\grubx64.efi"
WINDOWS_MENU_HELPER = "debian-move-windows.efi"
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
        raise EvidenceError(f"The installer lab could not complete {Path(argv[0]).name}.") from error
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
    info = LAB.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        raise EvidenceError("The installer lab state directory must be private to root.")
    if run(["/usr/bin/findmnt", "-n", "-o", "SOURCE", "/"]).strip() == b"/dev/vda1":
        return False
    media_source = LIVE_MEDIUM / "live/filesystem.squashfs"
    if (run(["/usr/bin/findmnt", "-n", "-o", "FSTYPE", "/"]).strip() != b"overlay"
            or run(["/usr/bin/findmnt", "-n", "-M", LIVE_MEDIUM, "-o", "FSTYPE"]).strip() != b"iso9660"
            or not os.statvfs(LIVE_MEDIUM).f_flag & os.ST_RDONLY
            or not media_source.is_file() or (LAB / "debian.squashfs").resolve() != media_source):
        raise EvidenceError("The disposable installer must run from its Debian lab system or boot media.")
    return True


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


def assessment(verify=None):
    arguments = [
        "/usr/bin/unshare", "--mount", "--propagation", "private", "--",
        "/usr/bin/python3", "-m", "installer.assessment.live", "--cli", CLI,
    ]
    if verify is not None:
        arguments.append("--verify-folders")
    payload = json.dumps(verify).encode() if verify is not None else None
    return json.loads(run(arguments, payload=payload, timeout=120))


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
    if (set(selection) != {"profile", "mode", "access", "folders"}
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
    validate_configuration(dict(record, uid=1000))
    return record


def prepare():
    note, digest = reviewed_note()
    proposal = note["proposal"]
    plan = proposal["plan"]
    if plan.get("windows_shrink") is not None:
        raise EvidenceError("The Calamares lab supports existing free space only. Use the isolated resize proof for shrink testing.")
    size = plan["capacity_gib"]
    if type(size) is not int or not 32 <= size <= 112:
        raise EvidenceError("The lab proposal has an invalid Debian capacity.")
    requests = folder_requests(note)
    report = assessment(requests)
    current = json.loads(run([CLI, "propose", "--evidence", "-", "--size-gib", str(size)],
                             payload=json.dumps(report["evidence"]).encode()))
    if current != proposal or current["blocker"] is not None or plan["preserve"]["name"] != "sda":
        raise EvidenceError("The current disk layout differs from the reviewed proposal.")
    sharing = sharing_record(note, report, requests)
    require_windows_firmware(plan["windows"]["efi_uuid"])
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
    try:
        run([PROJECT / "bin/debian-move-ntfs-check", f"/dev/disk/by-partuuid/{system}"])
    except EvidenceError as error:
        raise EvidenceError("Windows must shut down fully with a clean, unencrypted filesystem.") from error
    backend = note.get("storage_backend", "kpmcore")
    if backend == "sfdisk":
        from installer.calamares.lab.gpt import allocate_debian

        allocate_debian(plan)
    elif backend == "kpmcore":
        run([PROJECT / "bin/debian-move-storage-lab", "--apply-tagged-windows-vm"],
            payload=json.dumps(proposal).encode(), timeout=180)
    else:
        raise EvidenceError("The reviewed installer lab uses an unsupported partitioning backend.")
    run(["/usr/bin/udevadm", "settle"])
    return digest, mount_handoff(proposal, assessment()["evidence"]), sharing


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
    direct_loader = "chainloader /EFI/Microsoft/Boot/bootmgfw.efi"
    if entry.count(direct_loader) != 1:
        raise EvidenceError("The reviewed Windows startup menu entry is invalid.")
    return entry.replace(direct_loader, f"chainloader /EFI/debian/{WINDOWS_MENU_HELPER}")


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
        run(["/usr/sbin/chroot", root, "/usr/bin/dpkg", "--install", *names], timeout=180)


def install_sharing(root, note, username, sharing):
    if note.get("share") is None:
        return
    if not username:
        raise EvidenceError("Calamares did not create a Debian account for the shared folders.")
    record = run(["/usr/sbin/chroot", root, "/usr/bin/getent", "passwd", username])
    account = record.decode().strip().split(":")
    if len(account) != 7 or account[0] != username or account[5] != f"/home/{username}":
        raise EvidenceError("The new Debian account does not have the expected home directory.")
    if sharing is None:
        plan = note["proposal"]["plan"]
        system = plan["windows"]["system_uuid"]
        volume = next(part for part in plan["preserve"]["partitions"] if part["uuid"] == system)
        sharing = {"schema_version": 1, "partition_uuid": system,
                   "filesystem_uuid": volume["filesystem_uuid"], **note["share"]}
    config = validate_configuration(dict(sharing, uid=int(account[2])))
    directory = root / "etc/debian-move"
    directory.mkdir(mode=0o700)
    fd = os.open(directory / "sharing.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(config, stream)
    for filename in ("windows.py", "folders.py", "live.py", "sharing.py", "runtime.py"):
        relative = Path("installer/assessment") / filename
        shutil.copyfile(PROJECT / relative, root / "usr/lib/debian-move" / relative)
    if config.get("access") == "read_write":
        guard = root / "usr/lib/debian-move/debian-move-ntfs-check"
        shutil.copyfile(PROJECT / "bin/debian-move-ntfs-check", guard)
        guard.chmod(0o755)
    service = "debian-move-share.service"
    shutil.copyfile(PROJECT / "installer/assessment" / service, root / "usr/lib/systemd/system" / service)
    run(["/usr/bin/systemctl", "--root", root, "enable", service])
    link = root / account[5].lstrip("/") / "Windows Files"
    link.symlink_to("/run/debian-move-share", target_is_directory=True)
    os.chown(link, int(account[2]), int(account[3]), follow_symlinks=False)


def configure(root, approval_digest, username, sharing):
    before = signatures(root)
    if (root / "boot/efi/EFI/debian").exists():
        raise EvidenceError("An existing Debian EFI directory is already present.")
    note, digest = reviewed_note()
    if digest != approval_digest:
        raise EvidenceError("The reviewed setup changed while Calamares was running.")
    install_grub_packages(root)
    install_sharing(root, note, username, sharing)
    (root / "etc/xdg/autostart/debian-move.desktop").unlink(missing_ok=True)
    (root / "etc/polkit-1/rules.d/50-debian-move-assessment.rules").unlink(missing_ok=True)
    live_prompt = root / "etc/debian_chroot"
    if live_prompt.is_file() and live_prompt.read_text().strip() == "live":
        live_prompt.unlink()
    defaults = root / "etc/default/grub.d"
    defaults.mkdir(exist_ok=True)
    theme = root / "boot/grub/themes/debian-move"
    theme.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(__file__).with_name("grub-theme.txt"), theme / "theme.txt")
    (defaults / "99-debian-move.cfg").write_text(
        "GRUB_DISTRIBUTOR=Debian\nGRUB_TIMEOUT_STYLE=menu\n"
        "GRUB_TIMEOUT=15\nGRUB_DISABLE_OS_PROBER=true\n"
        "GRUB_THEME=/boot/grub/themes/debian-move/theme.txt\n"
    )
    script = root / "etc/grub.d/12_debian_move_windows"
    source = windows_menu_helper()
    destination = root / "boot/efi/EFI/debian"
    destination.mkdir(exist_ok=True)
    shutil.copyfile(source, destination / WINDOWS_MENU_HELPER)
    entry = windows_menu_entry(note["proposal"]["plan"]["windows_grub_entry"])
    script.write_text("#!/bin/sh\nexec tail -n +3 \"$0\"\n" + entry)
    script.chmod(0o755)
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
    theme_path = "boot/grub/themes/debian-move/theme.txt"
    if theme_path not in config_text or not (root / theme_path).is_file():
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
