#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Finish a local Windows trial and check its contents. No network or device access."""

import argparse
import hashlib
from pathlib import Path
import re
import zipfile


ROOT = Path(__file__).resolve().parents[1]
APP = "Debian Move Companion.exe"
UPDATE = "AppBridge-Recovery.pyz"
RUFUS = "rufus-4.16-source.zip"
FILES = {APP, UPDATE, RUFUS, "NOTICE.txt", "Debian-Move-LICENSE.txt", "Rufus-LICENSE.txt"}
OUTPUT = {"Start here.html", "SHA256SUMS", "ISO-SHA256SUMS"}
MARKER = b"DebianMove.ISO.1"


def check(ok, detail):
    if not ok:
        raise SystemExit(detail)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def installer(path, build):
    """The executable is a small managed PE, a delimiter and the unmodified ISO."""
    with path.open("rb") as f:
        prefix = f.read(16 * 1024 * 1024)
        boundary = prefix.rfind(MARKER)
        check(prefix.startswith(b"MZ") and boundary > 0, "Missing Companion or built-in ISO.")
        start = boundary + len(MARKER)
        check(build.encode("utf-16le") in prefix[:boundary], "Wrong Companion label.")
        check(prefix[start + 32769:start + 32774] == b"CD001", "Invalid ISO header.")
        f.seek(start)
        digest = hashlib.file_digest(f, "sha256").hexdigest()
        check(digest.encode("utf-16le") in prefix[:boundary], "Wrong embedded ISO digest.")
        return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--label", default="1.0 Test 10")
    parser.add_argument("--iso-sha256", required=True)
    parser.add_argument("--recovery-sha256", required=True)
    parser.add_argument("--check", action="store_true", help="Compare without writing.")
    args = parser.parse_args()
    base = args.folder
    label = args.label
    check(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9. -]{1,35}", label), "Invalid trial label.")
    expected = FILES | OUTPUT if args.check else FILES
    check(base.is_dir() and not base.is_symlink() and
          {p.name for p in base.iterdir()} == expected,
          "Provide only the expected files in a dedicated local folder.")
    for p in base.iterdir():
        attrs = getattr(p.lstat(), "st_file_attributes", 0)
        check(not attrs & 0x1400 and not p.is_symlink() and p.is_file(),
              "Use local regular files only.")
    entries = {name: sha(base / name) for name in FILES}
    iso = installer(base / APP, label)
    check(iso == args.iso_sha256.lower(), "ISO differs from the verified image.")
    check(entries[UPDATE] == args.recovery_sha256.lower(), "Unexpected recovery update.")
    check(entries[RUFUS] == "eace3077001795231944cecb84cbee048bf366d366a2994b62b0617e6c1227de",
          "Unexpected Rufus source.")
    with zipfile.ZipFile(base / RUFUS) as source:
        check(source.read("rufus-4.16/LICENSE.txt") == (base / "Rufus-LICENSE.txt").read_bytes(),
              "Rufus license mismatch.")
    with zipfile.ZipFile(base / UPDATE) as recovery:
        check(recovery.testzip() is None and {"__main__.py", "payload/usr/bin/debian-move"}
              <= set(recovery.namelist()), "Bad recovery archive.")
    for name, origin in [("NOTICE.txt", "windows/compatibility/NOTICE.txt"),
                         ("Debian-Move-LICENSE.txt", "LICENSE")]:
        check(entries[name] == sha(ROOT / origin), "Mismatch in " + name)
    guide = (ROOT / "windows/compatibility/guide.html.in").read_text(encoding="utf-8")
    icon = (ROOT / "docs/assets/debian-move.svg").read_text(encoding="utf-8")
    for key, value in {"logo": icon, "build": label, "iso": iso, "exe": entries[APP],
                       "recovery": entries[UPDATE]}.items():
        guide = guide.replace("{{" + key + "}}", value)
    check("{{" not in guide, "Incomplete guide.")
    files = {"Start here.html": guide.encode("utf-8"),
             "ISO-SHA256SUMS": f"{iso}  debian-move-{label.replace(' ', '-')}-amd64.iso\n".encode()}
    entries.update({name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    files["SHA256SUMS"] = "".join(f"{entries[n]}  {n}\n" for n in sorted(entries)).encode()
    for name, data in files.items():
        if args.check:
            check((base / name).read_bytes() == data, name + " differs from the build.")
        else:
            with (base / name).open("xb") as f:
                f.write(data)
    print(label, "verified", entries[APP])


if __name__ == "__main__":
    main()
