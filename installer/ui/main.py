#!/usr/bin/python3
"""Launch the Debian Move preview or the explicitly enabled installer lab."""

import argparse
from functools import lru_cache
import json
import re
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Property, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow  # Registers Qt Quick types with PySide.


@lru_cache(maxsize=1)
def app_directory():
    base = Path(__file__).resolve().parent
    return base / "apps" if (base / "apps").is_dir() else base.parents[1] / "apps"


@lru_cache(maxsize=1)
def library_index():
    folder = app_directory()
    curated = json.loads((folder / "appbridge-catalog.json").read_text(encoding="utf-8"))
    names = {item["package"]: item["name"] for item in curated}
    for line in (folder / "appbridge-library.tsv").read_text(encoding="utf-8").splitlines():
        key, title, _ = line.split("\t")
        names[key] = title
    return sorted(((title.casefold(), key.casefold(), title, key) for key, title in names.items()))


# Only these developer-reviewed destinations may open from "Find app".
# Neither a URL from a registry value nor a user-entered query is trusted.
DIRECTORIES = {"winux": "https://winuxdb.com/apps", "basecamp": "https://linuxbasecamp.com/apps",
               "alternativeto": "https://alternativeto.net/"}
GUIDES = {
    "control": ("Keep Windows for controller programming. Confirm Linux support with the equipment vendor.", ""),
    "android": ("Check the game publisher for a Linux build. Android emulator data stays in Windows.", ""),
    "embedded": ("Keep your vendor toolchain and debug probe setup in Windows until you verify a replacement.", ""),
    "enterprise": ("Ask your administrator about an approved Linux or web client. Keep your Windows setup.", ""),
    "finance": ("Use the access method approved by your provider. This terminal needs separate setup.", ""),
    "tax": ("Check the provider’s web version for your region and tax year before leaving Windows.", ""),
    "windows": ("Keep Windows for this utility. AppBridge has no verified Linux replacement.", ""),
    "sdk": ("Install a compatible .NET SDK from Microsoft after setup.",
            "https://learn.microsoft.com/en-us/dotnet/core/install/linux-debian"),
    "pwsh": ("Microsoft offers PowerShell separately for Debian.",
             "https://learn.microsoft.com/en-us/powershell/scripting/install/install-debian"),
    "mullvad": ("Mullvad offers a Linux app. Install it separately and sign in again.",
                "https://mullvad.net/en/download/vpn/linux"),
    "nord": ("Use NordVPN’s own Linux app to keep your subscription.",
             "https://nordvpn.com/download/linux/"),
    "icloud": ("Sign in to iCloud on the web. Download cloud-only files before leaving Windows.",
               "https://support.apple.com/guide/icloud/sign-in-and-use-icloudcom-mm281e3e7d/icloud"),
    "tailscale": ("Install Tailscale for Linux and authorize this device separately.",
                  "https://tailscale.com/download/linux"),
    "zerotier": ("Install ZeroTier for Linux and authorize this device separately.",
                 "https://www.zerotier.com/download/"),
}


def reference_key(title):
    return re.sub(r"[^a-z0-9]", "", title.casefold().replace("+", "plus").replace("μ", "u"))


@lru_cache(maxsize=1)
def reference_pages():
    pages = {}
    for line in (app_directory() / "appbridge-links.tsv").read_text(encoding="utf-8").splitlines():
        site, slug, names, guide = line.split("\t")
        if site not in ("winux", "basecamp") or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,100}", slug):
            continue
        for name in names.split("|"):
            key = reference_key(name)
            if not key:
                continue
            row = pages.setdefault(key, {})
            row[site] = DIRECTORIES[site] + "/" + slug
            if guide in GUIDES:
                row["advice"], row["vendor"] = GUIDES[guide]
    return pages


