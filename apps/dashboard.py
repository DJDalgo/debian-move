"""Unprivileged Qt model for the installed AppBridge dashboard."""

import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, Property, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow

from apps.appbridge import REPORT, TRANSFERS
from apps import maintenance as health
from apps.debian_move_apps import ALLOWED_PACKAGES, PACKAGE_NAMES

FOLDERS = Path("/run/debian-move-state/folders.json")
STARTUP = Path("/run/debian-move-startup/status.json")
ACTIVE = Path("/run/debian-move-appbridge")
MAX_REPORT = 4 * 1024 * 1024
APP_LABELS = {
    "installed": "Installed", "installing": "Installing", "pending": "Queued",
    "checking": "Checking", "waiting": "Waiting", "failed": "Action needed",
    "downloading": "Downloading", "configuring": "Setting up",
    "verifying": "Verifying",
}
DATA_LABELS = {
    "copied": "Copy saved", "imported": "Imported", "no_data": "No files found",
    "preserved": "Kept existing files", "copy_failed": "Copy failed", "copying": "Copying",
    "in_use": "Close the app", "incompatible": "Incompatible format", "local_required": "Needs local files",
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
    package_issue = report.get("repair_error")
    inventory = report.get("inventory", {})
    incomplete = set()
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
        if not active and state in ("checking", "verifying", "installing", "configuring", "downloading"):
            state = "waiting"
        error = report.get("errors", {}).get(package)
        if error and state != "installed" and origin == "Debian" and error["code"] in health.REPAIRS:
            package_issue = package_issue or error
        if state != "installed":
            incomplete.add(package)
        explanation = health.describe(error) if error else ""
        if state == "failed" and not explanation:
            explanation = "This earlier attempt has no recorded cause. Retry to check the package manager."
        apps.append({"name": PACKAGE_NAMES[package], "detail": "  ·  ".join([origin, *detail]),
                     "package": package, "origin": origin, "explanation": explanation,
                     "retry": state in ("waiting", "failed", "pending") and not active
                     and not (error and error["code"] in health.REPAIRS),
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
        if state == "in_use":
            hint = "Close the app. AppBridge will try again on the next Debian startup."
        if state == "local_required":
            hint = "Keep these files on the Windows system drive. Download online-only files in Windows first."
        if state == "incompatible":
            hint = "The file format is unsupported. Your original settings are unchanged."
        data.append({"name": title, "state": state, "status": DATA_LABELS[state], "detail": hint})
    shares = []
    for name, row in folders.get("folders", {}).items():
        if not valid_label(name) or row["state"] not in FOLDER_LABELS:
            raise ValueError("Invalid folder result")
        shares.append({"name": name, "state": row["state"], "status": FOLDER_LABELS[row["state"]],
                       "mapped": name in report.get("mapped", []),
                       "detail": row.get("message", "") if row.get("message") != folders.get("message") else ""})
    checked = folders.get("checked")
    repair = package_issue["code"] if package_issue else ""
    proposal = report.get("proposal", {})
    changes = [f"{item['action']} {item['name']}  ·  {item['version']}" for item in proposal.get("changes", [])]
    manual = inventory.get("manual", [])
    summary = {"installed": len(packages := report["packages"]) - len(incomplete),
               "failed": sum(v == "failed" for v in packages.values()),
               "pending": sum(v not in ("failed", "installed") for v in packages.values()),
               "connected": sum(row["state"] == "connected" for row in shares),
               "imported": sum(row["state"] == "imported" for row in data),
               "copies": sum(row["state"] == "copied" for row in data),
               "pending_data": sum(row["state"] in ("waiting_for_windows", "source_unavailable",
                                                   "in_use", "local_required", "copying", "copy_failed") for row in data)}
    summary["complete"] = (not package_issue and not incomplete and (not report.get("folders") or
                           bool(shares) and summary["connected"] == len(shares))
                           and not summary["pending_data"] and not any(row["state"] == "incompatible" for row in data))
    return {"apps": apps, "data": data, "shares": shares, "running": active,
            "attempts": report.get("attempts", 0), "sharing": bool(report.get("folders")),
            "awaitNetwork": bool(report.get("await_network")), "repair": repair,
            "repairText": health.describe(package_issue) if package_issue else "",
            "changes": "\n".join(changes), "digest": proposal.get("digest", ""),
            "operation": report.get("operation", "") if active else "",
            "detected": inventory.get("detected", len(packages)), "manual": manual, "summary": summary,
            "checked": time.strftime("%c", time.localtime(checked)) if type(checked) is int else "",
            "verifyWindows": bool(report.get("verify_windows")) and not folders.get("clean"),
            "writable": folders.get("access") == "read_write", "folderNote": folders.get("message", ""),
            "startup": startup.get("status", "unknown"), "basic": bool(startup.get("basic"))}


class Dashboard(QObject):
    changed = Signal()
    actionChanged = Signal()
    STARTING = "Checking the approved sources. Downloads will start when they are reachable."
    DEFERRED = "AppBridge will check again when the next connection comes up."
    REQUESTED = "Request sent. This window updates automatically."

    def __init__(self, sample=None):
        super().__init__()
        self._sample = sample
        self._state = {}
        self._stamp = None
        self._notice = ""
        self._resume = False
        self._action = ""
        self._process = QProcess(self)
        self._process.finished.connect(self._finished)
        self._process.errorOccurred.connect(self._error)
        self._power = QProcess(self)
        self._power.finished.connect(self._powerChecked)
        self._network = QProcess(self)
        self._network.finished.connect(self._networkChecked)
        self._connectivity = "unknown"
        self._next_check = 0
        self._permission = ""
        self._session = {}
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self.refresh()
        if sample is None:
            self._timer.start(1700)
            self._timer.timeout.connect(self._checkNetwork)
            self._checkNetwork()
            self._power.setWorkingDirectory(str(Path(__file__).resolve().parents[1]))
            self._power.start("/usr/bin/python3", ["-E", "-s", "-m", "apps.power", "session"])

    @Property(str, notify=actionChanged)
    def connectivity(self):
        return self._connectivity

    def _checkNetwork(self):
        # Read NetworkManager's existing state only. The worker tests each
        # software source after the user has released the queue.
        if (self._sample is not None or not self._state.get("awaitNetwork") or self._resume
                or self._network.state() != QProcess.NotRunning or time.monotonic() < self._next_check):
            return
        self._next_check = time.monotonic() + 4
        self._network.start("/usr/bin/busctl", ["--system", "--timeout=2", "get-property",
                            "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager",
                            "org.freedesktop.NetworkManager", "Connectivity"])

    def _networkChecked(self, code, _status):
        output = bytes(self._network.readAllStandardOutput()).strip()
        self._network.readAllStandardError()
        state = {b"u 1": "offline", b"u 2": "portal", b"u 3": "limited", b"u 4": "online"}
        self._connectivity = state.get(output, "unknown") if code == 0 else "unknown"
        self.actionChanged.emit()

    def _powerChecked(self, code, _status):
        try:
            value = json.loads(bytes(self._power.readAllStandardOutput()))
            self._session = value
            labels = {"yes": "available", "challenge": "needs approval", "no": "denied", "na": "unavailable"}
            self._permission = ("Power off · " + labels.get(value["PowerOff"], "unknown")
                                + "     Restart · " + labels.get(value["Reboot"], "unknown"))
            self.actionChanged.emit()
        except (ValueError, KeyError, TypeError):
            pass

    @Property(str, notify=actionChanged)
    def permission(self):
        return self._permission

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
            if (self._notice in (self.STARTING, self.DEFERRED) and not state.get("awaitNetwork")
                    or self._notice == self.REQUESTED and self._state):
                self._notice = ""
                self.actionChanged.emit()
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

    @Slot(result=str)
    def previewDiagnostics(self):
        from apps import diagnostics
        self._diagnostics = diagnostics.preview(live=False, session=self._session)
        return self._diagnostics

    @Slot(result=str)
    def exportDiagnostics(self):
        from apps import diagnostics
        from PySide6.QtGui import QDesktopServices
        if not getattr(self, "_diagnostics", ""):
            return "Review the report first."
        try:
            path = diagnostics.save(self._diagnostics)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
            return "Saved " + path.name + " in " + path.parent.name + "."
        except OSError:
            return "Could not save the ZIP. Check available space and folder permissions."

    @Slot(str)
    def power(self, action):
        if self._sample is not None or self.busy or self._state.get("running"):
            return
        if action not in ("PowerOff", "Reboot"):
            return
        from apps.power import BUS
        self._action = action
        self._notice = "Waiting for the desktop power service."
        self.actionChanged.emit()
        self._process.start(BUS[0], [*BUS[1:], action, "b", "true"])

    @Slot()
    def networkSettings(self):
        if self._sample is None:
            ok, _ = QProcess.startDetached("/usr/bin/gnome-control-center", ["wifi"])
            if not ok:
                self._notice = "Open Settings and choose Wi-Fi or Network."
                self.actionChanged.emit()

    @Slot()
    def ready(self):
        self._release(False)

    @Slot()
    def offline(self):
        self._release(True)

    def _release(self, later):
        if self._sample is not None or not self._state.get("awaitNetwork"):
            return
        try:
            name = "when-online" if later else "ready"
            marker = Path(f"/run/user/{os.getuid()}/debian-move-{name}")
            fd = os.open(marker, os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_WRONLY, 0o600)
            try:
                os.utime(fd)
            finally:
                os.close(fd)
            self._notice = self.DEFERRED if later else self.STARTING
            self._resume = True
        except OSError:
            self._notice = "Sign in again or use Retry downloads to start AppBridge."
        self.actionChanged.emit()

    @Property(bool, notify=actionChanged)
    def released(self):
        return self._resume

    @Slot(str)
    def retryOne(self, key):
        if any(row["package"] == key and row["retry"] for row in self._state.get("apps", [])):
            self.request("retry", key)

    @Slot(str)
    def request(self, operation, key=None):
        commands = {
            "apps": ["/usr/bin/debian-move-appbridge", "--request", "retry"],
            "retry": ["/usr/bin/debian-move-appbridge", "--request", "retry", "--key", key or ""],
            "configure": ["/usr/bin/debian-move-appbridge", "--request", "configure"],
            "preview": ["/usr/bin/debian-move-appbridge", "--request", "preview"],
            "repair": ["/usr/bin/debian-move-appbridge", "--request", "repair",
                       "--key", self._state.get("digest", "")],
            "files": ["/usr/bin/systemctl", "start", "--no-block", "debian-move-reconnect.service"],
            "startup": ["/usr/bin/debian-move-startup", "--restore"],
        }
        if self._sample is not None or self.busy or operation not in commands:
            return
        if operation == "repair" and not self._state.get("digest"):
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
        if self._action in ("PowerOff", "Reboot"):
            self._notice = ("Power request accepted." if code == 0 else
                            "Debian declined the power request. Check for open apps or updates and export diagnostics.")
        elif code == 0:
            self._notice = ("The startup menu is first. Restart to see it." if self._action == "startup"
                            else self.REQUESTED)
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


def request_reconnect():
    """Only notify the root service. Never pass a path or a mount option."""
    try:
        if os.access(REPORT, os.R_OK):
            marker = Path(f"/run/user/{os.getuid()}/debian-move-reconnect")
            fd = os.open(marker, os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_WRONLY, 0o600)
            os.close(fd)
    except OSError:
        pass


def show(*, welcome=False):
    if os.geteuid() == 0:
        return 1
    request_reconnect()
    marker = Path.home() / ".local/state/debian-move/dashboard-shown"
    if welcome:
        if not os.access(REPORT, os.R_OK):
            return 0
        try:
            if marker.exists() and not read_record(REPORT).get("await_network"):
                return 0
        except (ValueError, OSError):
            pass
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
