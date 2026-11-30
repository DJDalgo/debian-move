# Debian 13 live diagnostic image

Build in a disposable Debian 13 amd64 Linux guest with approximately 20 GiB of free space. The tool and package downloads require an available APT mirror and cached or reachable Rust dependencies. The resulting diagnostic session is designed to run offline.

```sh
sudo apt-get update
sudo apt-get install build-essential ca-certificates cargo rustc live-build debootstrap \
  xorriso squashfs-tools grub-pc-bin grub-efi-amd64-bin dosfstools mtools
bash iso/scripts/build.sh
```

The script creates a fresh directory under `dist/` or an optional output parent. It stages a locked Rust release binary, QML and GNOME autostart. Trixie's live-build uses the combined GRUB targets to emit both the UEFI boot record and a USB-visible EFI partition. The script checks for both before exporting the image and records the full build log, package manifest and ISO SHA-256. Mirror updates can change package versions between builds. Keep the source revision and artifact manifest together for reproduction. The image is an unofficial diagnostic preview with Secure Boot disabled and an empty installation sequence. [Debian Live Manual](https://live-team.pages.debian.net/live-manual/html/live-manual.en.html), [Trixie live-build configuration](https://manpages.debian.org/trixie/live-build/lb_config.1.en.html)

## UEFI smoke

```sh
sudo apt-get install qemu-system-x86 ovmf
bash tests/vm/boot-uefi.sh /absolute/path/to/debian-13-move-amd64.iso
```

1. Confirm that the UEFI GRUB menu appears and starts the live system.
2. Confirm that the Debian Move welcome window opens automatically after GNOME logs in.
3. Select **Get started** and confirm that the report lists UEFI and the 4 GiB disposable drive. Expect no Windows installation detection in this scenario.
4. Select **Try Debian** and confirm that GNOME remains available. Reopen Debian Move through the application launcher.

The QEMU script attaches the ISO as read-only virtual USB storage, creates a new firmware-variable copy and attaches a sparse scratch disk. It keeps the serial log and guest files together for review. Verify the image against its accompanying checksum with `sha256sum -c SHA256SUMS` from the image directory.
