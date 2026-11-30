# Download and boot

## Get the image

1. Sign in to GitHub with an account that has access to the private repository.
2. Open [Releases](https://github.com/DJDalgo/debian-move/releases) and select the **Setup Preview** prerelease.
3. Under **Assets**, download `debian-13-move-folder-sharing-amd64.iso` and `SHA256SUMS` into the same directory. `packages.txt` lists the packages in the image. GitHub also provides source archives for the release tag.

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
