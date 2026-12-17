#!/usr/bin/env python3
"""Read Debian 13, Flathub and WinGet metadata as an ordinary maintainer.

Use only distribution repositories, a preconfigured Flathub remote, and a
locally downloaded WinGet index. The installed system never runs this tool.
"""
import argparse
import gzip
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
APT = Path("/var/lib/apt/lists")
MAX_DATABASE = 256 * 1024 * 1024


def debian_desktops():
    import yaml

    files = sorted(APT.glob("*_dists_trixie_*_dep11_Components-amd64.yml.gz"))
    if not files:
        raise SystemExit("Install appstream and refresh the Debian 13 package indexes first.")
    for path in files:
        with gzip.open(path, "rt", encoding="utf-8") as file:
            for item in yaml.load_all(file, Loader=yaml.CSafeLoader):
                if not isinstance(item, dict) or item.get("Type") != "desktop-application":
                    continue
                names = item.get("Name")
                if isinstance(names, dict) and names.get("C") and item.get("Package"):
                    yield item["Package"], names["C"], item.get("ID", "")


def debian_packages():
    import apt

    cache = apt.Cache()
    return {p.name for p in cache if p.candidate and p.candidate.architecture in ("amd64", "all")
            and any(o.origin == "Debian" and o.codename in ("trixie", "trixie-security", "trixie-updates")
                    for o in p.candidate.origins)}


def flatpak_names():
    result = subprocess.run(
        ["flatpak", "remote-ls", "--system", "--app", "--arch=x86_64",
         "--columns=application,name,branch,options", "flathub"],
        text=True, capture_output=True, check=True, env={**os.environ, "LC_ALL": "C.UTF-8"},
    )
    for line in result.stdout.splitlines():
        fields = line.rstrip().split("\t")
        if len(fields) not in (3, 4):
            raise SystemExit("Unexpected output from flatpak remote-ls")
        identifier, title, branch = fields[:3]
        if branch != "stable" or (len(fields) == 4 and "eol" in fields[3].lower()):
            continue
        yield identifier, title, branch


def winget_names(msix):
    # No extraction of archive-controlled paths or execution of the installer.
    with ZipFile(msix) as zipfile, tempfile.TemporaryDirectory() as work:
        entry = zipfile.getinfo("Public/index.db")
        if not 0 < entry.file_size <= MAX_DATABASE:
            raise ValueError("Unexpected WinGet index size")
        file = Path(work) / "index.db"
        file.write_bytes(zipfile.read(entry))
        database = sqlite3.connect(file.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            database.execute("PRAGMA trusted_schema = OFF")
            database.execute("PRAGMA query_only = ON")
            return list(database.execute("SELECT id, name, moniker FROM packages ORDER BY id"))
        finally:
            database.close()


def validate(debs, flatpaks):
    apps = ROOT / "apps"
    curated = json.loads((apps / "appbridge-catalog.json").read_text(encoding="utf-8"))
    catalog = {row["package"] for row in curated}
    catalog.update(line.split("\t")[0] for line in
                   (apps / "appbridge-library.tsv").read_text(encoding="utf-8").splitlines())
    ids = {"flatpak:" + app for app, _, _ in flatpaks}
    missing = catalog - debs - ids
    print(f"{len(catalog & debs)} Debian and {len(catalog & ids)} Flathub targets available")
    if missing:
        raise SystemExit("Unavailable targets\n" + "\n".join(sorted(missing)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--winget", type=Path, help="Local WinGet source2.msix")
    parser.add_argument("--output", type=Path, help="Write input tables to a new directory")
    parser.add_argument("--check", action="store_true", help="Verify the checked-in package choices")
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Use an unprivileged Debian 13 account")
    if bool(args.output) != bool(args.winget) or not (args.output or args.check):
        parser.error("Use --check, or specify both --winget and --output")
    debs, apps = debian_packages(), sorted(flatpak_names())
    if not debs or not apps:
        raise SystemExit("The distribution or Flathub package cache is empty")
    if args.check:
        validate(debs, apps)
    if args.output:
        desktops = sorted(debian_desktops())
        names = winget_names(args.winget)
        if not desktops or not names:
            raise SystemExit("Application metadata is missing")
        args.output.mkdir(parents=True, exist_ok=False)
        tables = {
            "debian-apps.txt": "\n".join(sorted(debs)),
            "debian-desktop.json": json.dumps(desktops, ensure_ascii=False),
            "flathub-names.tsv": "\n".join("\t".join(row) for row in apps),
            "winget-names.json": json.dumps(names, ensure_ascii=False),
        }
        for file, text in tables.items():
            (args.output / file).write_text(text + "\n", encoding="utf-8")
        print(f"Read {len(desktops)} Debian desktop entries, {len(apps)} Flatpaks and {len(names)} Windows names")


if __name__ == "__main__":
    main()
