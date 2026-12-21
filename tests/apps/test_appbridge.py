import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from apps.appbridge import EvidenceError, bookmark_links, confirm_installed, migrate, selection, verify_selection
from apps.debian_move_apps import Application, inventory_rows


class AppBridgeTests(unittest.TestCase):
    def test_installed_apps_remain_visible_when_other_package_manager_fails(self):
        apt = "vlc"
        flatpak = "flatpak:com.microsoft.Edge"
        for working in (apt, flatpak):
            def query(group, root):
                if working in group:
                    return {working}
                raise EvidenceError("The package list is unavailable.")

            with self.subTest(working=working), patch("apps.appbridge.installed", side_effect=query) as check:
                self.assertEqual(confirm_installed({apt, flatpak}), {working})
                self.assertEqual([call.args[0] for call in check.call_args_list], [{apt}, {flatpak}])

    def setUp(self):
        self.note = {"appbridge": {
            "apps": [{"windows_name": "Microsoft Edge", "package": "flatpak:com.microsoft.Edge"}],
            "profile": ["Users", "Sample"], "data": True, "gaming": True,
        }}
        self.rows = inventory_rows([
            Application("Steam", None, None, "system"),
            Application("Microsoft Edge", None, None, "system"),
            Application("Microsoft Edge", None, None, "user"),
            Application("Unknown user app", None, None, "user"),
        ])

    def test_inventory_and_review(self):
        self.assertEqual(len(self.rows), 3)
        edge, steam, unknown = self.rows
        self.assertEqual((edge["windows_name"], edge["name"], edge["match"]),
                         ("Microsoft Edge", "Microsoft Edge", "native"))
        self.assertEqual(steam["match"], "native")
        self.assertIsNone(unknown["package"])
        report = {"apps": self.rows, "profiles": [{"path": ["Users", "Sample"]}]}
        verify_selection(self.note, report)
        with self.assertRaises(EvidenceError):
            verify_selection(self.note, dict(report, apps=self.rows[1:]))
        with self.assertRaises(EvidenceError):
            verify_selection(self.note, dict(report, apps=self.rows[:1]))
        self.note["appbridge"]["profile"] = ["Users", ".."]
        with self.assertRaises(EvidenceError):
            selection(self.note)

    def test_bookmarks_exclude_script_and_credential_urls(self):
        urls = [
            "javascript:alert(1)", "file:///tmp/test", "https://user:pass@example.org",
            "https://example.org?q=ok", "https://[broken",
        ]
        roots = [{"type": "folder", "children": [
            {"type": "url", "url": url, "name": "Example"} for url in urls
        ]}]
        self.assertEqual(list(bookmark_links(roots)), [("https://example.org?q=ok", "Example")])

    @unittest.skipUnless(sys.platform == "linux", "Descriptor-based filesystem checks require Linux")
    def test_migration_copies_selected_files_without_following_symlinks(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source, home = root / "source", root / "home"
            home.mkdir()
            edge = source / "Users/Sample/AppData/Local/Microsoft/Edge/User Data/Default/Bookmarks"
            chrome = source / "Users/Sample/AppData/Local/Google/Chrome/User Data/Default/Bookmarks"
            game = source / "Program Files (x86)/Steam/steamapps/common/Fixture/game.dat"
            save = source / "Program Files (x86)/Steam/userdata/2/5/remote/save.dat"
            for path, data in (
                (edge, '{"roots":{"bookmarks":{"type":"url","url":"https://example.org/?a&b","name":"<Test>"}}}'),
                (chrome, '{"roots":{"bookmarks":{"type":"url","url":"https://example.org","name":"Chrome"}}}'),
                (game, "game"), (save, "save"),
            ):
                path.parent.mkdir(parents=True)
                path.write_text(data, encoding="utf-8")
            (game.parent / "escape").symlink_to(root / "private.txt")
            (root / "private.txt").write_text("private", encoding="utf-8")
            (save.parents[2] / "config.vdf").write_text("excluded", encoding="utf-8")
            fd = os.open(source, os.O_RDONLY | os.O_DIRECTORY)
            try:
                with patch("apps.appbridge.MIN_FREE", 0):
                    result = migrate(fd, home, os.getuid(), os.getgid(), selection(self.note))
            finally:
                os.close(fd)
            self.assertEqual(result, {"Edge bookmarks": "imported", "Steam library": "imported",
                                      "Steam local saves": "imported", "My Games saves": "no_data"})
            data = home / "Windows AppBridge"
            saved = (data / "Edge bookmarks/Edge Default bookmarks.html").read_text()
            self.assertIn('HREF="https://example.org/?a&amp;b">&lt;Test&gt;', saved)
            self.assertFalse((data / "Edge bookmarks/Chrome Default bookmarks.html").exists())
            library = data / "Steam library/steamapps/common/Fixture"
            self.assertEqual((library / "game.dat").read_text(), "game")
            self.assertFalse((library / "escape").exists())
            self.assertEqual((data / "Steam local saves/2/5/remote/save.dat").read_text(), "save")
            self.assertFalse((data / "Steam local saves/2/config.vdf").exists())
            bookmarks = home / ".var/app/com.microsoft.Edge/config/microsoft-edge/Default/Bookmarks"
            self.assertIn("https://example.org/?a&b", bookmarks.read_text())
            self.assertEqual((home / ".steam/debian-installation/steamapps/common/Fixture/game.dat").read_text(),
                             "game")
            self.assertEqual((home / ".steam/debian-installation/userdata/2/5/remote/save.dat").read_text(), "save")
            self.assertEqual(game.read_text(), "game")

            # A second run cannot replace previous backups or an existing native profile.
            bookmarks.write_text("existing bookmarks")
            self.note["appbridge"]["apps"].append(
                {"windows_name": "Google Chrome 134.0", "package": "flatpak:com.google.Chrome"})
            fd = os.open(source, os.O_RDONLY | os.O_DIRECTORY)
            try:
                result = migrate(fd, home, os.getuid(), os.getgid(), selection(self.note))
            finally:
                os.close(fd)
            self.assertEqual(result["Edge bookmarks"], "preserved")
            self.assertEqual(result["Steam library"], "preserved")
            self.assertEqual(result["Chrome bookmarks"], "imported")
            self.assertEqual(bookmarks.read_text(), "existing bookmarks")
            chrome_target = home / ".var/app/com.google.Chrome/config/google-chrome/Default/Bookmarks"
            self.assertIn("Chrome", chrome_target.read_text())
            self.assertNotIn("?a&b", chrome_target.read_text())


if __name__ == "__main__":
    unittest.main()
