#!/usr/bin/env bash
set -euo pipefail

if (( $# != 1 )); then
    printf 'Usage: %s development-image.iso\n' "$0" >&2
    exit 2
fi

regular_file() {
    if [[ ! -f "$1" || -L "$1" ]]; then
        printf '%s\n' 'The ISO and firmware must be local regular files.' >&2
        return 1
    fi
    realpath -e -- "$1"
}

# QEMU's -drive option parser encodes literal commas as pairs.
drive_path() {
    local path=$1
    printf '%s' "${path//,/,,}"
}

image=$(regular_file "$1")
code=$(regular_file /usr/share/OVMF/OVMF_CODE_4M.fd)
vars=$(regular_file /usr/share/OVMF/OVMF_VARS_4M.fd)
command -v qemu-system-x86_64 > /dev/null
guest=$(mktemp -d)
printf 'Disposable guest files: %s\n' "$guest"
cp -- "$vars" "$guest/vars.fd"
truncate -s 4G "$guest/scratch.img"

accel=tcg
if [[ -r /dev/kvm && -w /dev/kvm ]]; then
    accel=kvm
fi
qemu-system-x86_64 \
    -machine "q35,accel=$accel" -m 4096 -smp 2 -vga virtio \
    -drive "if=pflash,format=raw,readonly=on,file=$(drive_path "$code")" \
    -drive "if=pflash,format=raw,file=$(drive_path "$guest/vars.fd")" \
    -drive "id=moveiso,if=none,format=raw,readonly=on,file=$(drive_path "$image")" \
    -device qemu-xhci,id=usb \
    -device usb-storage,bus=usb.0,drive=moveiso,bootindex=1 \
    -drive "if=virtio,format=raw,file=$(drive_path "$guest/scratch.img")" \
    -nic none -no-reboot \
    -serial "file:$guest/serial.log"

printf 'Guest files retained for inspection: %s\n' "$guest"
