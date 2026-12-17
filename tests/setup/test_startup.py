"""Synthetic UEFI records only, without host firmware or block device access."""

import struct
import unittest
from unittest.mock import patch
from uuid import UUID

from installer.assessment import startup
from installer.assessment.windows import EvidenceError

ESP = "ce730bce-6af2-4237-9e97-109876543210"


def option(loader, *, optional=b"WINDOWS\0data", esp=ESP):
    name = (loader + "\0").encode("utf-16-le")
    path = (struct.pack("<BBHIQQ16sBB", 4, 1, 42, 1, 2048, 131072, UUID(esp).bytes_le, 2, 2)
            + struct.pack("<BBH", 4, 4, len(name) + 4) + name + b"\x7f\xff\x04\x00")
    return struct.pack("<IH", 1, len(path)) + "Loader\0".encode("utf-16-le") + path + optional


class BootTests(unittest.TestCase):
    def setUp(self):
        self.original = option(startup.WINDOWS)
        self.valid = {
            1: (startup.WINDOWS, self.original),
            2: (startup.DEBIAN, option(startup.DEBIAN, optional=b"")),
        }
        with patch.object(startup, "records", return_value=([1, 2], self.valid)):
            self.pin = startup.pin_windows(ESP)

    def test_require_the_whole_path_and_windows_options(self):
        self.assertEqual(startup.loader(self.original, ESP), startup.WINDOWS)
        self.assertEqual(startup.loader(option(startup.DEBIAN, optional=b""), ESP), startup.DEBIAN)
        for data in (b"", self.original[:60], b"\0" + self.original[1:], self.original[:6] + b"\0" * 100,
                     option(startup.WINDOWS, optional=b""), option(startup.WINDOWS + ".bak"),
                     option(startup.WINDOWS, esp="00000000-1111-2222-3333-444444444444")):
            self.assertIsNone(startup.loader(data, ESP))

    def test_prefer_original_and_preserve_unrelated_order(self):
        self.valid[3] = (startup.WINDOWS, option(startup.WINDOWS, optional=b"WINDOWS\0different"))
        self.assertEqual(startup.identify([3, 7, 1, 2, 6], self.valid, self.pin),
                         ("windows_first", [2, 3, 7, 1, 6]))
        self.assertEqual(startup.identify([7, 1, 2, 6], self.valid, self.pin)[0], "unknown")
        with patch.object(startup, "records", return_value=([3, 1, 2], self.valid)):
            with self.assertRaises(EvidenceError):
                startup.pin_windows(ESP)
        with self.assertRaises(EvidenceError):
            startup.identify([2, 3], self.valid, self.pin)

    def test_handles_only_unique_renumbering(self):
        self.valid[5] = self.valid[1]
        self.valid[6] = self.valid[1]
        self.assertEqual(startup.identify([2, 5], self.valid, self.pin)[0], "ready")
        with self.assertRaises(EvidenceError):
            startup.identify([5, 6, 2], self.valid, self.pin)

    def test_restore_writes_only_the_order_and_verifies_readback(self):
        before = ("windows_first", [1, 4, 2], [2, 1, 4])
        after = ("ready", [2, 1, 4], [2, 1, 4])
        with patch.object(startup, "inspect_menu", side_effect=[before, before, after]), \
                patch.object(startup, "run") as run:
            self.assertEqual(startup.restore_menu(), "ready")
            run.assert_called_once_with("/usr/bin/efibootmgr", "-o", "0002,0001,0004")
        with patch.object(startup, "inspect_menu", side_effect=[before, after]), \
                patch.object(startup, "run") as run:
            with self.assertRaises(EvidenceError):
                startup.restore_menu()
            run.assert_not_called()
        with patch.object(startup, "inspect_menu", return_value=before), patch.object(startup, "run"):
            with self.assertRaises(EvidenceError):
                startup.restore_menu()

    def test_malformed_boot_order_is_rejected(self):
        for raw in (b"", b"\1", b"\1\0\1\0", b"\0" * 514):
            with patch.object(startup, "variable", return_value=raw), self.assertRaises(EvidenceError):
                startup.boot_order()
