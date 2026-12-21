"""Run as an ordinary user in a disposable Debian QEMU guest with sparse file support."""

import argparse
import errno
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from installer.assessment.ntfs import ResizeRefused, minimum_size, simulate_resize


def fingerprint(image):
    """Hash only allocated extents, including their positions in the sparse file."""
    metadata = image.stat()
    digest = hashlib.sha256()
    remaining = 512 * 1024**2
    with image.open("rb", buffering=0) as stream:
        position = 0
        while position < metadata.st_size:
            try:
                begin = stream.seek(position, os.SEEK_DATA)
            except OSError as error:
                if error.errno == errno.ENXIO:
                    break
                raise
            position = stream.seek(begin, os.SEEK_HOLE)
            if not begin < position <= metadata.st_size or position - begin > remaining:
                raise RuntimeError("The fixture requires sparse-file extent support.")
            digest.update(f"{begin}-{position}:".encode())
            stream.seek(begin)
            while stream.tell() < position:
                chunk = stream.read(min(position - stream.tell(), 1024**2))
                if not chunk:
                    raise RuntimeError("Unexpected end of image.")
                digest.update(chunk)
                remaining -= len(chunk)
    return metadata.st_size, metadata.st_mtime_ns, digest.digest()


def run():
    arguments = argparse.ArgumentParser()
    arguments.add_argument("--exercise-writer", type=Path, metavar="NTFS_CHECK",
                           help="Also test the filesystem tool against the disposable sparse file.")
    checker = arguments.parse_args().exercise_writer
    if os.geteuid() == 0 or Path("/sys/class/dmi/id/sys_vendor").read_text().strip() != "QEMU":
        raise SystemExit("Use an unprivileged user in a disposable QEMU guest.")
    current = 1950859264 * 512
    new = current - 100 * 1024**3
    for sector in (512, 4096):
        with tempfile.TemporaryDirectory(prefix="move-resize-") as directory:
            image = Path(directory) / "blank.ntfs"
            with image.open("xb") as stream:
                stream.truncate(current)
            subprocess.run(["/usr/sbin/mkntfs", "-F", "-Q", "-s", str(sector), image],
                           capture_output=True, check=True)
            image.chmod(0o400)
            before = fingerprint(image)
            minimum = minimum_size(image, current)
            if not 64 * 1024**2 < minimum < new:
                raise RuntimeError("Unexpected NTFS limits.")
            size = simulate_resize(image, current, new, sector)
            if size != new - 4096 + sector:
                raise RuntimeError("Unexpected rounded size.")
            try:
                simulate_resize(image, current, 64 * 1024**2, sector)
            except ResizeRefused as refusal:
                if refusal.code != "R04":
                    raise
            else:
                raise RuntimeError("The probe accepted an impossible size.")
            if before != fingerprint(image):
                raise RuntimeError("The read-only resize checks modified the fixture.")
            print(f"{sector}-byte sectors: 100 GiB accepted, impossible size refused, image unchanged.")
            if checker:
                from unittest.mock import patch
                from installer.calamares.lab import resize
                if (not image.is_file() or image.is_symlink() or image.resolve().parent != Path(directory)
                        or image.stat().st_nlink != 1 or checker.resolve(strict=True).is_dir()):
                    raise RuntimeError("The resize fixture must be a private regular file.")
                image.chmod(0o600)
                subprocess.run([checker, image], check=True)
                if resize.ntfs_size(image, sector, current) != current:
                    raise RuntimeError("Unexpected original NTFS size.")
                with patch.object(resize, "LAB", Path(directory)):
                    resize.resize_tool([resize.NTFS_RESIZE, "--no-progress-bar", "--size", str(new), image])
                actual = resize.ntfs_size(image, sector, current)
                if actual != size or actual > new:
                    raise RuntimeError(f"Result {actual} differs from simulation {size}.")
                with image.open("r+b") as stream:
                    stream.truncate(new)
                if resize.ntfs_size(image, sector, new) != size:
                    raise RuntimeError("New boundary failed verification.")
                status = subprocess.run([checker, image], check=False).returncode
                if status != 3:
                    raise RuntimeError(f"Expected Windows verification pending, got {status}.")
                print(f"{sector}-byte sectors: NTFS result {actual} matches simulation, Windows check pending.")


if __name__ == "__main__":
    run()
