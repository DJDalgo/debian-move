"""Add one sector-exact Linux partition while preserving the original GPT records."""

import json
import os
import stat
import subprocess
from pathlib import Path
from uuid import uuid4

from installer.assessment.windows import EvidenceError
from installer.assessment.region import extent
from installer.calamares.lab.signatures import prepare_region
from installer.assessment.live import ENVIRONMENT
from installer.calamares.lab.queue import run

SFDISK = "/usr/sbin/sfdisk"
LINUX_TYPE = "0fc63daf-8483-4772-8e79-3d69d8477de4"
WRITE_OPTIONS = ("--lock=yes", "--wipe", "never", "--wipe-partitions", "never")


def geometry(disk):
    run([SFDISK, "--verify", disk])
    return json.loads(run([SFDISK, "--json", disk]))["partitiontable"]


def geometry_rows(entries, keys):
    uuid, kind, start, length = keys
    return sorted((entry[uuid].lower(), entry[kind].lower(), entry[start], entry[length]) for entry in entries)


def verified_geometry(preserve, disk):
    before = geometry(disk)
    if (before["id"].lower() != preserve["uuid"] or before["label"] != "gpt"
            or before["unit"] != "sectors" or before["sectorsize"] != preserve["sector_bytes"]
            or before["firstlba"] != preserve["first_usable_lba"] or before["lastlba"] != preserve["last_usable_lba"]
            or geometry_rows(before["partitions"], ("uuid", "type", "start", "size"))
            != geometry_rows(preserve["partitions"], ("uuid", "type_uuid", "start_lba", "sectors"))):
        raise EvidenceError("The reviewed GPT records changed before partitioning.")
    return before


def check_empty_extent(disk, first, length, sector_bytes):
    """Look for residual filesystems before creating an entry in unallocated space."""
    offset, size = first * sector_bytes, length * sector_bytes
    try:
        descriptor = os.open(disk, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            for position in (offset, offset + size - sector_bytes):
                if len(os.pread(descriptor, sector_bytes, position)) != sector_bytes:
                    raise EvidenceError("The proposed space for Debian could not be read.")
        finally:
            os.close(descriptor)
        probe = subprocess.run(
            ["/usr/sbin/blkid", "--probe", "--offset", str(offset), "--size", str(size),
             "--output", "export", disk], env=ENVIRONMENT, timeout=60, check=False,
            stdin=subprocess.DEVNULL, capture_output=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise EvidenceError("Setup could not verify the proposed space for Debian.") from error
    if probe.returncode == 0:
        raise EvidenceError("The proposed space still contains a filesystem signature. "
                            "Setup stopped before creating the Debian partition. Check this space first.")
    if probe.returncode != 2 or probe.stdout or probe.stderr:
        raise EvidenceError("Setup could not confirm that the proposed space is unused.")


def allocate_debian(plan, *, target, preserved_partitions=None, transaction=None, consent=None):
    """Create and format only the reviewed Linux partition."""
    disk = target.path
    preserve = plan["preserve"]
    if preserved_partitions is not None:
        preserve = dict(preserve, partitions=preserved_partitions)
    before = verified_geometry(preserve, disk)
    rows = before["partitions"]
    first, length = plan["debian_root_start_lba"], plan["debian_root_sectors"]
    if (plan["debian_root_filesystem"] != "ext4" or type(first) is not int or type(length) is not int or length <= 0
            or not before["firstlba"] <= first <= first + length - 1 <= before["lastlba"]
            or any(first < row["start"] + row["size"] and row["start"] < first + length for row in rows)):
        raise EvidenceError("The new Debian partition would overlap an existing partition.")
    if transaction is None:
        raise EvidenceError("A verified recovery record is required before partition creation.")

    def revalidate():
        if target != target.identify(preserve, run) or geometry(disk) != before:
            raise EvidenceError("The selected drive changed while checking the proposed space.")

    uuid = str(uuid4())
    selected = extent(preserve, first, length)
    prepare_region(target, preserve, selected, consent, transaction, revalidate)
    transaction.update("creating", root=uuid)
    check_empty_extent(disk, first, length, preserve["sector_bytes"])
    if target != target.identify(preserve, run):
        raise EvidenceError("The reviewed installation drive changed before partitioning.")
    if geometry(disk) != before:
        raise EvidenceError("The drive layout changed while checking the proposed space.")
    run([SFDISK, *WRITE_OPTIONS, "--append", disk],
        payload=f"start={first},size={length},type={LINUX_TYPE},uuid={uuid}\n".encode("ascii"), timeout=None)
    run(["/usr/bin/udevadm", "settle"])
    after = geometry(disk)
    new = [row for row in after["partitions"] if row not in rows]
    if (len(new) != 1 or {**after, "partitions": [row for row in after["partitions"] if row not in new]} != before
            or new[0]["start"] != first or new[0]["size"] != length
            or new[0]["type"].lower() != LINUX_TYPE or new[0]["uuid"].lower() != uuid):
        raise EvidenceError("Could not verify creation of the one approved Linux partition.")
    transaction.update("created")
    link = Path("/dev/disk/by-partuuid") / uuid
    target.check_partition(uuid, new[0]["node"])
    signatures = json.loads(run(["/usr/sbin/wipefs", "--no-act", "--json", link]))["signatures"]
    if signatures:
        raise EvidenceError("The new partition contains older filesystem data. Debian did not format it.")
    if (link.resolve(strict=True) != Path(new[0]["node"]) or not stat.S_ISBLK(link.stat().st_mode)
            or run(["/usr/sbin/blockdev", "--getsize64", link]).strip()
            != str(length * preserve["sector_bytes"]).encode("ascii")):
        raise EvidenceError("The new Debian partition has an unexpected device identity or size.")
    transaction.update("formatting")
    target.check_partition(uuid, new[0]["node"])
    if (target != target.identify(preserve, run) or geometry(disk) != after
            or json.loads(run(["/usr/sbin/wipefs", "--no-act", "--json", link]))["signatures"]):
        raise EvidenceError("The newly created partition changed before formatting.")
    run(["/usr/sbin/mkfs.ext4", link], timeout=None)
    run(["/usr/bin/udevadm", "settle"])
    target.check_partition(uuid, new[0]["node"])
    if (geometry(disk) != after
            or run(["/usr/sbin/blkid", "--probe", "-s", "TYPE", "-o", "value", link]).strip() != b"ext4"):
        raise EvidenceError("The new Debian filesystem could not be verified.")
    transaction.update("formatted")
