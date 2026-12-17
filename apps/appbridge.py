"""Review Windows app choices and copy supported data from a read-only volume."""

import argparse
import html
import itertools
import json
import os
import re
import shutil
import stat
import time
import subprocess
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from apps import data as recipes
from apps.debian_move_apps import (
    ALLOWED_PACKAGES, APPBRIDGE_CLI, FLATPAK_PREFIX, PACKAGE_NAMES, clean_text, recommendation_for,
)
from installer.assessment.windows import EvidenceError, open_relative, plain_part, regular_file

REPORT = Path("/var/lib/debian-move/appbridge.json")
COMPLETE = REPORT.with_name("apps-complete")
TRANSFERS = REPORT.with_name("imports.json")
# Windows paths are relative to AppData/Local and package IDs are catalog keys.
BROWSERS = {
    "flatpak:com.google.Chrome": ("Chrome", ("Google", "Chrome"), ("google-chrome",)),
    "flatpak:com.microsoft.Edge": ("Edge", ("Microsoft", "Edge"), ("microsoft-edge",)),
    "flatpak:com.brave.Browser": ("Brave", ("BraveSoftware", "Brave-Browser"),
                                  ("BraveSoftware", "Brave-Browser")),
    "flatpak:com.vivaldi.Vivaldi": ("Vivaldi", ("Vivaldi",), ("vivaldi",)),
    "chromium": ("Chromium", ("Chromium",), ("chromium",)),
}
DATA_PATHS = {
    "kdenlive": ("Kdenlive titles", ("AppData", "Local", "kdenlive", "titles"),
                 re.compile(r"[^/]+\.kdenlivetitle", re.IGNORECASE)),
    "kicad": ("KiCad projects", ("Documents", "KiCad"),
              re.compile(r"(?:[^/]+/)*[^/]+\.kicad_(?:pro|sch|pcb|mod|sym)", re.IGNORECASE)),
    "calibre": ("Calibre books", ("Calibre Library",),
                re.compile(r"[^/]+/[^/]+/[^/]+\.(?:epub|pdf|mobi|azw3|fb2|cbz|cbr)", re.IGNORECASE)),
    "blender": ("Blender projects", ("Documents", "Blender"),
                re.compile(r"(?:[^/]+/)*[^/]+\.blend", re.IGNORECASE)),
    "freecad": ("FreeCAD drawings", ("Documents", "FreeCAD"),
                re.compile(r"(?:[^/]+/)*[^/]+\.fcstd", re.IGNORECASE)),
    "gimp": ("GIMP brushes", ("AppData", "Roaming", "GIMP"),
             re.compile(r"(?:2\.10|3\.0)/brushes/[^/]+\.(?:gbr|gih|vbr)", re.IGNORECASE)),
    "libreoffice": ("LibreOffice templates", ("AppData", "Roaming", "LibreOffice", "4", "user", "template"),
                    re.compile(r"[^/]+\.(?:ott|ots|otp|otg)", re.IGNORECASE)),
    "keepassxc": ("KeePassXC databases", ("Documents",),
                  re.compile(r"[^/]+\.kdbx", re.IGNORECASE)),
    "inkscape": ("Inkscape palettes", ("AppData", "Roaming", "inkscape", "palettes"),
                 re.compile(r"[^/]+\.gpl", re.IGNORECASE)),
    "krita": ("Krita brushes", ("AppData", "Roaming", "krita", "brushes"),
              re.compile(r"[^/]+\.(?:gbr|gih|vbr|abr|png|svg)", re.IGNORECASE)),
    "audacity": ("Audacity projects", ("Documents", "Audacity"),
                 re.compile(r"(?:[^/]+/)*[^/]+\.aup3", re.IGNORECASE)),
}
NATIVE_DATA = {
    "LibreOffice templates": (".config", "libreoffice", "4", "user", "template"),
    "Inkscape palettes": (".config", "inkscape", "palettes"),
    "Krita brushes": (".local", "share", "krita", "brushes"),
    **recipes.NATIVE_DIRECTORIES,
}
STEAM_LIBRARY = r"common/.+|appmanifest_[0-9]+\.acf"
STEAM_SAVES = re.compile(r"[0-9]+/[0-9]+/remote/.+")
FIREFOX_BACKUP = re.compile(r"[^/]+/bookmarkbackups/bookmarks-[^/]+\.jsonlz4")
MAX_BOOKMARKS = 16 * 1024 * 1024
MAX_IMPORTED_LINKS = 10000
MIN_FREE = 2 * 1024 ** 3


