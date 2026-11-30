#!/usr/bin/env bash
set -euo pipefail

if (( $# != 2 )) || [[ $(uname -m) != x86_64 ]] || ! (
    # shellcheck source=/dev/null
    . /etc/os-release
    [[ $ID == debian && $VERSION_CODENAME == trixie ]]
); then
    printf 'Usage on Debian 13 amd64: bash %s VERIFIED_PREVIEW.iso LAB_OUTPUT.iso\n' "$0" >&2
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
profile="$project/installer/calamares/lab/profile"
library="$layer/usr/lib/debian-move"
install -d "$project/bin" "$project/packages" "$profile/modules" "$library"

for module in queue launch gpt; do
    install -D -m 0644 "$source/$module.py" "$project/installer/calamares/lab/$module.py"
done
install -m 0644 "$source/grub-theme.txt" "$project/installer/calamares/lab/"
install -D -m 0644 "$repo/installer/calamares/handoff.py" "$project/installer/calamares/handoff.py"
install -d "$project/installer/assessment" "$project/apps"
install -m 0644 "$repo"/installer/assessment/*.{py,service} "$project/installer/assessment/"
install -m 0644 "$repo/apps/debian_move_apps.py" "$project/apps/"
install -m 0644 "$source/profile/settings.conf" "$profile/"
install -m 0644 "$source"/profile/modules/*.conf "$profile/modules/"
for module in mount users displaymanager machineid fstab; do
    install -m 0644 "/etc/calamares/modules/$module.conf" "$profile/modules/"
done
install -d "$project/installer/calamares/lab/modules/partition" "$profile/branding"
install -m 0644 "$source"/modules/partition/{module.desc,main.py} "$project/installer/calamares/lab/modules/partition/"
cp -aL /etc/calamares/branding/debian "$profile/branding/"
ln -s /usr/share/calamares/qml "$profile/qml"

read -r -a ntfs_cflags <<< "$(pkg-config --cflags libntfs-3g)"
read -r -a ntfs_libs <<< "$(pkg-config --libs libntfs-3g)"
gcc -Wall -Wextra -Werror "${ntfs_cflags[@]}" "$source/ntfs-check.c" \
    -o "$project/bin/debian-move-ntfs-check" "${ntfs_libs[@]}"
sh "$source/build-windows-boot.sh" "$project/bin/debian-move-windows.efi"
ln -s /usr/bin/debian-move "$project/bin/debian-move"
( cd "$project/packages" && apt-get download grub2-common grub-efi-amd64-bin grub-efi-amd64-unsigned )

install -m 0755 "$source/debian-move-install-lab" "$library/"
install -m 0755 "$repo/installer/ui/main.py" "$library/debian-move-welcome"
install -m 0644 "$repo"/installer/ui/*.qml "$library/"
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

# Install the base filesystem only. The lab tools and policy live in this second layer.
printf '%s\n' filesystem.squashfs installer-lab.squashfs > "$work/filesystem.module"
mksquashfs "$layer" "$work/installer-lab.squashfs" -noappend -all-root -processors 2 -quiet
xorriso -indev "$base" -outdev "$work/image.iso" -boot_image any replay \
    -map "$work/filesystem.module" /live/filesystem.module \
    -map "$work/installer-lab.squashfs" /live/installer-lab.squashfs
layout=$(xorriso -indev "$work/image.iso" -report_system_area plain -report_el_torito plain 2>&1)
grep -Eq 'System area summary:.*GPT' <<< "$layout"
grep -Eq 'El Torito boot img.*UEFI' <<< "$layout"
ln -- "$work/image.iso" "$output"
sha256sum "$output"
