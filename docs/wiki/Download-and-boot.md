# Download and boot

## Choose the right image

Check [GitHub Releases](https://github.com/DJDalgo/debian-move/releases) for an **ISO** and its matching **SHA256SUMS**. Only use assets listed for that release. A source ZIP cannot boot a computer.

| Image type | What it does |
| --- | --- |
| Setup Preview or diagnostic | Lets you try the desktop and review a plan. The preview ends at **Review**. |
| 1.0 test installer | Can install Debian alongside Windows and change partitions after your approval. Use a disposable VM or a backed-up spare PC. |

The latest source on GitHub can be newer than the available downloads. If you received a test image directly, use the checksum that came with it and check the [testing notes](../../RELEASE-NOTES.md). Developers can [build an image](../../iso/README.md).

## Check the file

Save the ISO and its checksum together in a new folder. In Windows File Explorer, open the folder, right-click an empty area and select **Open in Terminal**. In PowerShell, run

```powershell
Get-FileHash -Path .\*.iso -Algorithm SHA256
Get-Content -LiteralPath .\SHA256SUMS
```

Compare all 64 characters for the same filename. Capitalization does not matter. On Linux, run `sha256sum -c SHA256SUMS` in the folder and look for `OK`. If the hashes differ, stop and get a fresh copy from the original source.

## Prepare a spare computer

- Read the [supported configurations](../supported-platforms.md). Use one unencrypted Windows 10 or 11 installation on an internal GPT disk, with UEFI, Secure Boot off and an existing Windows Boot Manager entry. If you are unsure, try a disposable virtual machine first.
- Back up important files to a separate drive and check that you can restore them. Disconnect the backup before installing. Make cloud files available offline in Windows if you need them in Debian.
- Prefer at least 32 GiB of **unallocated** space in a single area. Free space inside C: is different. The test installer can check for a possible shrink, which needs separate approval. You can also [prepare unallocated space in Windows](https://learn.microsoft.com/en-us/windows-server/storage/disk-management/shrink-a-basic-volume).
- Finish Windows updates, save your work and use `shutdown /s /t 0` from Windows Command Prompt for a [full shutdown](https://learn.microsoft.com/en-us/troubleshoot/windows-client/setup-upgrade-and-drivers/fast-startup-causes-system-hibernation-shutdown-fail). Fast Startup can leave the Windows filesystem in use even when the laptop appears off.

## Write and boot the USB

1. Use a spare USB drive of at least 4 GB. **Writing the image erases that USB drive.** Copy anything you want to keep elsewhere.
2. In [Rufus](https://rufus.ie/), check the drive name and size under **Device**, select the ISO and click **Start**. Choose **DD Image mode** if offered. Wait for the write to finish, then safely eject the drive.
3. Connect the USB to your test PC. Open its one-time startup menu and select the **UEFI** entry for the USB.
4. Choose **Start Debian Move**. Use **Basic graphics** if the screen freezes or stays black. Older images may call the first entry **Live system**. See [startup troubleshooting](Troubleshooting.md) for the manual `nomodeset` option.
5. Choose **Try Debian** for the live desktop or [follow the setup screens](Setup-walkthrough.md). Stop if the disk or proposed sizes look unfamiliar.

## Try a virtual machine

Use an x86-64 UEFI guest with a disposable virtual disk and no host drives attached. A blank virtual disk is enough to try the desktop. To exercise installation, use a throwaway copy of a supported Windows guest and attach the verified ISO as **read-only virtual USB storage**. [QEMU smoke test](../../iso/README.md)
