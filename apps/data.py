"""Portable app data recipes. Never copy a complete, executable user profile."""

import json
import os
from pathlib import PureWindowsPath
import re
import subprocess
import xml.etree.ElementTree as ET

from apps.debian_move_apps import APPBRIDGE_CLI, AppError, find_node, open_hive_descriptor
from installer.assessment.windows import (
    SOFTWARE, VERSION_KEY, EvidenceError, is_directory, open_relative, plain_part, regular_file, strings,
)

ROAMING = ("AppData", "Roaming")
LOCAL = ("AppData", "Local")
MAX_DOCUMENT = 2 * 1024 ** 2

# recipe, Windows source, new file path relative to the installed user's home,
# name displayed in AppBridge. Every destination is constant, never a path
# supplied by a Windows preference.
DOCUMENTS = {
    "git": ("git", (".gitconfig",), (".gitconfig",), "Git name and email"),
    "flatpak:com.visualstudio.code": (
        "code", (*ROAMING, "Code", "User", "settings.json"),
        (".var", "app", "com.visualstudio.code", "config", "Code", "User", "settings.json"),
        "VS Code editor preferences",
    ),
    "qbittorrent": (
        "qbittorrent", (*ROAMING, "qBittorrent", "qBittorrent.ini"),
        (".config", "qBittorrent", "qBittorrent.conf"), "qBittorrent queue and speed limits",
    ),
    "mpv": ("mpv", (*ROAMING, "mpv", "mpv.conf"), (".config", "mpv", "mpv.conf"), "mpv playback preferences"),
    "vlc": ("vlc", (*ROAMING, "vlc", "vlcrc"), (".config", "vlc", "vlcrc"), "VLC playback preferences"),
    "audacity": ("audacity", (*ROAMING, "audacity", "audacity.cfg"),
                 (".config", "audacity", "audacity.cfg"), "Audacity preferences"),
    "handbrake": ("handbrake", (*ROAMING, "HandBrake", "presets.json"),
                  (".config", "ghb", "presets.json"), "HandBrake custom presets"),
    "kodi": ("kodi", (*ROAMING, "Kodi", "userdata", "guisettings.xml"),
             (".kodi", "userdata", "guisettings.xml"), "Kodi playback preferences"),
}

OTHER = {
    "obs-studio": "OBS scene layouts and video settings",
    "flatpak:md.obsidian.Obsidian": "Obsidian vaults and attachments",
    "syncthing": "Syncthing folder list for re-pairing",
    "retroarch": "RetroArch saves and states",
}
NATIVE_DIRECTORIES = {
    "OBS scene layouts": (".config", "obs-studio", "basic", "scenes"),
    "OBS video profiles": (".config", "obs-studio", "basic", "profiles"),
    "RetroArch saves": (".config", "retroarch", "saves"),
    "RetroArch states": (".config", "retroarch", "states"),
}
NATIVE_DIRECTORIES.update({title: path[:-1] for _, _, path, title in DOCUMENTS.values()})
VAULT_FILES = r"(?i:(?:[^./][^/]*/)*[^./][^/]*\.(?:md|canvas|png|jpe?g|gif|webp|pdf|wav|mp3|m4a|ogg|flac))"


def title_for(package):
    if package in DOCUMENTS:
        return DOCUMENTS[package][3]
    return OTHER.get(package, "")


def read_text(source, path):
    with regular_file(source, path) as file:
        metadata = os.fstat(file.fileno())
        if metadata.st_nlink != 1 or metadata.st_size > MAX_DOCUMENT:
            raise EvidenceError("The app settings file is not a bounded standalone file.")
        raw = file.read(MAX_DOCUMENT + 1)
        if len(raw) != metadata.st_size:
            raise EvidenceError("The app settings changed during the copy.")
        return raw.decode("utf-8-sig")


def children(source, path, limit=64):
    try:
        with open_relative(source, path, directory=True) as directory:
            result = []
            with os.scandir(directory) as entries:
                for index, entry in enumerate(entries):
                    if index >= 4096:
                        raise EvidenceError("This app profile has too many entries.")
                    if plain_part(entry.name) and not entry.is_symlink():
                        result.append(entry.name)
            return sorted(result)[:limit]
    except FileNotFoundError:
        return []


def filtered_xml(text):
    if "<!" in text or "\x00" in text:
        raise EvidenceError("Unsupported XML declarations in app settings.")
    try:
        return ET.fromstring(text)
    except ET.ParseError as error:
        raise EvidenceError("The XML settings could not be read.") from error


