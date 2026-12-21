"""Verify the installed boot menu. Changing BootOrder is an explicit admin action."""

import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
from uuid import UUID

from installer.assessment.windows import EvidenceError

VARIABLES = Path("/sys/firmware/efi/efivars")
GLOBAL = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
CONFIG = Path("/etc/debian-move/startup.json")
STATUS = Path("/run/debian-move-startup/status.json")
EFI_ROOT = Path("/boot/efi")
WINDOWS = r"\EFI\Microsoft\Boot\bootmgfw.efi"
DEBIAN = r"\EFI\debian\grubx64.efi"
PIN_FILE = "move-win.dat"
PIN_MAGIC = b"DMWIN001"


def variable(name):
    with (VARIABLES / f"{name}-{GLOBAL}").open("rb") as stream:
        raw = stream.read(4101)
    if not 4 < len(raw) <= 4100:
        raise EvidenceError("The firmware record has an unexpected length.")
    return raw[4:]  # efivarfs attributes


def boot_order():
    data = variable("BootOrder")
    if len(data) % 2 or not 2 <= len(data) <= 512:
        raise EvidenceError("The firmware boot order is invalid.")
    numbers = list(struct.unpack(f"<{len(data) // 2}H", data))
    if len(set(numbers)) != len(numbers):
        raise EvidenceError("The firmware boot order contains repeated entries.")
    return numbers


def loader(data, esp_uuid):
    """Parse an active EFI_LOAD_OPTION, including the final GPT and file nodes."""
    if len(data) > 4096 or len(data) < 8 or not data[0] & 1:
        return None
    size = int.from_bytes(data[4:6], "little")
    start = next((pos + 2 for pos in range(6, len(data) - 1, 2) if data[pos:pos + 2] == b"\0\0"), None)
    if start is None or start + size > len(data):
        return None
    path = data[start:start + size]
    while len(path) >= 4:
        length = int.from_bytes(path[2:4], "little")
        if length < 4 or length > len(path) or path[0] == 0x7f:
            return None
        if path[:2] == b"\x04\x01":
            break
        path = path[length:]
    if (len(path) < 52 or path[:4] != b"\x04\x01\x2a\x00" or path[40:42] != b"\x02\x02"
            or path[24:40] != UUID(esp_uuid).bytes_le or path[42:44] != b"\x04\x04"
            or int.from_bytes(path[44:46], "little") != len(path) - 46
            or path[-6:] != b"\0\0\x7f\xff\x04\x00"):
        return None
    try:
        name = path[46:-6].decode("utf-16-le").lower()
    except UnicodeError:
        return None
    if name == WINDOWS.lower() and data[start + size:].startswith(b"WINDOWS\0"):
        return WINDOWS
    return DEBIAN if name == DEBIAN.lower() else None


def records(esp_uuid):
    order = boot_order()
    valid = {}
    for number in order:
        try:
            option = variable(f"Boot{number:04X}")
        except FileNotFoundError:
            continue
        name = loader(option, esp_uuid)
        if name:
            valid[number] = (name, option)
    return order, valid


def pin_windows(esp_uuid):
    _, valid = records(esp_uuid)
    options = [(number, option) for number, (name, option) in valid.items() if name == WINDOWS]
    if not options or len({data for _, data in options}) != 1:
        raise EvidenceError("Choose the original Windows Boot Manager in the firmware and check for duplicate entries.")
    number, option = options[0]
    return PIN_MAGIC + struct.pack("<H", number) + option


def identify(order, valid, pin):
    if pin[:8] != PIN_MAGIC or not 18 <= len(pin) <= 4106:
        raise EvidenceError("The saved Windows entry is missing or invalid.")
    preferred = int.from_bytes(pin[8:10], "little")
    windows = [n for n in order if valid.get(n) == (WINDOWS, pin[10:])]
    debian = [n for n in order if n in valid and valid[n][0] == DEBIAN]
    if len(debian) != 1 or (preferred not in windows and len(windows) != 1):
        raise EvidenceError("The original boot entries could not be verified.")
    if order[0] == debian[0]:
        return "ready", order
    if order[0] in valid and valid[order[0]][0] == WINDOWS:
        return "windows_first", [debian[0], *(n for n in order if n != debian[0])]
    return "unknown", order


