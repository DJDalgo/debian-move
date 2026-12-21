"""Read-only NTFS checks for both the size picker and the final pre-write gate."""

import re
import subprocess

from installer.assessment.windows import EvidenceError

NTFS_RESIZE = "/usr/sbin/ntfsresize"
CHECK_TIMEOUT = 1200
DEVICE_SIZE = re.compile(rb"^Current device size:[ \t]*([0-9]{1,20}) bytes(?: |$)", re.MULTILINE)
VOLUME_SIZE = re.compile(rb"^Current volume size:[ \t]*([0-9]{1,20}) bytes(?: |$)", re.MULTILINE)
MINIMUM_SIZE = re.compile(rb"^You might resize at ([0-9]{1,20}) bytes(?: |$)", re.MULTILINE)
NEW_SIZE = re.compile(rb"^New volume size[ \t]*:[ \t]*([0-9]{1,20}) bytes(?: |$)", re.MULTILINE)
CLUSTER_SIZE = re.compile(rb"^Cluster size[ \t]*:[ \t]*([0-9]{1,10}) bytes(?: |$)", re.MULTILINE)
SUCCESS = b"The read-only test run ended successfully."
# Only fixed, local text is safe to show. The tool can quote filenames or metadata.
REASONS = {
    "R01": "Windows is in use. Close any open Windows folders, then start the USB again.",
    "R02": "Windows needs to check this drive. Start Windows and let its disk check finish. If it does not start, use Error checking in the drive’s Properties under Tools.",
    "R03": "The drive reported a read error or bad sectors. Back up your files and check the drive before continuing.",
    "R04": "Windows needs more room for its files. Choose a smaller Debian size or free up space in Windows.",
    "R05": "Some Windows data could not be moved for this size. Try less space for Debian or shrink Windows in Disk Management.",
    "R06": "There was not enough memory to check the drive. Restart the USB and close other applications.",
    "R07": "The read-only Windows check took too long. Check the drive in Windows before trying again.",
    "R08": "The Windows resize tool could not start. Check the USB image and restart setup.",
    "R09": "The drive size or the resize result could not be verified. Restart setup and check the drive again.",
    "R10": "Windows did not pass the resize test. Check the drive in Windows. You can also use Disk Management to leave unallocated space for Debian.",
    "R11": "The Windows partition changed or did not reappear after the drive check. Restart setup and check the drive again.",
    "R12": "Windows may be hibernating. Resume Windows, save your work and run shutdown /s /t 0 in Command Prompt.",
    "R13": "The Windows drive has unfinished changes or an unreadable journal. Check the drive in Windows before continuing.",
    "R14": "Windows still has changes in memory. Start Windows, save your work and run shutdown /s /t 0 in Command Prompt.",
    "R15": "The Windows drive health check could not finish. Check the drive in Windows and verify the USB image.",
}


class ResizeRefused(EvidenceError):
    def __init__(self, code):
        self.code = code
        super().__init__(f"[{code}] {REASONS[code]}")


def refusal_code(output):
    text = output.lower()
    for code, patterns in (
        ("R03", (b"bad sector", b"bad cluster", b"input/output error", b"i/o error", b"failed to read")),
        ("R12", (b"hibernat",)),
        ("R11", (b"no such file or directory", b"no such device")),
        ("R02", (b"scheduled for check", b"unclean", b"inconsistent", b"dirty",
                 b"filesystem check failed", b"chkdsk /f")),
        ("R01", (b"is mounted", b"is already mounted", b"is busy", b"resource busy", b"exclusively opened")),
        ("R06", (b"out of memory", b"cannot allocate memory", b"failed to allocate memory", b"couldn't get memory")),
        ("R09", (b"bigger than the device", b"couldn't get device size", b"nothing to do")),
        ("R04", (b"new size can't be less", b"volume is full", b"no free cluster", b"not enough free space")),
        ("R05", (b"fragmentation type", b"failed to relocate", b"could not relocate", b"couldn't relocate",
                 b"cluster allocation failed for", b"couldn't allocate $bitmap clusters")),
    ):
        if any(pattern in text for pattern in patterns):
            return code
    return "R10"


def _probe(device, new_bytes=None):
    # Put all switches before the device. Never allow an interactive write prompt.
    options = ["--info"] if new_bytes is None else ["--no-action", "--size", str(new_bytes)]
    try:
        result = subprocess.run(
            [NTFS_RESIZE, *options, "--no-progress-bar", device],
            env={"PATH": "/usr/sbin:/usr/bin", "LC_ALL": "C.UTF-8"},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=CHECK_TIMEOUT, check=False,
        )
    except subprocess.TimeoutExpired:
        raise ResizeRefused("R07") from None
    except (OSError, subprocess.SubprocessError):
        raise ResizeRefused("R08") from None
    if len(result.stdout) > 1024 * 1024:
        raise ResizeRefused("R09")
    if result.returncode or b"ERROR:" in result.stdout:
        raise ResizeRefused(refusal_code(result.stdout))
    return result.stdout


def parse_resize_info(output, expected_bytes):
    minimums = MINIMUM_SIZE.findall(output)
    if DEVICE_SIZE.findall(output) != [str(expected_bytes).encode("ascii")] or len(minimums) != 1:
        raise ResizeRefused("R09")
    minimum = int(minimums[0])
    if not 0 < minimum < expected_bytes:
        raise ResizeRefused("R09")
    return minimum


def minimum_size(device, expected_bytes):
    return parse_resize_info(_probe(device), expected_bytes)


def simulate_resize(device, current_bytes, new_bytes, sector_bytes):
    if (type(current_bytes) is not int or type(new_bytes) is not int
            or sector_bytes not in (512, 4096) or not 0 < new_bytes < current_bytes
            or current_bytes % sector_bytes or new_bytes % sector_bytes):
        raise ResizeRefused("R09")
    output = _probe(device, new_bytes)
    sizes = NEW_SIZE.findall(output)
    old_sizes = VOLUME_SIZE.findall(output)
    clusters = CLUSTER_SIZE.findall(output)
    if (DEVICE_SIZE.findall(output) != [str(current_bytes).encode("ascii")]
            or len(sizes) != 1 or len(old_sizes) != 1 or len(clusters) != 1
            or not output.rstrip().endswith(b"\n" + SUCCESS)):
        raise ResizeRefused("R09")
    # ntfsresize rounds down to whole clusters and reserves a backup boot sector.
    size, cluster = int(sizes[0]), int(clusters[0])
    if (not sector_bytes <= cluster <= 2**21 or cluster & (cluster - 1)
            or not 0 < size < int(old_sizes[0]) <= current_bytes
            or size != (new_bytes - sector_bytes) // cluster * cluster + sector_bytes):
        raise ResizeRefused("R09")
    return size
