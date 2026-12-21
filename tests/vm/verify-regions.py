"""Component fixture. Never address a device, only bounded local regular files."""
import os
import subprocess
import tempfile
from pathlib import Path
from installer.assessment.region import extent, inspect
from installer.calamares.lab.signatures import clear_marker
from installer.assessment.windows import EvidenceError

MIB = 1024**2


def fixture(work, sector, kind):
    image = work / f"{kind}-{sector}"
    disk = {"uuid": "fixture", "sector_bytes": sector, "first_usable_lba": 34,
            "last_usable_lba": 68*MIB//sector-34, "total_sectors": 68*MIB//sector,
            "writable": True, "removable": False, "partitions": []}
    selection = extent(disk, 2*MIB//sector, 64*MIB//sector)
    with image.open("xb") as file:
        file.truncate(68*MIB)
        file.write(b"protected")
        file.seek(selection.offset + selection.size)
        file.write(b"recovery")
    with image.open("rb") as file:
        assert inspect(file.fileno(), selection)["kind"] == "empty"
    volume = work / (image.name + "-old")
    with volume.open("xb") as file:
        file.truncate(selection.size)
    tool = ["mkfs.ext4", "-q", "-F"] if kind == "ext4" else ["mkntfs", "-Q", "-F", "-s", str(sector)]
    subprocess.run([*tool, str(volume)], capture_output=True, check=True)
    with image.open("r+b") as output, volume.open("rb") as source:
        output.seek(selection.offset)
        while chunk := source.read(MIB):
            output.write(chunk)
    with image.open("rb") as file:
        found = inspect(file.fileno(), selection)
        assert found["kind"] == kind, found
        assert file.read(9) == b"protected"
        file.seek(selection.offset + selection.size)
        assert file.read(8) == b"recovery"
    return image, selection, found


if __name__ == "__main__":
    if os.geteuid() == 0:
        raise SystemExit("Use an unprivileged account in the disposable Debian guest.")
    with tempfile.TemporaryDirectory() as directory:
        for logical in (512, 4096):
            for filesystem in ("ext4", "ntfs"):
                image, selected, found = fixture(Path(directory), logical, filesystem)
                original = image.read_bytes()
                with image.open("r+b") as output:
                    for invalid in (None, dict(found, start=1), dict(found, fingerprint="stale")):
                        try:
                            clear_marker(output.fileno(), selected, found, invalid)
                        except EvidenceError:
                            pass
                        else:
                            raise AssertionError("Invalid consent accepted")
                    assert original == image.read_bytes()
                    clear_marker(output.fileno(), selected, found, found)
                    assert inspect(output.fileno(), selected)["kind"] == "empty"
                offset, magic = (1080, b"\x53\xef") if filesystem == "ext4" else (3, b"NTFS    ")
                at = selected.offset + offset
                expected = bytearray(original)
                expected[at:at+len(magic)] = bytes(len(magic))
                if filesystem == "ntfs":
                    expected[selected.offset+510:selected.offset+512] = bytes(2)
                assert image.read_bytes() == expected
                print("Bounded probe, consent, exact marker and full outside-byte comparison passed", logical, filesystem)
