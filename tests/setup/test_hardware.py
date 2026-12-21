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
from installer.calamares.lab import gpt, queue


class HardwareTargetTest(unittest.TestCase):
    def test_installed_and_live_graphics_use_the_same_uefi_modes(self):
        display = Path(__file__).resolve().parents[2] / "iso/scripts/grub-display.cfg"
        live = display.read_text(encoding="utf-8")
        defaults = dict(line.split("=", 1) for line in queue.GRUB_DEFAULTS.splitlines())
        self.assertIn("loadfont /boot/grub/unicode.pf2", live)
        self.assertEqual(defaults["GRUB_VIDEO_BACKEND"], "efi_gop")
        self.assertIn("insmod efi_gop", live.split("else", 1)[0])
        self.assertIn("set gfxmode=" + defaults["GRUB_GFXMODE"], live.splitlines())
        self.assertNotIn("nomodeset", queue.GRUB_DEFAULTS)

    def test_tagged_guest_cannot_install_without_verified_live_media(self):
        with (
            patch.object(queue.os, "geteuid", create=True, return_value=0),
            patch.object(queue, "HARDWARE_MEDIA", SimpleNamespace(exists=lambda: False)),
            patch.object(Path, "read_text", return_value="QEMU\n"),
            patch.object(queue, "run", side_effect=[b"MOVELABGENUINE", b"120259084288", b"/dev/vda1"]),
            patch.object(queue, "verify_state_directory"),
            patch.object(queue, "verify_live_media", side_effect=EvidenceError("Missing live media")),
            self.assertRaisesRegex(EvidenceError, "Missing live media"),
        ):
            queue.installer_mode()

    def test_partition_overlap_and_replay_stop_before_writes(self):
        # All geometry and commands are synthetic, including the result of a prior install.
        original = {"uuid": "windows", "type": "ntfs", "start": 2048, "size": 4096}
        table = {"id": "disk", "label": "gpt", "unit": "sectors", "sectorsize": 512,
                 "firstlba": 34, "lastlba": 16383, "partitions": [original]}
        preserve = {"uuid": "disk", "sector_bytes": 512, "first_usable_lba": 34,
                    "last_usable_lba": 16383, "partitions": [
                        {"uuid": "windows", "type_uuid": "ntfs", "start_lba": 2048, "sectors": 4096}
                    ]}
        plan = {"preserve": preserve, "debian_root_filesystem": "ext4",
                "debian_root_start_lba": 6144, "debian_root_sectors": 8192}
        after = dict(table, partitions=[original, {"uuid": "debian", "type": gpt.LINUX_TYPE,
                                                 "start": 6144, "size": 8192}])
        target = SimpleNamespace(path="fixture")
        for scenario, current, expected in (
            (dict(plan, debian_root_start_lba=6143), table, "overlap"),
            (plan, after, "GPT records changed"),
        ):
            with (
                self.subTest(expected=expected),
                patch.object(gpt, "geometry", return_value=current),
                patch.object(gpt, "check_empty_extent") as probe,
                patch.object(gpt, "run") as run,
                self.assertRaisesRegex(EvidenceError, expected),
            ):
                gpt.allocate_debian(scenario, target=target)
            probe.assert_not_called()
            run.assert_not_called()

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
        identity = {"partition_uuid": "00000000-0000-4000-8000-000000000003",
                    "filesystem_uuid": "FACA0000FACA0001"}
        config = {"schema_version": 2, "system": identity, "volumes": []}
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
