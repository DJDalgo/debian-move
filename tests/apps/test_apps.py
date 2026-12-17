import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from apps import debian_move_apps as apps


class AppPlanTest(unittest.TestCase):
    def test_distinguishes_native_matches_alternatives_and_unknown_apps(self):
        cases = (
            ("7-Zip 25.01 (x64 edition)", "7zip", "native"),
            ("Microsoft Office Professional Plus 2021", "libreoffice", "alternative"),
            ("Notepad++ (64-bit x64)", "geany", "alternative"),
        )
        for name, package, match in cases:
            with self.subTest(name=name):
                option = apps.recommendation_for(name)
                self.assertEqual((option.package, option.match), (package, match))
        self.assertIsNone(apps.recommendation_for("Unrecognised VLC companion"))
        self.assertIsNone(apps.recommendation_for("--allow-unauthenticated"))
        self.assertEqual(apps.clean_text("A\u202e B\x1b"), "A B")

    def test_deduplicates_package_actions_but_preserves_application_inventory(self):
        applications = [
            apps.Application("Google Chrome Beta", "1", "Publisher", "system"),
            apps.Application("Microsoft Edge Beta", "2", "Publisher", "system"),
            apps.Application("Unmapped App", None, None, "user"),
        ]
        plan = apps.build_plan([*applications, applications[0]], "windows_registry")
        self.assertEqual(plan["packages"], ["chromium"])
        self.assertEqual(len(plan["applications"]), 3)
        self.assertIsNone(plan["applications"][2]["recommendation"])

    def test_load_packages_rejects_untrusted_actions_and_fixture_apply(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.json"
            plan = {"schema_version": 1, "source": "fixture", "packages": ["7zip", "geany"]}
            path.write_text(json.dumps(plan), encoding="utf-8")
            self.assertEqual(apps.load_packages(path, ["geany"], False), ["geany"])
            with self.assertRaises(apps.AppError):
                apps.load_packages(path, [], True)
            with self.assertRaises(apps.AppError):
                apps.load_packages(path, ["vlc"], False)
            for name in ("--allow-unauthenticated", "custom.deb", "vlc=3"):
                plan["packages"] = [name]
                path.write_text(json.dumps(plan), encoding="utf-8")
                with self.assertRaises(apps.AppError):
                    apps.load_packages(path, [], False)

    def test_apt_simulates_by_default_and_limits_the_apply_command(self):
        release = {"ID": "debian", "VERSION_CODENAME": "trixie"}
        with (
            patch.object(apps.sys, "platform", "linux"),
            patch.object(apps.os, "geteuid", return_value=1000, create=True),
            patch.object(apps.platform, "freedesktop_os_release", return_value=release),
            patch.object(apps.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run,
        ):
            self.assertEqual(apps.run_apt(["7zip"], False), 0)
            run.assert_called_once_with([
                "/usr/bin/apt-get", "--no-remove", "--no-install-recommends", "--simulate",
                "install", "--", "7zip",
            ], check=False)
            run.reset_mock()
            self.assertEqual(apps.run_apt(["7zip"], True), 0)
            run.assert_called_once_with([
                "/usr/bin/sudo", "/usr/bin/apt-get", "--no-remove", "--no-install-recommends",
                "--assume-yes", "install", "--", "7zip",
            ], check=False)

    def test_cli_defaults_to_synthetic_inventory(self):
        executable = Path(apps.__file__)
        result = subprocess.run(
            [sys.executable, str(executable), "scan", "--json"],
            check=True,
            capture_output=True,
            text=True,
        )
        report = json.loads(result.stdout)
        self.assertEqual(report["source"], "fixture")
        self.assertEqual(report["packages"], ["7zip", "geany"])