def selection(note):
    value = note.get("appbridge")
    if "appbridge" not in note:
        return None
    if (not isinstance(value, dict) or set(value) != {"apps", "profile", "data", "gaming"}
            or type(value["data"]) is not bool or type(value["gaming"]) is not bool
            or not isinstance(value["apps"], list) or len(value["apps"]) > 2048):
        raise EvidenceError("Review the AppBridge choices again.")
    for row in value["apps"]:
        if (not isinstance(row, dict) or set(row) - {"manual"} != {"windows_name", "package"}
                or type(row.get("manual", False)) is not bool
                or not isinstance(row["windows_name"], str) or not 1 <= len(row["windows_name"]) <= 256
                or not isinstance(row["package"], str) or row["package"] not in ALLOWED_PACKAGES):
            raise EvidenceError("An AppBridge app is outside the Debian catalog.")
    profile = value["profile"]
    if profile is not None and (
        not isinstance(profile, list) or len(profile) != 2 or not all(isinstance(part, str) for part in profile)
        or profile[0].casefold() != "users" or not all(plain_part(part) for part in profile)
    ):
        raise EvidenceError("Select a Windows account for AppBridge.")
    if value["data"] and (profile is None or not value["apps"]):
        raise EvidenceError("Choose an app and a Windows account to copy app data.")
    return value


def verify_selection(note, report):
    value = selection(note)
    if value is None:
        return
    available = {(row["windows_name"], row["package"]) for row in report["apps"]}
    names = {name for name, _ in available}
    selected = {row["windows_name"] for row in value["apps"]}
    if (len(selected) != len(value["apps"]) or not selected <= names
            or any((row["windows_name"], row["package"]) not in available
                   for row in value["apps"] if not row.get("manual"))):
        raise EvidenceError("A selected Windows app is no longer in the inventory.")
    if value["gaming"] and not any(package == "steam-installer" for _, package in available):
        raise EvidenceError("Move Gaming could not confirm the Windows Steam installation.")
    if value["profile"] is not None and not any(
        account["path"] == value["profile"] for account in report["profiles"]
    ):
        raise EvidenceError("AppBridge could not confirm the selected Windows account.")


def bookmark_links(roots):
    pending = list(roots)
    visited = 0
    while pending and visited < 50000:
        node = pending.pop()
        visited += 1
        if not isinstance(node, dict):
            continue
        if node.get("type") == "folder" and isinstance(node.get("children"), list):
            pending.extend(reversed(node["children"]))
        if node.get("type") != "url":
            continue
        address, name = node.get("url"), node.get("name")
        if (not isinstance(address, str) or len(address) > 8192 or not address.isprintable()
                or not isinstance(name, str)):
            continue
        try:
            parts = urlsplit(address)
        except ValueError:
            continue
        if parts.scheme in ("http", "https") and parts.hostname and not parts.username and not parts.password:
            yield address, name[:1024]


def copy_chromium_bookmarks(source, account, destination, selected, collections=None):
    copied = 0
    remaining = MAX_IMPORTED_LINKS
    for browser, parts in selected:
        base = (*account, "AppData", "Local", *parts, "User Data")
        try:
            with open_relative(source, base, directory=True) as directory:
                profiles = sorted(name for name in os.listdir(directory)
                                  if re.fullmatch(r"Default|Profile [0-9]+", name))[:32]
        except FileNotFoundError:
            continue
        for profile in profiles:
            try:
                with regular_file(source, (*base, profile, "Bookmarks")) as opened:
                    content = opened.read(MAX_BOOKMARKS + 1)
                if len(content) > MAX_BOOKMARKS:
                    continue
                roots = json.loads(content).get("roots")
                if not isinstance(roots, dict):
                    continue
                links = list(itertools.islice(bookmark_links(roots.values()), remaining))
            except (FileNotFoundError, UnicodeError, ValueError, RecursionError, AttributeError):
                continue
            if not links:
                continue
            remaining -= len(links)
            if collections is not None:
                collections.append((f"{browser} {profile}", links))
            target = destination / f"{browser} {profile} bookmarks.html"
            with target.open("x", encoding="utf-8") as output:
                output.write('<!DOCTYPE NETSCAPE-Bookmark-file-1>\n'
                             '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">\n'
                             '<TITLE>Bookmarks</TITLE>\n<H1>Bookmarks</H1>\n<DL><p>\n')
                for address, name in links:
                    output.write(f'<DT><A HREF="{html.escape(address)}">{html.escape(name)}</A>\n')
                output.write("</DL><p>\n")
            copied += 1
            if not remaining:
                return copied
    return copied


