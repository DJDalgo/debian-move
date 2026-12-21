"""Only JSON and in-memory evidence on the host. No live discovery or devices."""
import copy
import json
from pathlib import Path
import unittest
import os
import tempfile
from unittest.mock import patch

from installer.assessment import history, preflight, region, results
from installer.assessment.windows import EvidenceError
from installer.calamares.lab import journal


def example(shrink=True):
    data = json.loads((Path(__file__).resolve().parents[1] / "fixtures/setup-gpt.json").read_text())
    disk = data["disks"][0]
    system = disk["partitions"][2]
    count = 32 * 1024**3 // disk["sector_bytes"]
    size = system["sectors"]
    start = system["start_lba"] + size
    plan = {"windows": data["windows"][0], "preserve": disk, "capacity_gib": 32, "maximum_gib": 60,
            "debian_root_start_lba": start - count if shrink else start,
            "debian_root_sectors": count, "debian_root_filesystem": "ext4"}
    if shrink:
        plan["windows_shrink"] = {"partition_uuid": system["uuid"], "original_sectors": size,
                                  "new_sectors": size - count}
    return {"proposal": {"schema_version": 1, "source": "fixture", "plan": plan},
            "appbridge": {"apps": ["dummy"], "profile": "private-user", "data": True}}


def encoded(body):
    return json.dumps({"transaction": body, "digest": history.digest(body)}).encode()


def initial(shrink=True):
    note = example(shrink)
    disk = note["proposal"]["plan"]["preserve"]
    return journal.initial(note, history.digest(note), disk["partitions"][2]["sectors"] * disk["sector_bytes"])


