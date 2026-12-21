"""Structured findings for the live, explicitly requested read-only assessment."""

import json
from pathlib import Path
import subprocess

from installer.assessment.windows import EvidenceError

LINUX_TYPES = {"0fc63daf-8483-4772-8e79-3d69d8477de4", "4f68bce3-e8cd-4db1-96e7-fbcaf984b709"}
HEALTH = {
    2: ("ntfs_unverified", "The Windows filesystem could not be verified.", "Check the drive in Windows."),
    3: ("dirty", "Windows marked this drive for checking.", "Finish Windows Error checking and shut down fully."),
    4: ("hibernated", "Windows is hibernating.", "Resume Windows, save your work and shut down fully."),
    5: ("journal", "The NTFS journal has unfinished changes.", "Complete Windows Error checking."),
    6: ("cached", "Windows cached changes on the drive.", "Turn off Fast Startup and shut down fully."),
}


def finding(code, evidence, action, severity="blocking", device="windows"):
    return {"code": code, "severity": severity, "device": device, "evidence": evidence, "action": action}


def sector_check(disk, physical):
    logical = disk["sector_bytes"]
    if (type(physical) is not int or physical not in (512, 4096) or logical not in (512, 4096)
            or logical > physical or physical % logical):
        raise EvidenceError("The logical or physical sector size is unsupported or could not be verified.")


def disk_findings(disk):
    queue = Path("/sys/class/block") / disk["name"] / "queue"
    sector_check(disk, int((queue / "physical_block_size").read_text()))
    results = []
    if any(p["type_uuid"] in LINUX_TYPES or p.get("filesystem") in ("ext4", "btrfs", "xfs")
           for p in disk["partitions"]):
        results.append(finding("linux_present", "There is a previous Linux partition.",
                               "Setup can only use verified unallocated space. Existing partitions stay intact.",
                               "warning", "target"))
    health = None
    if Path("/usr/sbin/smartctl").is_file():
        try:
            job = subprocess.run(["/usr/sbin/smartctl", "-n", "standby", "-H", "-j", "/dev/" + disk["name"]],
                                 env={"PATH": "/usr/sbin:/usr/bin", "LC_ALL": "C"}, stdin=subprocess.DEVNULL,
                                 timeout=10, capture_output=True, check=False)
            health = json.loads(job.stdout).get("smart_status", {}).get("passed")
            if job.returncode & 0x18:
                health = False
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            pass
    if health is False:
        results.append(finding("storage_health", "The drive reports a hardware warning.",
                               "Back up Windows and check the drive before installing.", device="target"))
    elif health is not True:
        results.append(finding("health_unknown", "Hardware health information is unavailable.",
                               "Keep a verified backup before installing.", "info", "target"))
    return results


def policy_findings(policy):
    results = []
    if policy.get("scheduled") is True:
        results.append(finding("scheduled", "Windows has a non-default drive check scheduled.",
                               "Restart Windows, let its checks finish and verify this drive.", "recoverable"))
    if policy.get("fast_startup") is True:
        results.append(finding("fast_startup", "Fast Startup is enabled in Windows.",
                               "Disable it before sharing files and use a full shutdown.", "warning"))
    if policy.get("scheduled") is None or policy.get("fast_startup") is None:
        results.append(finding("settings_unknown", "Some Windows startup settings could not be read.",
                               "Check Fast Startup and scheduled drive checks in Windows.", "warning"))
    return results


def ntfs_finding(path, tool):
    try:
        job = subprocess.run([tool, path], env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin"},
                             stdin=subprocess.DEVNULL, capture_output=True, check=False, timeout=90)
        if job.returncode == 0:
            return finding("clean", "NTFS passed the read-only volume checks.",
                           "Keep Windows fully shut down during setup.", "info")
        diagnosis = HEALTH.get(job.returncode, HEALTH[2])
    except (OSError, subprocess.SubprocessError):
        diagnosis = HEALTH[2]
    return finding(*diagnosis, severity="recoverable")


def blocking(items):
    return [f"{item['evidence']} {item['action']}" for item in items
            if item["severity"] in ("blocking", "recoverable")]
