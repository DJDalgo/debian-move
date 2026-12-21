"""Synthetic tool output and plans only. Never run discovery against the host."""

import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from installer.assessment.live import check_size, checked_resize_device
from installer.assessment.ntfs import NTFS_RESIZE, ResizeRefused, simulate_resize

CURRENT = 1950859264 * 512
REQUEST = CURRENT - 100 * 2**30
DEVICE = "/dev/nvme0n1p3"
OUTPUT = (f"Current volume size: {CURRENT - 3584} bytes\nCurrent device size: {CURRENT} bytes (999 MB)\n"
          f"Cluster size       : 4096 bytes\nNew volume size    : {REQUEST - 3584} bytes\n"
          "The read-only test run ended successfully.\n").encode()


def proposal(size):
    return {"source": "live", "blocker": None, "plan": {
        "capacity_gib": size, "preserve": {"uuid": "disk", "sector_bytes": 512},
        "windows_shrink": {"partition_uuid": "part", "original_sectors": CURRENT // 512,
                           "new_sectors": (CURRENT - size * 2**30) // 512},
    }}


class ResizeChecks(unittest.TestCase):
    evidence = {"ntfs_resize": {"disk_uuid": "disk", "partition_uuid": "part", "device_bytes": CURRENT}}

    def test_windows_health_reasons_are_distinct_and_fail_closed(self):
        uuid = "00000000-0000-0000-0000-000000000003"
        for status, code in ((2, "R15"), (3, "R02"), (4, "R12"), (5, "R13"), (6, "R14"), (-1, "R15")):
            with self.subTest(status=status), patch("installer.assessment.live.Path.resolve", return_value=DEVICE), \
                    patch("installer.assessment.live.subprocess.run", return_value=SimpleNamespace(returncode=status)), \
                    self.assertRaisesRegex(ResizeRefused, code):
                checked_resize_device(uuid, {uuid: DEVICE})

    def test_exact_100_gib_is_read_only_on_a_decimal_terabyte_drive(self):
        for sector in (512, 4096):
            size = REQUEST - 4096 + sector
            output = OUTPUT.replace(str(REQUEST - 3584).encode(), str(size).encode())
            with patch("installer.assessment.ntfs.subprocess.run",
                       return_value=SimpleNamespace(returncode=0, stdout=output)) as run:
                self.assertEqual(simulate_resize(DEVICE, CURRENT, REQUEST, sector), size)
            self.assertEqual(run.call_args.args[0],
                             [NTFS_RESIZE, "--no-action", "--size", str(REQUEST), "--no-progress-bar", DEVICE])
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_a_zero_exit_code_is_not_sufficient(self):
        for sample in (b"", OUTPUT[:125], OUTPUT * 2, OUTPUT + b"unexpected",
                       OUTPUT.replace(str(CURRENT).encode(), b"1024"),
                       OUTPUT.replace(str(REQUEST - 3584).encode(), str(REQUEST + 512).encode()),
                       OUTPUT.replace(b"4096 bytes\nNew", b"7777 bytes\nNew")):
            with self.subTest(sample=sample), patch(
                "installer.assessment.ntfs.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=sample)
            ), self.assertRaisesRegex(ResizeRefused, "R09"):
                simulate_resize(DEVICE, CURRENT, REQUEST, 512)

    def test_private_diagnostics_are_replaced_with_actionable_reasons(self):
        for text, code in ((b"is mounted", "R01"), (b"Volume is scheduled for check", "R02"),
                           (b"bad sectors", "R03"), (b"New size can't be less", "R04"),
                           (b"The fragmentation type", "R05"), (b"Cannot allocate memory", "R06"),
                           (b"ERROR(2): Failed to check mount state: No such file or directory", "R11"),
                           (b"ERROR(6): Opening as NTFS failed: No such device or address", "R11"),
                           (b"Cluster allocation failed for 32:2024", "R05"), (b"Windows is hibernated", "R12"),
                           (b"unknown error", "R10"), (b"bad sectors and fragmentation type", "R03")):
            result = SimpleNamespace(returncode=1, stdout=b"ERROR: private-file-name " + text)
            with self.subTest(code=code), patch("installer.assessment.ntfs.subprocess.run", return_value=result), \
                    self.assertRaisesRegex(ResizeRefused, code) as refusal:
                simulate_resize(DEVICE, CURRENT, REQUEST, 512)
            self.assertNotIn("private-file-name", str(refusal.exception))
            self.assertNotIn(DEVICE, str(refusal.exception))

    def test_timeout_and_unavailable_tool_do_not_trigger_writes(self):
        for error, code in ((subprocess.TimeoutExpired("probe", 1), "R07"), (FileNotFoundError(), "R08")):
            with patch("installer.assessment.ntfs.subprocess.run", side_effect=error) as run, \
                    self.assertRaisesRegex(ResizeRefused, code):
                simulate_resize(DEVICE, CURRENT, REQUEST, 512)
            run.assert_called_once()

    def test_size_refusal_offers_a_separately_verified_choice(self):
        with patch("installer.assessment.live.command_json", side_effect=[proposal(100), proposal(75)]), \
                patch("installer.assessment.live.checked_resize_device", return_value=DEVICE) as device, \
                patch("installer.assessment.live.simulate_resize", side_effect=[ResizeRefused("R05"), 1]) as check:
            report = check_size("move", self.evidence, {}, 100)
        self.assertIn("R05", report["problem"])
        self.assertIsNone(report["proposal"])
        self.assertEqual(report["alternative_gib"], 75)
        self.assertEqual(device.call_count, 2)
        self.assertEqual([x.args[2] for x in check.call_args_list], [REQUEST, CURRENT - 75 * 2**30])

    def test_no_retry_for_unhealthy_volume_or_unverified_alternative(self):
        for errors in ([ResizeRefused("R02")], [ResizeRefused("R05"), ResizeRefused("R03")]):
            with patch("installer.assessment.live.command_json", side_effect=[proposal(100), proposal(75)]), \
                    patch("installer.assessment.live.checked_resize_device", return_value=DEVICE), \
                    patch("installer.assessment.live.simulate_resize", side_effect=errors) as check, \
                    self.assertRaisesRegex(ResizeRefused, errors[-1].code):
                check_size("move", self.evidence, {}, 100)
            self.assertEqual(check.call_count, len(errors))

    def test_only_integer_capacity_can_cross_the_helper_boundary(self):
        with patch("installer.assessment.live.command_json") as planner:
            for requested in (0, 31, 2**31, True, 100.0, "100", {"device": DEVICE}):
                with self.assertRaises(ResizeRefused):
                    check_size("move", self.evidence, {}, requested)
            planner.assert_not_called()

    def test_drive_change_aborts_the_simulation(self):
        plan = proposal(100)
        plan["plan"]["preserve"]["uuid"] = "different"
        with patch("installer.assessment.live.command_json", return_value=plan), \
                patch("installer.assessment.live.checked_resize_device") as device, \
                self.assertRaisesRegex(ResizeRefused, "R11"):
            check_size("move", self.evidence, {}, 100)
        device.assert_not_called()
