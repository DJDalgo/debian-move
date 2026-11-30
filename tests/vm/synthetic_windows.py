"""Create synthetic Windows metadata in two pre-mounted disposable fixture volumes."""

import argparse
import shutil
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "apps")]

from installer.assessment.windows import BOOT_DATABASE, BOOT_MANAGER, SOFTWARE, VERSION_KEY, WINDOWS_KERNEL
from apps.debian_move_apps import UNINSTALL
from test_registry import make_hive


def executable_header(efi=False):
    data = bytearray(64 + 94)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    data[64:70] = b"PE\x00\x00\x64\x86"
    if efi:
        struct.pack_into("<H", data, 64 + 20, 70)
        struct.pack_into("<H", data, 64 + 24, 0x20B)
        struct.pack_into("<H", data, 64 + 92, 10)
    return data


def create_fixture(template, windows, efi):
    pe = efi.joinpath(*BOOT_MANAGER)
    pe.parent.mkdir(parents=True, exist_ok=True)
    pe.write_bytes(executable_header(efi=True))
    shutil.copyfile(template, efi.joinpath(*BOOT_DATABASE))
    kernel = windows.joinpath(*WINDOWS_KERNEL)
    kernel.parent.mkdir(parents=True, exist_ok=True)
    kernel.write_bytes(executable_header())
    hive = windows.joinpath(*SOFTWARE)
    hive.parent.mkdir(parents=True, exist_ok=True)
    make_hive(template, hive, [
        (VERSION_KEY, {
            "ProductName": "Windows 10 Pro", "InstallationType": "Client",
            "SystemRoot": r"C:\Windows", "CurrentBuildNumber": "26100",
        }),
        ((*VERSION_KEY, "ProfileList", "S-1-5-21-10-20-30-1001"),
         {"ProfileImagePath": r"%SystemDrive%\Users\Sample"}),
        ((*VERSION_KEY, "ProfileList", "S-1-5-21-10-20-30-1002"),
         {"ProfileImagePath": r"C:\Users\Public"}),
        ((*UNINSTALL, "Sample VLC"), {"DisplayName": "VLC media player"}),
        ((*UNINSTALL, "Sample Notepad++"), {"DisplayName": "Notepad++"}),
    ])
    for folder in ("Documents", "Downloads"):
        path = windows / "Users" / "Sample" / folder
        path.mkdir(parents=True, exist_ok=True)
        (path / "read-only-proof.txt").write_text(folder + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    parser.add_argument("windows", type=Path)
    parser.add_argument("efi", type=Path)
    args = parser.parse_args()
    create_fixture(args.template, args.windows, args.efi)