def references(title):
    index = reference_pages()
    name = " ".join(title[:256].casefold().split())
    # Remove only recognizable version, language and architecture suffixes.
    # Do not let a prefix match e.g. "Steam" with "Steam Companion".
    for _ in range(5):
        row = index.get(reference_key(name))
        if row:
            return row
        shorter = re.sub(r" (?:(?:version |v|build )?[0-9]+(?:\.[0-9]+){0,6}(?:[-+][0-9]+)?"
                         r"|\((?:x64|x86|32-bit|64-bit|x64 edition|x86 edition|64-bit x64|x64 [a-z-]+|x86 [a-z-]+)\)"
                         r"|(?:32|64)[ -]bit|x64|x86|- [a-z]{2}-[a-z]{2})$|-(?:x64|x86)$", "", name)
        if shorter == name:
            break
        name = shorter
    return {}


class JsonTask(QObject):
    changed = Signal()
    OUTPUT_LIMIT = 16 * 1024 * 1024

    def __init__(self, validate, timeout=25000, parent=None):
        super().__init__(parent)
        self._validate = validate
        self._state = "idle"
        self._report = {}
        self._output = bytearray()
        self._input = b""
        self._process = QProcess(self)
        self._process.setStandardErrorFile(QProcess.nullDevice())
        self._process.started.connect(self._send_input)
        self._process.readyReadStandardOutput.connect(self._read)
        self._process.finished.connect(self._finished)
        self._process.errorOccurred.connect(self._error)
        self._timer = QTimer(self, singleShot=True, interval=timeout)
        self._timer.timeout.connect(self._fail)

    @Property(str, notify=changed)
    def state(self):
        return self._state

    @Property("QVariantMap", notify=changed)
    def report(self):
        return self._report

    def reset(self):
        if self._process.state() == QProcess.ProcessState.NotRunning:
            self._report = {}
            self._state = "idle"
            self.changed.emit()

    def start(self, program, args, payload=b""):
        if self._process.state() != QProcess.ProcessState.NotRunning:
            return
        self._process.setProgram(str(program))
        self._process.setArguments(args)
        self._output.clear()
        self._input = payload
        self._state = "scanning"
        self._report = {}
        self.changed.emit()
        if self._timer.interval() > 0:
            self._timer.start()
        self._process.start()

    def _send_input(self):
        if self._input:
            self._process.write(self._input)
        self._process.closeWriteChannel()

    @Slot()
    def stop(self):
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
            self._process.waitForFinished(2000)

    def _read(self):
        data = self._process.readAllStandardOutput()
        if self._state != "scanning":
            return
        if len(self._output) + data.size() > self.OUTPUT_LIMIT:
            self._fail()
            return
        self._output.extend(bytes(data))

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._fail()

    def _fail(self):
        self._timer.stop()
        self._state = "error"
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
        self.changed.emit()

    def _finished(self, exit_code, status):
        self._timer.stop()
        self._read()
        if self._state != "scanning":
            return
        if exit_code or status != QProcess.ExitStatus.NormalExit:
            self._fail()
            return
        try:
            report = json.loads(self._output)
            if not isinstance(report, dict) or not self._validate(report):
                raise ValueError("Unexpected report")
        except (ValueError, RecursionError):
            self._fail()
            return
        self._report = report
        self._state = "complete"
        self.changed.emit()


class Discovery(JsonTask):
    def __init__(self, cli, live=False, fixture=None):
        self.cli = cli
        self._fixture = not live
        self._args = ["scan", "--json"]
        if live:
            self._args.append("--live")
        if fixture:
            self._args.extend(["--fixture", str(fixture)])
        super().__init__(self._valid_report)

    def _valid_report(self, report):
        return (
            report.get("schema_version") == 1
            and report.get("source") == ("fixture" if self._fixture else "live")
            and isinstance(report.get("devices"), list)
            and isinstance(report.get("findings"), list)
        )

    @Property(bool, constant=True)
    def fixture(self):
        return self._fixture

    @Slot()
    def scan(self):
        self.start(self.cli, self._args)


