import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from installer.assessment import runtime
from installer.assessment.windows import EvidenceError
from installer.calamares.lab.target import InstallDisk
from installer.calamares.lab import queue


class HardwareTargetTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "linux", "Requires Linux home-folder links")
    def test_map_home_preserves_existing_data_and_uses_the_shared_name(self):
        config = {
            "profile": ["Users", "Sample"],
            "system": {"partition_uuid": "windows"},
            "volumes": [
                {"letter": "D:", "partition_uuid": "other", "folders": [["Archive", "Documents"]]},
                {"letter": "C:", "partition_uuid": "windows", "folders": [
                    ["Users", "Sample", "Documents"], ["Users", "Sample", "Music"], ["Projects"],
                ]},
            ],
        }
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            (home / "Documents").mkdir()
            (home / "Music").mkdir()
            local = home / "Music/debian-song.txt"
            local.write_text("keep")
            queue.map_home_folders(home, config, os.getuid(), os.getgid())
            self.assertEqual((home / "Documents").readlink(), queue.DESTINATION / "Documents (C 2)")
            self.assertEqual(local.read_text(), "keep")
            self.assertFalse((home / "Projects").is_symlink())

    def test_restart_requires_completed_unmount(self):
        root = "/tmp/calamares-root-example"
        with patch.object(queue, "run", return_value=f"{root}/boot/efi\n".encode()) as run:
            with self.assertRaisesRegex(EvidenceError, "unmounting"):
                queue.schedule_restart(root)
            self.assertEqual(run.call_count, 1)
        with patch.object(queue, "run", side_effect=[b"/run/live/medium\n", b""]) as run:
            queue.schedule_restart(root)
            self.assertEqual(run.call_args.args[0][-2:], ["/usr/bin/systemctl", "reboot"])

    def test_selects_an_internal_nvme_namespace_and_checks_device_generation(self):
        preserve = {"name": "nvme1n1", "total_sectors": 4096, "sector_bytes": 512}
        disk = {"path": str(Path("/dev") / preserve["name"]), "type": "disk",
                "size": 2097152, "ro": False, "rm": False, "log-sec": 512,
                "tran": "nvme", "mountpoints": [None]}
        kernel = Path("/sys/devices/pci0000:00/nvme/nvme1/nvme1n1")
        read = Mock(return_value=json.dumps({"blockdevices": [disk]}).encode())
        with (
            patch.object(Path, "resolve", return_value=kernel),
            patch.object(Path, "lstat", return_value=SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=258)),
            patch.object(Path, "iterdir", return_value=()),
            patch.object(Path, "read_text", return_value="23\n") as sequence,
        ):
            target = InstallDisk.identify(preserve, read)
            target.check_identity()
            sequence.return_value = "24\n"
            with self.assertRaisesRegex(EvidenceError, "drive changed"):
                target.check_identity()
            for change in ({"rm": True}, {"tran": "usb"}, {"mountpoints": ["/mnt"]}):
                read.return_value = json.dumps({"blockdevices": [dict(disk, **change)]}).encode()
                with self.assertRaises(EvidenceError):
                    InstallDisk.identify(preserve, read)

    def test_rejects_an_unverified_device_name_before_any_command(self):
        probe = Mock()
        for name in ("../../nvme0n1", "nvme0n1p1", "sda1", "vda"):
            with self.subTest(name=name), self.assertRaises(EvidenceError):
                InstallDisk.identify({"name": name}, probe)
        probe.assert_not_called()

    def test_failed_ntfs_check_blocks_read_only_and_writable_sharing(self):
        disk = Path("/dev/sda3")
        account = SimpleNamespace(pw_uid=1000, pw_gid=1000)
        config = {"schema_version": 2, "system": {}, "volumes": []}
        for mode in ("read_write", "read_only"):
            with (
                self.subTest(mode=mode),
                ExitStack() as stack,
                patch.object(runtime, "verified_volume", return_value=disk),
                patch.object(runtime, "verify_share_access", side_effect=EvidenceError("Unclean journal")),
                patch.object(runtime, "mounted_volume") as mount,
                self.assertRaisesRegex(EvidenceError, "Unclean journal"),
            ):
                runtime.active_shares(stack, dict(config, access=mode), account)
            mount.assert_not_called()
