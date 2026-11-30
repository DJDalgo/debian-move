"""Build Calamares mount input after a new Debian partition has been verified."""

import argparse
import json
import re
from pathlib import Path

from installer.assessment.live import EFI_TYPE, GUID, MAX_RESULT
from installer.assessment.windows import EvidenceError

FAT_ID = re.compile(r"[0-9a-fA-F]{4}-[0-9a-fA-F]{4}")
LINUX_TYPES = {
    "0fc63daf-8483-4772-8e79-3d69d8477de4",
    "4f68bce3-e8cd-4db1-96e7-fbcaf984b709",
}


def mount_entry(partition, mount_point):
    part_uuid = partition["uuid"]
    filesystem_uuid = partition["filesystem_uuid"]
    filesystem = "fat32" if partition["filesystem"] == "vfat" else "ext4"
    pattern = FAT_ID if filesystem == "fat32" else GUID
    if (not GUID.fullmatch(part_uuid) or not filesystem_uuid
            or not pattern.fullmatch(filesystem_uuid) or partition["in_use"]):
        raise EvidenceError("An installation mount could not be identified safely.")
    return {
        "device": f"/dev/disk/by-partuuid/{part_uuid}",
        "partuuid": part_uuid,
        "uuid": filesystem_uuid,
        "claimed": True,
        "fs": filesystem,
        "fsName": filesystem,
        "mountPoint": mount_point,
    }


def mount_handoff(proposal, assessment):
    if (proposal.get("schema_version") != 1 or proposal.get("source") != "live"
            or proposal.get("blocker") is not None or not proposal.get("plan")
            or assessment.get("schema_version") != 1 or assessment.get("source") != "live"
            or not assessment.get("layout_complete") or assessment.get("firmware") != "uefi"
            or assessment.get("secure_boot") not in {"disabled", "unsupported"}):
        raise EvidenceError("The setup proposal and storage assessment require a fresh live check.")

    plan = proposal["plan"]
    preserved = plan["preserve"]
    candidates = [disk for disk in assessment["disks"] if disk["uuid"] == preserved["uuid"]]
    if len(candidates) != 1 or assessment["windows"] != [plan["windows"]]:
        raise EvidenceError("The reviewed Windows drive or startup files changed.")
    disk = candidates[0]
    disk_keys = ("uuid", "name", "sector_bytes", "total_sectors", "first_usable_lba",
                 "last_usable_lba", "writable", "removable")
    if any(disk[key] != preserved[key] for key in disk_keys):
        raise EvidenceError("The reviewed drive geometry changed.")

    previous = {entry["uuid"]: entry for entry in preserved["partitions"]}
    current = {entry["uuid"]: entry for entry in disk["partitions"]}
    if (len(previous) != len(preserved["partitions"]) or len(current) != len(disk["partitions"])
            or any(current.get(uuid) != entry for uuid, entry in previous.items())):
        raise EvidenceError("An existing Windows partition changed.")
    added = [entry for uuid, entry in current.items() if uuid not in previous]
    if len(added) != 1:
        raise EvidenceError("The new Debian partition could not be identified uniquely.")
    root = added[0]
    efi = previous[plan["windows"]["efi_uuid"]]
    if (root["start_lba"] != plan["debian_root_start_lba"]
            or root["sectors"] != plan["debian_root_sectors"]
            or root["filesystem"] != "ext4" or plan["debian_root_filesystem"] != "ext4"
            or root["type_uuid"] not in LINUX_TYPES
            or efi["type_uuid"] != EFI_TYPE or efi["filesystem"] != "vfat"):
        raise EvidenceError("The Debian or startup partition differs from the reviewed plan.")
    ids = [
        part["filesystem_uuid"].casefold()
        for candidate in assessment["disks"] for part in candidate["partitions"]
        if part.get("filesystem_uuid")
    ]
    for partition in (root, efi):
        if ids.count((partition.get("filesystem_uuid") or "").casefold()) != 1:
            raise EvidenceError("The installation filesystem identifier is ambiguous.")
    return {
        "firmwareType": "efi",
        "efiSystemPartition": "/boot/efi",
        "partitions": [mount_entry(root, "/"), mount_entry(efi, "/boot/efi")],
    }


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
