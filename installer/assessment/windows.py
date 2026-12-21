"""Verify Windows files and profile folders through an existing read-only mount."""

import os
import re
import stat
import struct
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import PureWindowsPath
from uuid import UUID

from apps.debian_move_apps import (
    AppError, USER_KEYS, WINDOWS_KEYS, clean_text, find_node, inventory_rows,
    open_hive_descriptor, read_apps, store_registrations, value_as,
)

# Set only in the unprivileged data reader, never on a diagnostic scan.
IMPORT_NTFS = ContextVar("import_ntfs", default=False)

VERSION_KEY = ("Microsoft", "Windows NT", "CurrentVersion")
SOFTWARE = ("Windows", "System32", "config", "SOFTWARE")
SYSTEM = ("Windows", "System32", "config", "SYSTEM")
WINDOWS_KERNEL = ("Windows", "System32", "ntoskrnl.exe")
BOOT_MANAGER = ("EFI", "Microsoft", "Boot", "bootmgfw.efi")
BOOT_DATABASE = ("EFI", "Microsoft", "Boot", "BCD")
FOLDERS = ("Desktop", "Documents", "Downloads", "Music", "Pictures", "Videos")
NON_PERSONAL_PROFILES = {"public", "default", "default user", "all users", "defaultuser0"}
INVALID_NAME = re.compile(r'[\x00-\x1f<>:"/\\|?*]')


class EvidenceError(Exception):
    pass


def plain_part(part):
    return bool(part) and part not in (".", "..") and not INVALID_NAME.search(part)


@contextmanager
def open_relative(root, components, directory=False):
    """Open a fixed path without following symlinks or crossing a nested mount."""
    if not components or not all(plain_part(part) for part in components):
        raise ValueError("Unsafe relative path")
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
    root_device = os.fstat(root).st_dev
    current = os.dup(root)
    try:
        for index, part in enumerate(components):
            want_directory = directory or index < len(components) - 1
            next_fd = os.open(part, flags | (os.O_DIRECTORY if want_directory else 0),
                              dir_fd=current)
            os.close(current)
            current = next_fd
            metadata = os.fstat(current)
            if metadata.st_dev != root_device:
                raise ValueError("Nested storage is outside the inspected volume")
            if not want_directory and not stat.S_ISREG(metadata.st_mode):
                raise ValueError("Expected a regular file")
            if IMPORT_NTFS.get():
                from installer.assessment.folders import check_ntfs_entry
                check_ntfs_entry(current)
        yield current
    finally:
        os.close(current)


def regular_file(root, path):
    with open_relative(root, path) as fd:
        # The returned stream owns a duplicate of the bounded-path descriptor.
        return os.fdopen(os.dup(fd), "rb")


def is_directory(root, path):
    try:
        with open_relative(root, path, directory=True):
            return True
    except (OSError, ValueError):
        return False


def is_amd64_pe(opened, efi_application=False):
    header = opened.read(64)
    if len(header) != 64 or header[:2] != b"MZ":
        return False
    offset = struct.unpack_from("<I", header, 60)[0]
    if not 64 <= offset <= 1024 * 1024:
        return False
    opened.seek(offset)
    pe = opened.read(94)
    if len(pe) != 94 or pe[:6] != b"PE\0\0\x64\x86":
        return False
    if not efi_application:
        return True
    return (pe[24:26] == b"\x0b\x02" and
            struct.unpack_from("<H", pe, 20)[0] >= 70 and
            struct.unpack_from("<H", pe, 92)[0] == 10)


def verify_efi(root):
    try:
        with regular_file(root, BOOT_MANAGER) as boot, regular_file(root, BOOT_DATABASE) as bcd:
            return is_amd64_pe(boot, efi_application=True) and bcd.read(4) == b"regf"
    except (OSError, ValueError):
        return False


def strings(hive, node, wanted):
    result = {}
    for handle in hive.node_values(node):
        key = hive.value_key(handle).casefold()
        if key in wanted:
            value = value_as(hive, handle, (1, 2), hive.value_string)
            result[key] = clean_text(value)
    return result


