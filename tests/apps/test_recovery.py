from pathlib import Path
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from apps import appbridge as app, maintenance as health, diagnostics, power
from installer.assessment.windows import EvidenceError


def result(text="", code=0):
    return subprocess.CompletedProcess([], code, stdout=text)


class RepairTests(unittest.TestCase):
    def test_pending_package_health_and_manual_condition(self):
        for state, expected in (("half-configured", "configure"), ("unpacked", "configure"),
                                ("half-installed", "database"), ("triggers-pending", "configure")):
            with patch.object(health, "tool", side_effect=[result("pending"), result("vlc\t" + state + "\tok\n")]):
                self.assertEqual(health.audit()["code"], expected)
        with patch.object(health, "tool", side_effect=[result(), result("vlc\tinstalled\tok\n"), result()]):
            self.assertIsNone(health.audit())

    def test_proposal_declines_unreviewed_changes(self):
        for output in ["Remv libc6 [2.41]", "Inst libc6 [2.40] (2.41 Debian:13 [amd64])", "Purg vlc", ""]:
            with patch.object(health, "tool", return_value=result(output)) as execute:
                self.assertIsNone(health.simulate()[0])
                self.assertEqual(execute.call_count, 1)
                self.assertIn("--simulate", execute.call_args.args[0])

    @patch.object(health, "space_problem", return_value=None)
    def test_repair_rechecks_pinned_plan_and_never_approves_removal(self, _space):
        report = {}
        missing = health.problem("dependencies", "audit")
        data = result("Inst fix-library (1.2-3 Debian:13 [amd64])\nConf fix-library (1.2-3 Debian:13 [amd64])\n")
        with patch.object(health, "audit", return_value=missing), patch.object(health, "tool", return_value=data):
            self.assertEqual(health.recover("preview", report)["code"], "dependencies")
            token = report["proposal"]["digest"]
            self.assertEqual(health.recover("repair", report, "0"*64)["code"], "changed")
            with self.assertRaises(EvidenceError):
                app.authorized_request(report, "repair", "0"*64)
            self.assertEqual(app.authorized_request(report, "repair", token)["key"], token)
        with patch.object(health, "audit", side_effect=[missing, None]), patch.object(
                health, "tool", side_effect=[data, result()]) as execute:
            self.assertIsNone(health.recover("repair", report, token))
            args = execute.call_args.args[0]
            self.assertIn("--no-remove", args)
            self.assertIn("fix-library=1.2-3", args)
            self.assertNotIn("proposal", report)

    def test_no_configuration_when_database_is_damaged_or_healthy(self):
        for issue in [health.problem("database", "audit"), None]:
            with patch.object(health, "audit", return_value=issue), patch.object(health, "space_problem", return_value=None), \
                    patch.object(health, "tool") as execute:
                self.assertEqual(health.recover("configure", {}), issue)
                execute.assert_not_called()

    def test_repair_waits_for_real_package_lock(self):
        with patch.object(health, "space_problem", return_value=None), patch.object(health.time, "sleep"), \
             patch.object(health, "audit", side_effect=[health.problem("configure", "audit")]*2 + [None]), \
             patch.object(health, "tool", side_effect=[result("dpkg frontend lock was locked", 2), result()]) as execute:
            self.assertIsNone(health.recover("configure", {}))
            self.assertEqual(execute.call_count, 2)
            self.assertEqual(execute.call_args.args[0], ["/usr/bin/dpkg", "--configure", "-a"])


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.flat = "flatpak:com.microsoft.Edge"
        self.report = {"version": 1, "attempts": 0, "packages": {"7zip": "pending", self.flat: "pending"}}

    def test_audit_error_blocks_debian_only_and_waits_for_review(self):
        keys = set(self.report["packages"])
        app.apply_event(self.report, keys, {"packages": ["7zip"], "state": "failed",
                        "problem": health.problem("configure", "audit", 0, "libc6")})
        self.assertEqual(app.eligible(self.report, None, 1000), {self.flat})
        with self.assertRaises(EvidenceError):
            app.authorized_request(self.report, "retry", "vlc")
        self.assertEqual(app.eligible(self.report, app.authorized_request(self.report,"retry","7zip"),0), {"7zip"})
        self.assertIn("Finish Debian", health.describe(self.report["errors"]["7zip"]))

    def test_only_verified_install_counts_and_interrupted_state_resumes(self):
        with patch.object(app, "confirm_installed", return_value=set()):
            app.apply_event(self.report, {"7zip"}, {"packages": ["7zip"], "state": "installed"})
        self.assertEqual(self.report["packages"]["7zip"], "verifying")
        self.assertIn("7zip", app.eligible(self.report, None, 1))
        with self.assertRaises(EvidenceError):
            app.apply_event(self.report, {"7zip"}, {"packages": ["vlc"], "state": "installed"})

    @patch.object(health, "space_problem", return_value=None)
    @patch.object(app, "atomic_record")
    @patch.object(app, "confirm_installed", return_value=set())
    def test_login_gate_backoff_and_worker_checkpoint(self, _check, record, _space):
        self.report["await_network"] = True
        with patch.object(app, "network_ready", return_value=False), patch.object(app, "run_worker") as worker:
            self.assertEqual(app.process_queue(self.report, 1000), 0)
            worker.assert_not_called()

        def offline(report, pending, gid):
            app.apply_event(report, pending, {"packages": sorted(pending), "state": "waiting",
                                             "problem": health.problem("network", "refresh")})
        with patch.object(app, "network_ready", return_value=True), patch.object(app.time, "time", return_value=1), \
                patch.object(app, "run_worker", side_effect=offline):
            self.assertEqual(app.process_queue(self.report, 1000), 0)
        self.assertEqual(set(self.report["packages"].values()), {"waiting"})
        self.assertFalse(self.report["running"])
        self.assertFalse(app.eligible(self.report, None, 10))
        self.assertEqual(app.eligible(self.report, None, 16), {"7zip", self.flat})
        self.assertGreaterEqual(record.call_count, 2)


