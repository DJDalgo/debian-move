"""Resize a verified Windows volume as part of an approved installation."""

import os
import struct
import subprocess

from apps import diagnostics
from installer.assessment.live import ENVIRONMENT, NTFS_CHECK
from installer.assessment.ntfs import refusal_code

from installer.assessment.ntfs import NTFS_RESIZE, ResizeRefused, simulate_resize
from installer.assessment.runtime import verified_volume
from installer.assessment.windows import EvidenceError
from installer.calamares.handoff import partitions_after_resize
from installer.calamares.lab.gpt import SFDISK, WRITE_OPTIONS, geometry, verified_geometry
from installer.calamares.lab.queue import LAB, run, verify_ntfs


def ntfs_size(device, sector, limit):
    with device.open("rb") as stream:
        boot = stream.read(512)
    if (len(boot) != 512 or boot[3:11] != b"NTFS    " or boot[510:512] != b"\x55\xaa"
            or struct.unpack_from("<H", boot, 11)[0] != sector):
        raise ResizeRefused("R09")
    actual = (struct.unpack_from("<Q", boot, 40)[0] + 1) * sector
    if not sector < actual <= limit:
        raise ResizeRefused("R09")
    return actual


def resize_tool(argv):
    # Private in-memory live logs retain both streams. The opt-in ZIP exports only categories.
    process = subprocess.run(argv, input=b"y\n", stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=ENVIRONMENT, timeout=None, check=False)
    for name in ("stdout", "stderr"):
        with (LAB / ("ntfsresize." + name)).open("xb") as file:
            file.write(getattr(process, name))
    diagnostics.record("resize", "failed" if process.returncode else "ok", process.returncode, device="windows")
    if process.returncode or b"ERROR:" in process.stdout + process.stderr:
        raise ResizeRefused(refusal_code(process.stdout + process.stderr))


def resize_windows(plan, target, device, transaction=None):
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

    def recheck_windows():
        try:
            if target != target.identify(preserved, run) or geometry(target.path) != before:
                raise EvidenceError("The disk changed during the Windows resize checks.")
            target.check_partition(uuid, device)
            if (verified_volume(identity) != device
                    or run(["/usr/sbin/blockdev", "--getsize64", device]).strip() != old_size):
                raise EvidenceError("The Windows volume changed before its resize.")
        except (OSError, EvidenceError) as error:
            raise ResizeRefused("R11") from error
        verify_ntfs(device)

    partition_command = [SFDISK, *WRITE_OPTIONS, "-N", number, target.path]
    partition_input = f"size={resize['new_sectors']}\n".encode("ascii")
    resize_command = [NTFS_RESIZE, "--no-progress-bar", "--size", str(new_size), device]
    run([*partition_command, "--no-act"], payload=partition_input, timeout=90)
    # Even --no-act can issue BLKRRPART. The partition node and its by-partuuid
    # link briefly disappear while udev handles the remove/add events.
    try:
        run(["/usr/bin/udevadm", "settle", "--timeout=30"], timeout=35)
    except EvidenceError as error:
        raise ResizeRefused("R11") from error
    recheck_windows()
    simulated = simulate_resize(device, resize["original_sectors"] * sector_bytes, new_size, sector_bytes)
    recheck_windows()
    if transaction is None or transaction.value["original_ntfs_bytes"] != ntfs_size(
            device, sector_bytes, int(old_size)):
        raise EvidenceError("The reviewed filesystem size or recovery journal changed.")
    with (LAB / f"resize-started-{preserved['uuid']}").open("x", encoding="ascii") as marker:
        marker.write(f"{uuid} {new_size}\n")
        marker.flush()
        os.fsync(marker.fileno())

    try:
        # A long relocation must finish without a process timeout interrupting NTFS writes.
        transaction.update("shrinking")
        recheck_windows()
        resize_tool(resize_command)
        if target != target.identify(preserved, run) or geometry(target.path) != before:
            raise EvidenceError("The partition table changed while NTFS was resized.")
        target.check_partition(uuid, device)
        if ntfs_size(device, sector_bytes, int(old_size)) != simulated or simulated > new_size:
            raise EvidenceError("The resized filesystem does not fit the approved Windows partition.")
        transaction.update("shrunk", ntfs_bytes=simulated)
        transaction.update("changing_table")
        target.check_partition(uuid, device)
        if (target.identify(preserved, run) != target or geometry(target.path) != before
                or verified_volume(identity) != device or ntfs_size(device, sector_bytes, int(old_size)) != simulated):
            raise EvidenceError("The Windows volume changed before updating the partition table.")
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
        if ntfs_size(device, sector_bytes, new_size) != simulated:
            raise ResizeRefused("R09")
        health = subprocess.run([NTFS_CHECK, device], stdin=subprocess.DEVNULL, capture_output=True,
                                env=ENVIRONMENT, timeout=90, check=False)
        diagnostics.record("windows_check", "needs_windows" if health.returncode == 3 else
                           "ok" if not health.returncode else "blocked", health.returncode, device="windows")
        if health.returncode not in (0, 3):
            raise EvidenceError("The resized volume needs a manual Windows check.")
        transaction.update("prepared", verify_windows=health.returncode == 3)
    except (EvidenceError, OSError, subprocess.SubprocessError) as error:
        transaction.fail(error.code if isinstance(error, ResizeRefused) else "resize")
        detail = str(error) + " " if isinstance(error, EvidenceError) else ""
        raise EvidenceError(detail + "Windows resizing stopped after changes began. Start Windows and check its drive "
                            "before attempting another Debian installation.") from error
    return partitions
