"""Native hive tests using the empty template bundled in the hivex source package."""

import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from apps import debian_move_apps as apps


def make_hive(template, destination, entries):
    import hivex

    hive = hivex.Hivex(str(template), write=True)
    for path, values in entries:
        node = hive.root()
        for part in path:
            child = hive.node_get_child(node, part)
            node = child or hive.node_add_child(node, part)
        for key, value in values.items():
            number = isinstance(value, int)
            data = value.to_bytes(4, "little") if number else (value + "\0").encode("utf-16le")
            hive.node_set_value(node, {"key": key, "t": 4 if number else 1, "value": data})
    hive.commit(str(destination))


@unittest.skipUnless(os.environ.get("MOVE_TEST_HIVE_TEMPLATE"), "requires a hivex empty template")
class NativeRegistryTest(unittest.TestCase):
    def test_reads_system_and_authorised_profile_hives_without_modifying_them(self):
        template = Path(os.environ["MOVE_TEST_HIVE_TEMPLATE"])
        with tempfile.TemporaryDirectory() as directory:
            system = Path(directory) / "SOFTWARE"
            user = Path(directory) / "NTUSER.DAT"
            make_hive(template, system, [
                ((*apps.UNINSTALL, "Example 7-Zip"), {
                    "DisplayName": "7-Zip 25.01 (x64 edition)", "DisplayVersion": "25.01",
                    "Publisher": "Example", "UninstallString": "irrelevant-test-secret",
                }),
                (("WOW6432Node", *apps.UNINSTALL, "Example VLC"), {
                    "DisplayName": "VLC media player",
                }),
                ((*apps.UNINSTALL, "Hidden"), {
                    "DisplayName": "Hidden helper", "SystemComponent": 1,
                }),
                ((*apps.UNINSTALL, "Update"), {
                    "DisplayName": "Synthetic security update", "ReleaseType": "Security Update",
                }),
            ])
            make_hive(template, user, [
                (("Software", *apps.UNINSTALL, "Example user app"), {"DisplayName": "Notepad++"}),
                (("Software", "Other key"), {"DisplayName": "Outside uninstall scope"}),
            ])
            before = [hashlib.sha256(path.read_bytes()).digest() for path in (system, user)]
            records = apps.inspect_hive(system, apps.WINDOWS_KEYS) + apps.inspect_hive(user, apps.USER_KEYS)
            plan = apps.build_plan(records, "windows_registry")
            self.assertEqual(plan["packages"], ["7zip", "geany", "vlc"])
            self.assertEqual({app["scope"] for app in plan["applications"]},
                             {"system", "system_32bit", "user"})
            self.assertNotIn("irrelevant-test-secret", str(plan))
            self.assertEqual(before, [hashlib.sha256(path.read_bytes()).digest() for path in (system, user)])
            invalid = Path(directory) / "invalid"
            invalid.write_bytes(b"bad hive")
            with patch("sys.unraisablehook") as unraisable:
                with self.assertRaises(apps.AppError):
                    apps.inspect_hive(invalid, apps.WINDOWS_KEYS)
                unraisable.assert_not_called()
