"""Probe NTFS and verify a resize on the tagged disposable Windows fixture."""

import argparse
import json
import os
import struct
import sys
from pathlib import Path

from installer.assessment.live import BASIC_DATA, MAX_RESULT, NTFS_RESIZE as NTFSRESIZE, parse_resize_info
from installer.assessment.runtime import verified_volume
from installer.assessment.windows import EvidenceError
from installer.calamares.handoff import partitions_after_resize
from installer.calamares.lab.gpt import SFDISK, WRITE_OPTIONS, geometry, verified_geometry
from installer.calamares.lab.queue import DISK, LAB, PROJECT, assessment, require_lab, run

GIB = 1024**3


def resize_windows(plan, target, device):
    """Apply the Windows change from an already revalidated Move Core plan."""
    partitions = partitions_after_resize(plan)
    resize = plan["windows_shrink"]
    preserved = plan["preserve"]
    uuid = resize["partition_uuid"]
    windows = next(row for row in partitions if row["uuid"] == uuid)
    before = verified_geometry(preserved, target.path)
    rows = [row for row in before["partitions"] if row["uuid"].lower() == uuid]
    target.check_partition(uuid, device)
    disk_name, partition_name = target.path.name, device.name
    prefix = f"{disk_name}p" if disk_name.startswith("nvme") else disk_name
    number = partition_name.removeprefix(prefix)
    if (len(rows) != 1 or rows[0]["node"] != str(device) or not partition_name.startswith(prefix)
            or not number.isascii() or not number.isdecimal() or int(number) < 1):
        raise EvidenceError("The reviewed Windows partition number could not be verified.")
    sector_bytes = preserved["sector_bytes"]
    old_size = str(resize["original_sectors"] * sector_bytes).encode("ascii")
    new_size = resize["new_sectors"] * sector_bytes
    identity = {"partition_uuid": uuid, "filesystem_uuid": windows["filesystem_uuid"]}
    if verified_volume(identity) != device or run(["/usr/sbin/blockdev", "--getsize64", device]).strip() != old_size:
        raise EvidenceError("The Windows volume changed before its resize.")

    partition_command = [SFDISK, *WRITE_OPTIONS, "-N", number, target.path]
    partition_input = f"size={resize['new_sectors']}\n".encode("ascii")
    resize_command = [NTFSRESIZE, "--no-progress-bar", "--size", str(new_size), device]
    run([*partition_command, "--no-act"], payload=partition_input, timeout=90)
    run([*resize_command, "--no-action"], timeout=300)

    if target != target.identify(preserved, run) or geometry(target.path) != before:
        raise EvidenceError("The disk changed during the Windows resize checks.")
    target.check_partition(uuid, device)
    run([PROJECT / "bin/debian-move-ntfs-check", device])
    with (LAB / f"resize-started-{preserved['uuid']}").open("x", encoding="ascii") as marker:
        marker.write(f"{uuid} {new_size}\n")
        marker.flush()
        os.fsync(marker.fileno())

    try:
        # A long relocation must finish without a process timeout interrupting NTFS writes.
        run(resize_command, payload=b"y\n", timeout=None)
        if target != target.identify(preserved, run) or geometry(target.path) != before:
            raise EvidenceError("The partition table changed while NTFS was resized.")
        target.check_partition(uuid, device)
        with device.open("rb") as volume:
            boot = volume.read(512)
        if (len(boot) != 512 or boot[3:11] != b"NTFS    "
                or struct.unpack_from("<H", boot, 11)[0] != sector_bytes
                or not 0 < struct.unpack_from("<Q", boot, 40)[0] * sector_bytes < new_size):
            raise EvidenceError("The resized filesystem does not fit the approved Windows partition.")
        run(partition_command, payload=partition_input, timeout=None)
        run(["/usr/bin/udevadm", "settle"])
        expected = dict(before, partitions=[
            dict(row, size=resize["new_sectors"]) if row["uuid"].lower() == uuid else row
            for row in before["partitions"]
        ])
        target.check_partition(uuid, device)
        if (geometry(target.path) != expected or verified_volume(identity) != device
                or run(["/usr/sbin/blockdev", "--getsize64", device]).strip() != str(new_size).encode("ascii")):
            raise EvidenceError("The new partition table does not match the reviewed Windows resize.")
    except (EvidenceError, OSError) as error:
        raise EvidenceError("Windows resizing stopped after changes began. Start Windows and check its drive "
                            "before attempting another Debian installation.") from error
    return partitions


def probe(evidence):
    if not evidence["layout_complete"] or len(evidence["windows"]) != 1:
        raise EvidenceError("A single Windows installation on a verified drive is required.")
    windows = evidence["windows"][0]
    disks = [disk for disk in evidence["disks"] if disk["uuid"] == windows["disk_uuid"]]
    if len(disks) != 1 or disks[0]["name"] != Path(DISK).name:
        raise EvidenceError("The verified Windows installation is outside the disposable fixture.")
    disk = disks[0]
    matching = [part for part in disk["partitions"] if part["uuid"] == windows["system_uuid"]]
    if (len(matching) != 1 or not disk["writable"] or disk["removable"]
            or disk["sector_bytes"] not in (512, 4096) or any(p["in_use"] for p in disk["partitions"])):
        raise EvidenceError("The Windows fixture geometry or mount state cannot be verified.")
    partition = matching[0]
    if partition["type_uuid"] != BASIC_DATA or partition["filesystem"] != "ntfs":
        raise EvidenceError("The Windows fixture partition must contain plain NTFS.")
    identity = {"partition_uuid": partition["uuid"], "filesystem_uuid": partition["filesystem_uuid"]}
    path = verified_volume(identity)
    if path != Path(f"{DISK}3"):
        raise EvidenceError("The lab expects Windows in partition three of the disposable image.")
    run([PROJECT / "bin/debian-move-ntfs-check", path])
    device_bytes = disk["sector_bytes"] * partition["sectors"]
    output = run([NTFSRESIZE, "--info", "--no-progress-bar", path], timeout=300)
    minimum = parse_resize_info(output, device_bytes)
    return {**identity, "disk_uuid": disk["uuid"], "device_bytes": device_bytes, "minimum_bytes": minimum}


