"""Read-only, byte-bounded inspection of the exact gap selected by Move Core."""

from dataclasses import dataclass
import hashlib
import os
import re
import subprocess

from installer.assessment.windows import EvidenceError

# Only singleton, known magic ranges can ever be offered for removal.
# Container, partition table, RAID, encrypted and multi-copy formats require review.
MAGIC = {
    "ext2": (1080, b"\x53\xef"), "ext3": (1080, b"\x53\xef"), "ext4": (1080, b"\x53\xef"),
    "ntfs": (3, b"NTFS    "), "xfs": (0, b"XFSB"),
}
SUPPORTED = frozenset(MAGIC)
BINARY_MIB = 1024**2


@dataclass(frozen=True)
class Region:
    disk: str
    start: int
    count: int
    sector: int

    @property
    def offset(self):
        return self.start * self.sector

    @property
    def size(self):
        return self.count * self.sector

    def binding(self, kind, fingerprint):
        return {"disk": self.disk, "start": self.start, "count": self.count,
                "sector": self.sector, "kind": kind, "fingerprint": fingerprint}


def extent(disk, start, count):
    sector = disk["sector_bytes"]
    total, lo, hi = disk["total_sectors"], disk["first_usable_lba"], disk["last_usable_lba"]
    if (any(type(n) is not int for n in (sector, start, count, total, lo, hi))
            or sector not in (512, 4096) or not 1 < lo <= start < start + count <= hi + 1 < total
            or total * sector > 2**63 - 1 or (start * sector) % BINARY_MIB or (count * sector) % BINARY_MIB
            or not disk["writable"] or disk["removable"]):
        raise EvidenceError("The Debian region is outside the verified, aligned GPT space.")
    end = lo
    seen = set()
    for part in sorted(disk["partitions"], key=lambda p: p["start_lba"]):
        first, length = part["start_lba"], part["sectors"]
        if (type(first) is not int or type(length) is not int or part["in_use"] is not False
                or part["uuid"] in seen or not end <= first < first + length <= hi + 1
                or first < start + count and start < first + length):
            raise EvidenceError("The proposed space overlaps a partition or the drive is in use.")
        seen.add(part["uuid"])
        end = first + length
    return Region(disk["uuid"], start, count, sector)


def inspect(fd, region):
    """blkid is constrained to the interval. Its labels and UUIDs never reach the UI."""
    first = os.pread(fd, 4096, region.offset)
    last = os.pread(fd, 4096, region.offset + region.size - 4096)
    if len(first) != 4096 or len(last) != 4096:
        raise EvidenceError("The selected Debian space could not be read.")
    try:
        job = subprocess.run(
            ["/usr/sbin/blkid", "--probe", "--offset", str(region.offset), "--size", str(region.size),
             "--output", "export", f"/proc/self/fd/{fd}"],
            pass_fds=(fd,), env={"PATH": "/usr/sbin:/usr/bin", "LC_ALL": "C"},
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise EvidenceError("Could not check the selected space for old filesystems.") from error
    if job.returncode == 2 and not job.stdout and not job.stderr:
        return region.binding("empty", "")
    matches = re.findall(rb"^TYPE=([A-Za-z0-9._-]{1,64})$", job.stdout, re.M)
    if (job.returncode or job.stderr or len(matches) != 1 or b"PTTYPE=" in job.stdout
            or b"USAGE=filesystem" not in job.stdout.splitlines()):
        raise EvidenceError("The selected space contains conflicting, encrypted or managed storage metadata. "
                            "No signatures will be removed. Choose other space or export diagnostics.")
    kind = matches[0].decode("ascii")
    if kind not in MAGIC:
        raise EvidenceError("This previous filesystem cannot be cleared automatically. Choose other space.")
    offset, magic = MAGIC[kind]
    if first[offset:offset+len(magic)] != magic:
        raise EvidenceError("The previous filesystem marker could not be confirmed.")
    if kind == "ntfs":
        # A stale NTFS boot sector ends in 55 AA, also recognised as a DOS label
        # after the OEM marker is gone. Never remove a non-empty partition table.
        width = int.from_bytes(first[11:13], "little")
        length = int.from_bytes(first[40:48], "little") + 1
        if (width != region.sector or not 1 < length <= region.count
                or first[446:510] != bytes(64) or first[510:512] != b"\x55\xaa"):
            raise EvidenceError("The previous NTFS boot sector could contain a partition table. Setup stopped.")
    token = hashlib.sha256(first + last).hexdigest()
    return region.binding(kind, token)


def inspect_gap(plan):
    disk = plan["preserve"]
    if plan.get("windows_shrink") or not re.fullmatch(r"sd[a-z]+|nvme[0-9]+n[0-9]+", disk["name"]):
        raise EvidenceError("Only a verified unallocated region can be inspected.")
    selected = extent(disk, plan["debian_root_start_lba"], plan["debian_root_sectors"])
    fd = os.open("/dev/" + disk["name"], os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        return inspect(fd, selected)
    finally:
        os.close(fd)


def consent_matches(binding, approved):
    if not isinstance(approved, dict) or set(approved) != set(binding):
        return False
    if any(type(approved[k]) is not int for k in ("start", "count", "sector")):
        return False
    if binding["kind"] not in SUPPORTED:
        return False
    if approved == binding:
        return True
    # Conditional authorization before a shrink is restricted to the ext family.
    return (binding["kind"] in ("ext2", "ext3", "ext4")
            and approved == dict(binding, kind="ext_after_resize", fingerprint=""))
