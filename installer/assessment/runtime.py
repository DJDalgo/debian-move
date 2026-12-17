"""Keep explicitly approved Windows folders available on installed Debian."""

import json
import os
import re
import signal
import stat
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path

from installer.assessment.folders import DRIVE, allowed_folder, valid_name, valid_profile
from installer.assessment.live import BASIC_DATA, ENVIRONMENT, GUID, command, command_json, mounted_volume
from installer.assessment.sharing import publish_folders, share_folders
from installer.assessment.windows import EvidenceError, FOLDERS, NON_PERSONAL_PROFILES, plain_part

CONFIG = Path("/etc/debian-move/sharing.json")
DESTINATION = Path("/run/debian-move-share")
STATE = Path("/run/debian-move-state")
NTFS_ID = re.compile(r"[0-9A-Fa-f]{16}")
NTFS_CHECK = "/usr/lib/debian-move/debian-move-ntfs-check"
MAX_CONFIG = 128 * 1024
STATUS_FILE = "Reconnect Windows files.txt"
HEALTH_MESSAGES = {
    2: "Debian could not verify the Windows filesystem.",
    3: "Windows marked this filesystem as needing a check.",
    4: "Windows may be hibernating. Resume Windows and save your work before shutting it down.",
    5: "The Windows drive has unfinished changes or an unreadable journal.",
    6: "Windows has cached filesystem changes. Use a full Windows shutdown to reconnect.",
}


def load_configuration(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as stream:
        metadata = os.fstat(descriptor)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0
                or metadata.st_mode & 0o077 or not 0 < metadata.st_size <= MAX_CONFIG):
            raise EvidenceError("The Windows folder configuration must be owned by root and private.")
        payload = stream.read(MAX_CONFIG + 1)
    if len(payload) > MAX_CONFIG:
        raise EvidenceError("The Windows folder configuration is too large.")
    return validate_configuration(json.loads(payload))


def validate_configuration(config):
    if (not isinstance(config, dict) or type(config.get("schema_version")) is not int
            or type(config.get("uid")) is not int or not 1000 <= config["uid"] < 2**32 - 1):
        raise EvidenceError("The Windows folder configuration has an invalid Debian account.")
    if config["schema_version"] == 2:
        return validate_volume_configuration(config)
    keys = {"schema_version", "partition_uuid", "filesystem_uuid", "uid", "profile", "folders"}
    if config.keys() != keys or config["schema_version"] != 1:
        raise EvidenceError("The Windows folder configuration has an unsupported format.")
    if not valid_identity(config):
        raise EvidenceError("The Windows storage identifiers are invalid.")
    profile = config["profile"]
    folders = config["folders"]
    if (not isinstance(profile, list) or len(profile) != 2
            or not all(isinstance(part, str) and plain_part(part) for part in profile)
            or profile[0].casefold() != "users"
            or profile[1].casefold() in NON_PERSONAL_PROFILES
            or not isinstance(folders, list) or not folders
            or not all(isinstance(folder, str) and folder in FOLDERS for folder in folders)
            or len(set(folders)) != len(folders)):
        raise EvidenceError("The Windows profile or folder selection is invalid.")
    return config


def valid_identity(record):
    return (isinstance(record, dict) and isinstance(record.get("partition_uuid"), str)
            and GUID.fullmatch(record["partition_uuid"])
            and isinstance(record.get("filesystem_uuid"), str) and NTFS_ID.fullmatch(record["filesystem_uuid"]))


def validate_volume_configuration(config):
    keys = {"schema_version", "uid", "mode", "access", "profile", "system", "volumes"}
    identity_keys = {"partition_uuid", "filesystem_uuid"}
    if (config.keys() != keys or config["mode"] not in ("move", "dual_boot")
            or config["access"] not in ("read_only", "read_write")
            or config["profile"] is not None and not valid_profile(config["profile"])
            or not valid_identity(config["system"]) or config["system"].keys() != identity_keys
            or not isinstance(config["volumes"], list) or not 1 <= len(config["volumes"]) <= 26):
        raise EvidenceError("The Windows folder configuration has an unsupported format.")
    letters, partitions = set(), set()
    count = 0
    for volume in config["volumes"]:
        if (not valid_identity(volume) or volume.keys() != identity_keys | {"letter", "folders"}
                or not isinstance(volume["letter"], str) or not DRIVE.fullmatch(volume["letter"])
                or volume["letter"] in letters or volume["partition_uuid"] in partitions
                or not isinstance(volume["folders"], list) or not 1 <= len(volume["folders"]) <= 64):
            raise EvidenceError("A selected Windows drive has an invalid configuration.")
        letters.add(volume["letter"])
        partitions.add(volume["partition_uuid"])
        profile = None
        if volume["partition_uuid"] == config["system"]["partition_uuid"]:
            if volume["filesystem_uuid"] != config["system"]["filesystem_uuid"]:
                raise EvidenceError("The Windows drive identifiers disagree.")
            profile = config["profile"]
        seen = []
        for parts in volume["folders"]:
            if not allowed_folder(parts, profile):
                raise EvidenceError("A selected Windows folder is protected or outside the selected account.")
            folded = tuple(part.casefold() for part in parts)
            if any(folded[:len(path)] == path or path[:len(folded)] == folded for path in seen):
                raise EvidenceError("Choose a parent folder or its subfolders individually.")
            seen.append(folded)
            count += 1
    if count > 64:
        raise EvidenceError("Choose up to 64 Windows folders.")
    return config