class PrivacyTests(unittest.TestCase):
    def test_export_whitelists_categories_and_saves_exact_preview(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            data = {"packages": {"private-handle": "installed"}, "labels": {"name": "private-token"},
                    "history": [{"at": 1, "package": "private-app", "code": "script", "stage": "install",
                                 "exit": 1, "count": 3, "url": "https://private"}]}
            (folder / "20.json").write_text(json.dumps({"at": 1, "operation": "resize", "exit": 1,
                "result": "blocked", "device": "windows", "extra": "private-pass"}))
            (folder / "30.json").write_text(json.dumps({"operation": "private-token"}))
            (folder / "report").write_text(json.dumps(data))
            with patch.object(diagnostics, "INSTALLED", folder), patch.object(diagnostics, "APP_STATE", folder/"report"), \
                    patch.object(diagnostics, "FOLDER_STATE", folder/"unused"), patch.object(diagnostics, "STARTUP", folder/"unused"):
                preview = diagnostics.preview(session={"PowerOff": "yes", "Reboot": "private-user",
                    "seat": "active", "inhibitors": ["blocked_shutdown", "private-app"]})
            self.assertEqual(json.loads(preview)["power_session"], {"PowerOff": "yes", "Reboot": "unknown",
                             "seat": "active", "inhibitors": ["blocked_shutdown"]})
            self.assertNotIn("private", preview)
            self.assertIn("resize", preview)
            self.assertIn("script", preview)
            destination = diagnostics.save(preview, folder)
            with zipfile.ZipFile(destination) as archive:
                self.assertEqual(archive.namelist(), ["diagnostics.json"])
                self.assertEqual(archive.read("diagnostics.json").decode(), preview)

    def test_pending_recovery_is_visible_without_an_install_history(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            with patch.object(diagnostics, "INSTALLED", folder), patch.object(diagnostics, "APP_STATE", folder/"report"), \
                    patch.object(diagnostics, "FOLDER_STATE", folder/"unused"), patch.object(diagnostics, "STARTUP", folder/"unused"):
                data = {"repair_error": {"stage": "audit", "code": "configure", "exit": 0,
                                         "package": "private-package", "output": "private output"}}
                (folder / "report").write_text(json.dumps(data))
                report = diagnostics.build()
                self.assertEqual(report["package_check"], {"stage": "audit", "reason": "configure", "exit": 0})
                self.assertEqual(report["package_errors"], [])
                self.assertNotIn("private", json.dumps(report))
                data["repair_error"]["stage"] = ["private"]
                (folder / "report").write_text(json.dumps(data))
                self.assertNotIn("package_check", diagnostics.build())
                (folder / "report").write_text("{}")
                self.assertNotIn("package_check", diagnostics.build())

    def test_shutdown_classification_does_not_export_message(self):
        self.assertEqual(power.categories("Access denied for private-user\nFailed unmounting /home/secret\n"
                                          "dpkg was interrupted"), {"power_denied","unmount_failed","package_pending"})

    def test_power_checks_report_only_permission_and_seat_categories(self):
        with patch.object(power, "run", side_effect=['s "challenge"', 's "yes"',
                "Active=yes\nSeat=seat-secret\nRemote=no",
                "secret-user 123 shutdown saving delay\nprivate-app 456 shutdown backup block"]):
            self.assertEqual(power.session(), {"PowerOff": "challenge", "Reboot": "yes", "seat": "active",
                             "inhibitors": ["blocked_shutdown", "delay_shutdown"]})


@unittest.skipUnless(hasattr(__import__("signal"), "sigpending"), "Linux shutdown handling")
class ReaderTests(unittest.TestCase):
    def test_only_retry_unfinished_or_previously_empty_approved_collections(self):
        from apps import deferred
        previous = {"one": "imported", "two": "copied", "three": "preserved",
                    "four": "no_data", "five": "source_unavailable", "old": "copied"}
        choices = {"one": "", "two": "", "three": "", "four": "", "five": "", "new": ""}
        with patch.object(deferred.diagnostics, "read", return_value=previous), \
                patch.object(deferred, "pending_transfers", return_value=choices):
            self.assertEqual(deferred.transfer_progress(choices),
                             {"one": "imported", "two": "copied", "three": "preserved"})

    def test_import_can_stop_between_checkpoints_and_rejects_truncated_data(self):
        from apps import deferred
        with tempfile.TemporaryFile() as stream:
            stream.write(b'[1]\n[2]\nunfinished')
            stream.seek(0)
            lines = deferred.messages(stream)
            self.assertEqual([next(lines), next(lines)], [b"[1]", b"[2]"])
            with self.assertRaises(EvidenceError):
                next(lines)
            with patch.object(deferred, "shutdown_pending", return_value=True), self.assertRaises(InterruptedError):
                next(deferred.messages(stream))
