"""Transfer an approved setup to Calamares in the disposable installation lab."""

import json
import os
import subprocess
import sys

from installer.assessment.live import ENVIRONMENT, MAX_RESULT
from installer.assessment.windows import EvidenceError
from installer.calamares.lab.queue import PROJECT, RUN_NOTE, folder_requests, require_lab, windows_menu_helper


def reviewed_payload(payload):
    if not 0 < len(payload) <= MAX_RESULT:
        raise EvidenceError("The reviewed setup record is missing or too large.")
    note = json.loads(payload)
    if (not isinstance(note, dict) or set(note) != {"proposal", "share", "backup_acknowledged"}
            or note["backup_acknowledged"] is not True):
        raise EvidenceError("Review the setup and confirm your backup before installing.")
    proposal = note["proposal"]
    if (not isinstance(proposal, dict) or type(proposal.get("schema_version")) is not int
            or proposal["schema_version"] != 1
            or proposal.get("source") != "live" or proposal.get("blocker") is not None
            or not isinstance(proposal.get("plan"), dict) or not proposal["plan"]
            or proposal["plan"].get("windows_shrink") is not None):
        raise EvidenceError("The lab installer needs a verified existing-space proposal.")
    if note["share"] is not None and folder_requests(note) is None:
        raise EvidenceError("Review the Windows folder choices again.")
    return note


def launch(payload):
    live_media = require_lab()
    note = reviewed_payload(payload)
    if live_media:
        note["storage_backend"] = "sfdisk"
    windows_menu_helper()
    environment = dict(ENVIRONMENT)
    for name in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"):
        if name in os.environ:
            environment[name] = os.environ[name]
    if "DISPLAY" not in environment:
        raise EvidenceError("Open the installer from the lab's graphical session.")
    profile = PROJECT / "installer/calamares/lab/profile"
    if not (profile / "settings.conf").is_file():
        raise EvidenceError("The Calamares lab profile is unavailable.")
    descriptor = os.open(RUN_NOTE, os.O_WRONLY | os.O_NOFOLLOW | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(note, stream)
            stream.flush()
            os.fsync(stream.fileno())
        completed = subprocess.run(["/usr/bin/calamares", "-c", profile], cwd=PROJECT,
                                   env=environment, stdin=subprocess.DEVNULL, stdout=sys.stderr, check=False)
        if completed.returncode:
            raise EvidenceError("The Calamares window could not complete its session.")
    finally:
        RUN_NOTE.unlink()
    # Calamares may exit after cancel. Only its own final screen reports installation success.
    print('{"session_closed": true}')


if __name__ == "__main__":
    try:
        launch(sys.stdin.buffer.read(MAX_RESULT + 1))
    except (EvidenceError, OSError, TypeError, ValueError, KeyError, RecursionError) as error:
        print(str(error) if isinstance(error, EvidenceError) else "The installer session could not start.",
              file=sys.stderr)
        raise SystemExit(3)
