#!/usr/bin/env bash
set -euo pipefail

if [[ "$(uname -s)" != Linux || "$(uname -m)" != x86_64 ]]; then
    printf '%s\n' 'Use a disposable Debian 13 amd64 Linux build system.' >&2
    exit 1
fi
if ! (
    # shellcheck source=/dev/null
    . /etc/os-release
    [[ "$ID" == debian && "$VERSION_CODENAME" == trixie ]]
); then
    printf '%s\n' 'This build script targets Debian 13 (trixie).' >&2
    exit 1
fi
if (( EUID == 0 )); then
    printf '%s\n' 'Run this script as a regular user. It uses sudo for live-build.' >&2
    exit 1
fi
if (( $# > 1 )); then
    printf 'Usage: %s [output-parent]\n' "$0" >&2
    exit 2
fi
for command in cargo lb sudo sha256sum xorriso; do
    command -v "$command" > /dev/null || { printf 'Missing build tool %s\n' "$command" >&2; exit 1; }
done

repo=$(realpath "$(dirname "$0")/../..")
output_parent=${1:-"$repo/dist"}
mkdir -p -- "$output_parent"
output=$(mktemp -d -- "$(realpath "$output_parent")/move-build.XXXXXXXX")
work="$output/work"
mkdir -- "$work"
printf 'Build and logs directory: %s\n' "$output"

export CARGO_TARGET_DIR="$work/target"
cargo build --manifest-path "$repo/Cargo.toml" --release --locked -p move-cli

cp -R -- "$repo/iso/live-build/config" "$work/config"
chmod +x "$work/config/hooks/normal/0900-debian-move.hook.chroot"
includes="$work/config/includes.chroot"
install -D -m 0755 "$CARGO_TARGET_DIR/release/debian-move" "$includes/usr/bin/debian-move"
install -D -m 0755 "$repo/installer/ui/main.py" "$includes/usr/lib/debian-move/debian-move-welcome"
install -m 0644 "$repo"/installer/ui/*.qml "$includes/usr/lib/debian-move/"
install -D -m 0644 "$repo/installer/assessment/windows.py" \
    "$includes/usr/lib/debian-move/installer/assessment/windows.py"
install -m 0644 "$repo"/installer/assessment/{history,preflight,region,results}.py "$includes/usr/lib/debian-move/installer/assessment/"
install -D -m 0644 "$repo/installer/assessment/live.py" \
    "$includes/usr/lib/debian-move/installer/assessment/live.py"
install -D -m 0644 "$repo/installer/assessment/ntfs.py" \
    "$includes/usr/lib/debian-move/installer/assessment/ntfs.py"
install -D -m 0644 "$repo/installer/assessment/folders.py" \
    "$includes/usr/lib/debian-move/installer/assessment/folders.py"
install -D -m 0644 "$repo/apps/debian_move_apps.py" \
    "$includes/usr/lib/debian-move/apps/debian_move_apps.py"
install -D -m 0644 "$repo/apps/appbridge-catalog.json" \
    "$includes/usr/lib/debian-move/apps/appbridge-catalog.json"
install -D -m 0644 "$repo/apps/appbridge.py" "$includes/usr/lib/debian-move/apps/appbridge.py"
install -m 0644 "$repo"/apps/{data,diagnostics,maintenance,imports}.py "$includes/usr/lib/debian-move/apps/"
install -D -m 0644 "$repo/apps/appbridge-library.tsv" "$includes/usr/lib/debian-move/apps/appbridge-library.tsv"
install -D -m 0644 "$repo/apps/appbridge-links.tsv" "$includes/usr/lib/debian-move/apps/appbridge-links.tsv"
chmod +x "$includes/usr/lib/debian-move/debian-move-assessment"
ln -s ../lib/debian-move/debian-move-welcome "$includes/usr/bin/debian-move-welcome"
install -D -m 0644 "$repo/LICENSE" "$includes/usr/share/doc/debian-move/LICENSE"
install -D -m 0644 "$repo/docs/assets/debian-move.svg" "$includes/usr/share/icons/hicolor/scalable/apps/debian-move.svg"

cd -- "$work"
lb config --mode debian --distribution trixie --architecture amd64 \
    --binary-image iso-hybrid --bootloaders 'grub-pc grub-efi' --uefi-secure-boot disable \
    --debian-installer none --archive-areas 'main contrib non-free-firmware' --memtest none \
    --firmware-chroot true --firmware-binary true --apt-recommends true --iso-volume DEBIAN_MOVE_DEV \
    --iso-publisher 'Unofficial Debian Move development image' \
    --bootappend-live 'boot=live components'
sudo lb build 2>&1 | tee "$output/build.log"

image=live-image-amd64.hybrid.iso
manifest=live-image-amd64.packages
test -s "$image"
test -s "$manifest"

boot_layout=$(xorriso -indev "$image" -report_system_area plain -report_el_torito plain 2>&1)
printf '%s\n' "$boot_layout" >> "$output/build.log"
if ! grep -Eq 'System area summary:.*GPT' <<< "$boot_layout" ||
   ! grep -Eq 'El Torito boot img.*UEFI' <<< "$boot_layout"; then
    printf 'The image is missing its hybrid GPT or UEFI boot record.\n%s\n' "$boot_layout" >&2
    exit 1
fi

install -m 0644 "$image" "$output/debian-13-move-amd64.iso"
install -m 0644 "$manifest" "$output/packages.txt"
cd -- "$output"
sha256sum debian-13-move-amd64.iso > SHA256SUMS
printf 'Image: %s/debian-13-move-amd64.iso\n' "$output"
