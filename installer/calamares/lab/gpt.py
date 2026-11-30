"""Sector-exact partition table changes for the disposable resize test workflow."""

import json
import stat
from pathlib import Path

from installer.assessment.live import GUID
from installer.assessment.windows import EvidenceError
from installer.calamares.lab.queue import DISK, require_lab, run

SFDISK = "/usr/sbin/sfdisk"
LINUX_TYPE = "0fc63daf-8483-4772-8e79-3d69d8477de4"
WRITE_OPTIONS = ("--lock=yes", "--wipe", "never", "--wipe-partitions", "never")


def geometry():
    run([SFDISK, "--verify", DISK])
    return json.loads(run([SFDISK, "--json", DISK]))["partitiontable"]


def geometry_rows(entries, keys):
    uuid, kind, start, length = keys
    return sorted((entry[uuid].lower(), entry[kind].lower(), entry[start], entry[length]) for entry in entries)


def allocate_debian(plan):
    """Create and format the one reviewed Linux partition using the resize lab backend."""
    require_lab()
    before = geometry()
    preserve = plan["preserve"]
    rows = before["partitions"]
    if (before["id"].lower() != preserve["uuid"] or before["label"] != "gpt"
            or before["unit"] != "sectors" or before["sectorsize"] != preserve["sector_bytes"]
            or before["firstlba"] != preserve["first_usable_lba"] or before["lastlba"] != preserve["last_usable_lba"]
            or geometry_rows(rows, ("uuid", "type", "start", "size"))
            != geometry_rows(preserve["partitions"], ("uuid", "type_uuid", "start_lba", "sectors"))):
        raise EvidenceError("The reviewed GPT records changed before creating Debian space.")
    first, length = plan["debian_root_start_lba"], plan["debian_root_sectors"]
    if (plan["debian_root_filesystem"] != "ext4" or type(first) is not int or type(length) is not int or length <= 0
            or not before["firstlba"] <= first <= first + length - 1 <= before["lastlba"]
            or any(first < row["start"] + row["size"] and row["start"] < first + length for row in rows)):
        raise EvidenceError("The new Debian partition would overlap an existing partition.")
    run([SFDISK, *WRITE_OPTIONS, "--append", DISK],
        payload=f"start={first},size={length},type={LINUX_TYPE}\n".encode("ascii"), timeout=90)
    run(["/usr/bin/udevadm", "settle"])
    after = geometry()
    new = [row for row in after["partitions"] if row not in rows]
    if (len(new) != 1 or {**after, "partitions": [row for row in after["partitions"] if row not in new]} != before
            or new[0]["start"] != first or new[0]["size"] != length
            or new[0]["type"].lower() != LINUX_TYPE or not GUID.fullmatch(new[0]["uuid"].lower())
            or new[0]["node"] != f"{DISK}5"):
        raise EvidenceError("Could not verify creation of the one approved Linux partition.")
    uuid = new[0]["uuid"].lower()
    link = Path("/dev/disk/by-partuuid") / uuid
    if (link.resolve(strict=True) != Path(new[0]["node"]) or not stat.S_ISBLK(link.stat().st_mode)
            or run(["/usr/sbin/blockdev", "--getsize64", link]).strip()
            != str(length * preserve["sector_bytes"]).encode("ascii")):
        raise EvidenceError("The new Debian partition has an unexpected device identity or size.")
    run(["/usr/sbin/mkfs.ext4", link], timeout=180)
    run(["/usr/bin/udevadm", "settle"])
