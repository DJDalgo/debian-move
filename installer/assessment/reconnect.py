"""One bounded retry trigger. No user-supplied commands, device names or paths."""

import os
from pathlib import Path
import subprocess

from installer.assessment.runtime import CONFIG, STATE
from apps import diagnostics

IMPORT = CONFIG.with_name("import.json")
SHARE = "debian-move-share.service"
COPY = "debian-move-import.service"
TRIGGER = "debian-move-reconnect.service"


def rules(volumes):
    from installer.assessment.runtime import valid_identity
    if not all(valid_identity(volume) for volume in volumes):
        raise ValueError("Invalid Windows identity")
    return "".join(sorted({
        f'SUBSYSTEM=="block", ENV{{ID_PART_ENTRY_UUID}}=="{item["partition_uuid"]}", '
        f'ENV{{ID_FS_UUID}}=="{item["filesystem_uuid"]}", ENV{{UDISKS_AUTO}}="0", '
        'TAG+="systemd", ENV{SYSTEMD_WANTS}+="debian-move-reconnect.service"\n'
        for item in volumes
    }))


def path_unit(uid):
    if type(uid) is not int or not 1000 <= uid < 2**32 - 1:
        raise ValueError("Invalid target account")
    return f"""[Unit]
Description=Notice a request to check approved Windows folders

[Path]
PathChanged=/run/user/{uid}/debian-move-reconnect
Unit={TRIGGER}
TriggerLimitIntervalSec=60s
TriggerLimitBurst=30

[Install]
WantedBy=multi-user.target
"""


def operation(sharing, pending, service_state, folders):
    if not sharing:
        return ["start", COPY] if pending else []
    if service_state in ("inactive", "failed"):
        return ["start", SHARE]
    if service_state == "active" and any(v.get("state") == "blocked" for v in folders.values()):
        return ["reload", SHARE]
    return []


def run():
    if os.geteuid() != 0:
        return 2
    state = subprocess.run(["/usr/bin/systemctl", "show", "-p", "ActiveState", "--value", SHARE],
                           timeout=12, capture_output=True, text=True, check=False)
    args = operation(CONFIG.is_file(), IMPORT.is_file(), state.stdout.strip(),
                     diagnostics.read(STATE / "folders.json").get("folders", {}))
    if args:
        diagnostics.record("reconnect", "started", directory=diagnostics.INSTALLED, device="windows")
        return subprocess.run(["/usr/bin/systemctl", "--no-block", *args], timeout=12, check=False).returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
