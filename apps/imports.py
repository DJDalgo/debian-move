"""Versioned import safeguards shared by immediate and deferred transfers."""

import ctypes
import errno
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile

from installer.assessment.windows import EvidenceError

VERSION = 1
DONE = {"imported", "copied", "preserved", "no_data"}
RETRY = {"copy_failed", "in_use", "local_required", "incompatible"}
WAITING = {"copying", "waiting_for_windows", "source_unavailable"}
# Linux task names are limited to 15 bytes. Conservative matches intentionally
# defer a profile if its corresponding desktop application may be using it.
PROCESSES = {
    "Chrome": ("chrome", "google-chrome"), "Edge": ("msedge", "microsoft-edge"),
    "Chromium": ("chromium",), "Brave": ("brave",), "Vivaldi": ("vivaldi",),
    "Firefox": ("firefox", "firefox-esr"), "VS Code": ("code", "code-oss"),
    "Steam": ("steam", "steamwebhelper"), "My Games": ("steam", "wine", "wineserver"),
    "qBittorrent": ("qbittorrent",), "OBS": ("obs", "obs-studio"), "mpv": ("mpv",),
    "Git": ("git", "git-remote-http"), "Audacity": ("audacity",), "VLC": ("vlc",),
    "Kodi": ("kodi", "kodi.bin"), "HandBrake": ("ghb",), "RetroArch": ("retroarch",),
    "Obsidian": ("obsidian",), "Syncthing": ("syncthing",), "GIMP": ("gimp", "gimp-3.0"),
    "LibreOffice": ("soffice.bin",), "Inkscape": ("inkscape",), "Krita": ("krita",),
}


def active(uid, proc=Path("/proc")):
    names = set()
    for entry in proc.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            if entry.stat().st_uid == uid:
                names.add((entry / "comm").read_text(errors="replace").strip().casefold())
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return names


def in_use(title, running):
    return any(title.startswith(prefix + " ") and not running.isdisjoint(names)
               for prefix, names in PROCESSES.items())


def publish(source, target):
    """Atomic no-clobber, even if an empty destination appeared during the copy."""
    if os.name == "nt":
        source.rename(target)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(target), 1):  # RENAME_NOREPLACE
        code = ctypes.get_errno()
        if code == errno.EEXIST:
            raise FileExistsError(code, os.strerror(code))
        raise OSError(code, os.strerror(code))


def install_copy(source, destination, uid, gid):
    """Keep the original import unchanged when the application edits its new preferences."""
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as staged:
        temp = Path(staged.name)
        try:
            with source.open("rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise EvidenceError("The staged file cannot be verified.")
                shutil.copyfileobj(stream, staged)
            staged.flush()
            if staged.tell() != info.st_size:
                raise EvidenceError("The staged file changed.")
            os.fchown(staged.fileno(), uid, gid)
            os.link(temp, destination, follow_symlinks=False)
        finally:
            temp.unlink(missing_ok=True)


class Unsupported(EvidenceError):
    """Input is present but is not compatible with this adapter."""


def raise_walk_error(error):
    raise error


def validate(name, file):
    """Validate generated settings before publishing. Raw project files remain copies."""
    if name in {"VS Code editor preferences", "HandBrake custom presets", "OBS scene layouts"}:
        try:
            if not isinstance(json.loads(file.read_text(encoding="utf-8")), dict):
                raise Unsupported("Unsupported settings format.")
        except (ValueError, RecursionError) as error:
            raise Unsupported("The converted settings are invalid.") from error
    if name == "Git name and email" and not file.read_text(encoding="utf-8").lstrip().startswith("[user]"):
        raise Unsupported("Invalid Git identity.")
    if name == "Kodi playback preferences":
        from apps.data import filtered_xml
        if filtered_xml(file.read_text(encoding="utf-8")).tag != "settings":
            raise Unsupported("Invalid Kodi settings.")
