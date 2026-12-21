#!/usr/bin/env bash
# Synthetic inputs only. Never invoke live discovery or a storage operation here.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
export PYTHONPATH=$PWD
cargo fmt --all -- --check
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo test --locked --workspace
cargo build --locked -p move-cli
python3 -m unittest discover -s tests/apps
python3 -m unittest discover -s tests/setup
python3 tests/ui/smoke.py --cli target/debug/debian-move
python3 tests/ui/dashboard.py
grub-script-check iso/scripts/grub-display.cfg
shellcheck iso/scripts/build{,-install-lab}.sh tests/vm/boot-uefi.sh \
    installer/calamares/lab/debian-move-appbridge-online \
    iso/live-build/config/hooks/normal/0900-debian-move.hook.chroot tools/check-debian.sh
desktop-file-validate iso/live-build/config/includes.chroot/{etc/xdg/autostart,usr/share/applications}/debian-move.desktop \
    installer/calamares/lab/*.desktop

work=$(mktemp -d)
trap 'rm -f -- "$work/loader.efi" "$work/ntfs-check" "$work/mark.png"; rmdir -- "$work"' EXIT
sh installer/calamares/lab/build-windows-boot.sh "$work/loader.efi"
read -r -a flags <<< "$(pkg-config --cflags libntfs-3g)"
read -r -a libs <<< "$(pkg-config --libs libntfs-3g)"
gcc -Wall -Wextra -Werror "${flags[@]}" installer/calamares/lab/ntfs-check.c -o "$work/ntfs-check" "${libs[@]}"
rsvg-convert -w 44 -h 44 docs/assets/debian-move.svg -o "$work/mark.png"
test -s "$work/loader.efi" && test -s "$work/mark.png"