def verified_volume(config):
    path = (Path("/dev/disk/by-partuuid") / config["partition_uuid"]).resolve(strict=True)
    if not stat.S_ISBLK(path.stat().st_mode):
        raise EvidenceError("The configured Windows drive is unavailable.")
    output = command(["/usr/sbin/blkid", "--probe", "-o", "export", str(path)],
                     stdout=subprocess.PIPE).stdout.decode("utf-8")
    values = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
    if (
        values.get("TYPE") != "ntfs"
        or values.get("UUID", "").casefold() != config["filesystem_uuid"].casefold()
        or values.get("PART_ENTRY_UUID", "").casefold() != config["partition_uuid"]
        or values.get("PART_ENTRY_TYPE", "").casefold() != BASIC_DATA
    ):
        raise EvidenceError("The Windows drive no longer matches the saved configuration.")
    return path


def verify_share_access(path, *, writable=False):
    info = command_json(["/usr/bin/lsblk", "--json", "--nodeps", "-o", "RO,TYPE,MOUNTPOINTS", str(path)])
    devices = info["blockdevices"]
    if (len(devices) != 1 or devices[0]["type"] != "part" or (writable and devices[0]["ro"] is not False)
            or any(devices[0]["mountpoints"]) or any((Path("/sys/class/block") / path.name / "holders").iterdir())):
        raise EvidenceError("The Windows drive is already in use or is unavailable.")
    try:
        health = subprocess.run([NTFS_CHECK, str(path)], env=ENVIRONMENT, timeout=90, check=False,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as error:
        raise EvidenceError(HEALTH_MESSAGES[2]) from error
    if health.returncode:
        raise EvidenceError(HEALTH_MESSAGES.get(health.returncode, HEALTH_MESSAGES[2]))


def verify_write_access(path):
    verify_share_access(path, writable=True)


def share_status(message):
    info = DESTINATION.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise EvidenceError("Folder sharing needs a protected destination.")
    path = DESTINATION / STATUS_FILE
    if message is None:
        path.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DESTINATION, prefix=".status-",
                                     delete=False) as report:
        report.write(
            "Windows folders are temporarily disconnected.\n\n"
            f"{message}\n\n"
            "Start Windows and let it finish any startup disk check. Save your work, "
            "open Command Prompt and run:\n"
            "    shutdown /s /t 0\n\n"
            "Start Debian again. If this message returns, use Windows to check the affected drive "
            "for errors. Debian reconnects the folders when the drive passes its safety checks.\n"
        )
        os.fchmod(report.fileno(), 0o644)
    temporary = Path(report.name)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def share_name(parts, letter, seen):
    stem = parts[-1].encode("utf-8")[:224].decode("utf-8", errors="ignore").rstrip(" .")
    label = stem if valid_name(stem) else "Windows folder"
    stem = label
    duplicate = 1
    while label.casefold() in seen or label.casefold() == STATUS_FILE.casefold():
        duplicate += 1
        label = f"{stem} ({letter[0]} {duplicate})"
    seen.add(label.casefold())
    return label


def folder_layout(config):
    """Reserve every label before attempting any mounts, including offline drives."""
    seen = set()
    return [(volume, [(parts, share_name(parts, volume["letter"], seen))
                      for parts in volume["folders"]]) for volume in config["volumes"]]


def publish_state(config, account, folders, message=""):
    info = STATE.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise EvidenceError("The sharing status directory is not protected.")
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=STATE,
                                     prefix=".folders-", delete=False) as report:
        json.dump({"access": config.get("access", "read_only"), "folders": folders,
                   "message": message}, report)
        os.fchown(report.fileno(), 0, account.pw_gid)
        os.fchmod(report.fileno(), 0o640)
    Path(report.name).replace(STATE / "folders.json")


