"""Build Calamares mount input after a new Debian partition has been verified."""

import argparse
import json
import os
import subprocess
from pathlib import Path

from installer.assessment.live import MAX_RESULT
from installer.assessment.windows import EvidenceError

def partitions_after_resize(plan):
    partitions = plan["preserve"]["partitions"]
    resize = plan.get("windows_shrink")
    if resize is None:
        return partitions
    windows_uuid = plan["windows"]["system_uuid"]
    matching = [part for part in partitions if part["uuid"] == windows_uuid]
    if (not isinstance(resize, dict) or set(resize) != {"partition_uuid", "original_sectors", "new_sectors"}
            or resize["partition_uuid"] != windows_uuid or len(matching) != 1
            or type(resize["original_sectors"]) is not int or type(resize["new_sectors"]) is not int
            or resize["original_sectors"] != matching[0]["sectors"]
            or not 0 < resize["new_sectors"] < resize["original_sectors"]
            or plan["debian_root_start_lba"] != matching[0]["start_lba"] + resize["new_sectors"]):
        raise EvidenceError("The reviewed Windows partition change is invalid.")
    return [dict(part, sectors=resize["new_sectors"]) if part["uuid"] == windows_uuid else part
            for part in partitions]


def mount_handoff(proposal, assessment):
    return verify_record("installer-handoff", json.dumps({"proposal": proposal, "assessment": assessment}).encode())


def verify_record(command, payload):
    cli = Path("/usr/bin/debian-move")
    local = Path(__file__).resolve().parents[2] / "target/debug" / ("debian-move.exe" if os.name == "nt" else "debian-move")
    if local.is_file():
        cli = local
    try:
        completed = subprocess.run(
            [cli, command], input=payload, capture_output=True, check=False, timeout=30,
        )
        if completed.returncode:
            raise EvidenceError(completed.stderr.decode("utf-8", errors="replace").strip()
                                or "The reviewed installer record could not be verified.")
        return json.loads(completed.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise EvidenceError("The Debian Move installer verifier is unavailable.") from error


def read_json(path):
    with path.open("rb") as opened:
        payload = opened.read(MAX_RESULT + 1)
    if len(payload) > MAX_RESULT:
        raise EvidenceError("The storage record is too large.")
    return json.loads(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proposal", type=Path)
    parser.add_argument("assessment", type=Path)
    args = parser.parse_args()
    try:
        report = read_json(args.assessment)
        print(json.dumps(mount_handoff(read_json(args.proposal), report["evidence"]), indent=2))
        return 0
    except (EvidenceError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(3, str(error) + "\n" if isinstance(error, EvidenceError)
                    else "Could not read the reviewed storage records.\n")


if __name__ == "__main__":
    raise SystemExit(main())
