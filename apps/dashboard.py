"""Unprivileged Qt model for the installed AppBridge dashboard."""

import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Property, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow

from apps.appbridge import REPORT, TRANSFERS
from apps.debian_move_apps import ALLOWED_PACKAGES, PACKAGE_NAMES

FOLDERS = Path("/run/debian-move-state/folders.json")
STARTUP = Path("/run/debian-move-startup/status.json")
ACTIVE = Path("/run/debian-move-appbridge")
MAX_REPORT = 4 * 1024 * 1024
APP_LABELS = {
    "installed": "Installed", "installing": "Installing", "pending": "Queued",
    "checking": "Checking", "waiting": "Waiting", "failed": "Needs attention",
    "verifying": "Verifying",
}
DATA_LABELS = {
    "copied": "Copy saved", "imported": "Imported", "no_data": "No files found",
    "preserved": "Kept existing files", "copy_failed": "Copy failed", "copying": "Copying",
    "source_unavailable": "Waiting for Windows", "waiting_for_windows": "Waiting for Windows",
}
FOLDER_LABELS = {
    "connected": "Connected", "blocked": "Unavailable", "disconnected": "Disconnected",
    "checking": "Checking",
}


def read_record(path):
    if path.stat().st_size > MAX_REPORT:
        raise ValueError("Invalid report")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Invalid record")
    return payload


def optional_record(path):
    try:
        return read_record(path)
    except FileNotFoundError:
        return {}


def valid_label(value):
    return (isinstance(value, str) and 0 < len(value) <= 255 and value not in (".", "..")
            and value.isprintable() and "/" not in value and "\\" not in value)


IMPORT_HELP = {
    "OBS scene layouts": "In OBS, select your scene collection and reconnect cameras, media and browser sources. Placeholders preserve their positions.",
    "OBS video profiles": "Select your Windows video profile in OBS. Add your streaming account again.",
    "Git name and email": "Your commit identity is ready. Sign in to your Git hosting service separately.",
    "VS Code editor preferences": "Editor preferences were applied. Install extensions you trust from VS Code.",
    "qBittorrent queue and speed limits": "Existing downloads and private trackers stay in Windows.",
    "Syncthing folder list": "Open Folders.txt and pair this computer as a new device. Confirm folder locations before syncing.",
    "Obsidian vaults": "Open a vault in Obsidian. Notes and supported attachments were copied without community plugins.",
    "RetroArch states": "Load each state with the same core and game version you used in Windows.",
    "RetroArch saves": "Use the same game and compatible core. Games and BIOS files stay in Windows.",
    "VLC music playlists": "Open an M3U8 file in VLC. Tracks should be available in your Debian Music folder.",
    "HandBrake custom presets": "Check the presets in HandBrake before encoding. Hardware encoders depend on your computer.",
    "Steam library": "Sign in to Steam and verify your games. Some titles require a download or a compatibility tool.",
}


def snapshot(report, folders, transfers, startup, running):
    active = bool(report.get("running") and running)
    apps = []
    for package, state in report["packages"].items():
        if package not in ALLOWED_PACKAGES or state not in APP_LABELS:
            raise ValueError("Unrecognised package")
        label = report.get("labels", {}).get(package, {})
        origin = "Flathub" if package.startswith("flatpak:") else "Debian"
        sources = label.get("sources", [])
        alternatives = [s["name"] for s in sources if s["kind"] == "alternative"]
        native = [s["name"] for s in sources if s["kind"] == "native"]
        reviewed = [s["name"] for s in sources if s["kind"] == "candidate"]
        detail = []
        if alternatives:
            detail.append("Alternative to " + ", ".join(alternatives))
        if native:
            detail.append("Native version of " + ", ".join(native))
        if reviewed:
            detail.append("Selected for " + ", ".join(reviewed))
        if not active and state in ("checking", "verifying", "installing"):
            state = "waiting"
        apps.append({"name": PACKAGE_NAMES[package], "detail": "  ·  ".join([origin, *detail]),
                     "alternative": bool(alternatives), "status": APP_LABELS[state], "state": state})
    apps.sort(key=lambda row: row["name"].casefold())
    data = []
    for title, state in (transfers or report.get("transfers", {})).items():
        if not valid_label(title) or state not in DATA_LABELS:
            raise ValueError("Invalid data result")
        hint = IMPORT_HELP.get(title, "") if state in ("copied", "imported") else ""
        if state == "copied" and title in (
                "Git name and email", "VS Code editor preferences", "OBS video profiles", "Steam library"):
            hint = "Existing settings were left in place. You can compare them with this copy."
        data.append({"name": title, "state": state, "status": DATA_LABELS[state], "detail": hint})
    shares = []
    for name, row in folders.get("folders", {}).items():
        if not valid_label(name) or row["state"] not in FOLDER_LABELS:
            raise ValueError("Invalid folder result")
        shares.append({"name": name, "state": row["state"], "status": FOLDER_LABELS[row["state"]],
                       "mapped": name in report.get("mapped", []), "detail": row.get("message", "")})
    return {"apps": apps, "data": data, "shares": shares, "running": active,
            "attempts": report.get("attempts", 0), "sharing": bool(report.get("folders")),
            "writable": folders.get("access") == "read_write", "folderNote": folders.get("message", ""),
            "startup": startup.get("status", "unknown"), "basic": bool(startup.get("basic"))}


