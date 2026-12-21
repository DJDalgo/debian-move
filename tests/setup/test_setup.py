import copy
import json
import unittest
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest.mock import Mock, patch

from installer.assessment.folders import allowed_folder
from installer.assessment.live import verified_drives
from installer.assessment.ntfs import parse_resize_info
from installer.assessment.windows import EvidenceError, profile_location
from installer.assessment.runtime import validate_configuration
from installer.calamares.handoff import mount_handoff
from installer.calamares.lab.launch import reviewed_payload
from installer.calamares.lab.queue import (
    windows_optional_data,
    WINDOWS_LOADER, firmware_has, folder_requests, selected_folders, sharing_record, windows_menu_entry,
)
from installer.calamares.lab.resize import resize_windows


class SetupTest(unittest.TestCase):
    def test_native_boot_menu_adds_hotkey_and_keeps_the_efi_partition_search(self):
        entry = ("menuentry 'Windows Boot Manager' --class windows {\n"
                 "  if search --fs-uuid --set=root TEST; then\n"
                 "    chainloader /EFI/Microsoft/Boot/bootmgfw.efi\n  fi\n}\n")
        self.assertEqual(windows_menu_entry(entry),
                         "menuentry 'Windows Boot Manager' --hotkey=w --class windows {\n"
                         "  if search --fs-uuid --set=root TEST; then\n"
                         "    chainloader /EFI/debian/debian-move-windows.efi\n  fi\n}\n")
        with self.assertRaises(EvidenceError):
            windows_menu_entry(entry * 2)

    def test_installer_handoff_requires_explicit_backup_and_live_evidence(self):
        proposal = {"schema_version": 1, "source": "live", "blocker": None, "plan": {"capacity_gib": 48}}
        note = {"backup_acknowledged": True, "proposal": proposal, "share": None}
        self.assertEqual(reviewed_payload(json.dumps(note).encode()), note)
        for invalid in (dict(note, backup_acknowledged=False), dict(note, extra=True),
                        dict(note, proposal=dict(proposal, source="fixture")),
                        dict(note, proposal=dict(proposal, plan={"windows_shrink": {"new_sectors": 1}}))):
            with self.subTest(invalid=invalid), self.assertRaises(EvidenceError):
                reviewed_payload(json.dumps(invalid).encode())

    def test_ntfs_probe_requires_unique_byte_counts_and_matching_partition_size(self):
        output = (b"ntfsresize v2022.10.3 (libntfs-3g)\nCurrent device size: 53687091200 bytes (53688 MB)\n"
                  b"You might resize at 18707955712 bytes or 18708 MB (freeing 34980 MB).\n")
        self.assertEqual(parse_resize_info(output, 53687091200), 18707955712)
        for text, expected in ((output, 53687091201), (output * 2, 53687091200),
                               (output.replace(b"18707955712", b"0"), 53687091200),
                               (output.replace(b"bytes", b"sectors"), 53687091200)):
            with self.subTest(text=text, expected=expected), self.assertRaises(EvidenceError):
                parse_resize_info(text, expected)

    def setUp(self):
        source = Path(__file__).resolve().parents[1] / "fixtures" / "setup-gpt.json"
        self.assessment = json.loads(source.read_text(encoding="utf-8"))
        self.assessment["source"] = "live"
        self.disk = self.assessment["disks"][0]
        self.plan = {
            "schema_version": 1, "source": "live", "blocker": None,
            "plan": {
                "preserve": copy.deepcopy(self.disk), "windows": self.assessment["windows"][0],
                "debian_root_start_lba": 42013952, "debian_root_sectors": 12582912,
                "debian_root_filesystem": "ext4",
            },
        }
        self.root = {
            "uuid": "b0000000-0000-4000-8000-000000000006",
            "type_uuid": "0fc63daf-8483-4772-8e79-3d69d8477de4",
            "start_lba": 42013952, "sectors": 12582912, "filesystem": "ext4",
            "filesystem_uuid": "b0000000-0000-4000-8000-000000000007", "in_use": False,
        }
        self.disk["partitions"].append(self.root)

    def test_handoff_mounts_only_new_debian_root_and_existing_esp(self):
        values = mount_handoff(self.plan, self.assessment)
        self.assertEqual(values["firmwareType"], "efi")
        self.assertEqual(values["efiSystemPartition"], "/boot/efi")
        self.assertEqual([p["mountPoint"] for p in values["partitions"]], ["/", "/boot/efi"])
        self.assertEqual([p["fs"] for p in values["partitions"]], ["ext4", "fat32"])
        self.assertEqual(values["partitions"][0]["partuuid"], self.root["uuid"])

    def test_handoff_rejects_shifted_root_and_altered_windows(self):
        self.root["start_lba"] += 1
        with self.assertRaises(EvidenceError):
            mount_handoff(self.plan, self.assessment)
        self.root["start_lba"] -= 1
        self.disk["partitions"][2]["sectors"] -= 1
        with self.assertRaises(EvidenceError):
            mount_handoff(self.plan, self.assessment)

    def test_resize_requires_approval_and_preserves_every_other_partition(self):
        windows = self.disk["partitions"][2]
        old_size = windows["sectors"]
        windows["sectors"] -= 4096
        self.root["start_lba"] = windows["start_lba"] + windows["sectors"]
        self.plan["plan"].update(
            debian_root_start_lba=self.root["start_lba"],
            windows_shrink={"partition_uuid": windows["uuid"], "original_sectors": old_size,
                            "new_sectors": windows["sectors"]},
        )
        note = {"proposal": self.plan, "share": None, "backup_acknowledged": True,
                "resize_checked": True, "resize_acknowledged": True}
        self.assertEqual(reviewed_payload(json.dumps(note).encode()), note)
        for key in ("backup_acknowledged", "resize_checked", "resize_acknowledged"):
            with self.subTest(key=key), self.assertRaises(EvidenceError):
                reviewed_payload(json.dumps(dict(note, **{key: False})).encode())
        self.assertEqual(mount_handoff(self.plan, self.assessment)["partitions"][0]["partuuid"], self.root["uuid"])
        for partition, field in ((windows, "start_lba"), (windows, "sectors"),
                                 (self.disk["partitions"][3], "sectors")):
            with self.subTest(field=field):
                original = partition[field]
                partition[field] += 1
                with self.assertRaises(EvidenceError):
                    mount_handoff(self.plan, self.assessment)
                partition[field] = original

    def resize_fixture(self):
        plan = self.plan["plan"]
        disk = plan["preserve"]
        windows = disk["partitions"][2]
        size = windows["sectors"] - 4096
        plan.update(debian_root_start_lba=windows["start_lba"] + size,
                    windows_shrink={"partition_uuid": windows["uuid"],
                                    "original_sectors": windows["sectors"], "new_sectors": size})
        device = PurePosixPath("/dev/nvme0n1p3")
        target = SimpleNamespace(path=device.parent / "nvme0n1", check_partition=Mock())
        target.identify = Mock(return_value=target)
        geometry = {"partitions": [{"uuid": windows["uuid"], "node": str(device)}]}
        blocks = str(windows["sectors"] * disk["sector_bytes"]).encode("ascii")
        return plan, target, device, geometry, blocks

    def test_resize_stops_when_the_exact_ntfs_simulation_fails(self):
        plan, target, device, geometry, blocks = self.resize_fixture()
        sector_bytes = plan["preserve"]["sector_bytes"]
        size = plan["windows_shrink"]["new_sectors"]
        with (
            patch("installer.calamares.lab.resize.verified_geometry", return_value=geometry),
            patch("installer.calamares.lab.resize.geometry", return_value=geometry),
            patch("installer.calamares.lab.resize.verified_volume", return_value=device),
            patch("installer.calamares.lab.resize.verify_ntfs") as health,
            patch("installer.calamares.lab.resize.run", side_effect=[blocks, b"", b"", blocks]) as run,
            patch("installer.calamares.lab.resize.simulate_resize",
                  side_effect=EvidenceError("NTFS simulation failed")) as check,
            self.assertRaisesRegex(EvidenceError, "NTFS simulation failed"),
        ):
            resize_windows(plan, target, device)
        self.assertEqual(run.call_count, 4)
        self.assertIn("--no-act", run.call_args_list[1].args[0])
        self.assertEqual(run.call_args_list[2].args[0], ["/usr/bin/udevadm", "settle", "--timeout=30"])
        self.assertEqual(run.call_args_list[3].args[0], ["/usr/sbin/blockdev", "--getsize64", device])
        health.assert_called_once_with(device)
        check.assert_called_once_with(device, int(blocks), size * sector_bytes, sector_bytes)

    def test_resize_requires_the_same_volume_after_partition_events_and_after_simulation(self):
        for failure in ("timeout", "missing", "replacement", "size", "after simulation"):
            plan, target, device, geometry, blocks = self.resize_fixture()
            settle = EvidenceError("timeout") if failure == "timeout" else b""
            second = {"missing": FileNotFoundError(), "replacement": device.with_name("nvme0n1p4")}.get(failure, device)
            final = second if failure != "after simulation" else FileNotFoundError()
            size = blocks if failure != "size" else b"1024"
            with (
                self.subTest(failure=failure),
                patch("installer.calamares.lab.resize.verified_geometry", return_value=geometry),
                patch("installer.calamares.lab.resize.geometry", return_value=geometry),
                patch("installer.calamares.lab.resize.verified_volume", side_effect=[device, second, final]),
                patch("installer.calamares.lab.resize.run", side_effect=[blocks, b"", settle, size]) as run,
                patch("installer.calamares.lab.resize.verify_ntfs"),
                patch("installer.calamares.lab.resize.simulate_resize", return_value=1) as check,
                patch("installer.calamares.lab.resize.LAB") as lab,
            ):
                with self.assertRaisesRegex(EvidenceError, "R11"):
                    resize_windows(plan, target, device)
                self.assertEqual(check.call_count, int(failure == "after simulation"))
                self.assertIn("--no-act", run.call_args_list[1].args[0])
                self.assertEqual(run.call_args_list[2].args[0][1], "settle")
                lab.__truediv__.assert_not_called()

    def test_handoff_rejects_mounted_or_untrusted_partition_identifiers(self):
        for replacement in ({"in_use": True}, {"filesystem_uuid": "literal\ninvalid"}):
            with self.subTest(replacement=replacement):
                root = self.root.copy()
                self.disk["partitions"][-1] = {**root, **replacement}
                with self.assertRaises(EvidenceError):
                    mount_handoff(self.plan, self.assessment)

    def test_windows_profile_path_stays_inside_the_selected_drive(self):
        self.assertEqual(profile_location(r"%SystemDrive%\Users\Maya", "C:"), ("Users", "Maya"))
        for path in (r"D:\Users\Maya", r"C:\Users\..\Maya", r"C:\Users\Default",
                     r"C:\Users\defaultuser0", r"\Users\Maya"):
            with self.subTest(path=path):
                self.assertIsNone(profile_location(path, "C:"))

    def test_installed_sharing_needs_explicit_identity_and_supported_folders(self):
        config = {
            "schema_version": 1, "partition_uuid": self.root["uuid"],
            "filesystem_uuid": "FACA0000FACA0001", "uid": 1000,
            "profile": ["Users", "Maya"], "folders": ["Documents", "Downloads"],
        }
        self.assertEqual(validate_configuration(config), config)
        for change in ({"uid": 0}, {"profile": ["Users", "Public"]}, {"folders": [".."]},
                       {"folders": ["Documents", "Documents"]}, {"filesystem_uuid": "../device"}):
            with self.subTest(change=change), self.assertRaises(EvidenceError):
                validate_configuration({**config, **change})

    def test_installer_shares_only_folders_present_in_the_fresh_assessment(self):
        profile = ["Users", "Maya"]
        report = {"profiles": [{"path": profile, "folders": ["Documents", "Downloads"]}]}
        selected_folders({"share": {"profile": profile, "folders": ["Documents"]}}, report)
        for selection in (
            {"profile": profile, "folders": ["Pictures"]},
            {"profile": profile, "folders": ["Documents", "Documents"]},
            {"profile": ["Users", "Other"], "folders": ["Documents"]},
        ):
            with self.subTest(selection=selection), self.assertRaises(EvidenceError):
                selected_folders({"share": selection}, report)

    def test_windows_firmware_requires_the_native_boot_options(self):
        prefix = bytes.fromhex("07000000010000000400") + "Windows\0".encode("utf-16-le")
        path = bytes.fromhex("7fff0400")
        self.assertFalse(windows_optional_data(prefix + path))
        self.assertTrue(windows_optional_data(prefix + path + b"WINDOWS\0"))
        self.assertFalse(windows_optional_data(prefix + b"WINDOWS\0"))

    def test_firmware_entries_must_point_to_the_reviewed_esp(self):
        esp = self.plan["plan"]["windows"]["efi_uuid"]
        entry = f"Boot0004* Windows Boot Manager HD(1,GPT,{esp.upper()},0x800,0x82000)/File({WINDOWS_LOADER})"
        active = f"BootOrder: 0001,0004\n{entry}"
        self.assertTrue(firmware_has(active, esp, WINDOWS_LOADER))
        self.assertFalse(firmware_has(active, self.root["uuid"], WINDOWS_LOADER))
        self.assertFalse(firmware_has(active.replace("0004*", "0004 "), esp, WINDOWS_LOADER))
        self.assertFalse(firmware_has(f"BootOrder: 0001\n{entry}", esp, WINDOWS_LOADER))

    def test_advanced_paths_exclude_windows_and_other_accounts(self):
        profile = ["Users", "Maya"]
        self.assertTrue(allowed_folder(["Projects", "Studio work"], profile))
        self.assertTrue(allowed_folder(["Users", "Maya", "Music", "Live"], profile))
        for path in ([], ["windows", "Temp"], ["ProgramData"], ["$Recycle.Bin"], ["Projects", ".."],
                     ["Projects", "NUL.txt"], ["Projects", "space "], ["Users", "Maya"],
                     ["Users", "Other", "Documents"], ["Users", "Maya", "AppData", "Local"]):
            with self.subTest(path=path):
                self.assertFalse(allowed_folder(path, profile))

    def test_additional_drive_letters_require_unique_matching_gpt_and_ntfs(self):
        system = self.assessment["windows"][0]
        data_id = "b0000000-0000-4000-8000-000000000009"
        data = {**self.disk["partitions"][2], "uuid": data_id, "filesystem_uuid": "FACA0000FACA0009"}
        self.disk["partitions"].append(data)
        details = {"drive_letter": "F:", "mounted_letters": {"F:": system["system_uuid"], "D:": data_id}}
        self.assertEqual([d["letter"] for d in verified_drives([self.disk], system, details)], ["D:", "F:"])
        details["mounted_letters"]["E:"] = data_id
        self.assertEqual([d["letter"] for d in verified_drives([self.disk], system, details)], ["F:"])
        details["mounted_letters"] = {"F:": data_id, "D:": data_id}
        self.assertEqual([d["letter"] for d in verified_drives([self.disk], system, details)], ["F:"])

    def test_both_setup_modes_keep_the_reviewed_volume_identity_and_access(self):
        windows = self.assessment["windows"][0]
        drives = verified_drives([self.disk], windows, {"drive_letter": "F:", "mounted_letters": {}})
        report = {"drives": drives}
        folders = [{"drive": "F:", "path": ["Projects", "Studio work"]}]
        for mode in ("move", "dual_boot"):
            note = {"share": {"mode": mode, "access": "read_write", "profile": None, "folders": folders}}
            with self.subTest(mode=mode):
                record = sharing_record(note, report, folder_requests(note))
                config = validate_configuration(dict(record, uid=1000))
                self.assertEqual(config["mode"], mode)
                self.assertEqual(config["access"], "read_write")
                self.assertEqual(config["system"]["partition_uuid"], windows["system_uuid"])
                self.assertEqual(config["volumes"][0]["folders"], [["Projects", "Studio work"]])
                config["volumes"][0]["folders"].append(["projects"])
                with self.assertRaises(EvidenceError):
                    validate_configuration(config)
