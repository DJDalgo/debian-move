"""Exercise the Qt screens against the compiled CLI without enumerating host disks."""

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
if os.name == "nt" and "SystemRoot" in os.environ:
    os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ["SystemRoot"]) / "Fonts"))

from PySide6.QtCore import QEvent, QLocale, QObject, Qt, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "installer" / "ui"))
from main import DIRECTORIES, GUIDES, Discovery, load_window, references


def wait_for(predicate, message):
    for _ in range(250):
        if predicate():
            return
        QTest.qWait(20)
    raise AssertionError(message)


def visible_item(parent, name):
    if parent.objectName() == name:
        return parent
    for child in parent.childItems():
        match = visible_item(child, name)
        if match is not None:
            return match
    return None


def exercise(app, cli, fixture=None, expect_success=True):
    discovery = Discovery(cli, fixture=fixture)
    engine = load_window(app, discovery)
    assert engine.rootObjects(), "The QML component did not load"
    window = engine.rootObjects()[0]
    setup = window.property("setup")
    assert setup.referenceUrl("winux", "7-Zip 25.01 (x64 edition)").endswith("/7-zip")
    assert setup.referenceUrl("basecamp", "Adobe Lightroom 14.0").endswith("/adobe-lightroom-lhvv")
    assert setup.referenceUrl("basecamp", "Notepad++ (64-bit x64)").endswith("/notepad-plus-plus")
    assert setup.referenceUrl("winux", "Steam companion") == DIRECTORIES["winux"]
    assert setup.referenceUrl("vendor", "Mullvad VPN") == ""
    for service, home in DIRECTORIES.items():
        assert setup.referenceUrl(service, "Unknown ?token=hidden") == home
    assert setup.appGuide("PowerShell 7-x64")["url"].startswith("https://learn.microsoft.com/")
    assert setup.appGuide("Tailscale 1.80.2")["url"] == "https://tailscale.com/download/linux"
    assert not setup.appGuide("Tailscale password")["url"]
    entries = ROOT / "apps/appbridge-links.tsv"
    for line in entries.read_text(encoding="utf-8").splitlines():
        site, slug, names, note = line.split("\t")
        for title in names.split("|"):
            assert setup.referenceUrl(site, title) == DIRECTORIES[site] + "/" + slug, (site, title)
            if note != "-":
                assert references(title)["advice"] == GUIDES[note][0]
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
        manual.setProperty("text", r"D:\Archive\Private")
        assert not add.property("enabled"), "Editing a path left an old choice active"
        manual.setProperty("text", r"D:\Archive\Photos")
        add.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        wait_for(lambda: not picker.property("visible"), "The custom folder picker did not close")
        editing = window.findChild(QObject, "setupAllowEditing")
        editing.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert editing.property("checked")
        mapping = window.findChild(QObject, "setupMapHome")
        assert mapping.property("visible") and not mapping.property("checked")
        mapping.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert mapping.property("checked")
        button.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        wait_for(lambda: heading.property("text") == "Choose apps for Debian",
                 "App selection did not load")
        alternative = visible_item(window.contentItem(), "setupAppgeany")
        assert alternative.property("text") == "Geany · Alternative to Notepad++"
        assert not alternative.property("checked")
        alternative.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert alternative.property("checked")
        search = window.findChild(QObject, "setupAppSearch")
        search.setProperty("text", "spotify")
        wait_for(lambda: visible_item(window.contentItem(), "setupAppgeany") is None,
                 "App search did not hide unrelated matches")
        spotify = visible_item(window.contentItem(), "setupAppflatpak:com.spotify.Client")
        assert spotify is not None and not spotify.property("checked")
        search.setProperty("text", "")
        wait_for(lambda: visible_item(window.contentItem(), "setupAppgeany") is not None,
                 "Clearing search did not restore the matches")
        assert visible_item(window.contentItem(), "setupAppgeany").property("checked")
        search.setProperty("text", "sample windows")
        pick = visible_item(window.contentItem(), "pickForSample Windows app")
        assert pick is not None
        pick.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        dialog = window.findChild(QObject, "libraryPicker")
        wait_for(lambda: dialog.property("opened"), "Missing replacement picker")
        window.findChild(QObject, "librarySearch").setProperty("text", "gimp")
        wait_for(lambda: visible_item(window.contentItem(), "libraryChoicegimp") is not None,
                 "No offline search results")
        result = visible_item(window.contentItem(), "libraryChoicegimp")
        result.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        wait_for(lambda: not dialog.property("visible"), "Replacement picker did not close")
        assert visible_item(window.contentItem(), "setupAppgimp").property("checked")
        window.findChild(QObject, "setupAppFilter").setProperty("currentIndex", 0)
        search.setProperty("text", "")
        window.findChild(QObject, "selectAllApps").forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        import_data = window.findChild(QObject, "setupImportAppData")
        assert import_data.property("visible") and import_data.property("checked")
        gaming = window.findChild(QObject, "setupMoveGaming")
        assert gaming.property("visible")
        gaming.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        assert gaming.property("checked")
        button.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        wait_for(lambda: heading.property("text") == "Review your setup plan",
                 "Review did not load")
        assert window.findChild(QObject, "setupPreviewStatus").property("visible")
        assert window.findChild(QObject, "setupReviewFolders").property("text") == "Windows folders · Read and write"
        plan = window.property("setup").property("sharingPlan")
        assert plan["mode"] == "move" and plan["access"] == "read_write" and plan["map_home"] is True
        assert plan["folders"] == [
            {"drive": "C:", "path": ["Users", "Sample", "Documents"]},
            {"drive": "D:", "path": ["Archive", "Photos"]},
        ]
    else:
        assert discovery.state == "error"
        assert window.findChild(QObject, "scanError").property("visible")
    window.close()
    # Drain deleted delegates before destroying their QML engine. The regular
    # application event loop processes these during shutdown.
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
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