def copy_files(source, base, destination, pattern, *, depth, count=250000):
    """Pass pinned directories to the Rust transfer engine."""
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY | os.O_CLOEXEC
    target = os.open(destination, flags)
    try:
        if isinstance(pattern, re.Pattern):
            expression = f"(?i:{pattern.pattern})" if pattern.flags & re.IGNORECASE else pattern.pattern
        else:
            expression = pattern
        request = {"base": base, "pattern": expression, "depth": depth,
                   "count": count, "min_free": MIN_FREE}
        completed = subprocess.run(
            [APPBRIDGE_CLI, "appbridge-copy", "--source-fd", str(source), "--destination-fd", str(target)],
            input=json.dumps(request), pass_fds=(source, target), capture_output=True,
            text=True, check=False,
        )
        if completed.returncode:
            raise EvidenceError(completed.stderr.strip() or "AppBridge could not copy the selected files.")
        return json.loads(completed.stdout)
    finally:
        os.close(target)


def transfer(home, name, uid, gid, copy):
    destination = user_directory(home, ("Windows AppBridge",), uid, gid)
    if os.path.lexists(destination / name):
        return "preserved"
    with tempfile.TemporaryDirectory(dir=destination, prefix=".copy-") as work:
        staged = Path(work)
        try:
            copied = copy(staged)
            if not copied:
                return "no_data"
        except (EvidenceError, OSError, ValueError):
            return "copy_failed"
        for path, _, files in os.walk(staged):
            os.chown(path, uid, gid)
            os.chmod(path, 0o700)
            for name_in_dir in files:
                filename = Path(path) / name_in_dir
                os.chown(filename, uid, gid)
                filename.chmod(0o600)
        staged.rename(destination / name)
        return "copied"


def user_directory(home, parts, uid, gid):
    directory = home
    for part in parts:
        directory /= part
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            if not stat.S_ISDIR(directory.lstat().st_mode) or directory.stat().st_uid != uid:
                raise EvidenceError("The destination app folder is unavailable.")
        else:
            os.chown(directory, uid, gid)
    return directory


def install_chromium_bookmarks(home, collections, uid, gid, profile):
    # Chromium rebuilds the IDs and checksum when it first reads these bookmarks.
    ids = itertools.count(1)

    def node(name, **fields):
        return {"name": name, "id": str(next(ids)), "guid": str(uuid.uuid4()),
                "date_added": "0", "date_last_used": "0", **fields}

    def folder(name, children):
        return node(name, type="folder", date_modified="0", children=children)

    collections = [
        folder(name, [node(title, type="url", url=address) for address, title in links])
        for name, links in collections
    ]
    roots = {"bookmark_bar": folder("Bookmarks bar", collections),
             "other": folder("Other bookmarks", []), "synced": folder("Mobile bookmarks", [])}
    path = user_directory(home, (*profile, "Default"), uid, gid)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path, delete=False) as staged:
        temporary = Path(staged.name)
        try:
            json.dump({"version": 1, "checksum": "", "roots": roots}, staged)
            staged.flush()
            os.fchown(staged.fileno(), uid, gid)
            os.link(temporary, path / "Bookmarks")
        finally:
            temporary.unlink(missing_ok=True)