class Dashboard(QObject):
    changed = Signal()
    actionChanged = Signal()

    def __init__(self, sample=None):
        super().__init__()
        self._sample = sample
        self._state = {}
        self._stamp = None
        self._notice = ""
        self._action = ""
        self._process = QProcess(self)
        self._process.finished.connect(self._finished)
        self._process.errorOccurred.connect(self._error)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self.refresh()
        if sample is None:
            self._timer.start(1700)

    @Property("QVariantMap", notify=changed)
    def report(self):
        return self._state

    @Property(str, notify=actionChanged)
    def notice(self):
        return self._notice

    @Property(bool, notify=actionChanged)
    def busy(self):
        return bool(self._action)

    @Slot()
    def refresh(self):
        try:
            if self._sample is not None:
                state = self._sample
            else:
                paths = (REPORT, FOLDERS, TRANSFERS, STARTUP, ACTIVE)
                stamp = tuple(p.stat().st_mtime_ns if p.exists() else None for p in paths)
                if stamp == self._stamp:
                    return
                state = snapshot(read_record(REPORT), optional_record(FOLDERS), optional_record(TRANSFERS),
                                 optional_record(STARTUP), ACTIVE.exists())
                self._stamp = stamp
        except (ValueError, KeyError, TypeError, OSError, AttributeError):
            self._stamp = None
            state = {"error": True, "apps": [], "data": [], "shares": [], "startup": "unknown"}
        if self._state != state:
            self._state = state
            self.changed.emit()

    @Slot(str, str)
    def openFolder(self, section, label):
        if self._sample is not None:
            return
        if section == "files":
            parent = Path.home() / "Windows Files"
            allowed = [r["name"] for r in self._state.get("shares", []) if r["state"] == "connected"]
        elif section == "data":
            parent = Path.home() / "Windows AppBridge"
            allowed = [r["name"] for r in self._state.get("data", [])
                       if r["state"] in ("copied", "imported", "preserved")]
        else:
            return
        if not allowed or (label and (not valid_label(label) or label not in allowed)):
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(parent / label))):
            self._notice = "Open this folder from Home in Files."
            self.actionChanged.emit()

    @Slot(str)
    def request(self, operation):
        commands = {
            "apps": ["/usr/bin/systemctl", "start", "--no-block", "debian-move-appbridge.service"],
            "files": ["/usr/bin/systemctl", "start", "--no-block", "debian-move-share.service"],
            "startup": ["/usr/bin/debian-move-startup", "--restore"],
        }
        if self._sample is not None or self.busy or operation not in commands:
            return
        if operation == "startup" and self._state.get("startup") != "windows_first":
            return
        self._notice = "Confirm this request in the system prompt."
        self._action = operation
        self.actionChanged.emit()
        self._process.start("/usr/bin/pkexec", commands[operation])

    def _finished(self, code, _status):
        if not self._action:
            return
        if code == 0:
            self._notice = ("The startup menu is first. Restart to see it." if self._action == "startup"
                            else "Request sent. This window updates automatically.")
        else:
            self._notice = "The request was cancelled or could not be completed."
        self._action = ""
        self.actionChanged.emit()
        self.refresh()

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._finished(1, None)


def load_dashboard(app, model):
    app.setFont(QFont("Segoe UI" if sys.platform == "win32" else "Cantarell"))
    engine = QQmlApplicationEngine()
    engine.setInitialProperties({"dashboard": model})
    folder = Path(__file__).resolve().parents[1]
    if not (folder / "Dashboard.qml").is_file():
        folder = folder / "installer/ui"
    engine.load(QUrl.fromLocalFile(str(folder / "Dashboard.qml")))
    windows = engine.rootObjects()
    if not windows or not isinstance(windows[0], QQuickWindow):
        raise ValueError("The dashboard did not load.")
    return engine


def show(*, welcome=False):
    if os.geteuid() == 0:
        return 1
    marker = Path.home() / ".local/state/debian-move/dashboard-shown"
    if welcome and (marker.exists() or not os.access(REPORT, os.R_OK)):
        return 0
    app = QGuiApplication([sys.argv[0]])
    app.setApplicationName("AppBridge")
    app.setDesktopFileName("debian-move-appbridge")
    model = Dashboard()
    engine = load_dashboard(app, model)
    if welcome and not model.report.get("error"):
        try:
            marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            marker.touch(mode=0o600, exist_ok=False)
        except OSError:
            pass
    return app.exec() if engine.rootObjects() else 1
