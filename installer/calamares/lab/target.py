"""Verify the approved internal disk before each destructive storage operation."""

import json
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from installer.assessment.live import GUID
from installer.assessment.windows import EvidenceError

INTERNAL_DISK = re.compile(r"(?:sd[a-z]+|nvme[0-9]+n[0-9]+)")


@dataclass(frozen=True)
class InstallDisk:
    path: Path
    kernel_path: Path
    device_id: int
    sequence: int

    @classmethod
    def identify(cls, preserved, run):
        name = preserved["name"]
        if not isinstance(name, str) or not INTERNAL_DISK.fullmatch(name):
            raise EvidenceError("The installer supports internal SATA and NVMe drives.")
        path = Path("/dev") / name
        kernel = (Path("/sys/class/block") / name).resolve(strict=True)
        metadata = path.lstat()
        if not stat.S_ISBLK(metadata.st_mode) or any(
            re.fullmatch(r"usb[0-9]+", part) for part in kernel.parts
        ):
            raise EvidenceError("The reviewed installation drive is unavailable or connected by USB.")
        topology = json.loads(run([
            "/usr/bin/lsblk", "--json", "--tree", "--bytes",
            "-o", "PATH,TYPE,SIZE,RO,RM,TRAN,LOG-SEC,MOUNTPOINTS", path,
        ]))["blockdevices"]
        if len(topology) != 1:
            raise EvidenceError("The reviewed installation drive is ambiguous.")
        disk = topology[0]
        children = disk.get("children", [])
        if (disk["path"] != str(path) or disk["type"] != "disk"
                or disk["tran"] not in {"ata", "sata", "nvme"}
                or disk["ro"] is not False or disk["rm"] is not False
                or disk["log-sec"] != preserved["sector_bytes"]
                or disk["size"] != preserved["total_sectors"] * preserved["sector_bytes"]
                or any(disk["mountpoints"]) or any((kernel / "holders").iterdir())
                or any(child["type"] != "part" or child.get("children") or any(child["mountpoints"])
                       or any((kernel / Path(child["path"]).name / "holders").iterdir())
                       for child in children)):
            raise EvidenceError("The reviewed drive changed or is in use.")
        sequence = int((kernel / "diskseq").read_text())
        return cls(path, kernel, metadata.st_rdev, sequence)

    def check_identity(self):
        metadata = self.path.lstat()
        if (not stat.S_ISBLK(metadata.st_mode) or metadata.st_rdev != self.device_id
                or int((self.kernel_path / "diskseq").read_text()) != self.sequence):
            raise EvidenceError("The reviewed installation drive changed.")

    def check_partition(self, uuid, node):
        self.check_identity()
        node = Path(node)
        if (not GUID.fullmatch(uuid) or node.parent != self.path.parent
                or (Path("/sys/class/block") / node.name).resolve(strict=True).parent != self.kernel_path
                or not stat.S_ISBLK(node.lstat().st_mode)
                or (Path("/dev/disk/by-partuuid") / uuid).resolve(strict=True) != node):
            raise EvidenceError("The partition does not belong to the approved installation drive.")
