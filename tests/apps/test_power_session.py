import stat
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from apps import maintenance, power_session as power


class SessionTests(unittest.TestCase):
    held = ("shutdown", "APT", "installation", "block", 0, 1441)
    group = "0::/system.slice/debian-move-appbridge.service\n"

    def test_only_the_system_worker_can_explain_a_package_delay(self):
        for field, value in ((0, "sleep"), (1, "some-app"), (3, "delay"), (4, 1000), (5, -1)):
            changed = list(self.held)
            changed[field] = value
            self.assertFalse(power.appbridge_block([changed]))
        with patch.object(power.Path, "read_text", return_value=self.group):
            self.assertTrue(power.appbridge_block([self.held]))
        with patch.object(power.Path, "read_text", return_value="0::/user.slice/other.service\n"):
            self.assertFalse(power.appbridge_block([self.held]))
        with patch.object(power.Path, "read_text", side_effect=FileNotFoundError):
            self.assertFalse(power.appbridge_block([self.held]))

    def test_only_matching_failed_power_actions_offer_manual_retry(self):
        with patch.object(power.Path, "read_text", return_value=self.group):
            for signal, method in (("ConfirmedReboot", "Reboot"), ("ConfirmedShutdown", "Shutdown")):
                attempt = power.Attempt()
                self.assertIsNone(attempt.resumed())
                attempt.confirmed(signal, [])
                self.assertIsNone(attempt.resumed())
                attempt.confirmed(signal, [self.held])
                self.assertEqual(attempt.resumed()[0], method)
                self.assertIsNone(attempt.resumed())
                attempt.confirmed("ConfirmedLogout", [self.held])
                self.assertIsNone(attempt.resumed())
                with patch.object(power.time, "monotonic", side_effect=(1, 21)):
                    attempt.confirmed(signal, [self.held])
                    self.assertIsNone(attempt.resumed())

    def test_a_stale_or_unsafe_request_cannot_hold_up_the_queue(self):
        info = SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_uid=1000, st_size=0, st_nlink=1,
                               st_mtime_ns=10_000_000_000)
        with patch.object(maintenance.time, "time_ns", return_value=11_000_000_000), \
                patch.object(maintenance.Path, "lstat", return_value=info):
            self.assertTrue(maintenance.desktop_pause(1000))
            for uid in (0, None, "1000", 1001, True):
                self.assertFalse(maintenance.desktop_pause(uid))
            for key, value in (("st_size", 2), ("st_nlink", 2), ("st_mode", stat.S_IFREG | 0o664),
                               ("st_mode", stat.S_IFLNK | 0o600), ("st_mtime_ns", 1),
                               ("st_mtime_ns", 12_000_000_000)):
                with patch.object(info, key, value):
                    self.assertFalse(maintenance.desktop_pause(1000))
