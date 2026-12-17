"""Synthetic profiles only. Linux tests exercise the real Rust CLI through directory FDs."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from apps import appbridge, data
from apps.debian_move_apps import recommendation_for

APPLICATIONS = (
    "OBS Studio", "Microsoft Visual Studio Code (User)", "Git version 2.46.0",
    "qBittorrent", "Obsidian", "Syncthing", "RetroArch", "Kodi", "mpv",
    "VLC media player", "Audacity", "HandBrake",
)


def choices():
    return [{"windows_name": name, "package": recommendation_for(name).package} for name in APPLICATIONS]


class DataPolicy(unittest.TestCase):
    def test_match_requires_a_known_source(self):
        for row in choices():
            with self.subTest(row["windows_name"]):
                self.assertTrue(appbridge.data_title(row))
                self.assertFalse(appbridge.data_title(dict(row, manual=True)))
                self.assertFalse(appbridge.data_title(dict(row, windows_name="Unreviewed app")))
        self.assertFalse(appbridge.data_title({"windows_name": "TIDAL", "package": "vlc"}))

    def test_paths_stay_under_the_selected_account(self):
        account = ("Users", "Sample")
        self.assertEqual(data.account_path("F:/Users/Sample/Documents/Test", "F:", account),
                         (*account, "Documents", "Test"))
        for raw in ("C:/Users/Sample/Notes", "F:/Users/Other/Notes", "F:Users/Sample/Notes",
                    "//server/Users/Sample/Vault", "F:/Users/Sample/.hidden", "F:/Users/Sample/AppData/apps",
                    "F:/Users/Sample/Notes/../Temp", r"F:\Users\Sample\Notes:secret", {}, 123):
            with self.subTest(value=raw):
                self.assertIsNone(data.account_path(raw, "F:", account))

    def test_xml_cannot_reference_external_files(self):
        for xml in ('<!DOCTYPE root [<!ENTITY x SYSTEM "file:///missing">]><settings>&x;</settings>',
                    "<settings>\0</settings>", "<broken>"):
            with self.assertRaises(data.EvidenceError):
                data.kodi(xml)

    def test_individual_converters_discard_secrets(self):
        cases = (
            ("mpv", "volume=70\nscript=SECRET\ninput-conf=SECRET", "volume=70"),
            ("git", "[user]\nname=Test\n[credential]\nhelper=SECRET", "Test"),
            ("code", '{"editor.fontSize":16,"terminal.integrated.env.linux":{"key":"SECRET"},}', "16"),
            ("vlc", "[core]\nrepeat=1\nhttp-password=SECRET", "repeat=1"),
            ("qbittorrent", "[BitTorrent]\nSession\\MaxConnections=50\nWebUI\\Password=SECRET", "50"),
            ("audacity", "[GUI]\nTheme=dark\nRecent=SECRET", "dark"),
            ("kodi", '<settings><setting id="locale.audiolanguage">English</setting>'
                     '<setting id="services.webserverpassword">SECRET</setting></settings>', "English"),
        )
        for name, text, sample in cases:
            with self.subTest(name):
                result = data.convert(name, text)
                self.assertIn(sample, result)
                self.assertNotIn("SECRET", result)


def profile_files():
    return {
        ".gitconfig": "[user]\nname = Developer\nemail = user@example.test\n[credential]\nhelper=SECRET",
        "AppData/Roaming/Code/User/settings.json": '{//prefs\n"editor.tabSize": 3,"git.path":"SECRET",}',
        "AppData/Roaming/qBittorrent/qBittorrent.ini":
            "[BitTorrent]\nSession\\MaxActiveTorrents=19\n[Preferences]\nWebUI\\Password=SECRET",
        "AppData/Roaming/mpv/mpv.conf": "volume=74\nscript=SECRET\n",
        "AppData/Roaming/vlc/vlcrc": "[core]\nrepeat=1\nhttp-password=SECRET",
        "Music/list.m3u8": "#EXTM3U\nF:\\Users\\Sample\\Music\\Music.flac\n"
                          "https://example.test/SECRET\n../SECRET.mp3\nArtist/Album/song.ogg",
        "AppData/Roaming/audacity/audacity.cfg": "[GUI]\nTheme=dark\nLastFile=SECRET",
        "Documents/Audacity/Project.aup3": "audio",
        "AppData/Roaming/Kodi/userdata/guisettings.xml":
            '<settings><setting id="locale.audiolanguage">English</setting>'
            '<setting id="services.webserverpassword">SECRET</setting></settings>',
        "AppData/Roaming/HandBrake/presets.json": json.dumps({
            "VersionMajor": 56, "VersionMinor": 0, "VersionMicro": 0,
            "PresetList": [{"PresetName": "Walkthrough", "Type": 1, "VideoEncoder": "x264",
                            "PictureWidth": 1280, "VideoOptionExtra": "SECRET"}],
        }),
        "AppData/Roaming/obs-studio/basic/scenes/Screen.json": json.dumps({
            "name": "Screen",
            "sources": [{"id": "browser_source", "name": "Web", "settings": {"url": "SECRET"}},
                        {"id": "scene", "name": "Scene", "settings": {
                            "items": [{"name": "Web", "pos": {"x": 40, "y": 2}}]}}],
        }),
        "AppData/Roaming/obs-studio/basic/profiles/Live/basic.ini": "[Video]\nBaseCX=1920\nKey=SECRET",
        "AppData/Roaming/obs-studio/basic/profiles/Live/service.json": "SECRET",
        "AppData/Local/Syncthing/config.xml": '<configuration><folder label="Documents" id="SECRET"/>'
                                              '<gui><apikey>SECRET</apikey></gui></configuration>',
        "AppData/Roaming/RetroArch/saves/Core/game.srm": "save",
        "AppData/Roaming/RetroArch/saves/game.nes": "SECRET",
        "AppData/Roaming/RetroArch/states/game.state1": "state",
        "AppData/Roaming/obsidian/obsidian.json": json.dumps({"vaults": {
            "one": {"path": "F:/Users/Sample/Documents/Notes"},
            "two": {"path": "F:/Users/Other/Private"},
            "three": {"path": "F:/Users/Sample/AppData/Secrets"},
        }}),
        "Documents/Notes/Folder/Résumé.md": "note",
        "Documents/Notes/Attachment.png": "sample",
        "Documents/Notes/.obsidian/plugins/key.md": "SECRET",
        "Documents/Notes/plugin.js": "SECRET",
        "AppData/Secrets/.obsidian/test.md": "SECRET",
    }


@unittest.skipUnless(sys.platform == "linux", "The copy engine uses Linux directory descriptors")
class CopyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.windows = base / "volume"
        self.profile = self.windows / "Users/Sample"
        self.home = base / "new"
        self.home.mkdir()
        for name, content in profile_files().items():
            file = self.profile / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
        self.value = {"apps": choices(), "profile": ["Users", "Sample"], "data": True, "gaming": False}

    def migrate(self):
        fd = os.open(self.windows, os.O_DIRECTORY | os.O_RDONLY)
        try:
            with patch("apps.data.system_drive", return_value="F:"), patch("apps.appbridge.MIN_FREE", 0):
                return appbridge.migrate(fd, self.home, os.getuid(), os.getgid(), self.value,
                                         installed_home=Path("/home/test"))
        finally:
            os.close(fd)

    def test_twelve_apps_preserve_layout_without_receiving_secrets(self):
        self.assertEqual(self.migrate(), {
            "VS Code editor preferences": "imported", "Git name and email": "imported",
            "qBittorrent queue and speed limits": "imported", "mpv playback preferences": "imported",
            "VLC playback preferences": "imported", "VLC music playlists": "copied",
            "Audacity preferences": "imported", "Audacity projects": "copied",
            "HandBrake custom presets": "imported", "Kodi playback preferences": "imported",
            "OBS scene layouts": "imported", "OBS video profiles": "imported",
            "Syncthing folder list": "copied", "Obsidian vaults": "imported",
            "RetroArch saves": "imported", "RetroArch states": "imported",
        })
        for path in self.home.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"SECRET", path.read_bytes(), path.name)
        self.assertIn("Developer", (self.home / ".gitconfig").read_text())
        self.assertEqual((self.home / ".config/retroarch/saves/Core/game.srm").read_text(), "save")
        profile = self.home / ".var/app/md.obsidian.Obsidian/config/obsidian/obsidian.json"
        vaults = json.loads(profile.read_text())["vaults"]
        self.assertEqual([v["path"] for v in vaults.values()], ["/home/test/Windows AppBridge/Obsidian vaults/Notes"])
        backup = self.home / "Windows AppBridge"
        self.assertEqual((backup / "Obsidian vaults/Notes/Folder/Résumé.md").read_text(), "note")
        self.assertIn("../../Music/Music.flac", (backup / "VLC music playlists/Playlist 1.m3u8").read_text())
        self.assertIn("Documents", (backup / "Syncthing folder list/Folders.txt").read_text())
        self.assertEqual(set(self.migrate().values()), {"preserved"})

    def test_bad_file_does_not_break_other_imports_or_overwrite_a_profile(self):
        (self.home / ".gitconfig").write_text("mine")
        (self.profile / "AppData/Roaming/Code/User/settings.json").write_text("{")
        (self.profile / "AppData/Roaming/mpv/mpv.conf").unlink()
        (self.profile / "AppData/Roaming/mpv/mpv.conf").symlink_to(self.profile / ".gitconfig")
        (self.home / ".kodi").symlink_to(self.profile)
        status = self.migrate()
        self.assertEqual(status["Git name and email"], "copied")
        self.assertEqual((self.home / ".gitconfig").read_text(), "mine")
        self.assertEqual(status["VS Code editor preferences"], "copy_failed")
        self.assertEqual(status["mpv playback preferences"], "copy_failed")
        self.assertEqual(status["Kodi playback preferences"], "copied")
        self.assertFalse((self.profile / "userdata").exists())
        self.assertEqual(status["VLC playback preferences"], "imported")

    def test_declined_import_does_no_work(self):
        self.value["data"] = False
        self.assertEqual(self.migrate(), {})
        self.assertEqual(list(self.home.iterdir()), [])
