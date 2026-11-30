"""Validate and browse personal data paths without following Windows links."""

import os
import re
import stat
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
    if len(flags) != 4 or int.from_bytes(flags, "big") & 0x4400:
        raise EvidenceError("A selected folder contains a Windows link or encrypted item.")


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


def browse_folders(root, parts, profile):
    if not allowed_folder(parts, profile, browse=True):
        raise EvidenceError("This Windows folder is protected or outside the selected account.")
    names = []
    with (checked_folder(root, parts, check_attributes=True) if parts else nullcontext(root)) as folder:
        with os.scandir(folder) as entries:
            for entry in entries:
                child = [*parts, entry.name]
                if not allowed_folder(child, profile, browse=True) or not entry.is_dir(follow_symlinks=False):
                    continue
                try:
                    with open_relative(folder, [entry.name], directory=True) as child_fd:
                        check_ntfs_entry(child_fd)
                except (OSError, ValueError, EvidenceError):
                    continue
                names.append(entry.name)
                if len(names) > 4096:
                    raise EvidenceError("This location has too many folders to list. Enter a folder path instead.")
    return sorted(names, key=lambda item: (item.casefold(), item))


def verify_writable_tree(directory):
    """Refuse existing links and filesystem objects that could escape the selected tree."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    device = os.fstat(directory).st_dev
    checked = 0

    def visit(parent, depth):
        nonlocal checked
        if depth > 64:
            raise EvidenceError("Choose a smaller folder without deeply nested subfolders.")
        with os.scandir(parent) as entries:
            for entry in entries:
                checked += 1
                if checked > 500_000:
                    raise EvidenceError("Choose smaller folders so Debian can check every item before enabling edits.")
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    # Existing junctions in Documents and elsewhere remain links.
                    # The published bind mount disables traversal of every link.
                    continue
                directory_entry = stat.S_ISDIR(info.st_mode)
                if (info.st_dev != device or not (directory_entry or stat.S_ISREG(info.st_mode))
                        or not directory_entry and info.st_nlink != 1):
                    raise EvidenceError("A selected folder contains a Windows link or unsupported item.")
                fd = os.open(entry.name, flags | (os.O_DIRECTORY if directory_entry else 0), dir_fd=parent)
                try:
                    current = os.fstat(fd)
                    if (current.st_dev, current.st_ino) != (device, info.st_ino):
                        raise EvidenceError("A Windows folder changed during verification.")
                    check_ntfs_entry(fd)
                    if directory_entry:
                        visit(fd, depth + 1)
                finally:
                    os.close(fd)

    visit(directory, 0)