class Setup(QObject):
    changed = Signal()
    foldersChanged = Signal()
    sharingChanged = Signal()
    installationChanged = Signal()
    INSTALLER = Path("/usr/lib/debian-move/debian-move-install-lab")

    def __init__(self, discovery, installation_lab=False):
        super().__init__(discovery)
        self._discovery = discovery
        self._assessment = JsonTask(self._valid_assessment, timeout=360000, parent=self)
        self._planning = JsonTask(self._valid_plan, parent=self)
        self._browser = JsonTask(self._valid_folders, timeout=90000, parent=self)
        self._installer = JsonTask(lambda result: result.get("session_closed") is True, timeout=0, parent=self)
        self._installation_lab = installation_lab and not discovery.fixture and self.INSTALLER.is_file()
        self._installer.changed.connect(self.installationChanged.emit)
        self._assessment.changed.connect(self._assessed)
        self._planning.changed.connect(self.changed.emit)
        self._browser.changed.connect(self._browsed)
        self._profiles = []
        self._apps = []
        self._drives = []
        self._folder_state = "idle"
        self._folder_names = []
        self._sharing_plan = {}
        self._resize_options = False

    @staticmethod
    def _valid_assessment(report):
        return (
            isinstance(report.get("evidence"), dict)
            and report["evidence"].get("source") == "live"
            and isinstance(report.get("profiles"), list)
            and isinstance(report.get("apps"), list)
            and isinstance(report.get("drives"), list)
            and isinstance(report.get("problems"), list)
        )

    def _valid_plan(self, report):
        return (
            report.get("schema_version") == 1
            and report.get("source") == ("fixture" if self._discovery.fixture else "live")
            and (isinstance(report.get("plan"), dict) or isinstance(report.get("blocker"), str))
        )

    @Property(str, notify=changed)
    def state(self):
        state = self._assessment.state
        return state if state in ("scanning", "error") else self._planning.state

    @Property("QVariantMap", notify=changed)
    def proposal(self):
        return self._planning.report

    @Property("QVariantList", notify=changed)
    def profiles(self):
        return self._profiles

    @Property("QStringList", notify=changed)
    def problems(self):
        return self._assessment.report.get("problems", [])

    @Property("QVariantList", notify=changed)
    def apps(self):
        return self._apps

    @Property("QVariantList", notify=changed)
    def drives(self):
        return self._drives

    @Property(str, notify=foldersChanged)
    def folderState(self):
        return self._folder_state

    @Property("QStringList", notify=foldersChanged)
    def folderNames(self):
        return self._folder_names

    @Property("QVariantMap", notify=sharingChanged)
    def sharingPlan(self):
        return self._sharing_plan

    @Property(bool, constant=True)
    def installationLab(self):
        return self._installation_lab

    @Slot(str, result="QVariantList")
    def searchApps(self, text):
        query = text.strip().casefold()[:120]
        if not query:
            return []
        found = [(0 if title == query or key == query else 1 if title.startswith(query) else 2, title,
                  key, original, package) for title, key, original, package in library_index()
                 if query in title or query in key]
        return [{"name": original, "package": package} for _, _, _, original, package in sorted(found)[:60]]

    @Slot(str, str, result=str)
    def referenceUrl(self, site, title):
        # A local lookup narrows a public link. Never construct a query with
        # untrusted registry data or send the inventory to a remote service.
        if site not in DIRECTORIES:
            return ""
        return references(title).get(site, DIRECTORIES[site])

    @Slot(str, result="QVariantMap")
    def appGuide(self, title):
        info = references(title)
        return {"message": info.get("advice", ""), "url": info.get("vendor", "")}

    @Property(str, notify=installationChanged)
    def installationState(self):
        if self._installer.state == "complete" and self._installer.report.get("installed") is True:
            return "restarting" if self._installer.report.get("restarting") is True else "installed"
        return self._installer.state

    @Property(bool, constant=True)
    def basicGraphicsBoot(self):
        try:
            return self._installation_lab and "nomodeset" in Path("/proc/cmdline").read_text().split()
        except OSError:
            return False

    @Slot(bool, "QVariantMap", bool, bool)
    def install(self, backup_acknowledged, appbridge, basic_graphics, resize_acknowledged):
        plan = self.proposal.get("plan")
        if (not self._installation_lab or not backup_acknowledged or self.state != "complete" or not plan
                or self.installationState != "idle"
                or (plan.get("windows_shrink") and not (self._resize_options and resize_acknowledged))):
            return
        share = None
        if self._sharing_plan.get("folders"):
            selected = {row["drive"] for row in self._sharing_plan["folders"]}
            identities = {drive["letter"]: {key: drive[key] for key in ("partition_uuid", "filesystem_uuid")}
                          for drive in self._drives if drive["letter"] in selected}
            share = dict(self._sharing_plan, identities=identities)
        approval = {"proposal": self.proposal, "share": share, "backup_acknowledged": True,
                    "basic_graphics": basic_graphics, "resize_checked": self._resize_options,
                    "resize_acknowledged": resize_acknowledged}
        if appbridge.get("apps") or appbridge.get("gaming"):
            approval["appbridge"] = appbridge
        self._installer.start("/usr/bin/pkexec", [str(self.INSTALLER)], json.dumps(approval).encode())

    @Slot("QVariantMap")
    def reviewSharing(self, selection):
        self._sharing_plan = selection
        self.sharingChanged.emit()

    @staticmethod
    def _valid_folders(report):
        names = report.get("folders")
        return isinstance(names, list) and all(isinstance(name, str) for name in names)

    def _browsed(self):
        self._folder_state = self._browser.state
        self._folder_names = self._browser.report.get("folders", [])
        self.foldersChanged.emit()

    @Slot(str, "QVariantList", int)
    def browse(self, drive, path, profile_index):
        if self._folder_state == "scanning":
            return
        profile = self._profiles[profile_index]["path"] if 0 <= profile_index < len(self._profiles) else None
        if self._discovery.fixture:
            directories = {
                ("C:", ()): ["Projects", "Users"],
                ("C:", ("Projects",)): ["Studio work"],
                ("C:", ("Projects", "Studio work")): [],
                ("C:", ("Users",)): ["Sample"],
                ("C:", ("Users", "Sample")): ["Documents", "Downloads"],
                ("C:", ("Users", "Sample", "Documents")): [],
                ("C:", ("Users", "Sample", "Downloads")): [],
                ("D:", ()): ["Archive"],
                ("D:", ("Archive",)): ["Photos"],
                ("D:", ("Archive", "Photos")): [],
            }
            key = (drive, tuple(path))
            self._folder_state = "complete" if key in directories else "error"
            self._folder_names = directories.get(key, [])
            self.foldersChanged.emit()
            return
        request = json.dumps({"drive": drive, "path": path, "profile": profile}).encode("utf-8")
        self._browser.start("/usr/bin/pkexec", ["/usr/lib/debian-move/debian-move-assessment", "--browse"], request)

    @Property(bool, notify=changed)
    def resizeOptions(self):
        return self._resize_options

    @Slot()
    @Slot(bool)
    def prepare(self, resize_options=False):
        if self.installationState in ("installed", "restarting", "scanning"):
            return
        if self.installationState in ("error", "complete"):
            self._installer.reset()
        self._resize_options = resize_options and self._installation_lab
        self._profiles = []
        self._apps = []
        self._drives = []
        self._sharing_plan = {}
        self.sharingChanged.emit()
        if self._discovery.fixture:
            self._profiles = [{"name": "Sample Windows account", "path": ["Users", "Sample"],
                               "folders": ["Documents", "Downloads"]}]
            self._drives = [{"letter": "C:", "system": True}, {"letter": "D:", "system": False}]
            self._apps = [
                {"windows_name": "VLC media player", "name": "VLC", "package": "vlc", "match": "native",
                 "data_title": "VLC playlists"},
                {"windows_name": "Notepad++", "name": "Geany", "package": "geany", "match": "alternative"},
                {"windows_name": "Microsoft Edge", "name": "Microsoft Edge", "package": "flatpak:com.microsoft.Edge",
                 "match": "native", "data_title": "Edge bookmarks"},
                {"windows_name": "Spotify", "name": "Spotify", "package": "flatpak:com.spotify.Client", "match": "native"},
                {"windows_name": "TIDAL", "name": "High Tide", "package": "flatpak:io.github.nokse22.high-tide",
                 "match": "alternative"},
                {"windows_name": "Roblox Player", "name": "Sober", "package": "flatpak:org.vinegarhq.Sober",
                 "match": "alternative", "details": "Community compatibility tool"},
                {"windows_name": "Steam", "name": "Steam", "package": "steam-installer", "match": "native"},
                {"windows_name": "Sample Windows app", "name": "Sample Windows app",
                 "package": None, "match": "unavailable"},
            ]
            self.propose(0)
        else:
            arguments = ["/usr/lib/debian-move/debian-move-assessment"]
            if self._resize_options:
                arguments.append("--resize-limits")
            self._assessment.start("/usr/bin/pkexec", arguments)

    @Slot(int)
    def propose(self, capacity):
        args = ["propose"]
        payload = b""
        if not self._discovery.fixture:
            evidence = self._assessment.report.get("evidence")
            if evidence is None:
                return
            args.extend(["--evidence", "-"])
            payload = json.dumps(evidence).encode("utf-8")
        if capacity:
            args.extend(["--size-gib", str(capacity)])
        self._planning.start(self._discovery.cli, args, payload)

    def _assessed(self):
        if self._assessment.state == "complete":
            self._profiles = self._assessment.report["profiles"]
            self._apps = self._assessment.report["apps"]
            self._drives = self._assessment.report["drives"]
            self.propose(0)
        self.changed.emit()

    @Slot()
    def stop(self):
        self._assessment.stop()
        self._planning.stop()
        self._browser.stop()