def profile_location(raw, drive):
    if not raw:
        return None
    if raw[:13].casefold() == "%systemdrive%":
        raw = drive + raw[13:]
    path = PureWindowsPath(raw)
    parts = path.parts[1:]
    if (
        not path.is_absolute()
        or path.drive.casefold() != drive.casefold()
        or len(parts) != 2
        or parts[0].casefold() != "users"
        or not all(plain_part(part) for part in parts)
        or parts[1].casefold() in NON_PERSONAL_PROFILES
    ):
        return None
    return parts


KNOWN = {"desktop": "Desktop", "personal": "Documents", "my music": "Music",
         "my pictures": "Pictures", "my video": "Videos",
         "{374de290-123f-4565-9164-39c4925e467b}": "Downloads"}
USER_SHELL = ("Software", "Microsoft", "Windows", "CurrentVersion", "Explorer", "User Shell Folders")


def known_location(raw, profile, drive, environment):
    """Expand only the selected account's known shell variables. Never expand host variables."""
    from installer.assessment.folders import allowed_folder
    if not isinstance(raw, str) or not raw or len(raw) > 1024:
        return None
    variables = {"userprofile": drive + "\\" + "\\".join(profile), "systemdrive": drive,
                 **{name: value for name, value in environment.items()
                    if name in ("onedrive", "onedriveconsumer", "onedrivecommercial") and isinstance(value, str)}}
    for _ in range(2):
        raw = re.sub(r"%([a-z]+)%", lambda match: variables.get(match[1].lower(), match[0]), raw, flags=re.I)
    path = PureWindowsPath(raw)
    if ("%" in raw or not path.is_absolute() or not re.fullmatch(r"[a-zA-Z]:", path.drive)
            or not allowed_folder(list(path.parts[1:]), list(profile) if path.drive.upper() == drive else None)):
        return None
    return {"drive": path.drive.upper(), "path": list(path.parts[1:])}


def known_folders(root, parts, drive):
    from installer.assessment.folders import checked_folder
    drive = drive.upper()
    locations, missing, cloud = {}, [], []
    raw, environment = {}, {}
    try:
        with regular_file(root, (*parts, "NTUSER.DAT")) as opened:
            hive = open_hive_descriptor(opened)
            node = find_node(hive, USER_SHELL)
            if node:
                raw = {KNOWN[k]: v for k, v in strings(hive, node, set(KNOWN)).items()}
            node = find_node(hive, ("Environment",))
            if node:
                environment = strings(hive, node, {"onedrive", "onedriveconsumer", "onedrivecommercial"})
    except (AppError, OSError, RuntimeError, TypeError, UnicodeError, ValueError):
        pass
    for name in FOLDERS:
        path = known_location(raw.get(name, "%USERPROFILE%\\" + name), parts, drive, environment)
        if not path:
            missing.append(name)
            continue
        if any(part.lower().startswith("onedrive") for part in path["path"]):
            cloud.append(name)
        if path["drive"] == drive:
            try:
                with checked_folder(root, path["path"], check_attributes=True):
                    pass
            except (EvidenceError, OSError, ValueError):
                if name in raw:
                    missing.append(name)
                continue
        locations[name] = path
    return locations, missing, cloud


def boot_policy(root):
    """SYSTEM is untrusted. Report booleans only and never run registry commands."""
    result = {"fast_startup": None, "scheduled": None}
    try:
        with regular_file(root, SYSTEM) as opened:
            hive = open_hive_descriptor(opened)
            def value(path, key, kind, reader):
                node = find_node(hive, path)
                return value_as(hive, hive.node_get_value(node, key), (kind,), reader) if node else None

            active = value(("Select",), "Current", 4, hive.value_dword)
            if type(active) is not int or not 1 <= active <= 999:
                return result
            base = (f"ControlSet{active:03}", "Control", "Session Manager")
            fast = value((*base, "Power"), "HiberbootEnabled", 4, hive.value_dword)
            hibernate = value((*base[:2], "Power"), "HibernateEnabled", 4, hive.value_dword)
            if hibernate == 0:
                result["fast_startup"] = False
            elif fast in (0, 1):
                result["fast_startup"] = bool(fast)
            boot = value(base, "BootExecute", 7, hive.value_multiple_strings)
            if isinstance(boot, (list, tuple)) and all(isinstance(item, str) for item in boot):
                checks = [" ".join(cmd.lower().split()) for cmd in boot if "autochk" in cmd.lower()]
                if checks:
                    result["scheduled"] = checks != ["autocheck autochk *"]
    except (AppError, OSError, RuntimeError, TypeError, UnicodeError, ValueError):
        pass
    return result


