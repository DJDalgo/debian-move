"""Validate and browse personal data paths without following Windows links."""

import json
import os
import re
import subprocess
from contextlib import ExitStack, contextmanager, nullcontext

from installer.assessment.windows import EvidenceError, NON_PERSONAL_PROFILES, open_relative, plain_part

DRIVE = re.compile(r"[A-Z]:")
RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?", re.I)
PROTECTED = {
    "boot", "config.msi", "documents and settings", "efi", "esd", "oem", "perflogs",
    "program files", "program files (x86)", "programdata", "recovery", "recycler",
    "system volume information", "system reserved", "windows", "windowsapps", "wpsystem",
    "wudownloadcache",
}


def valid_profile(profile):
    return (isinstance(profile, list) and len(profile) == 2
            and all(valid_name(part) for part in profile)
            and profile[0].casefold() == "users"
            and profile[1].casefold() not in NON_PERSONAL_PROFILES)


def valid_name(part):
    return (isinstance(part, str) and len(part) <= 255 and part.isprintable()
            and plain_part(part) and not part.endswith((" ", "."))
            and not RESERVED.fullmatch(part))


def allowed_folder(parts, profile=None, *, browse=False):
    if (not isinstance(parts, list) or len(parts) > 32 or not all(valid_name(p) for p in parts)):
        return False
    if not parts:
        return browse
    first = parts[0].casefold()
    if first in PROTECTED or first.startswith(("$", ".ntfs-3g", "windows.old", "found.")):
        return False
    if first != "users":
        return True
    if len(parts) == 1:
        return browse and valid_profile(profile)
    if not valid_profile(profile) or [p.casefold() for p in parts[:2]] != [p.casefold() for p in profile]:
        return False
    if len(parts) == 2:
        return browse
    return parts[2].casefold() not in {"appdata", "application data", "local settings"}


def check_ntfs_entry(fd):
    # NTFS-3G exports the on-disk flags in network byte order. An unavailable
    # flag record is ambiguous, so it cannot be used to approve a writable path.
    flags = os.getxattr(fd, "system.ntfs_attrib_be")
    if len(flags) != 4:
        raise EvidenceError("Debian cannot verify the Windows file attributes.")
    bits = int.from_bytes(flags, "big")
    if bits & (0x1000 | 0x40000 | 0x400000):
        raise EvidenceError("[F12] Online-only files need downloading in Windows. Choose Always keep on this device there.")
    if bits & 0x4400:
        raise EvidenceError("[F13] The selected folder contains a Windows link or encrypted item.")


@contextmanager
def checked_folder(root, parts, *, check_attributes=False):
    with ExitStack() as checked:
        directory = root
        for part in parts:
            with os.scandir(directory) as entries:
                if not any(entry.name == part and entry.is_dir(follow_symlinks=False) for entry in entries):
                    raise EvidenceError("Use the Windows folder’s full name and exact spelling.")
            directory = checked.enter_context(open_relative(directory, [part], directory=True))
            if check_attributes:
                check_ntfs_entry(directory)
        yield directory


def scan_directory(command, folder, timeout):
    try:
        completed = subprocess.run(
            ["/usr/bin/debian-move", command, "--fd", str(folder)],
            pass_fds=(folder,), capture_output=True, text=True, check=False, timeout=timeout,
        )
        if completed.returncode:
            raise EvidenceError(completed.stderr.strip() or "The selected Windows folder could not be checked.")
        return json.loads(completed.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise EvidenceError("The selected Windows folder could not be checked.") from error


def browse_folders(root, parts, profile):
    if not allowed_folder(parts, profile, browse=True):
        raise EvidenceError("This Windows folder is protected or outside the selected account.")
    with (checked_folder(root, parts, check_attributes=True) if parts else nullcontext(root)) as folder:
        names = [name for name in scan_directory("folder-list", folder, 30)
                 if allowed_folder([*parts, name], profile, browse=True)]
    if len(names) > 4096:
        raise EvidenceError("This location has too many folders to list. Enter a folder path instead.")
    return sorted(names, key=lambda item: (item.casefold(), item))


def verify_writable_tree(directory):
    """Refuse existing links and filesystem objects that could escape the selected tree."""
    scan_directory("folder-check-writable", directory, 180)