def kodi(text):
    root = filtered_xml(text)
    if root.tag != "settings":
        return None
    target = ET.Element("settings", version="2")
    choices = {"videoplayer.usedisplayasclock", "videoplayer.autoplaynextitem", "musicplayer.replaygainavoidclipping",
               "musicplayer.usevisualisation", "musicplayer.queuebydefault", "subtitles.overrideassfonts",
               "videolibrary.groupmoviesets", "videolibrary.flattentvshows"}
    for row in root.findall("setting"):
        key, value = row.get("id"), row.text or ""
        if ((key in choices and value in ("true", "false"))
                or (key in ("locale.audiolanguage", "locale.subtitlelanguage")
                    and re.fullmatch(r"[a-zA-Z _-]{2,36}", value))
                or (key in ("subtitles.fontsize", "subtitles.height") and value.isdigit()
                    and len(value) < 4 and 8 <= int(value) <= 120)):
            ET.SubElement(target, "setting", id=key).text = value
    return ET.tostring(target, encoding="unicode") if len(target) else None


def convert(recipe, text):
    if recipe == "kodi":
        return kodi(text)
    result = subprocess.run([APPBRIDGE_CLI, "appbridge-preferences"], capture_output=True,
                            input=json.dumps({"recipe": recipe, "text": text}, ensure_ascii=False),
                            text=True, encoding="utf-8", check=False, timeout=15)
    if result.returncode:
        raise EvidenceError("These app preferences could not be converted.")
    return json.loads(result.stdout)


def preference(source, path, recipe, target):
    try:
        value = convert(recipe, read_text(source, path))
    except FileNotFoundError:
        return 0
    if not value:
        return 0
    target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with target.open("x", encoding="utf-8") as file:
        file.write(value)
        if not value.endswith("\n"):
            file.write("\n")
    return 1


def obs(source, account, destination, *, profiles):
    base = (*account, *ROAMING, "obs-studio", "basic", "profiles" if profiles else "scenes")
    count, errors = 0, 0
    for index, name in enumerate(children(source, base)):
        if not profiles and not name.lower().endswith(".json"):
            continue
        path = (*base, name, "basic.ini") if profiles else (*base, name)
        target = (destination / f"Windows_{index + 1}" / "basic.ini" if profiles
                  else destination / f"Windows_{index + 1}.json")
        try:
            count += preference(source, path, "obs_video" if profiles else "obs", target)
            if profiles and target.is_file():
                with target.open("a", encoding="utf-8") as file:
                    file.write(f"\n[General]\nName=Windows video {index + 1}\n")
        except (EvidenceError, OSError, ValueError, subprocess.SubprocessError):
            errors += 1
    if errors and not count:
        raise EvidenceError("No readable OBS profiles were found.")
    return count


def syncthing(source, account, destination):
    try:
        tree = filtered_xml(read_text(source, (*account, *LOCAL, "Syncthing", "config.xml")))
    except FileNotFoundError:
        return 0
    labels = set()
    for folder in tree.findall("folder"):
        label = folder.get("label", "").strip()
        if label and label.isprintable() and len(label) <= 128 and "://" not in label:
            labels.add(label)
    if not labels:
        return 0
    (destination / "Folders.txt").write_text(
        "Select these folders in Syncthing and pair this Debian device with your other devices.\n"
        "Check each copy before enabling synchronization. Device keys were left in Windows.\n\n"
        + "\n".join(sorted(labels)) + "\n", encoding="utf-8")
    return 1


def system_drive(source):
    """Use only the system volume on which this account was identified."""
    try:
        with regular_file(source, SOFTWARE) as opened:
            hive = open_hive_descriptor(opened)
            version = find_node(hive, VERSION_KEY)
            if version:
                raw = strings(hive, version, {"systemroot"}).get("systemroot")
                path = PureWindowsPath(raw or "")
                if path.is_absolute() and re.fullmatch(r"[a-zA-Z]:", path.drive) and \
                        [part.lower() for part in path.parts[1:]] == ["windows"]:
                    return path.drive.upper()
    except (AppError, RuntimeError, OSError, ValueError):
        pass
    raise EvidenceError("The drive holding the Windows account could not be verified.")


def account_path(raw, drive, account):
    if not isinstance(raw, str) or not raw or len(raw) > 1024:
        return None
    absolute = PureWindowsPath(raw)
    if not absolute.is_absolute() or absolute.drive.upper() != drive:
        return None
    parts = absolute.parts[1:]
    if (not len(account) < len(parts) <= 32 or not all(plain_part(part) for part in parts)
            or [part.casefold() for part in parts[:len(account)]] != [part.casefold() for part in account]
            or parts[len(account)].lower() == "appdata" or any(part.startswith(".") for part in parts)):
        return None
    return (*account, *parts[len(account):])


