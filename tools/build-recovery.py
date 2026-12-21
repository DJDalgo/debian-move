#!/usr/bin/python3
"""Build a self-contained, APT-independent recovery archive on Debian 13."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from installer.calamares.lab import payload

LAB = ROOT / "installer/calamares/lab"
LIBRARY = "usr/lib/debian-move/"
UNITS = "usr/lib/systemd/system/"


def files(checker):
    yield ROOT / "target/release/debian-move", "usr/bin/debian-move", 0o755
    yield checker, LIBRARY + "debian-move-ntfs-check", 0o755
    yield LAB / "debian-move-appbridge", "usr/bin/debian-move-appbridge", 0o755
    yield LAB / "debian-move-appbridge-online", "etc/NetworkManager/dispatcher.d/90-debian-move-appbridge", 0o755
    yield LAB / "debian-move-appbridge.desktop", "usr/share/applications/debian-move-appbridge.desktop", 0o644
    for entry in ("debian-move-welcome.desktop", "debian-move-power-session.desktop"):
        yield LAB / entry, "etc/xdg/autostart/" + entry, 0o644
    for name in payload.UNITS:
        yield LAB / name, UNITS + name, 0o644
    for name in ("debian-move-share.service", "debian-move-reconnect.service"):
        yield ROOT / "installer/assessment" / name, UNITS + name, 0o644
    for folder, names in (("installer/assessment/", payload.ASSESSMENT), ("apps/", payload.APPBRIDGE)):
        for name in names:
            yield ROOT / folder / name, LIBRARY + folder + name, 0o644
    for item in sorted((ROOT / "installer/ui").glob("*.qml")):
        if item.name.startswith("Move") or item.name in ("Dashboard.qml", "SupportPanel.qml"):
            yield item, LIBRARY + item.name, 0o644


def make(target):
    subprocess.run(["cargo", "build", "--release", "--offline", "--locked", "-p", "move-cli"],
                   cwd=ROOT, check=True)
    with tempfile.TemporaryDirectory() as work:
        checker = Path(work) / "check"
        flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", "libntfs-3g"], text=True).split()
        subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", LAB / "ntfs-check.c",
                        "-o", checker, *flags], check=True)
        manifest = {}
        with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
            bundle.write(ROOT / "tools/recover-installed.py", "__main__.py")
            for source, name, mode in files(checker):
                data = source.read_bytes()
                if not data or name in manifest:
                    raise ValueError(name)
                manifest[name] = [mode, hashlib.sha256(data).hexdigest()]
                bundle.writestr("payload/" + name, data)
            bundle.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
    print(hashlib.sha256(target.read_bytes()).hexdigest(), target.name)


if __name__ == "__main__":
    make(Path(sys.argv[1]))
