"""Transfer an approved setup to Calamares in the disposable installation lab."""

import json
import os
import subprocess
import sys

from apps.appbridge import selection
from installer.assessment.live import ENVIRONMENT, MAX_RESULT
from installer.assessment.windows import EvidenceError
from installer.calamares.handoff import partitions_after_resize, verify_record
from installer.calamares.lab.queue import (
    COMPLETION, PROJECT, RUN_NOTE, finish_request, folder_requests, installer_mode, reviewed_note, windows_menu_helper,
)


def reviewed_payload(payload):
    if not 0 < len(payload) <= MAX_RESULT:
        raise EvidenceError("The reviewed setup record is missing or too large.")
    note = verify_record("installer-approval", payload)
    proposal = note["proposal"]
    if proposal["plan"].get("windows_shrink") is not None:
        partitions_after_resize(proposal["plan"])
    if note["share"] is not None and folder_requests(note) is None:
        raise EvidenceError("Review the Windows folder choices again.")
    selection(note)
    return note


def launch(payload):
    mode = installer_mode()
    if COMPLETION.exists():
        raise EvidenceError("Installation already finished. Restart this computer and remove the USB.")
    note = reviewed_payload(payload)
    if mode != "hardware" and note["proposal"]["plan"].get("windows_shrink") is not None:
        raise EvidenceError("Windows resize requires the hardware installer image.")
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
        digest = reviewed_note()[1]
        completed = subprocess.run(["/usr/bin/calamares", "-c", profile], cwd=PROJECT,
                                   env=environment, stdin=subprocess.DEVNULL, stdout=sys.stderr, check=False)
        if completed.returncode:
            raise EvidenceError("The Calamares window could not complete its session.")
    finally:
        RUN_NOTE.unlink()
    # A zero exit code also covers cancellation. Only the verified last job
    # can confirm success for this particular approval.
    result = {"session_closed": True}
    if COMPLETION.is_file():
        marker = json.loads(COMPLETION.read_text())
        if marker.get("approval") == digest:
            result.update(installed=True, restarting=marker.get("restarting") is True,
                          windows_check=marker.get("windows_check") is True,
                          automatic=marker.get("automatic") is True)
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        if sys.argv[1:] in (["--restart-windows"], ["--restart-menu"]):
            print(json.dumps(finish_request(sys.argv[1] == "--restart-windows")))
        elif len(sys.argv) == 1:
            launch(sys.stdin.buffer.read(MAX_RESULT + 1))
        else:
            raise SystemExit(2)
    except (EvidenceError, OSError, TypeError, ValueError, KeyError, RecursionError) as error:
        print(str(error) if isinstance(error, EvidenceError) else "The installer session could not start.",
              file=sys.stderr)
        raise SystemExit(3)