def profiles(hive, root, drive):
    parent = find_node(hive, (*VERSION_KEY, "ProfileList"))
    if not parent:
        return []
    found = {}
    for node in hive.node_children(parent):
        if not re.fullmatch(r"S-1-5-21-(?:[0-9]+-){3}[0-9]+", hive.node_name(node)):
            continue
        raw = strings(hive, node, {"profileimagepath"}).get("profileimagepath")
        parts = profile_location(raw, drive)
        if not parts or not is_directory(root, parts):
            continue
        locations, missing, cloud = known_folders(root, parts, drive)
        found[parts] = {"name": parts[-1], "path": list(parts), "folders": list(locations),
                        "locations": locations, "unavailable": missing, "cloud": cloud}
    return sorted(found.values(), key=lambda profile: profile["name"].casefold())


def mounted_letters(root):
    """Read only drive-letter values with the GPT partition GUID representation."""
    try:
        with regular_file(root, SYSTEM) as opened:
            hive = open_hive_descriptor(opened)
            node = find_node(hive, ("MountedDevices",))
            if not node:
                return {}
            result = {}
            for handle in hive.node_values(node):
                name = hive.value_key(handle).casefold()
                if not re.fullmatch(r"\\dosdevices\\[a-z]:", name) or hive.value_type(handle) != (3, 24):
                    continue
                _, data = hive.value_value(handle)
                if data[:8] == b"DMIO:ID:" and len(data) == 24:
                    result[name[-2:].upper()] = str(UUID(bytes_le=data[8:]))
            return result
    except (AppError, OSError, RuntimeError, TypeError, UnicodeError, ValueError):
        return {}


def installed_apps(hive, root, accounts):
    applications = read_apps(hive, WINDOWS_KEYS)
    try:
        applications.extend(store_registrations(hive))
    except (OSError, RuntimeError, UnicodeError, ValueError):
        pass
    for account in accounts:
        try:
            with regular_file(root, (*account["path"], "NTUSER.DAT")) as opened:
                applications.extend(read_apps(open_hive_descriptor(opened), USER_KEYS))
        except (AppError, OSError, RuntimeError, UnicodeError, ValueError):
            continue
    return inventory_rows(applications)


def inspect_windows(root):
    """Return evidence for a 64-bit Windows client on the supplied volume."""
    try:
        with regular_file(root, WINDOWS_KERNEL) as kernel:
            if not is_amd64_pe(kernel):
                return None
        with regular_file(root, SOFTWARE) as opened:
            hive = open_hive_descriptor(opened)
            version = find_node(hive, VERSION_KEY)
            if not version:
                return None
            details = strings(hive, version, {"currentbuildnumber", "installationtype",
                                               "productname", "systemroot"})
            product = details.get("productname") or ""
            build = details.get("currentbuildnumber") or ""
            system_root = PureWindowsPath(details.get("systemroot") or "")
            if (
                details.get("installationtype") != "Client"
                or not product.startswith(("Windows 10", "Windows 11"))
                or not re.fullmatch(r"[0-9]{5}", build)
                or int(build) < 10240
                or not re.fullmatch(r"[A-Za-z]:", system_root.drive)
                or not system_root.is_absolute()
                or [part.casefold() for part in system_root.parts[1:]] != ["windows"]
            ):
                return None
            accounts = profiles(hive, root, system_root.drive)
            return {
                "release": "windows11" if int(build) >= 22000 else "windows10",
                "drive_letter": system_root.drive.upper(),
                "mounted_letters": mounted_letters(root),
                "policy": boot_policy(root),
                "profiles": accounts,
                "apps": installed_apps(hive, root, accounts),
            }
    except FileNotFoundError:
        return None
    except (AppError, OSError, RuntimeError, UnicodeError, ValueError) as error:
        raise EvidenceError("The Windows installation could not be checked safely.") from error