def register_vaults(home, source, uid, gid, installed_home):
    config = user_directory(home, (".var", "app", "md.obsidian.Obsidian", "config", "obsidian"), uid, gid)
    vaults = {}
    for folder in sorted(source.iterdir()):
        if stat.S_ISDIR(folder.lstat().st_mode):
            path = installed_home / folder.relative_to(home)
            vaults[uuid.uuid4().hex[:16]] = {"path": str(path), "ts": int(time.time() * 1000)}
    if not vaults:
        return "copied"
    # Never open notes automatically and never replace the user's vault list.
    with tempfile.NamedTemporaryFile(mode="w", dir=config, delete=False, encoding="utf-8") as file:
        temporary = Path(file.name)
        try:
            os.fchown(file.fileno(), uid, gid)
            json.dump({"vaults": vaults}, file)
            file.flush()
            os.link(temporary, config / "obsidian.json", follow_symlinks=False)
        finally:
            temporary.unlink(missing_ok=True)
    return "imported"


def connect_import(home, name, uid, gid, browser=None, installed_home=None):
    source = home / "Windows AppBridge" / name
    try:
        if browser:
            collections, profile = browser
            install_chromium_bookmarks(home, collections, uid, gid, profile)
        elif name in ("Steam library", "Steam local saves"):
            directory = user_directory(home, (".steam", "debian-installation"), uid, gid)
            basename = "steamapps" if name == "Steam library" else "userdata"
            files = source / "steamapps" if name == "Steam library" else source
            link = directory / basename
            link.symlink_to(os.path.relpath(files, directory), target_is_directory=True)
            os.chown(link, uid, gid, follow_symlinks=False)
        elif name == "Obsidian vaults":
            return register_vaults(home, source, uid, gid, installed_home or home)
        elif name == "GIMP brushes" or name in NATIVE_DATA:
            if name == "GIMP brushes":
                # The Debian 13 build uses GIMP 3. Prefer its brush copies to GIMP 2.
                files = [file for version in ("3.0", "2.10")
                         for file in sorted((source / version / "brushes").glob("*"))]
                parts = (".config", "GIMP", "3.0", "brushes")
            else:
                files = sorted(source.rglob("*"))
                parts = NATIVE_DATA[name]
            placed = False
            for file in files:
                if not stat.S_ISREG(file.lstat().st_mode):
                    continue
                parents = () if name == "GIMP brushes" else file.parent.relative_to(source).parts
                directory = user_directory(home, (*parts, *parents), uid, gid)
                try:
                    os.link(file, directory / file.name, follow_symlinks=False)
                    placed = True
                except FileExistsError:
                    continue
            return "imported" if placed else "copied"
        else:
            return "copied"
        return "imported"
    except (EvidenceError, OSError, ValueError):
        # The backup remains available even when native settings already exist.
        return "copied"


def steam_library(source, destination):
    destination.mkdir()
    for parent in ("Program Files (x86)", "Program Files"):
        copied = copy_files(
            source, (parent, "Steam", "steamapps"), destination,
            STEAM_LIBRARY, depth=40,
        )
        if copied:
            return copied
    return 0


def steam_saves(source, destination):
    for parent in ("Program Files (x86)", "Program Files"):
        copied = copy_files(source, (parent, "Steam", "userdata"), destination,
                            STEAM_SAVES, depth=20, count=50000)
        if copied:
            return copied
    return 0


def data_title(row):
    if row.get("manual"):
        return ""
    match = recommendation_for(row["windows_name"])
    if not match or match.package != row["package"] or (match.match != "native" and match.package != "keepassxc"):
        return ""
    if match.package in BROWSERS:
        return BROWSERS[match.package][0] + " bookmarks"
    if match.package == "firefox-esr":
        return "Firefox bookmark backups"
    labels = [recipes.title_for(match.package)]
    if match.package in DATA_PATHS:
        labels.append(DATA_PATHS[match.package][0])
    if match.package == "vlc":
        labels.append("VLC music playlists")
    return ", ".join(filter(None, labels))


