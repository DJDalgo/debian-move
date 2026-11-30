"""Keep explicitly approved Windows folders available on installed Debian."""

import json
import os
import re
import signal
import stat
import subprocess
from contextlib import ExitStack
from pathlib import Path

from installer.assessment.folders import DRIVE, allowed_folder, valid_profile
from installer.assessment.live import BASIC_DATA, GUID, command, command_json, mounted_volume
from installer.assessment.sharing import publish_folders, share_folders
from installer.assessment.windows import EvidenceError, FOLDERS, NON_PERSONAL_PROFILES, plain_part

CONFIG = Path("/etc/debian-move/sharing.json")
DESTINATION = Path("/run/debian-move-share")
NTFS_ID = re.compile(r"[0-9A-Fa-f]{16}")
NTFS_CHECK = "/usr/lib/debian-move/debian-move-ntfs-check"
MAX_CONFIG = 128 * 1024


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


def verify_write_access(path):
    info = command_json(["/usr/bin/lsblk", "--json", "--nodeps", "-o", "RO,TYPE,MOUNTPOINTS", str(path)])
    devices = info["blockdevices"]
    if (len(devices) != 1 or devices[0]["type"] != "part" or devices[0]["ro"] is not False
            or any(devices[0]["mountpoints"]) or any((Path("/sys/class/block") / path.name / "holders").iterdir())):
        raise EvidenceError("Windows storage is already in use or cannot be opened for editing.")
    try:
        command([NTFS_CHECK, str(path)], timeout=90, stdout=subprocess.DEVNULL)
    except EvidenceError as error:
        raise EvidenceError("Windows storage is unsafe to edit. Fully shut down Windows and check the drive there before retrying.") from error


def share_name(parts, letter, seen):
    stem = parts[-1].encode("utf-8")[:224].decode("utf-8", errors="ignore").rstrip(" .")
    label = stem
    duplicate = 1
    while label.casefold() in seen:
        duplicate += 1
        label = f"{stem} ({letter[0]} {duplicate})"
    seen.add(label.casefold())
    return label


def active_shares(stack, config, account):
    options = {"uid": account.pw_uid, "gid": account.pw_gid}
    if config["schema_version"] == 1:
        source = stack.enter_context(mounted_volume(verified_volume(config), "ntfs", **options))
        return stack.enter_context(share_folders(source, config["profile"], config["folders"], DESTINATION))
    writable = config["access"] == "read_write"
    volumes = [(volume, verified_volume(volume)) for volume in config["volumes"]]
    if writable:
        system = verified_volume(config["system"])
        for path in {system, *(path for _, path in volumes)}:
            verify_write_access(path)
    selections, names = [], set()
    for volume, path in volumes:
        if writable:
            path = verified_volume(volume)
            verify_write_access(path)
        source = stack.enter_context(mounted_volume(path, "ntfs", writable=writable, **options))
        for parts in volume["folders"]:
            selections.append((source, parts, share_name(parts, volume["letter"], names)))
    return stack.enter_context(publish_folders(selections, DESTINATION, writable=writable, uid=account.pw_uid))


def run():
    if os.geteuid() != 0:
        raise EvidenceError("Start the Windows folder service as a system service.")
    import pwd

    signals = {signal.SIGINT, signal.SIGTERM}
    signal.pthread_sigmask(signal.SIG_BLOCK, signals)
    config = load_configuration(CONFIG)
    account = pwd.getpwuid(config["uid"])
    with ExitStack() as stack:
        active_shares(stack, config, account)
        mode = "read and write" if config.get("access") == "read_write" else "read-only"
        print(f"The selected Windows folders are available in {mode} mode.", flush=True)
        signal.sigwait(signals)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except FileNotFoundError:
        print("The saved Windows folder configuration or its drive is unavailable.", flush=True)
        raise SystemExit(1)
    except (EvidenceError, OSError, KeyError, ValueError, TypeError) as error:
        print(str(error) if isinstance(error, EvidenceError)
              else "The Windows folders could not be connected safely.", flush=True)
        raise SystemExit(1)