def waiting_folders(config, account):
    """A missing drive must never turn a mapped folder into a writable local copy."""
    parent = DESTINATION.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_mode & 0o022:
        raise EvidenceError("Folder sharing needs a protected destination.")
    folders = {}
    for _, paths in folder_layout(config):
        for _, name in paths:
            path = DESTINATION / name
            path.mkdir(mode=0o700, exist_ok=True)
            info = path.lstat()
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
                    or info.st_dev != parent.st_dev or os.path.ismount(path)):
                raise EvidenceError("A Windows folder destination is already in use.")
            os.chown(path, 0, account.pw_gid)
            path.chmod(0o550)
            message = path / "Open AppBridge for folder status.txt"
            if not message.exists():
                with message.open("x", encoding="utf-8") as guide:
                    guide.write("Windows files are not connected here yet. Open AppBridge and choose "
                                "Windows folders to check the connection. Your files stay on Windows.\n")
                    os.fchown(guide.fileno(), 0, account.pw_gid)
                    os.fchmod(guide.fileno(), 0o440)
            folders[name] = {"state": "checking"}
    return folders


def active_shares(stack, config, account, *, status=None):
    options = {"uid": account.pw_uid, "gid": account.pw_gid}
    if config["schema_version"] == 1:
        device = verified_volume(config)
        verify_share_access(device)
        source = stack.enter_context(mounted_volume(device, "ntfs", **options))
        return stack.enter_context(share_folders(source, config["profile"], config["folders"], DESTINATION))
    writable = config["access"] == "read_write"
    system = verified_volume(config["system"])
    verify_share_access(system, writable=writable)
    selections = []

    def blocked(name, message):
        status[name] = {"state": "blocked", "message": message}

    for volume, paths in folder_layout(config):
        try:
            path = verified_volume(volume)
            if volume["partition_uuid"] == config["system"]["partition_uuid"]:
                if path != system:
                    raise EvidenceError("The selected Windows drive changed.")
            else:
                verify_share_access(path, writable=writable)
            source = stack.enter_context(mounted_volume(path, "ntfs", writable=writable, **options))
        except (EvidenceError, OSError) as error:
            if status is None:
                raise
            for _, name in paths:
                blocked(name, str(error) if isinstance(error, EvidenceError)
                        else "This Windows drive is unavailable.")
            continue
        selections.extend((source, parts, name) for parts, name in paths)
    stack.enter_context(publish_folders(selections, DESTINATION, writable=writable, uid=account.pw_uid,
                                        unavailable=blocked if status is not None else None,
                                        prepared=status is not None))
    if status is not None:
        for _, _, name in selections:
            if status[name]["state"] != "blocked":
                status[name] = {"state": "connected"}


def notify_ready():
    if subprocess.run(["/usr/bin/systemd-notify", "--ready"], check=False).returncode:
        raise EvidenceError("The Windows folder service could not report that it was ready.")


def run():
    if os.geteuid() != 0:
        raise EvidenceError("Start the Windows folder service as a system service.")
    import pwd

    signals = {signal.SIGINT, signal.SIGTERM}
    signal.pthread_sigmask(signal.SIG_BLOCK, signals)
    config = load_configuration(CONFIG)
    account = pwd.getpwuid(config["uid"])
    share_status(None)
    status = None
    if config["schema_version"] == 2:
        status = waiting_folders(config, account)
        publish_state(config, account, status)
        # GNOME can now start without waiting for a full recursive NTFS check.
        notify_ready()
    # Finish a deferred copy before opening any read-write mount. Always release
    # its private read-only mount and repeat identity and health checks below.
    if Path("/etc/debian-move/import.json").is_file():
        from apps.deferred import import_if_ready
        import_if_ready()
    with ExitStack() as stack:
        try:
            active_shares(stack, config, account, status=status)
        except (EvidenceError, OSError, KeyError, ValueError, TypeError) as error:
            if status is not None:
                reason = str(error) if isinstance(error, EvidenceError) else "The Windows drive is unavailable."
                publish_state(config, account, {name: {"state": "blocked", "message": reason}
                                                for name in status}, reason)
            raise
        if status is None:
            notify_ready()
        else:
            publish_state(config, account, status)
            if not any(item["state"] == "connected" for item in status.values()):
                raise EvidenceError("None of the selected folders could be connected. See AppBridge for details.")
            if any(item["state"] == "blocked" for item in status.values()):
                print("Some Windows folders are unavailable. See AppBridge for details.", flush=True)
        mode = "read and write" if config.get("access") == "read_write" else "read-only"
        print(f"The selected Windows folders are available in {mode} mode.", flush=True)
        signal.sigwait(signals)
        if status is not None:
            publish_state(config, account, {name: {"state": "disconnected"} for name in status})
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except (EvidenceError, OSError, KeyError, ValueError, TypeError) as error:
        message = str(error) if isinstance(error, EvidenceError) else "The Windows folders could not be connected safely."
        print(message, flush=True)
        try:
            share_status(message)
        except (EvidenceError, OSError):
            pass
        raise SystemExit(1)
