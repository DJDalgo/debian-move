# Download and boot

## Get the image

1. Open [Releases](https://github.com/DJDalgo/debian-move/releases) and select the **Setup Preview** prerelease.
2. Under **Assets**, download `debian-13-move-folder-sharing-amd64.iso` and `SHA256SUMS` into the same directory. `packages.txt` lists the packages in the image. GitHub also provides source archives for the release tag.

Use an x86-64 PC with UEFI or an x86-64 virtual machine configured for UEFI. The initial Windows target for setup planning is one unencrypted Windows 10 or 11 installation on an internal GPT drive. The preview can still open the live desktop when planning is unavailable. Keep a backup of important files before trying any OS boot or setup workflow.

## Verify the download

On Windows, open PowerShell in the download directory and run:

```powershell
Get-FileHash .\debian-13-move-folder-sharing-amd64.iso -Algorithm SHA256
Get-Content .\SHA256SUMS
```

The two 64-character hashes must match. Uppercase and lowercase letters are equivalent in a checksum. If the hashes differ, download both files again before writing the image.

On Linux, run `sha256sum -c SHA256SUMS` in the download directory and look for `OK`.

## Try it in a virtual machine

1. Create an x86-64 virtual machine with UEFI and attach the ISO as virtual boot media. Use a disposable virtual disk and avoid attaching physical drives.
2. Start the virtual machine, select **Live system** in the boot menu, and wait for Debian Move to open.
3. A blank virtual disk is enough to try the desktop. To test Windows detection or setup planning, use a disposable virtual Windows image with the required disk layout.

## Boot from a USB drive

1. Use a spare USB drive of at least 4 GB. Copy anything you want to keep off it first. The image-writing step erases that drive.
2. On Windows, open [Rufus](https://rufus.ie/), choose the USB under **Device**, and select the ISO under **Boot selection**. Double-check the USB's name and size, then click **Start**. If Rufus asks how to write the image, choose **DD Image mode**. [Debian USB guidance](https://wiki.debian.org/DebianInstall#Creating_a_Bootable_Debian_USB_Flashdrive)
3. Restart your computer with the USB plugged in. Open the one-time startup menu using the key your computer shows at startup and select the **UEFI** entry for the USB. The menu key depends on your PC model.
4. Select **Live system**. When the preview opens, follow the [setup walkthrough](Setup-walkthrough.md), or choose **Try Debian** to open the desktop.

If a firmware security setting blocks startup, use a disposable UEFI virtual machine to try this preview. The [troubleshooting guide](Troubleshooting.md) also explains how to boot back into Windows.

## Hardware installer preview

Use the hardware installer image and the checksum provided with that exact build. The diagnostic image can show your plan at **Review**.

- Use an x86-64 laptop that boots Windows in UEFI mode from an unencrypted internal SATA or NVMe GPT drive. The installer requires Secure Boot to be off and an existing Windows Boot Manager firmware entry.
- Back up your important files. The hardware installer can use existing **unallocated** space or check whether it can shrink Windows to make room. Debian needs one contiguous area of at least 32 GiB. If setup cannot verify a suitable area, you can prepare space in Windows Disk Management. [Microsoft Disk Management instructions](https://learn.microsoft.com/en-us/windows-server/storage/disk-management/shrink-a-basic-volume)
- Fully shut down Windows before starting the USB. Save your work and run `shutdown /s /t 0` from Windows Command Prompt. [Microsoft full shutdown instructions](https://learn.microsoft.com/en-us/troubleshoot/windows-client/setup-upgrade-and-drivers/fast-startup-causes-system-hibernation-shutdown-fail)
- Flash the image to a spare USB drive using the steps above, then select the USB from the laptop’s UEFI startup menu. In Debian Move, choose **Get started → Plan Setup → Dual-Boot Mode** and review the disk, folders, and AppBridge selections before confirming your backup.

Debian creates and formats its own partition in the reviewed space. Previous tests verified this on disposable SATA and NVMe guest disks. Check the release notes for the hardware test status of the image you are using.
