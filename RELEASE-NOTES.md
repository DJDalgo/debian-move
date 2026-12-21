# Debian Move release notes

## 1.0

The project owner confirmed the physical laptop test and approved release. The Companion and ISO are byte-for-byte identical to the validated **1.0 Test 10** build, so that label still appears in the installer. The public filenames differ from the local trial filenames listed below. Use the **SHA256SUMS** supplied with the [GitHub release](https://github.com/DJDalgo/debian-move/releases/tag/v1.0.0).

Start with the [Windows Companion guide](docs/wiki/Download-and-boot.md), then follow the [installer walkthrough](docs/wiki/Setup-walkthrough.md). Existing Test 9 systems can use the [offline AppBridge update](docs/wiki/Troubleshooting.md#update-an-existing-test-9-installation).

**Use a spare machine and keep a verified independent backup.** The installer can write to disk. A diagnostic preview stops at Review. Check the image name and checksum before booting.

## 1.0 Test 10 · local hardware trial

**Start in the trial folder.** Open **Start here.html** for the two setup paths. If Test 9 is already installed, use the [offline AppBridge update](docs/wiki/Troubleshooting.md#update-an-existing-test-9-installation) first. Leave your partitions alone. For a fresh install, use **Debian Move Companion.exe** on a supported Windows laptop. It contains Rufus and the installer. No separate ISO download is required. Choose **DD Image mode** when asked. [Requirements](docs/supported-platforms.md) · [Walkthrough](docs/wiki/Setup-walkthrough.md) · [Laptop checklist](docs/laptop-trial.md)

| Local file | Bytes | SHA-256 |
| --- | ---: | --- |
| Debian Move Companion.exe | 2,141,730,832 | `3edd54e7f5183a97e4fa079960c83ead3c7250e9b375f896deb91612787a5f5c` |
| Included installer, available from **Save ISO copy** | 2,139,641,856 | `41cbd14120a8f97e0429ff1ef3a7a59985445c366cf51e14359b7ea681498e9a` |
| AppBridge-Recovery.pyz | 1,968,550 | `7c9c2dbd2895da2b35f6fe357bb7223d5b73dd2bcf3804a43d42e663525bbbdb` |

- The Windows Companion checks the system drive before preparing the USB. After a resize, it can request a full Windows startup check with your approval and requires a fresh scan before the final shutdown. The optional sign-in reminder expires after seven days.
- Setup rechecks the reviewed Windows size before resizing and records progress on the existing EFI partition. It checks for leftover filesystem signatures only in the proposed new area. Unknown layouts stop the installation. Back up the laptop before starting.
- After a resize, setup requests one Windows boot. Press **W** for Windows each time a further check needs a restart. Sign back in, finish **Verify Windows**, choose **Shut down fully**, then power on and select Debian. If startup freezes, try **Basic graphics**. The older manual fallback is the kernel argument `nomodeset`. [Startup help](docs/wiki/Troubleshooting.md#the-usb-wont-start-or-the-screen-freezes)
- AppBridge separates connection problems, package failures, file sharing and supported app data. A failed Debian package can now identify a shared problem and offer an authenticated repair. Flathub can still proceed. Downloads can pause for shutdown. If GNOME returns to the desktop while APT is configuring packages, wait for the AppBridge prompt to offer the power action again.
- The [guest test record](docs/progress.md) covers Windows, Debian, virtual USB writes, the two package sources, imports, file sharing and power actions. The Companion is unsigned. The 1.0 release above preserves this validated build.

**Known limits.** The resize path is experimental. The final guest completed the full Windows drive check without errors. An earlier Windows guest recorded stop code 0xA before and after installation, and a Windows-only guest stalled on shutdown. The cause of those earlier failures remains unresolved. Keep a verified backup and stop if Windows is unstable. GPU, wireless, power management and game compatibility still need physical testing. AppBridge imports selected data once and preserves existing profiles. Some apps need you to sign in again. [Windows stop code reference](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/bug-check-0xa--irql-not-less-or-equal) · [Supported imports](docs/appbridge.md#app-data)

## 1.0 Test 9 · superseded by Test 10

Use `debian-move-1.0-test9-amd64.iso` (2,139,170,816 bytes) with its matching `SHA256SUMS`.

```text
98ca3af6acfb647bd5d847ff40186b934017e5db9e4c333a93bf5cfc81c67564
```

This candidate includes Test 8’s sharing, data import and network retry changes. It also waits for APT to release its package list lock, which GNOME Software may hold when the network first connects. AppBridge keeps generated APT caches in memory to avoid conflicts with background refreshes. The Debian guest held and released the real lock while the packaged installer waited, then verified the requested package installed.

After resizing Windows, complete any Windows disk check before using shared files. If AppBridge shows **F02** or **F04**, use Windows drive error checking. See the [laptop setup walkthrough](docs/wiki/Setup-walkthrough.md), [troubleshooting](docs/wiki/Troubleshooting.md) and [test results](docs/progress.md).

## 1.0 Test 8 · superseded by Test 9

Use `debian-move-1.0-test8-amd64.iso` (2,139,170,816 bytes) with its matching `SHA256SUMS`.

```text
92484621b41fe82af77cfa2dddc6b64c6d9e6b5daf3511118a4185773978d9d9
```

AppBridge now starts pending downloads when the network connects and retries periodically. Debian package and Flatpak checks run independently. Windows folder sharing waits for the approved disk and explains which check prevented a connection. After a resize, start Windows first and let it finish checking the drive. If AppBridge shows **F02** or **F04**, use Windows drive error checking. A full shutdown alone will not clear either condition.

See the [laptop setup walkthrough](docs/wiki/Setup-walkthrough.md), [troubleshooting](docs/wiki/Troubleshooting.md) and [test results](docs/progress.md).

## 1.0 Test 7 · local laptop test

Use `debian-move-1.0-test7-amd64.iso` (2,139,166,720 bytes). Verify the file against the accompanying `SHA256SUMS` before flashing a spare USB drive.

```text
30a295fe3ae732e601a65a92b85d1a656f5f9e2ebd9fbd0cf24d940ac0fdceb5
```

Test 5 could stop with “The installer could not complete ntfsresize.” The withdrawn Test 6 image could still stop with R10 before resizing. **Reflash the USB with Test 7.** It waits for the Windows partition to reappear after Linux refreshes the disk layout and checks the drive, filesystem and size again. It also tests the selected size while you are still on the storage screen. A refusal now gives a [reason code and next steps](docs/wiki/Troubleshooting.md#windows-resize-stops). For some size limits you can review a smaller size that passed its own check. Setup repeats the checks immediately before resizing. It leaves the request unchanged unless you approve a new one.

If you shrink Windows, **start Windows first** after removing the USB. Press **W** at the installed boot menu. Let any disk check finish, sign in, check your files and fully shut down Windows before trying Debian. If Windows needs attention, leave the shared folders alone until Windows reports a clean drive. Never force a resize or a writable mount.

The installed boot menu also uses the firmware graphics driver on UEFI. If the laptop previously froze during startup, choose **Basic graphics** on the USB. Read the [test results](docs/progress.md) before approving disk changes. This build is for local testing and has no public release.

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

An earlier dual-boot test used a disposable Windows 11 disk. Debian and Windows reached their desktops through GRUB and exchanged files in the same Documents folder. That result applies to that build and configuration. Read the [per-build results](docs/progress.md) before testing another machine.

[Download and boot](docs/wiki/Download-and-boot.md) · [Hardware limits](docs/supported-platforms.md) · [Troubleshooting](docs/wiki/Troubleshooting.md)
