# Debian Move 1.0 testing notes

**Use a spare machine and keep a verified independent backup.** The installer can write to disk. A diagnostic preview stops at Review. Check the image name and checksum before booting.

## 1.0 Test 5

The test image is `debian-move-1.0-test5-amd64.iso` (2,139,226,112 bytes). Compare it with the matching `SHA256SUMS`. For this exact build, the SHA-256 is

```text
b359941171b66eeea26ada78361a7d3e729fd3c8d1f85b7deab8f09d341cb600
```

This build corrects garbled output when starting **Basic graphics** on the tested UEFI virtual display. GRUB now loads the font from its location on the live image and uses the firmware display driver on UEFI. All 572 internal file checks passed. The normal and basic options both opened the setup assistant. [See the results and limits for each build](docs/progress.md).

## What to try

- Start from USB and follow the new setup assistant. Pick a Windows account, choose which original folders Debian should open and decide whether it may edit them.
- Use the existing free-space option first. The installer offers an experimental Windows shrink after an additional check and explicit approval. It formats only the new Debian partition.
- Try both entries in the GRUB menu. Press **W** for Windows. Debian’s **AppBridge → Startup** page checks the boot order.
- Check **AppBridge** after signing in. The background installer handles reviewed Debian and Flathub choices. It includes the Steam installer and its 32-bit dependencies. Verify app data separately from app installation.
- The latest source adds the searchable 5,285-package catalog, manual vendor guides and selective data imports. [Read the list of supported formats](docs/appbridge.md).

## Booting and hardware

If the screen goes black or freezes, choose **Basic graphics** on the USB or **Debian (basic graphics)** on the installed system. On an older GRUB menu, press **E**, add a space and `nomodeset` at the end of the line starting with `linux`, then press **Ctrl+X** or **F10**. This workaround can limit acceleration, gestures and smooth animations.

An earlier physical laptop test required `nomodeset`. Windows files opened, but networking, graphics and Steam setup needed work. The current images include the GNOME desktop task, libinput, Mesa, additional graphics and Wi-Fi firmware and the Realtek Ethernet firmware missing during that test. Proprietary NVIDIA drivers are separate. Individual wireless adapters, touchpads and hybrid GPUs still require physical validation.

## Verification

The dual-boot test used a disposable Windows 11 disk. Debian and Windows reached their desktops through GRUB and exchanged files in the same Documents folder. This is evidence for one tested configuration. Read the [per-build results](docs/progress.md) before testing another machine.

[Download and boot](docs/wiki/Download-and-boot.md) · [Hardware limits](docs/supported-platforms.md) · [Troubleshooting](docs/wiki/Troubleshooting.md)
