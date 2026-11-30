#!/usr/bin/python3
"""Launch the Debian Move preview or the explicitly enabled installer lab."""

import argparse
import json
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Property, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow  # Registers Qt Quick types with PySide.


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
        self._assessment = JsonTask(self._valid_assessment, timeout=90000, parent=self)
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

    @Property(str, notify=installationChanged)
    def installationState(self):
        return self._installer.state

    @Slot(bool)
    def install(self, backup_acknowledged):
        if (not self._installation_lab or not backup_acknowledged or self.state != "complete"
                or not self.proposal.get("plan") or self.proposal["plan"].get("windows_shrink")):
            return
        share = self._sharing_plan if self._sharing_plan.get("folders") else None
        approval = {"proposal": self.proposal, "share": share, "backup_acknowledged": True}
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

    @Slot()
    def prepare(self):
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
                {"windows_name": "VLC media player", "name": "VLC", "package": "vlc", "match": "native"},
                {"windows_name": "Notepad++", "name": "Geany", "package": "geany", "match": "alternative"},
            ]
            self.propose(0)
        else:
            self._assessment.start(
                "/usr/bin/pkexec", ["/usr/lib/debian-move/debian-move-assessment"]
            )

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
    discovery = Discovery(args.cli.resolve(), live=args.live, fixture=args.fixture)
    engine = load_window(app, discovery, args.fullscreen, args.installation_lab)
    return app.exec() if engine.rootObjects() else 1


if __name__ == "__main__":
    sys.exit(main())