class Reliability(unittest.TestCase):
    def test_strict_assessment_and_plan(self):
        for shrink in (False, True):
            note = example(shrink)
            plan = note["proposal"]["plan"]
            disk = plan["preserve"]
            self.assertTrue(results.valid_plan(note["proposal"], True))
            data = {"source": "live", "schema_version": 1, "disks": [disk], "windows": [plan["windows"]],
                    "layout_complete": True}
            state = {"evidence": data, "apps": [], "profiles": [], "drives": [], "problems": []}
            self.assertTrue(results.valid_assessment(state))
            for invalid in [None, {}, {"evidence": None}, dict(state, profiles=[None]), dict(state, apps=[{}]),
                            dict(state, findings=[{}]), dict(state, evidence=dict(data, windows=[None])),
                            dict(state, evidence=dict(data, disks=[None])), dict(state, recovery={})]:
                self.assertFalse(results.valid_assessment(invalid))
            for value in (None, 0, "4096", False, 256, 4096.0):
                disk["sector_bytes"] = value
                self.assertFalse(results.valid_plan(note["proposal"], True))
                self.assertFalse(results.valid_assessment(state))
            disk.pop("sector_bytes")
            self.assertFalse(results.valid_plan(note["proposal"], True))
            disk["sector_bytes"] = 4096
            disk["partitions"][1]["start_lba"] = 257
            self.assertFalse(results.valid_plan(note["proposal"], True))
            self.assertFalse(results.valid_assessment(state))

    def test_aligned_bounded_gap_and_protected_partitions(self):
        plan = example(False)["proposal"]["plan"]
        disk = plan["preserve"]
        start, length = plan["debian_root_start_lba"], plan["debian_root_sectors"]
        span = region.extent(disk, start, length)
        self.assertEqual(span.size, 32 * 1024**3)
        for pos, sectors in [(start - 256, length), (start + 1, length), (start, -1), (start, True),
                             (0, 256), (256, 256), (66816, 4096), (start, 24500000),
                             (disk["last_usable_lba"], 2**64)]:
            with self.assertRaises(EvidenceError):
                region.extent(disk, pos, sectors)
        for part in disk["partitions"]:
            part["in_use"] = True
            with self.assertRaises(EvidenceError):
                region.extent(disk, start, length)
            part["in_use"] = False

    def test_guard_status_uses_current_evidence(self):
        for code, key in [(0, "clean"), (2, "ntfs_unverified"), (3, "dirty"), (4, "hibernated"),
                          (5, "journal"), (6, "cached"), (37, "ntfs_unverified")]:
            with patch.object(preflight.subprocess, "run") as call:
                call.return_value.returncode = code
                row = preflight.ntfs_finding("fixture", "mock-check")
                self.assertEqual(row["code"], key)
                self.assertEqual(bool(preflight.blocking([row])), bool(code))
        self.assertTrue(preflight.blocking(preflight.policy_findings({"scheduled": True})))
        self.assertFalse(preflight.blocking(preflight.policy_findings({"scheduled": False, "fast_startup": True})))
        for logical, physical in ((512, 512), (512, 4096), (4096, 4096)):
            preflight.sector_check({"sector_bytes": logical}, physical)
        for logical, physical in ((4096, 512), (512, 1024), (512, None), (2048, 4096)):
            with self.assertRaises(EvidenceError):
                preflight.sector_check({"sector_bytes": logical}, physical)

    def test_malformed_even_with_a_recomputed_digest(self):
        body = initial()
        self.assertEqual(history.decode(encoded(body)), body)
        self.assertNotIn(b"private-user", encoded(body))
        for key, value in (("completed", ["reviewed", "created"]), ("time", False), ("generation", -1),
                           ("ntfs_bytes", 2**64), ("start", 1), ("count", -2), ("pending", []),
                           ("manifest", {"secret": 1}), ("verify_windows", 1), ("approval", "test"),
                           ("stage", "complete"), ("original", {}), ("prepared", []), ("user", "private-user")):
            with self.subTest(key=key), self.assertRaises(EvidenceError):
                history.decode(encoded(dict(body, **{key: value})))
        for raw in (b"", b"null", b"[]", b"[" * 2048, b"0" * (history.LIMIT + 1), encoded(body)[:-3]):
            with self.assertRaises(EvidenceError):
                history.decode(raw)

    @unittest.skipUnless(os.name == "posix", "Guest-only file durability and no-follow checks")
    def test_journal_reopens_and_fails_closed_after_interruption(self):
        with tempfile.TemporaryDirectory() as name:
            esp = Path(name)
            folder = esp / "EFI" / history.DIRECTORY
            folder.parent.mkdir()
            first = initial(False)
            journal.store(esp, first, None)
            self.assertEqual(history.read(esp), first)
            transaction = journal.Transaction(first, location=esp)
            with patch.object(journal, "verify_mount"):
                with patch.object(journal.os, "fsync", side_effect=OSError("test I/O failure")), self.assertRaises(OSError):
                    transaction.update("prepared")
                self.assertEqual(history.read(esp), first)
                transaction.update("prepared")
                saved = history.read(esp)
                self.assertEqual(saved, transaction.value)
                self.assertEqual(saved["stage"], "prepared")
                plan = example(False)["proposal"]["plan"]
                self.assertEqual(history.recovery(saved, plan["preserve"], plan["windows"])["capacity"], 32)
                with self.assertRaises(EvidenceError):
                    journal.store(esp, initial(False), first)
                transaction.update("clear")
                last = history.read(esp)
                self.assertEqual(last["generation"], 3)
                current = folder / "setup-1.json"
                current.write_bytes(b"{")
                with self.assertRaises(EvidenceError):
                    history.read(esp)
                current.unlink()
                with self.assertRaises(EvidenceError):
                    history.read(esp)
                current.symlink_to(folder / "setup-0.json")
                with self.assertRaises(EvidenceError):
                    history.read(esp)

    def test_every_interruption_requires_new_proof(self):
        note = example()
        plan = note["proposal"]["plan"]
        disk, windows = copy.deepcopy(plan["preserve"]), plan["windows"]
        transaction = journal.Transaction(initial())
        def simulate_save(snapshot):
            snapshot["generation"] += 1
            transaction.value = history.decode(encoded(snapshot))
        transaction._save = simulate_save
        with self.assertRaises(EvidenceError):
            transaction.update("created")
        for stage, extra in [
            ("shrinking", {}), ("shrunk", {"ntfs_bytes": 128 * 1024**3}), ("changing_table", {}),
            ("prepared", {"verify_windows": True}), ("clearing", {"signature": "ext4"}), ("clear", {}),
            ("creating", {"root": "f0000000-0000-4000-8000-000000000022"}), ("created", {}),
            ("formatting", {}), ("formatted", {}), ("copying", {}), ("copied", {}),
            ("bootloader", {"bootloader": "debian", "original_windows": "f" * 64}),
            ("verified", {}), ("apps", {}), ("complete", {})
        ]:
            transaction.update(stage, **extra)
            row = transaction.value
            if stage == "changing_table":
                with self.assertRaises(EvidenceError):
                    history.recovery(row, disk, windows)
                disk["partitions"][2]["sectors"] = plan["windows_shrink"]["new_sectors"]
            if stage == "created":
                disk["partitions"].append({"uuid": row["root"], "start_lba": row["start"], "sectors": row["count"],
                                           "type_uuid": "0fc63daf-8483-4772-8e79-3d69d8477de4", "in_use": False})
            if stage in ("changing_table", "prepared", "clearing", "clear", "creating"):
                resume = history.recovery(row, disk, windows)
                self.assertEqual(resume["capacity"], 32)
                self.assertEqual(resume["token"], history.digest(row))
                for i in range(4):
                    altered = copy.deepcopy(disk)
                    altered["partitions"][i]["sectors"] -= 1
                    with self.assertRaises(EvidenceError):
                        history.recovery(row, altered, windows)
                with self.assertRaises(EvidenceError):
                    history.recovery(row, dict(disk, uuid="unrelated"), windows)
            else:
                with self.assertRaises(EvidenceError):
                    history.recovery(row, disk, windows)
        with self.assertRaises(EvidenceError):
            transaction.update("prepared")
