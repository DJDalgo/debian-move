"""Check both matching engines with synthetic titles and the offline package index."""

from collections import Counter
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from apps import debian_move_apps as apps


def rows_for(names):
    return [apps.Application(name, None, None, "system") for name in names]


class Catalog(unittest.TestCase):
    def test_curated_and_browsable_packages_are_disjoint_and_safe(self):
        aliases = [alias for row in apps.RULES for alias in row.get("aliases", [])]
        self.assertEqual(len(aliases), len(set(aliases)))
        self.assertTrue(all(name and name == name.strip().lower() for name in aliases))
        self.assertTrue(all(rule["match"] in {"native", "alternative"} and
                            bool(rule.get("aliases")) != bool(rule.get("pattern")) for rule in apps.RULES))
        browse = set()
        index = Path(apps.__file__).with_name("appbridge-library.tsv")
        for line in index.read_text(encoding="utf-8").splitlines():
            key, label, action = line.split("\t")
            self.assertIn(action, ("browse", "review"))
            self.assertTrue(label and label.isprintable() and len(label) <= 100)
            self.assertNotIn(key, browse)
            self.assertNotIn(key, apps.CURATED_PACKAGES)
            browse.add(key)
        self.assertEqual(apps.ALLOWED_PACKAGES, apps.CURATED_PACKAGES | browse)
        for key in apps.ALLOWED_PACKAGES:
            self.assertRegex(key, r"\A(?:[a-z0-9][a-z0-9+.-]{1,125}|flatpak:[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+){2,})\Z")

    def test_each_directory_link_has_a_known_linux_route_or_manual_guidance(self):
        count, seen = Counter(), set()
        references = Path(apps.__file__).with_name("appbridge-links.tsv")
        for line in references.read_text(encoding="utf-8").splitlines():
            site, slug, titles, note = line.split("\t")
            self.assertIn(site, {"winux", "basecamp"})
            self.assertTrue(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,100}", slug))
            self.assertNotIn((site, slug), seen)
            seen.add((site, slug))
            count[site] += 1
            if note == "-":
                for title in titles.split("|"):
                    self.assertIsNotNone(apps.recommendation_for(title), title)
            else:
                self.assertRegex(note, r"^[a-z]+$")
        self.assertGreaterEqual(count["winux"], 335)
        self.assertGreaterEqual(count["basecamp"], 49)

    @unittest.skipUnless(apps.APPBRIDGE_CLI.is_file(), "Build the CLI for matching parity checks")
    def test_cli_and_diagnostic_agree_on_registered_names(self):
        names = [*apps.ALIASES, *(r.name for r in apps.REVIEW.values())]
        names += ["7-Zip 27.01 (x64 edition)", "µTorrent 3.5", "Microsoft 365 - fr-fr",
                  "App name with no mapping", "Steam companion", "PowerShell 7-x64"]
        for start in range(0, len(names), 512):
            batch = rows_for(names[start:start + 512])
            results = apps.inventory_rows(batch)
            with patch.object(Path, "is_file", return_value=False):
                diagnostic = apps.inventory_rows(batch)
            by_name = {r["windows_name"]: r for r in results}
            self.assertEqual(set(by_name), {r["windows_name"] for r in diagnostic})
            for row in diagnostic:
                self.assertEqual(by_name[row["windows_name"]], row)

    def test_duplicate_store_registration_does_not_hide_uninstall_record(self):
        fixture = rows_for(["Steam"]) + [apps.Application("Steam", None, None, "store_registration")]
        rows = apps.inventory_rows(fixture)
        self.assertEqual([r["package"] for r in rows], ["steam-installer"])
        self.assertIsNone(apps.inventory_rows(fixture[1:])[0]["package"])
