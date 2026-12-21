# Download and boot

## Before you start

Use a spare [supported PC](../supported-platforms.md), an empty USB stick of at least **4 GB**, and a backup on a separate drive. Check that you can open the backup, then disconnect it before installing. The USB will be erased.

**Have Test 9 installed already?** Follow the [AppBridge repair path](Troubleshooting.md#update-an-existing-test-9-installation) to keep that installation.

## If you have the Windows Companion

Open the [1.0 release](https://github.com/DJDalgo/debian-move/releases/tag/v1.0.0) and download **Debian-Move-Companion.exe**, **Start-here.html**, and **SHA256SUMS**. Keep the included notices, licenses, and Rufus source with the downloads. The Companion needs Windows 10 or 11 x64 and roughly 2.2 GB of free space to extract the installer. Its window displays **1.0 Test 10**, the exact build checked on the laptop.

1. Copy the folder to the Windows laptop and verify the checksum using [Check the file](#check-the-file). Run **Debian-Move-Companion.exe** as your normal user. If a security control blocks the unsigned installer, stop and confirm the source.
2. Select **Check this PC**. Use **Check as administrator** if prompted. Finish any Windows checks and resolve encryption warnings in Windows. Turning off Fast Startup in Companion also switches off hibernation. Select **Scan Windows** and wait for it to pass.
3. Choose **Make a USB → Use included installer**. Companion verifies the image and offers **Open Rufus**. In Rufus, identify the spare USB by name and capacity, confirm the image, and choose **Start**. Select **DD Image mode** if asked and wait for **READY**. Decline any Windows prompt to format the finished USB.
4. Close Rufus. If prompted, confirm that it finished. On **Before you boot**, optionally enable the sign-in reminder. Save your work, choose **Shut down fully**, then confirm.
5. Turn the laptop on and open its one-time startup menu using the key shown by the manufacturer. Select the **UEFI** entry for the USB. Choose **Start Debian Move** and [follow the setup walkthrough](Setup-walkthrough.md). If the screen freezes, reboot from USB and choose **Basic graphics**. [More startup help](Troubleshooting.md#the-usb-wont-start-or-the-screen-freezes)

**Save ISO copy** saves a separate copy of the installer for later. To make it bootable, write it with Rufus. [Rufus project](https://rufus.ie/en/)

## Choose the right image

If you received a standalone ISO, use the matching `SHA256SUMS` or `ISO-SHA256SUMS`. A **test installer** can change your disk after review. A **Setup Preview** lets you try Debian or review a plan. The preview stops at Review. Source ZIPs contain project files and cannot boot your PC.

## Check the file

A checksum is a fingerprint for a file. Open the download folder in File Explorer, right-click an empty area, and choose **Open in Terminal**. For the Companion, run this in PowerShell.

```powershell
Get-FileHash -LiteralPath '.\Debian-Move-Companion.exe' -Algorithm SHA256
Get-Content -LiteralPath .\SHA256SUMS
```

Compare all 64 characters for the same filename. For a standalone ISO, replace the EXE filename with the exact ISO filename and use its matching checksum list. If the fingerprints differ, get a fresh copy from the original source.

## Write and boot the USB from a standalone ISO

1. Open [Rufus](https://rufus.ie/en/), verify the USB name and size, and select the checked ISO.
2. Choose **Start**, then **DD Image mode** if offered. Wait for **READY**.
3. Save your work and [fully shut down Windows](https://learn.microsoft.com/en-us/troubleshoot/windows-client/setup-upgrade-and-drivers/fast-startup-causes-system-hibernation-shutdown-fail). Then turn the PC on, select the UEFI USB entry, and [follow the setup walkthrough](Setup-walkthrough.md).

## Try a virtual machine

Use an x86-64 UEFI guest with a disposable virtual disk and no host drives attached. A blank virtual disk is enough to try the live desktop. An installation rehearsal needs its own Windows guest and backup. [Guest testing guide](../testing.md)
