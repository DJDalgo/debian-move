#!/usr/bin/env python3
"""Build a reviewable, offline application index from distribution metadata.

Accept app names/IDs only. This tool neither runs package metadata nor contacts
a service. See docs/appbridge.md for obtaining and checking its inputs.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
DEB = re.compile(r"[a-z0-9][a-z0-9+.-]{1,125}")
FLATPAK = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+\.[A-Za-z_][A-Za-z0-9_-]*")
GENERIC = frozenset("arch ark art clock code connect control core desktop editor files git go home launcher media music notes office open paper photos player reader remote screen server settings shell studio sync system terminal viewer web windows writer".split())


def name(value):
    if not isinstance(value, str):
        return ""
    text = " ".join(unicodedata.normalize("NFC", value).split())
    if not 1 <= len(text) <= 100 or not text.isprintable() or "<" in text or ">" in text:
        return ""
    return text


def library(directory):
    rules = json.loads((ROOT / "apps/appbridge-catalog.json").read_text(encoding="utf-8"))
    curated = {row["package"] for row in rules}
    debs = set((directory / "debian-apps.txt").read_text(encoding="utf-8").split())
    candidates = defaultdict(set)
    for package, title, _ in json.loads((directory / "debian-desktop.json").read_text(encoding="utf-8")):
        if DEB.fullmatch(package) and package in debs and name(title):
            candidates[package].add(name(title))
    for line in (directory / "flathub-names.tsv").read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or parts[-1] != "stable":
            continue
        package, title, _ = parts
        if (FLATPAK.fullmatch(package) and len(package) < 225 and name(title)
                and not package.endswith((".BaseApp", ".Platform", ".Sdk", ".Devel", ".Debug"))):
            candidates["flatpak:" + package].add(name(title))

    windows = defaultdict(set)
    for identifier, title, _ in json.loads((directory / "winget-names.json").read_text(encoding="utf-8")):
        title = name(title).lower()
        if len(title) >= 4 and title not in GENERIC:
            windows[title].add(identifier)

    # Name equality alone cannot prove two products are the same. Even unique
    # candidates require an explicit choice and never replace a maintained rule.
    by_title = defaultdict(set)
    labels = {}
    for package, titles in candidates.items():
        if len(titles) != 1:
            continue  # e.g. a bundle of desktop entries that is not one app
        title = next(iter(titles))
        labels[package] = title
        by_title[title.lower()].add(package)
    entries = []
    for package, title in sorted(labels.items()):
        if package in curated:
            continue
        key = title.lower()
        match = len(windows[key]) == 1 and len(by_title[key]) == 1
        entries.append("\t".join((package, title, "review" if match else "browse")))
    return "\n".join(entries) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "apps/appbridge-library.tsv")
    args = parser.parse_args()
    content = library(args.metadata)
    if not content.strip():
        sys.exit("No valid packages found.")
    args.out.write_bytes(content.encode("utf-8"))
    print(f"{len(content.splitlines())} additional package choices, {content.count(chr(9)+'review'+chr(10))} suggestions to review")