def run(*arguments):
    return subprocess.run(arguments, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env={"PATH": "/usr/sbin:/usr/bin", "LANG": "C"}, timeout=20,
                          text=True).stdout.strip()


def inspect_menu():
    info = CONFIG.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid or info.st_mode & 0o077 or info.st_size > 1024:
        raise EvidenceError("The saved boot details could not be verified.")
    config = json.loads(CONFIG.read_text())
    esp = str(UUID(config["esp"]))
    device, kind = run("/usr/bin/findmnt", "-rn", "-o", "SOURCE,FSTYPE", "-M", EFI_ROOT).split()
    if (kind != "vfat" or not device.startswith("/dev/") or not stat.S_ISBLK(os.stat(device).st_mode)
            or run("/usr/sbin/blkid", "-p", "-s", "PART_ENTRY_UUID", "-o", "value", device).lower() != esp):
        raise EvidenceError("The mounted startup partition does not match this installation.")
    for name in (DEBIAN, WINDOWS, r"\EFI\debian\debian-move-windows.efi"):
        if not (EFI_ROOT / name.lstrip("\\").replace("\\", "/")).is_file():
            raise EvidenceError("A startup file is missing.")
    with (EFI_ROOT / "EFI/debian" / PIN_FILE).open("rb") as file:
        pin = file.read(4107)
    if hashlib.sha256(pin).hexdigest() != config["pin"]:
        raise EvidenceError("The Windows startup reference has changed.")
    order, valid = records(esp)
    status, planned = identify(order, valid, pin)
    return status, order, planned


def select_windows_once(esp_uuid, original):
    """Select only the pinned active Windows loader. Never rewrite another BootNext."""
    order, valid = records(esp_uuid)
    if identify(order, valid, original)[0] != "ready" or pin_windows(esp_uuid) != original:
        raise EvidenceError("The boot entries changed. Choose Windows in the startup menu.")
    number = int.from_bytes(original[8:10], "little")
    try:
        variable("BootNext")
    except FileNotFoundError:
        pass
    else:
        raise EvidenceError("Another one-time boot is already scheduled. Use the firmware menu.")
    if records(esp_uuid) != (order, valid):
        raise EvidenceError("The boot entries changed. Use the firmware menu.")
    run("/usr/bin/efibootmgr", "-n", f"{number:04X}")
    if variable("BootNext") != struct.pack("<H", number) or records(esp_uuid) != (order, valid):
        raise EvidenceError("The firmware could not confirm the one-time Windows boot. Use the startup menu.")


def restore_menu():
    before = inspect_menu()
    if before[0] != "windows_first" or inspect_menu() != before:
        raise EvidenceError("The boot order cannot be changed safely.")
    expected = before[2]
    # Only change the order. Preserve BootNext, all boot entries, BCD and EFI files.
    run("/usr/bin/efibootmgr", "-o", ",".join(f"{n:04X}" for n in expected))
    result, current, _ = inspect_menu()
    if result != "ready" or current != expected:
        raise EvidenceError("The firmware did not retain the requested order.")
    return result


def main(args):
    if os.geteuid() != 0 or args not in (["--restore"], ["--status"]):
        return 2
    state = "unknown"
    try:
        state = restore_menu() if args == ["--restore"] else inspect_menu()[0]
    except (OSError, EvidenceError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        pass
    STATUS.parent.mkdir(mode=0o755, exist_ok=True)
    basic = "nomodeset" in Path("/proc/cmdline").read_text().split()
    with tempfile.NamedTemporaryFile(mode="w", dir=STATUS.parent, delete=False) as file:
        json.dump({"status": state, "basic": basic}, file)
        file.flush()
        os.fchmod(file.fileno(), 0o644)
        os.replace(file.name, STATUS)
    return int(args == ["--restore"] and state != "ready")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
