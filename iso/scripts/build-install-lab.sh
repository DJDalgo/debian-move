#!/usr/bin/env bash
set -euo pipefail

hardware=false
if [[ ${1-} == --hardware ]]; then
    hardware=true
    shift
fi

if (( $# != 2 )) || [[ $(uname -m) != x86_64 ]] || ! (
    # shellcheck source=/dev/null
    . /etc/os-release
    [[ $ID == debian && $VERSION_CODENAME == trixie ]]
); then
    printf 'Usage on Debian 13 amd64: bash %s [--hardware] VERIFIED_PREVIEW.iso OUTPUT.iso\n' "$0" >&2
    exit 2
fi

repo=$(realpath "$(dirname "$0")/../..")
base=$(realpath -e "$1")
output=$(realpath -m "$2")
[[ -f $base && ! -e $output && ! -L $output ]]
xorriso -indev "$base" -ls /live/filesystem.squashfs >/dev/null

work=$(mktemp -d -- "$(dirname "$output")/debian-move-lab.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
layer="$work/layer"
project="$layer/opt/debian-move-lab"
source="$repo/installer/calamares/lab"
mark="$repo/docs/assets/debian-move.svg"
profile="$project/installer/calamares/lab/profile"
library="$layer/usr/lib/debian-move"
install -d "$project/bin" "$project/packages" "$profile/modules" "$library"
xorriso -osirrox on -indev "$base" -extract /sha256sum.txt "$work/base-sha256sum.txt"
awk '$2 == "./live/filesystem.squashfs" {print $1}' "$work/base-sha256sum.txt" > "$project/filesystem.sha256"
[[ $(wc -l < "$project/filesystem.sha256") -eq 1 ]]
grep -Exq '[0-9a-f]{64}' "$project/filesystem.sha256"

for module in queue launch gpt target resize journal signatures payload; do
    install -D -m 0644 "$source/$module.py" "$project/installer/calamares/lab/$module.py"
done
if "$hardware"; then
    install -m 0644 /dev/null "$project/hardware-existing-space"
fi
install -m 0644 "$source/grub-theme.txt" "$source"/selection_{c,w}.png "$project/installer/calamares/lab/"
rsvg-convert -w 44 -h 44 "$mark" -o "$project/installer/calamares/lab/move-logo.png"
install -D -m 0644 "$repo/installer/calamares/handoff.py" "$project/installer/calamares/handoff.py"
install -d "$project/installer/assessment" "$project/apps"
install -m 0644 "$repo"/installer/assessment/*.{py,service} "$project/installer/assessment/"
install -m 0644 "$repo"/apps/{debian_move_apps,appbridge,data,dashboard,deferred,maintenance,diagnostics,power,power_session,imports}.py "$project/apps/"
install -m 0644 "$repo/apps/appbridge-catalog.json" "$project/apps/"
install -m 0644 "$repo/apps/appbridge-library.tsv" "$project/apps/"
install -m 0755 "$source/debian-move-appbridge" "$project/installer/calamares/lab/"
install -m 0755 "$source/debian-move-startup" "$project/installer/calamares/lab/"
install -m 0644 "$source/debian-move-appbridge.desktop" "$project/installer/calamares/lab/"
install -m 0644 "$source/debian-move-appbridge.service" "$project/installer/calamares/lab/"
install -m 0644 "$source"/{debian-move-appbridge.timer,debian-move-appbridge-online,debian-move-import.service,debian-move-welcome.desktop,debian-move-power-session.desktop,debian-move-power.service} \
    "$project/installer/calamares/lab/"
install -m 0644 "$source/profile/settings.conf" "$profile/"
install -m 0644 "$source"/profile/modules/*.conf "$profile/modules/"
for module in mount users displaymanager machineid fstab; do
    install -m 0644 "/etc/calamares/modules/$module.conf" "$profile/modules/"
done
install -d "$project/installer/calamares/lab/modules/partition" "$profile/branding"
install -m 0644 "$source"/modules/partition/{module.desc,main.py} "$project/installer/calamares/lab/modules/partition/"
cp -aL /etc/calamares/branding/debian "$profile/branding/"
branding="$profile/branding/debian"
rsvg-convert -w 160 -h 160 "$mark" -o "$branding/move.png"
install -m 0644 "$source/show.qml" "$branding/show.qml"
sed -i -e 's/^\( *product\(Logo\|Icon\): *\).*/\1"move.png"/' \
    -e 's/^\( *productName: *\).*/\1Debian Move/' \
    -e 's/#26475b/#1c2138/g; s/#265370/#373e60/g' "$branding/branding.desc"
ln -s /usr/share/calamares/qml "$profile/qml"

read -r -a ntfs_cflags <<< "$(pkg-config --cflags libntfs-3g)"
read -r -a ntfs_libs <<< "$(pkg-config --libs libntfs-3g)"
gcc -Wall -Wextra -Werror "${ntfs_cflags[@]}" "$source/ntfs-check.c" \
    -o "$project/bin/debian-move-ntfs-check" "${ntfs_libs[@]}"
sh "$source/build-windows-boot.sh" "$project/bin/debian-move-windows.efi"
# The rules embedded in the binary must match the JSON catalog in this layer.
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$repo/target}"
cargo build --manifest-path "$repo/Cargo.toml" --locked --release -p move-cli
install -D -m 0755 "$CARGO_TARGET_DIR/release/debian-move" "$layer/usr/bin/debian-move"
ln -s /usr/bin/debian-move "$project/bin/debian-move"
( cd "$project/packages" && apt-get download grub2-common grub-efi-amd64-bin grub-efi-amd64-unsigned 7zip )

install -m 0755 "$source/debian-move-install-lab" "$library/"
install -m 0755 "$repo/installer/ui/main.py" "$library/debian-move-welcome"
install -m 0644 "$repo"/installer/ui/*.qml "$library/"
install -D -m 0644 "$repo/installer/assessment/folders.py" "$library/installer/assessment/folders.py"
install -m 0644 "$repo"/installer/assessment/{windows,history,preflight,region,results}.py "$library/installer/assessment/"
install -D -m 0644 "$repo/installer/assessment/live.py" "$library/installer/assessment/live.py"
install -D -m 0644 "$repo/installer/assessment/ntfs.py" "$library/installer/assessment/ntfs.py"
install -m 0755 "$repo/iso/live-build/config/includes.chroot/usr/lib/debian-move/debian-move-assessment" "$library/"
install -D -m 0644 "$repo/apps/debian_move_apps.py" "$library/apps/debian_move_apps.py"
install -D -m 0644 "$repo/apps/appbridge.py" "$library/apps/appbridge.py"
install -m 0644 "$repo"/apps/{data,diagnostics,maintenance,imports}.py "$library/apps/"
install -D -m 0644 "$repo/apps/appbridge-catalog.json" "$library/apps/appbridge-catalog.json"
install -D -m 0644 "$repo/apps/appbridge-library.tsv" "$library/apps/appbridge-library.tsv"
install -D -m 0644 "$repo/apps/appbridge-links.tsv" "$library/apps/appbridge-links.tsv"
install -m 0644 "$repo/apps/appbridge-links.tsv" "$project/apps/"
install -D -m 0644 "$source/org.debian-move.install-lab.policy" \
    "$layer/usr/share/polkit-1/actions/org.debian-move.install-lab.policy"
install -d "$layer/etc/polkit-1/rules.d" "$layer/usr/lib/tmpfiles.d" "$layer/etc/xdg/autostart"
cat > "$layer/etc/polkit-1/rules.d/51-debian-move-install-lab.rules" <<'EOF'
polkit.addRule(function(action, subject) {
    if (action.id === "org.debian-move.install-lab" && subject.local && subject.active &&
        subject.user === "user") {
        return polkit.Result.YES;
    }
});
EOF
cat > "$layer/usr/lib/tmpfiles.d/debian-move-lab.conf" <<'EOF'
d /run/debian-move-lab 0700 root root - -
L /run/debian-move-lab/debian.squashfs - - - - /run/live/medium/live/filesystem.squashfs
L /run/debian-move-lab/packages - - - - /opt/debian-move-lab/packages
EOF
sed 's/--live --fullscreen/--live --installation-lab --fullscreen/' \
    "$repo/iso/live-build/config/includes.chroot/etc/xdg/autostart/debian-move.desktop" \
    > "$layer/etc/xdg/autostart/debian-move.desktop"
install -d "$layer/usr/share/applications"
install -D -m 0644 "$repo/docs/assets/debian-move.svg" "$layer/usr/share/icons/hicolor/scalable/apps/debian-move.svg"
sed -e 's/--live$/--live --installation-lab --fullscreen/' \
    -e 's/^GenericName=.*/GenericName=Debian setup assistant/' \
    -e 's/^Comment=.*/Comment=Choose Windows folders and apps, then install Debian/' \
    "$repo/iso/live-build/config/includes.chroot/usr/share/applications/debian-move.desktop" \
    > "$layer/usr/share/applications/debian-move.desktop"
desktop-file-validate "$layer/usr/share/applications/debian-move.desktop"

# Install the base filesystem only. The lab tools and policy live in this second layer.
printf '%s\n' filesystem.squashfs installer-lab.squashfs > "$work/filesystem.module"
mksquashfs "$layer" "$work/installer-lab.squashfs" -noappend -all-root -processors 2 -quiet

# Offer a graphics fallback without disabling SMP or other hardware. Keep the
# original fail-safe parameters as a third, separate recovery option.
xorriso -osirrox on -indev "$base" \
    -extract /boot/grub/grub.cfg "$work/original-grub.cfg" \
    -extract /sha256sum.txt "$work/original-sha256sum.txt"
install -d "$work/boot/grub/move" "$work/live"
# Use the font shipped at the root of Debian Live's GRUB directory. A failed
# default-font lookup otherwise loads all_video, which can reprogram QEMU VGA
# behind UEFI's back and leave a scrambled framebuffer with nomodeset.
grep -Eq '^[0-9a-f]{64}  \./boot/grub/unicode\.pf2$' "$work/original-sha256sum.txt"
install -m 0644 "$repo/iso/scripts/grub-display.cfg" "$work/boot/grub/config.cfg"
grub-script-check "$work/boot/grub/config.cfg"
install -m 0644 "$source/grub-live-theme.txt" "$work/boot/grub/move/theme.txt"
install -m 0644 "$project/installer/calamares/lab/"{selection_c,selection_w,move-logo}.png "$work/boot/grub/move/"
awk '
/^source \/boot\/grub\/config.cfg/ {
    print
    print "set theme=/boot/grub/move/theme.txt"
    print "export theme"
    print "set timeout=15"
    next
}
/^menuentry "Live system \(amd64\)"/ {
    normal = 1
    print "menuentry \"Start Debian Move\" --hotkey=l {"
    next
}
normal && /^[[:space:]]*linux[[:space:]]+/ {
    linuxline = $0 " noeject"
    print linuxline " quiet"
    next
}
normal && /^[[:space:]]*initrd[[:space:]]+/ { initrdline = $0 }
normal && /^}/ {
    if (!linuxline || !initrdline) exit 1
    print
    print "menuentry \"Basic graphics (black screen or freeze)\" --hotkey=b {"
    print linuxline " nomodeset"
    print initrdline
    print "}"
    normal = 0
    next
}
/^menuentry "Live system \(amd64 fail-safe mode\)"/ {
    print "menuentry \"Fail-safe mode\" {"
    next
}
/^[[:space:]]*linux[[:space:]]+\/live\/vmlinuz.* noapic/ {
    print $0 " nomodeset noeject"
    next
}
{ print }
END { if (!initrdline || normal) exit 1 }
' "$work/original-grub.cfg" > "$work/boot/grub/grub.cfg"
grub-script-check "$work/boot/grub/grub.cfg"
mv -- "$work/filesystem.module" "$work/installer-lab.squashfs" "$work/live/"
(
    cd -- "$work"
    # xorriso updates the BIOS boot image's embedded sector addresses on replay.
    # The outer ISO checksum covers that image, and this one verifies the files used by Debian Live.
    awk '$2 != "./boot/grub/grub.cfg" && $2 != "./boot/grub/config.cfg" &&
         $2 != "./boot/grub/grub_eltorito" &&
         $2 != "./live/installer-lab.squashfs" && $2 != "./live/filesystem.module"' original-sha256sum.txt
    sha256sum ./boot/grub/{config,grub}.cfg ./boot/grub/move/* ./live/filesystem.module ./live/installer-lab.squashfs
) > "$work/sha256sum.txt"
xorriso -indev "$base" -outdev "$work/image.iso" -padding included -boot_image any replay \
    -map "$work/boot/grub/config.cfg" /boot/grub/config.cfg \
    -map "$work/boot/grub/grub.cfg" /boot/grub/grub.cfg \
    -map "$work/boot/grub/move" /boot/grub/move \
    -map "$work/sha256sum.txt" /sha256sum.txt \
    -map "$work/live/filesystem.module" /live/filesystem.module \
    -map "$work/live/installer-lab.squashfs" /live/installer-lab.squashfs
python3 "$repo/iso/scripts/finalize-hybrid.py" "$work/image.iso"
layout=$(xorriso -indev "$work/image.iso" -report_system_area plain -report_el_torito plain 2>&1)
grep -Eq 'System area summary:.*GPT' <<< "$layout"
grep -Eq 'El Torito boot img.*UEFI' <<< "$layout"
ln -- "$work/image.iso" "$output"
sha256sum "$output"