def migrate(source, home, uid, gid, value, *, installed_home=None):
    account = tuple(value["profile"] or [])
    packages = set()
    for row in value["apps"]:
        if data_title(row):
            packages.add(row["package"])
    tasks, browsers = {}, {}
    if value["data"]:
        recipes.add_tasks(tasks, source, account, packages, copy_files)
        for package in sorted(packages & BROWSERS.keys()):
            browser, parts, profile = BROWSERS[package]
            if package.startswith(FLATPAK_PREFIX):
                profile = (".var", "app", package.removeprefix(FLATPAK_PREFIX), "config", *profile)
            else:
                profile = (".config", *profile)
            title = browser + " bookmarks"
            collections = []
            browsers[title] = (collections, profile)
            tasks[title] = lambda dest, src=(browser, parts), links=collections: copy_chromium_bookmarks(
                source, account, dest, [src], links,
            )
        if "firefox-esr" in packages:
            tasks["Firefox bookmark backups"] = lambda dest: copy_files(
                source, (*account, "AppData", "Roaming", "Mozilla", "Firefox", "Profiles"),
                dest, FIREFOX_BACKUP, depth=3, count=30000,
            )
        for package in sorted(packages & DATA_PATHS.keys()):
            title, path, pattern = DATA_PATHS[package]
            tasks[title] = lambda dest, path=path, pattern=pattern: copy_files(
                source, (*account, *path), dest, pattern, depth=5, count=30000,
            )
    if value["gaming"]:
        tasks["Steam library"] = lambda dest: steam_library(source, dest / "steamapps")
        tasks["Steam local saves"] = lambda dest: steam_saves(source, dest)
        if account:
            tasks["My Games saves"] = lambda dest: copy_files(
                source, (*account, "Documents", "My Games"), dest, r".+", depth=20,
            )
    results = {}
    for name, copy in tasks.items():
        try:
            status = transfer(home, name, uid, gid, copy)
            if status == "copied":
                status = connect_import(home, name, uid, gid, browsers.get(name), installed_home)
            results[name] = status
        except (EvidenceError, OSError, ValueError, RecursionError, subprocess.SubprocessError):
            results[name] = "copy_failed"
    return results


def package_installed(package, root=None):
    prefix = ["/usr/sbin/chroot", root] if root is not None else []
    if package.startswith(FLATPAK_PREFIX):
        if not ((root or Path("/")) / "usr/bin/flatpak").is_file():
            return False
        return subprocess.run(
            [*prefix, "/usr/bin/flatpak", "info", "--system", "--show-ref", package.removeprefix(FLATPAK_PREFIX)],
            capture_output=True, check=False, timeout=15,
        ).returncode == 0
    completed = subprocess.run(
        [*prefix, "/usr/bin/dpkg-query", "-W", "-f=${db:Status-Status}", package],
        capture_output=True, check=False, timeout=15,
    )
    return completed.returncode == 0 and completed.stdout == b"installed"


