# Build and test a Debian Move image

Run these commands from the repository root in a disposable **Debian 13 amd64** guest. Use a regular account with sudo, a local Linux filesystem, room for the unpacked desktop and build trees, a working Debian mirror and cached or reachable Cargo dependencies. Never give the guest access to host disks or personal shares.

## 1. Build the diagnostic image

```sh
sudo apt-get update
sudo xargs -a tools/debian-ci-packages.txt apt-get install -y --no-install-recommends
sudo apt-get install live-build debootstrap xorriso squashfs-tools grub-pc-bin \
  grub-efi-amd64-bin dosfstools mtools calamares calamares-settings-debian
bash tools/check-debian.sh
bash iso/scripts/build.sh
```

Record the new `dist/move-build.XXXXXXXX` folder printed by the script. It contains the diagnostic ISO, package manifest, log and checksum. The diagnostic assistant ends at Review. Image builds use Debian main, contrib and non-free-firmware with Secure Boot disabled. Keep the revision and the package manifest together because mirror versions change.

Set **build** to the actual folder from this run. Verify the base before adding a layer.

```sh
build=dist/move-build.XXXXXXXX
(cd "$build" && sha256sum -c SHA256SUMS)
```

## 2. Add the installer only when needed

These commands create new images. Use the verified diagnostic image as input. Run one of the following options.

**Restricted lab image** for the tagged, disposable Windows QEMU fixture only

```sh
bash iso/scripts/build-install-lab.sh "$build/debian-13-move-amd64.iso" "$build/lab.iso"
```

**Hardware test image** with disk changes enabled after review, including the experimental resize path

```sh
bash iso/scripts/build-install-lab.sh --hardware "$build/debian-13-move-amd64.iso" "$build/test.iso"
(cd "$build" && sha256sum test.iso > test.iso.sha256 && sha256sum -c test.iso.sha256)
```

The installer layer adds Calamares jobs, the packaged GRUB files, the startup helper, NTFS checks and AppBridge. The builder checks the boot configuration and hybrid UEFI layout. Record the new ISO's own checksum. Never distribute it with the base image's checksum.

## 3. Check the image before installation

For a locally built image, extract it into a fresh guest directory and verify the included manifest. Use an ordinary user and enough free space for a second copy.

```sh
image="$build/test.iso"
check=$(mktemp -d --tmpdir=/var/tmp)
xorriso -indev "$image" -report_system_area plain -report_el_torito plain
xorriso -osirrox on -indev "$image" -extract / "$check"
(cd "$check" && sha256sum -c sha256sum.txt)
```

Confirm GPT and a UEFI boot image, then boot it in QEMU.

```sh
sudo apt-get install qemu-system-x86 ovmf
bash tests/vm/boot-uefi.sh "$image"
```

The smoke test attaches a read-only virtual USB, new firmware variables and a 4 GiB scratch disk. Check the normal and basic graphics entries on separate boots. Confirm that the assistant opens, **Get started** shows UEFI and setup stops without Windows. Choose **Try Debian** to reach GNOME.

A blank-disk smoke test cannot establish dual-boot or resize safety. Follow the [storage and file verification checklist](../docs/testing.md) using disposable overlays and record results in the [progress log](../docs/progress.md). [Debian Live Manual](https://live-team.pages.debian.net/live-manual/html/live-manual.en.html) · [live-build configuration](https://manpages.debian.org/trixie/live-build/lb_config.1.en.html)
