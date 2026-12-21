"""Exercise the installed account dashboard with synthetic status only."""

import argparse
import sys
from pathlib import Path

from smoke import QObject, QGuiApplication, QTest, Qt, QEvent, ROOT, qInstallMessageHandler, visible_item

sys.path.insert(0, str(ROOT))
from apps.dashboard import Dashboard, load_dashboard, snapshot


def example():
    return snapshot(
        {"packages": {"steam-installer": "checking", "7zip": "installed", "vlc": "installed",
                      "flatpak:com.spotify.Client": "installed", "geany": "installed", "firefox-esr": "waiting"},
         "labels": {"geany": {"sources": [{"kind": "alternative", "name": "Notepad++"}]}},
         "folders": True, "mapped": ["Documents"], "running": True, "attempts": 1},
        {"access": "read_write", "folders": {"Documents": {"state": "connected"},
         "Photos": {"state": "connected"}, "Music": {"state": "blocked", "message": "Drive is offline."}}},
        {"Edge bookmarks": "imported", "Steam library": "copied", "Firefox bookmark backups": "no_data"},
        {"status": "ready", "basic": False}, True,
    )


def exercise(app, directory=None):
    model = Dashboard(example())
    engine = load_dashboard(app, model)
    window = engine.rootObjects()[0]
    window.resize(1150, 790)
    heading = window.findChild(QObject, "dashboardHeading")
    assert window.findChild(QObject, "appProgress").property("text") == "4 of 6 apps installed"
    assert window.property("connected") == 2 and window.property("copied") == 2

    def capture(name):
        QTest.qWait(95)
        if directory is not None:
            assert window.grabWindow().save(str(directory / (name + ".png")))

    def visit(name):
        tile = visible_item(window.contentItem(), name)
        tile.forceActiveFocus()
        QTest.keyClick(window, Qt.Key.Key_Space)
        QTest.qWait(35)

    capture("overview")
    visit("appsTile")
    assert heading.property("text") == "Your apps"
    capture("appstatus")
    query = window.findChild(QObject, "dashboardSearch")
    query.setProperty("text", "notepad")
    items = window.property("results").toVariant()
    assert len(items) == 1 and items[0]["name"] == "Geany"
    assert not window.findChild(QObject, "retryApps").property("visible")
    updated = example()
    updated.update(running=False, startup="windows_first", detected=15,
                   manual=["Windows Helper"] + [f"Unmatched {i}" for i in range(8)])
    model._sample = updated
    model.refresh()
    assert window.findChild(QObject, "retryApps").property("visible")
    window.setProperty("section", 0)
    unmatched = window.findChild(QObject, "unmatchedNames")
    assert not unmatched.property("visible")
    assert window.findChild(QObject, "unmatchedToggle").property("text") == "No automatic match (9)"
    visit("unmatchedToggle")
    assert unmatched.property("visible")
    assert unmatched.property("text").splitlines() == updated["manual"][:8]
    visit("moreUnmatched")
    assert unmatched.property("text") == "Unmatched 7"
    visit("unmatchedToggle")
    assert not unmatched.property("visible")
    visit("foldersTile")
    assert heading.property("text") == "Windows files"
    assert window.findChild(QObject, "openDashboardFiles").property("visible")
    capture("connected")
    window.setProperty("section", 0)
    visit("dataTile")
    assert heading.property("text") == "Imported data"
    window.resize(800, 600)
    window.setProperty("dark", True)
    capture("imports")
    window.setProperty("section", 4)
    assert window.findChild(QObject, "restoreStartup").property("visible")
    fallback = window.findChild(QObject, "graphicsFallback")
    assert fallback.property("visible") and "nomodeset" in fallback.property("text")
    model._sample = dict(updated, basic=True)
    model.refresh()
    assert not fallback.property("visible")
    assert "try normal graphics" in window.findChild(QObject, "graphicsHelp").property("text")
    capture("startup")
    model._sample = snapshot({"packages": {"7zip": "failed"}, "await_network": True,
                             "errors": {"7zip": {"code": "configure", "stage": "audit", "exit": 0,
                                                "package": "fixture"}}, "folders": True},
                            {"checked": 125, "message": "[F02] Needs a check.",
                             "folders": {"Documents": {"state": "blocked", "message": "[F02] Needs a check."}}},
                            {}, {}, False)
    model.refresh()
    window.setProperty("section", 0)
    assert not window.findChild(QObject, "unmatchedToggle").property("visible")
    capture("recovery")
    assert window.findChild(QObject, "networkPrompt").property("visible")
    for mode, heading in (("online", "Internet connected"), ("portal", "Finish signing in to Wi-Fi"),
                          ("offline", "Connect to the internet"), ("limited", "Check your internet connection")):
        model._connectivity = mode
        model.actionChanged.emit()
        app.processEvents()
        assert window.findChild(QObject, "networkHeading").property("text") == heading
        guidance = window.findChild(QObject, "networkHelp").property("text")
        assert "do not need access to your Windows folders" in guidance
        assert "can connect now" not in guidance
    assert window.findChild(QObject, "finishPackages").property("visible")
    assert "fixture" in model.report["repairText"]
    assert model.report["shares"][0]["detail"] == ""
    assert not model.report["summary"]["complete"]
    assert window.findChild(QObject, "overviewFolderHelp").property("visible")
    model._sample = snapshot({"packages": {}, "folders": True, "verify_windows": True},
                             {"checked": 125, "message": "[F02] Needs a check.",
                              "folders": {str(n): {"state": "blocked"} for n in range(10)}}, {}, {}, False)
    model.refresh()
    window.setProperty("section", 2)
    capture("blocked")
    help_note = visible_item(window.contentItem(), "folderHelp")
    assert help_note.property("text").startswith("[F02]")
    assert 0 < help_note.mapToScene(help_note.boundingRect().center()).y() < window.height() - 50
    assert window.findChild(QObject, "diagnosticsButton")
    model._sample = snapshot({"packages": {}}, {}, {}, {}, False)
    model.refresh()
    assert not window.findChild(QObject, "restoreStartup").property("visible")
    window.close()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    del engine
    app.processEvents()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    app = QGuiApplication([])
    app.setQuitOnLastWindowClosed(False)
    messages = []
    previous = qInstallMessageHandler(lambda _kind, _context, message: messages.append(message))
    try:
        exercise(app, args.screenshots)
    finally:
        qInstallMessageHandler(previous)
        if messages:
            print("\n".join(messages), file=sys.stderr)
    assert not messages, "Unexpected Qt warnings"
    print("AppBridge overview, search, folder, import and startup states passed.")