def load_window(app, discovery, fullscreen=False, installation_lab=False):
    app.setFont(QFont("Segoe UI" if sys.platform == "win32" else "Cantarell"))
    engine = QQmlApplicationEngine()
    setup = Setup(discovery, installation_lab)
    engine.setInitialProperties({"discovery": discovery, "setup": setup})
    engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().with_name("Main.qml"))))
    windows = engine.rootObjects()
    if windows and isinstance(windows[0], QQuickWindow):
        if fullscreen:
            windows[0].showFullScreen()
        app.aboutToQuit.connect(discovery.stop)
        app.aboutToQuit.connect(setup.stop)
    return engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--live", action="store_true")
    source.add_argument("--fixture", type=Path)
    default_cli = Path("/usr/bin/debian-move")
    if not default_cli.is_file():
        name = "debian-move.exe" if sys.platform == "win32" else "debian-move"
        default_cli = Path(__file__).resolve().parents[2] / "target" / "debug" / name
    parser.add_argument("--cli", type=Path, default=default_cli)
    parser.add_argument("--fullscreen", action="store_true")
    parser.add_argument("--installation-lab", action="store_true", help="Enable the tagged-VM installer handoff")
    args = parser.parse_args()
    app = QGuiApplication([sys.argv[0]])
    app.setApplicationName("Debian Move")
    app.setDesktopFileName("debian-move")
    discovery = Discovery(args.cli.resolve(), live=args.live, fixture=args.fixture)
    engine = load_window(app, discovery, args.fullscreen, args.installation_lab)
    return app.exec() if engine.rootObjects() else 1


if __name__ == "__main__":
    sys.exit(main())
