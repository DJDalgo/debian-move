"""Synthetic tests of installed file permissions and preflight, without real system paths."""
import importlib.util
import os
from pathlib import Path
import stat
import tempfile
import types
import unittest
from unittest.mock import patch

from installer.calamares.lab import payload


@unittest.skipUnless(os.name == "posix", "Linux file modes and installer tools")
class Update(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[2] / "tools/recover-installed.py"
        spec = importlib.util.spec_from_file_location("update", path)
        cls.updater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.updater)

    def test_explicit_permissions_and_atomic_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "new"
            source.write_bytes(b"fixture")
            target = Path(folder) / "system-file"
            target.symlink_to(source)
            old = os.umask(0o002)
            try:
                payload.install(source, target)
                self.assertFalse(target.is_symlink())
                self.assertEqual(target.read_bytes(), b"fixture")
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
                payload.install(source, target, 0o755)
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)
                payload.write_config(target, "example")
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
            finally:
                os.umask(old)

    def test_group_write_exception_limited_to_old_root_payload(self):
        path = self.updater.LIB / "Dashboard.qml"

        def verify(target=path, uid=0, gid=0, mode=0o664, links=1, replace=True):
            def metadata(p):
                if p != target:
                    return types.SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=0)
                return types.SimpleNamespace(st_mode=stat.S_IFREG | mode, st_uid=uid,
                                             st_gid=gid, st_nlink=links)

            with patch.object(Path, "lstat", metadata):
                return self.updater.trusted(target, replacing=replace)

        self.assertEqual(stat.S_IMODE(verify().st_mode), 0o664)
        self.assertEqual(stat.S_IMODE(verify(mode=0o644, replace=False).st_mode), 0o644)
        for args in ({"replace": False}, {"target": self.updater.REPORT}, {"uid": 1000},
                     {"gid": 1000}, {"mode": 0o666}, {"mode": 0o775}, {"links": 2}):
            with self.subTest(**args), self.assertRaises(RuntimeError):
                verify(**args)
