"""Exercise the Qt screens against the compiled CLI without enumerating host disks."""

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
if os.name == "nt" and "SystemRoot" in os.environ:
    os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ["SystemRoot"]) / "Fonts"))

from PySide6.QtCore import QLocale, QObject, Qt, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "installer" / "ui"))
from main import Discovery, load_window


def wait_for(predicate, message):
    for _ in range(250):
        if predicate():
            return
        QTest.qWait(20)
    raise AssertionError(message)


def exercise(app, cli, fixture=None, expect_success=True):
    discovery = Discovery(cli, fixture=fixture)
    engine = load_window(app, discovery)
    assert engine.rootObjects(), "The QML component did not load"
    window = engine.rootObjects()[0]
    button = window.findChild(QObject, "primaryButton")
    assert button.property("text") == "Get started"
    button.forceActiveFocus()
    QTest.keyClick(window, Qt.Key.Key_Space)
    wait_for(lambda: discovery.state in ("complete", "error"), "Scan did not finish")
    assert window.property("showDiscovery")
    assert button.property("text") == "Scan again"
    if expect_success:
        assert discovery.state == "complete"
        assert discovery.report["source"] == "fixture"
        assert discovery.report["findings"][0]["code"] == "ntfs_candidate"
        summary = window.findChild(QObject, "firmwareSummary")
        assert "UEFI observed" in summary.property("text")
        assert "256.0 GiB" in summary.property("text")
        prepare = window.findChild(QObject, "planSetupButton")
        prepare.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        heading = window.findChild(QObject, "setupHeading")
        wait_for(lambda: heading.property("text") == "Give Debian its own space",
                 "Setup plan did not load")
        move_mode = window.findChild(QObject, "setupMoveMode")
        move_mode.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert move_mode.property("checked")
        capacity = window.findChild(QObject, "debianCapacity")
        capacity.setProperty("value", 48)
        button.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        wait_for(lambda: heading.property("text") == "Choose your Windows folders",
                 "Folder selection did not load")
        folder = window.contentItem().childItems()
        # Repeater delegates live in the visual tree rather than the QObject chain.
        while folder and folder[0].objectName() != "setupFolderDocuments":
            folder.extend(folder.pop(0).childItems())
        assert folder, "The Documents choice was missing"
        folder[0].forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert folder[0].property("checked")
        for name in ("setupAdvancedFolders", "setupBrowseFolders"):
            action = window.findChild(QObject, name)
            action.forceActiveFocus()
            QTest.keyClick(window, Qt.Key.Key_Space)
        picker = window.findChild(QObject, "windowsFolderPicker")
        wait_for(lambda: picker.property("opened"), "The Advanced folder picker did not open")
        drive = window.findChild(QObject, "folderDriveChoice")
        drive.setProperty("currentIndex", 1)
        manual = window.findChild(QObject, "folderPathEntry")
        manual.setProperty("text", r"D:\Archive\Photos")
        manual.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Return)
        add = window.findChild(QObject, "includeWindowsFolder")
        wait_for(lambda: add.property("enabled"), "The custom folder was not accepted")
        add.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        wait_for(lambda: not picker.property("visible"), "The custom folder picker did not close")
        editing = window.findChild(QObject, "setupAllowEditing")
        editing.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert editing.property("checked")
        button.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        wait_for(lambda: heading.property("text") == "Choose apps for Debian",
                 "App selection did not load")
        button.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        wait_for(lambda: heading.property("text") == "Review your setup plan",
                 "Review did not load")
        assert window.findChild(QObject, "setupPreviewStatus").property("visible")
        assert window.findChild(QObject, "setupReviewFolders").property("text") == "Windows folders · Read and write"
        plan = window.property("setup").property("sharingPlan")
        assert plan["mode"] == "move" and plan["access"] == "read_write"
        assert plan["folders"] == [
            {"drive": "C:", "path": ["Users", "Sample", "Documents"]},
            {"drive": "D:", "path": ["Archive", "Photos"]},
        ]
    else:
        assert discovery.state == "error"
        assert window.findChild(QObject, "scanError").property("visible")
    window.close()
    del engine
    app.processEvents()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True, type=Path)
    args = parser.parse_args()
    app = QGuiApplication([])
    QLocale.setDefault(QLocale.c())
    app.setQuitOnLastWindowClosed(False)
    messages = []
    previous = qInstallMessageHandler(lambda _kind, _context, message: messages.append(message))
    try:
        exercise(app, args.cli.resolve())
        exercise(app, args.cli.resolve(), ROOT / "tests" / "fixtures" / "missing.json", False)
    except Exception:
        print("\n".join(messages), file=sys.stderr)
        raise
    finally:
        qInstallMessageHandler(previous)
    assert not messages, "\n".join(messages)
    print("Qt discovery, keyboard navigation, setup planning and error states passed.")


if __name__ == "__main__":
    main()
