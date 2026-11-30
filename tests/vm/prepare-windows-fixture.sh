#!/usr/bin/env bash
set -euo pipefail

if (( EUID != 0 || $# != 2 )) || [[ "$1" != "--initialize-disposable-vdb" ]]; then
    printf '%s\n' 'Use the disposable Debian Move QEMU test guest and supply the empty hivex template.' >&2
    exit 2
fi
disk=/dev/vdb
if [[ "$(cat /sys/class/dmi/id/sys_vendor)" != QEMU ||
      "$(findmnt -n -o SOURCE /)" != /dev/vda1 ||
      "$(lsblk -dn -o SERIAL "$disk")" != MOVELABWINDOWSFIXTUR ||
      "$(lsblk -b -dn -o SIZE "$disk")" != 68719476736 ||
      "$(lsblk -n -o TYPE "$disk")" != disk ||
      -n "$(wipefs -n "$disk")" ]]; then
    printf '%s\n' 'The explicitly tagged, blank 64 GiB fixture disk was not found. No changes made.' >&2
    exit 1
fi

script_dir=$(realpath "$(dirname "$0")")
sfdisk --wipe never --wipe-partitions never "$disk" <<'PARTITIONS'
label: gpt
unit: sectors

start=1MiB, size=260MiB, type=c12a7328-f81f-11d2-ba4b-00a0c93ec93b
start=261MiB, size=16MiB, type=e3c9e316-0b5c-4db8-817d-f92df00215ae
start=277MiB, size=8GiB, type=ebd0a0a2-b9e5-4433-87c0-68b6b72699c7
start=62GiB, size=1GiB, type=de94bba4-06d1-4d40-a16a-bfd50179d6ac
PARTITIONS
udevadm settle
mkfs.vfat -F 32 /dev/vdb1
mkfs.ntfs --quick /dev/vdb3

temporary=$(mktemp -d)
mkdir "$temporary/efi" "$temporary/windows"
cleanup() {
    if mountpoint -q "$temporary/windows"; then umount "$temporary/windows"; fi
    if mountpoint -q "$temporary/efi"; then umount "$temporary/efi"; fi
    rmdir "$temporary/windows" "$temporary/efi" "$temporary"
}
trap cleanup EXIT
mount -t vfat /dev/vdb1 "$temporary/efi"
ntfs-3g /dev/vdb3 "$temporary/windows"
python3 "$script_dir/synthetic_windows.py" "$2" "$temporary/windows" "$temporary/efi"
sync
