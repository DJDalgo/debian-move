"""Shared file list for clean installation and the AppBridge-only update."""

import shutil
import tempfile
from pathlib import Path


def install(source, destination, mode=0o644):
    """Replace a system file without inheriting a live session's group write bit."""
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
        staged = Path(handle.name)
    try:
        shutil.copyfile(source, staged)
        staged.chmod(mode)
        staged.replace(destination)
    finally:
        staged.unlink(missing_ok=True)


def write_config(path, contents):
    path.write_text(contents, encoding="ascii")
    path.chmod(0o644)


ASSESSMENT = ("windows.py", "folders.py", "live.py", "ntfs.py", "sharing.py", "runtime.py", "startup.py",
              "history.py", "region.py", "preflight.py", "results.py", "reconnect.py")
APPBRIDGE = ("debian_move_apps.py", "appbridge-catalog.json", "appbridge-library.tsv", "appbridge-links.tsv",
             "appbridge.py", "data.py", "dashboard.py", "deferred.py", "diagnostics.py",
             "power.py", "power_session.py", "maintenance.py", "imports.py")
UNITS = ("debian-move-appbridge.service", "debian-move-appbridge.timer",
         "debian-move-power.service", "debian-move-import.service")
