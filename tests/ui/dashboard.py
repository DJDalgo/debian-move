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
    updated.update(running=False, startup="windows_first")
    model._sample = updated
    model.refresh()
    assert window.findChild(QObject, "retryApps").property("visible")
    window.setProperty("section", 0)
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
    capture("startup")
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
