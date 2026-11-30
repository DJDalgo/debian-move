#!/usr/bin/env bash
set -euo pipefail

if (( EUID != 0 || $# != 1 )) || [[ ! -x "$1" ]]; then
    printf '%s\n' 'Run in a disposable Debian guest and pass the compiled NTFS check.' >&2
    exit 2
fi

work=$(mktemp -d)
image="$work/fixture.ntfs"
header="$work/hiberfil.sys"
checksum="$work/fixture.sha256"
trap 'rm -f -- "$image" "$header" "$checksum"; rmdir -- "$work"' EXIT

truncate -s 64M "$image"
mkntfs -F -Q "$image" >/dev/null
sha256sum "$image" > "$checksum"
"$1" "$image"
sha256sum -c "$checksum"

{
    printf hibr
    head -c 4092 /dev/zero
} > "$header"
ntfscp -f "$image" "$header" /hiberfil.sys
sha256sum "$image" > "$checksum"
if "$1" "$image"; then
    printf '%s\n' 'The health check accepted a hibernated NTFS fixture.' >&2
    exit 1
fi
sha256sum -c "$checksum"