def provision(root, package, offline):
    try:
        if package_installed(package, root):
            return "installed"
        if package.startswith(FLATPAK_PREFIX):
            return "pending"
        files = sorted(offline.glob(f"{package}_*.deb"))
        if len(files) != 1:
            return "pending"
        with tempfile.TemporaryDirectory(dir=root / "tmp", prefix="move-appbridge-") as work:
            os.chmod(work, 0o755)
            staged = Path(work)
            target = staged / files[0].name
            shutil.copyfile(files[0], target)
            (staged / "sources.list").touch()
            (staged / "sources.d").mkdir()
            local = "/" + staged.relative_to(root).as_posix()
            command = ["/usr/bin/unshare", "--net", "--", "/usr/sbin/chroot", root, "/usr/bin/apt-get",
                       "-o", f"Dir::Etc::sourcelist={local}/sources.list",
                       "-o", f"Dir::Etc::sourceparts={local}/sources.d",
                       "--no-remove", "--no-install-recommends"]
            for option in ("--simulate", "--assume-yes"):
                subprocess.run([*command, option, "install", f"{local}/{target.name}"], check=True,
                               timeout=300, env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "installed" if package_installed(package, root) else "failed"
    except (OSError, subprocess.SubprocessError):
        return "failed"


def atomic_record(path, value, gid, *, private=False):
    """Keep the plan root-owned and expose display state only to this account's group."""
    path.parent.mkdir(parents=True, mode=0o755, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as file:
        temporary = Path(file.name)
        try:
            if gid is not None:
                os.fchown(file.fileno(), -1, gid)
            os.fchmod(file.fileno(), 0o600 if private else 0o640)
            json.dump(value, file, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def write_report(root, packages, transfers, *, rows, gid, folders=False, mapped=None):
    labels = {key: {"name": PACKAGE_NAMES[key], "sources": []} for key in packages}
    for row in rows:
        key = row["package"]
        match = recommendation_for(row["windows_name"])
        if key in labels:
            kind = match.match if match and match.package == key and not row.get("manual") else "alternative"
            labels[key]["sources"].append({"name": clean_text(row["windows_name"]), "kind": kind})
    report = {"version": 1, "packages": packages, "transfers": transfers, "labels": labels,
              "folders": folders, "mapped": mapped or [], "attempts": 0, "running": False}
    atomic_record(root / REPORT.relative_to("/"), report, gid)
    if all(state == "installed" for state in packages.values()):
        (root / COMPLETE.relative_to("/")).touch(mode=0o600)


def installed(packages, root=None):
    if not packages:
        return set()
    prefix = ["/usr/sbin/chroot", root] if root is not None else []
    command = "/usr/bin/debian-move" if root is not None else APPBRIDGE_CLI
    try:
        result = subprocess.run([*prefix, command, "appbridge-installed"],
                                input=json.dumps(sorted(packages)), capture_output=True,
                                text=True, timeout=60, check=True)
        found = json.loads(result.stdout)
        if isinstance(found, list) and all(key in packages for key in found):
            return set(found)
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    raise EvidenceError("The installed app list is temporarily unavailable.")


def apply_event(report, pending, event):
    packages = event["packages"]
    state = event["state"]
    if (state not in ("checking", "installing", "waiting", "failed", "installed")
            or not isinstance(packages, list) or not all(key in pending for key in packages)):
        raise EvidenceError("The installer reported an unexpected app.")
    for key in packages:
        # A package manager success is provisional until the local database confirms it.
        report["packages"][key] = "verifying" if state == "installed" else state
    if state == "installed":
        # A large Flatpak download may follow a complete Debian package batch.
        # Reflect the confirmed apps immediately, even if a later download fails.
        try:
            for key in installed(set(packages)):
                report["packages"][key] = "installed"
        except EvidenceError:
            pass  # The final verification below will retry the package query.


def process_queue(report, gid):
    packages = report["packages"]
    if (not isinstance(packages, dict) or not packages.keys() <= ALLOWED_PACKAGES
            or report["version"] != 1):
        raise EvidenceError("The approved application list could not be verified.")
    pending = {key for key, state in packages.items() if state != "installed"}
    if pending:
        for key in installed(pending):
            packages[key] = "installed"
            pending.remove(key)
    report["running"] = bool(pending)
    report["attempts"] += 1
    report["last_attempt"] = int(time.time())
    for key in pending:
        packages[key] = "pending"
    atomic_record(REPORT, report, gid)
    if pending:
        try:
            with subprocess.Popen([APPBRIDGE_CLI, "appbridge-install", "--events"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8") as child:
                child.stdin.write(json.dumps(sorted(pending)))
                child.stdin.close()
                for line in child.stdout:
                    apply_event(report, pending, json.loads(line))
                    atomic_record(REPORT, report, gid)
                child.wait()
            confirmed = installed(pending)
            for key in confirmed:
                packages[key] = "installed"
        finally:
            for key in pending:
                if packages[key] not in ("installed", "failed"):
                    packages[key] = "waiting"
            report["running"] = False
            atomic_record(REPORT, report, gid)
    if all(state == "installed" for state in packages.values()):
        COMPLETE.touch(mode=0o600)
        return 0
    return 1


def install_pending():
    import fcntl

    if os.geteuid() != 0:
        raise EvidenceError("Start AppBridge from the system service.")
    with open("/run/debian-move-appbridge.lock", "w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        if COMPLETE.exists():
            return 0
        metadata = REPORT.lstat()
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid or metadata.st_mode & 0o037
                or metadata.st_size > 4 * 1024 ** 2):
            raise EvidenceError("Review the permissions on the AppBridge plan.")
        return process_queue(json.loads(REPORT.read_text(encoding="utf-8")), metadata.st_gid)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--install", action="store_true", help="Install pending apps from the approved list")
    mode.add_argument("--show", action="store_true", help="Open the AppBridge dashboard")
    mode.add_argument("--welcome", action="store_true", help="Show the dashboard on the first login")
    args = parser.parse_args(argv)
    try:
        if args.install:
            return install_pending()
        from apps.dashboard import show
        return show(welcome=args.welcome)
    except (EvidenceError, KeyError, TypeError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(str(error) if isinstance(error, EvidenceError) else "AppBridge could not read its setup information.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