def proof_plan(remaining_gib):
    evidence = assessment()["evidence"]
    resize = probe(evidence)
    before = geometry()
    new_bytes = remaining_gib * GIB
    if not max(32 * GIB, resize["minimum_bytes"] + 8 * GIB) <= new_bytes < resize["device_bytes"]:
        raise EvidenceError("The proposed Windows size is outside the verified capacity with headroom.")
    system = [row for row in before["partitions"] if row["uuid"].lower() == resize["partition_uuid"]]
    if (before["id"].lower() != resize["disk_uuid"] or len(system) != 1
            or system[0]["node"] != f"{DISK}3"
            or system[0]["size"] * before["sectorsize"] != resize["device_bytes"]):
        raise EvidenceError("The partition table changed while checking NTFS.")
    run([NTFSRESIZE, "--no-action", "--no-progress-bar", "--size", str(new_bytes), system[0]["node"]], timeout=300)
    return {"schema_version": 1, "remaining_gib": remaining_gib, "ntfs_resize": resize, "before": before}


def apply_proof(review):
    if (not isinstance(review, dict) or type(review.get("remaining_gib")) is not int
            or not 32 <= review["remaining_gib"] <= 112 or proof_plan(review["remaining_gib"]) != review):
        raise EvidenceError("The fresh read-only resize plan differs from the reviewed proof.")
    if geometry() != review["before"]:
        raise EvidenceError("The Windows table changed before the test write.")
    path = verified_volume(review["ntfs_resize"])
    run([PROJECT / "bin/debian-move-ntfs-check", path])
    # A restart must use a new disposable overlay, even when the command fails.
    with (LAB / "resize-proof-started.json").open("x", encoding="utf-8") as record:
        json.dump(review, record)
        record.flush()
        os.fsync(record.fileno())
    target = review["remaining_gib"] * GIB
    run([NTFSRESIZE, "--no-progress-bar", "--size", str(target), path], payload=b"y\n", timeout=600)
    with path.open("rb") as volume:
        boot = volume.read(512)
    sector_bytes = review["before"]["sectorsize"]
    if (len(boot) != 512 or boot[3:11] != b"NTFS    " or struct.unpack_from("<H", boot, 11)[0] != sector_bytes
            or not 0 < struct.unpack_from("<Q", boot, 40)[0] * sector_bytes < target
            or geometry() != review["before"]):
        raise EvidenceError("The resized NTFS filesystem or original partition table could not be verified.")
    require_lab()
    new_sectors = target // sector_bytes
    run([SFDISK, *WRITE_OPTIONS, "-N", "3", DISK],
        payload=f"size={new_sectors}\n".encode("ascii"), timeout=90)
    run(["/usr/bin/udevadm", "settle"])
    expected = dict(review["before"], partitions=[
        dict(row, size=new_sectors) if row["node"] == str(path) else row
        for row in review["before"]["partitions"]
    ])
    if geometry() != expected:
        raise EvidenceError("The resulting table differs from the approved partition-length change.")
    # ntfsresize schedules a Windows consistency check. Leave the volume untouched.
    print("The reviewed Windows fixture partition was shortened. Windows must now complete its disk check.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--probe", action="store_true", help="Print assessment with verified NTFS limits")
    action.add_argument("--proof-gib", type=int, help="Dry-run an exact Windows partition size in the lab")
    action.add_argument("--apply-proof", action="store_true", help="Apply a reviewed fixture proof from stdin")
    parser.add_argument("--backup-acknowledged", action="store_true", help="Confirm the disposable backing image is retained")
    args = parser.parse_args()
    try:
        require_lab()
        if args.probe:
            report = assessment()["evidence"]
            report["ntfs_resize"] = probe(report)
            print(json.dumps(report))
        elif args.proof_gib is not None:
            if not 32 <= args.proof_gib <= 112:
                raise EvidenceError("Choose between 32 and 112 GiB for the fixture.")
            print(json.dumps(proof_plan(args.proof_gib), indent=2))
        elif args.backup_acknowledged:
            data = sys.stdin.buffer.read(MAX_RESULT + 1)
            if len(data) > MAX_RESULT:
                raise EvidenceError("The reviewed resize record is too large.")
            apply_proof(json.loads(data))
        else:
            raise EvidenceError("The fixture resize requires an explicit backup acknowledgement.")
    except (EvidenceError, KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(3, str(error) + "\n" if isinstance(error, EvidenceError)
                    else "Could not verify the disposable resize record.\n")


if __name__ == "__main__":
    main()