def obsidian(source, account, destination, copy_files):
    try:
        settings = json.loads(read_text(source, (*account, *ROAMING, "obsidian", "obsidian.json")))
    except FileNotFoundError:
        return 0
    vaults = settings.get("vaults") if isinstance(settings, dict) else None
    if not isinstance(vaults, dict) or len(vaults) > 64:
        raise EvidenceError("The Obsidian vault list is invalid.")
    drive = system_drive(source)
    copied = 0
    seen = set()
    for entry in vaults.values():
        path = account_path(entry.get("path"), drive, account) if isinstance(entry, dict) else None
        if not path or path in seen or not is_directory(source, (*path, ".obsidian")):
            continue
        seen.add(path)
        # Preserve wiki links by keeping the structure within each vault.
        # Discard hidden directories, executable extensions, and plugin settings.
        target = destination / path[-1]
        if target.exists():
            target = destination / f"Vault {len(seen)}"
            while target.exists():
                target = target.with_name(target.name + "_")
        target.mkdir(mode=0o700)
        count = copy_files(source, path, target, VAULT_FILES, depth=32, count=100000)
        if not count:
            target.rmdir()
        copied += count
    return copied


def retroarch(source, account, destination, copy_files, *, states):
    pattern = (r"(?i:(?:[^./][^/]*/)*[^./][^/]*\.state(?:[0-9]+|\.auto)?)" if states else
               r"(?i:(?:[^./][^/]*/)*[^./][^/]*\.(?:srm|sav|rtc|mcr|dsv|eep|fla|sra|mpk|nv))")
    # Keep one coherent save tree. Do not mix different installations.
    for prefix in ((*account, *ROAMING, "RetroArch"), (*account, *LOCAL, "RetroArch"),
                   ("RetroArch-Win64",), ("RetroArch",), ("Program Files", "RetroArch"),
                   ("Program Files (x86)", "Steam", "steamapps", "common", "RetroArch")):
        copied = copy_files(source, (*prefix, "states" if states else "saves"), destination,
                            pattern, depth=6, count=50000)
        if copied:
            return copied
    return 0


def music_playlists(source, account, destination):
    base = (*account, "Music")
    copied = 0
    drive = None
    for index, name in enumerate(children(source, base, 512)):
        if not name.casefold().endswith((".m3u8", ".m3u")):
            continue
        lines = []
        for line in read_text(source, (*base, name)).splitlines()[:10000]:
            if not line or line.startswith("#") or "://" in line:
                continue
            entry = PureWindowsPath(line)
            parts = entry.parts
            if entry.drive and entry.is_absolute():
                drive = drive or system_drive(source)
                path = account_path(line, drive, account)
                if not path or path[len(account)].lower() != "music":
                    continue
                parts = path[len(base):]
            if (not parts or len(parts) > 24 or not all(plain_part(p) for p in parts)
                    or not re.fullmatch(r".+\.(?:mp3|wav|flac|aiff|m4a|ogg|aac|opus)", parts[-1], re.I)):
                continue
            # A local path from ~/Windows AppBridge/VLC music playlists to ~/Music.
            lines.append("../../Music/" + "/".join(parts))
        if lines:
            target = destination / f"Playlist {index + 1}.m3u8"
            target.write_text("#EXTM3U\n" + "\n".join(lines) + "\n", encoding="utf-8")
            copied += 1
            if copied == 64:
                break
    return copied


def add_tasks(tasks, source, account, packages, copy_files):
    for package in sorted(packages & DOCUMENTS.keys()):
        recipe, path, native, title = DOCUMENTS[package]
        tasks[title] = lambda dest, path=path, recipe=recipe, name=native[-1]: preference(
            source, (*account, *path), recipe, dest / name,
        )
    if "obs-studio" in packages:
        tasks["OBS scene layouts"] = lambda dest: obs(source, account, dest, profiles=False)
        tasks["OBS video profiles"] = lambda dest: obs(source, account, dest, profiles=True)
    if "syncthing" in packages:
        tasks["Syncthing folder list"] = lambda dest: syncthing(source, account, dest)
    if "vlc" in packages:
        tasks["VLC music playlists"] = lambda dest: music_playlists(source, account, dest)
    if "flatpak:md.obsidian.Obsidian" in packages:
        tasks["Obsidian vaults"] = lambda dest: obsidian(source, account, dest, copy_files)
    if "retroarch" in packages:
        tasks["RetroArch saves"] = lambda dest: retroarch(source, account, dest, copy_files, states=False)
        tasks["RetroArch states"] = lambda dest: retroarch(source, account, dest, copy_files, states=True)
