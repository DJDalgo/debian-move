#!/bin/sh
set -eu

if [ "$#" -ne 1 ] || [ "$(uname -m)" != x86_64 ]; then
    printf '%s\n' 'Usage on Debian 13 amd64: sh build-windows-boot.sh OUTPUT.efi' >&2
    exit 2
fi

source_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -f -- "$work/boot.o" "$work/boot.so"; rmdir -- "$work"' EXIT
gcc -std=c11 -Wall -Wextra -Werror -ffreestanding -fpic -fshort-wchar -mno-red-zone \
    -fno-stack-protector -DEFI_FUNCTION_WRAPPER -I/usr/include/efi -I/usr/include/efi/x86_64 \
    -c "$source_dir/windows-boot.c" -o "$work/boot.o"
ld -nostdlib -znocombreloc -T /usr/lib/elf_x86_64_efi.lds -shared -Bsymbolic \
    /usr/lib/crt0-efi-x86_64.o "$work/boot.o" -L/usr/lib -lefi -lgnuefi -o "$work/boot.so"
objcopy -j .text -j .sdata -j .data -j .rodata -j .dynamic -j .dynsym -j .rel -j .rela -j .reloc \
    --target=efi-app-x86_64 "$work/boot.so" "$1"
