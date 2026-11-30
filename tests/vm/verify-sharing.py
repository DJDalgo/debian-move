"""Verify zero-copy bind mounts inside the tagged disposable Windows fixture."""

import errno
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from installer.assessment.live import mounted_volume
from installer.assessment.sharing import share_folders
from installer.assessment.windows import regular_file


def main():
    if (os.geteuid() != 0 or os.readlink("/proc/self/ns/mnt") == os.readlink("/proc/1/ns/mnt")
            or Path("/sys/class/dmi/id/sys_vendor").read_text().strip() != "QEMU"
            or subprocess.check_output(["findmnt", "-n", "-o", "SOURCE", "/"], text=True).strip()
            != "/dev/vda1"
            or subprocess.check_output(["lsblk", "-dn", "-o", "SERIAL", "/dev/vdb"], text=True).strip()
            != "MOVELABWINDOWSFIXTUR"):
        raise SystemExit("Use the tagged disposable fixture and a private mount namespace.")
    profile = ["Users", "Sample"]
    folders = ["Documents", "Downloads"]
    with (mounted_volume("/dev/vdb3", "ntfs") as volume,
          tempfile.TemporaryDirectory(dir="/run") as root):
        destination = Path(root)
        with share_folders(volume, profile, folders, destination):
            for folder in folders:
                path = destination / folder / "read-only-proof.txt"
                with regular_file(volume, (*profile, folder, path.name)) as original:
                    actual = path.stat()
                    expected = os.fstat(original.fileno())
                    assert (actual.st_dev, actual.st_ino) == (expected.st_dev, expected.st_ino)
                    assert path.read_bytes() == original.read()
                try:
                    fd = os.open(path, os.O_WRONLY)
                except OSError as error:
                    assert error.errno == errno.EROFS
                else:
                    os.close(fd)
                    raise AssertionError("The Windows file opened for writing")
            assert list(destination.iterdir())
        assert not list(destination.iterdir())
    print("The shared folders exposed the original NTFS file identities and rejected writes.")


if __name__ == "__main__":
    main()
