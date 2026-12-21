# Troubleshooting

## Update an existing Test 9 installation

Already installed Debian successfully? Keep it. The optional **AppBridge-Recovery.pyz** trial replaces the installed Debian Move app and connection services without repartitioning, running a package repair or changing the Windows or EFI partitions. It uses Debian's installed Python interpreter so that it can run when APT cannot install a package.

1. Copy the file to the Debian account’s **Downloads** folder. Compare `sha256sum AppBridge-Recovery.pyz` with the supplied digest in **SHA256SUMS**. Only use the matching file from the builder. Keep your separate backup.
2. Save work, close AppBridge and let any running updates finish. Open Terminal in the folder containing the file. Check the existing plan first with `sudo python3 -I AppBridge-Recovery.pyz --check`. The command may ask for your Debian password.
3. If the check confirms the original selections, run `sudo python3 -I AppBridge-Recovery.pyz --apply`. The update keeps a private backup under `/var/lib/debian-move`. It rechecks the approved app IDs and leaves folder approvals and completed data imports in place. If the installation or owner cannot be verified, stop and retain the error.
4. Restart Debian and open **AppBridge**. Follow the network and package checks below. Use **Verify Windows** in the Windows Companion to resolve a pending Windows check.

The update cannot recreate data requests discarded by an earlier release, replace an old bootloader, or repair a damaged package database. Do not use the USB installer as an in-place update.

## The USB won’t start or the screen freezes

- Select the USB's **UEFI** entry in the one-time startup menu. If it is missing, verify the ISO and write it again in DD mode. Try another USB stick or port. [USB instructions](Download-and-boot.md)
- If you see repeated **SQUASHFS** read errors, stop. Check the ISO checksum and rewrite the USB before trying again. A graphics option cannot repair an unreadable image.
- For a blank screen or frozen startup, choose **Basic graphics** with **B** on the USB. On installed Debian, choose **Debian (basic graphics)**. On an older GRUB menu, highlight Debian, press **E**, add a space and `nomodeset` at the end of the line starting with `linux`, then press **Ctrl+X** or **F10**. The edit lasts for one boot.
- If the live desktop works, check the keyboard, Wi-Fi, touchpad and display before installing. Basic graphics can limit acceleration, gestures and animation. Update Debian and try the normal entry again. Proprietary NVIDIA drivers are separate.

## Setup stops before installation

| What you see | Next step |
| --- | --- |
| The last button says **Done**. | Check the image name. A diagnostic preview ends at Review. An installer shows **Install Debian** or **Resize and install** after a valid plan. |
| Windows cannot be verified. | Check the [requirements](../supported-platforms.md). Setup needs one unencrypted Windows installation and its EFI startup partition. Close open volumes in the live file manager and try a full Windows shutdown. |
| The installer asks for a clean filesystem. | Windows can leave a hibernated session through Fast Startup. Save your work, complete Windows updates and perform a full shutdown. If the warning persists, check the drive in Windows. |
| There is too little space. | Setup needs at least 32 GiB in one contiguous area. Only the test installer can check for a possible shrink. If no safe size is offered, do not force a resize. |
| Secure Boot is active or cannot be verified. | This build requires Secure Boot off. Try a disposable UEFI VM if you are unsure about changing firmware settings. |

## Windows resize stops

Test 5 could show **The installer could not complete ntfsresize** when its read-only trial failed. An early Test 6 image could still stop with **R10** during the final check. Use **Test 7** or newer. Setup tests your size from the storage screen and waits for Linux to finish refreshing its partition list before the last check. If a warning appears, take a photo of the code and the selected size. Keep account names, recovery keys and disk identifiers private.

| Code | What to do |
| --- | --- |
| R01 | Close any Windows folders open on the live desktop. Restart setup. |
| R02, R13 | Start Windows and let its drive check finish. If needed, use **Properties → Tools → Error checking** on the Windows drive. [Microsoft’s disk check reference](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/chkdsk) |
| R03 | Stop and back up your files. Investigate the read errors before trying to resize. |
| R04, R05 | Choose less space for Debian. If a smaller size passed its own test, setup offers a button for it. You can also [shrink the volume in Windows](https://learn.microsoft.com/en-us/windows-server/storage/disk-management/shrink-a-basic-volume). Leave the resulting space **unallocated**. |
| R06, R07, R08, R15 | Restart with a verified USB. Report the code if the check still runs out of memory, times out or cannot run. |
| R09, R11 | Scan again. Stop if the size, layout or identity cannot be verified. |
| R10 | The tool refused the size for an unrecognized reason. Check the drive in Windows and use already unallocated space if available. |
| R12, R14 | Resume Windows, save your work and use `shutdown /s /t 0` from Windows Command Prompt. |

If setup says **changes began**, do not repeat installation or create another partition. Start Windows and check the drive first. If it cannot start or files are missing, stop using that disk and get recovery help.

## Windows files are missing or read-only

1. Open **AppBridge → Windows files** and **Home → Windows Files**. Read **Reconnect Windows files.txt** if present. Standard Debian folders only link when you choose that option and the destination is empty.
2. If you resized Windows, start Windows first and let its drive check finish. If it was hibernated, resume that session. Save your work and use `shutdown /s /t 0` in Windows Command Prompt. [Microsoft’s full shutdown guide](https://learn.microsoft.com/en-us/troubleshoot/windows-client/setup-upgrade-and-drivers/fast-startup-causes-system-hibernation-shutdown-fail)
3. Return to Debian and check AppBridge. Use **Windows files → Reconnect** after addressing the reason shown. If AppBridge shows **F02** or **F04**, Windows still needs to check the volume. In Windows File Explorer, open the drive’s **Properties → Tools → Error checking** and complete any requested restart. A full shutdown alone will not clear a pending check. [Microsoft’s disk check documentation](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/chkdsk)
4. Check the exact account, folder and access level you selected. Cloud placeholders must be downloaded in Windows before Debian can read their contents. An advanced selection must be a personal folder on a verified drive.

| Folder code | Next step |
| --- | --- |
| F01, F02, F04 | Use error checking on the Windows drive. Restart Windows if it asks. |
| F03, F05 | Resume Windows, save your work and fully shut down. If F05 returns, check the drive in Windows. |
| F06, F07 | Check that the selected drive is still present. A replacement partition needs a new reviewed setup plan. |
| F08 | Close Windows folders already open in Debian’s Files app, eject that volume there and use **Reconnect** in AppBridge. |
| F09 | Stop and check device encryption in Windows. Pausing BitLocker protection does not decrypt the volume. |
| F10 | A drive passed checks but could not be connected. Close any disk tools and choose **Reconnect**. |
| F11 | Disconnect any duplicate or cloned drive. AppBridge needs one unique match. |
| F12 | Make online-only files available locally in Windows, then perform a full shutdown. |
| F13 | Choose a local, unencrypted personal folder without Windows links. Do not remove protection from files just to share them. |
| F14 | Windows has a scheduled or custom drive check. Boot Windows and let its checks finish. |

After shrinking Windows, F02 can persist after a full shutdown. It means Windows still marks the volume as needing a check. Return to Windows, run **Verify Windows** in the Companion and allow any required restarts. Check **Properties → Tools → Error checking** if the issue persists. Do not force a writable mount, delete a hibernation file or clear the dirty flag manually.

## Debian package setup was interrupted

In **AppBridge → Apps**, expand **Details** for the affected package. The screen identifies the source, stage and next action. Another updater may own the lock. Let it finish. Never delete lock files or interrupt a package script.

- If Debian needs to finish unpacked packages, select **Finish Debian package setup** and authorize it. The worker runs [dpkg’s configuration step](https://manpages.debian.org/trixie/dpkg/dpkg.1.en.html) with the normal package locks and checks the result.
- If dependencies need repair, select **Review proposed repair**. Inspect the package names and versions. Approve only changes you understand. AppBridge checks the proposal again and refuses removals or replacement of installed versions.
- If a setup script continues to fail, note the named package and stage. Export diagnostics. Repeatedly clicking Retry will not fix a failed maintainer script. Flatpak downloads and safe Windows connections can continue separately.

## The power menu does not respond

If GNOME returns to the desktop while Debian packages are being configured, look for **Finishing an app installation**. Downloads can pause, but APT may temporarily block a power request to protect an active install. When the wait ends, choose **Restart…** or **Power Off…** and confirm again in GNOME. If you choose **Stay on** or the prompt times out, use the normal power menu later. AppBridge never forces a restart.

Save work and check for a Windows import, Debian package configuration or an open application asking for input. Let it finish. Open **AppBridge → Startup** to check whether the desktop authorizes power actions. When available, choose **Restart…** or **Power off…** and confirm. These actions use the system power service and do not override inhibitors. If shutdown stalls again, record the last visible message and export diagnostics on the next boot. Forced power loss can interrupt package setup.

## Export diagnostics

Open the diagnostics section in setup or AppBridge. Review the preview before saving. The ZIP contains the displayed JSON with stage and error codes, exit statuses, counts, startup and power categories. It excludes filenames, usernames, volume IDs, raw registry contents, credentials and raw log text. The archive stays local. On the live USB, copy it to a separate safe location before restarting because the live session is temporary. Keep the package name and stage shown in the app if you need to report a specific failure.

## An app or its settings are missing

Connect to the internet. AppBridge retries when NetworkManager connects and also checks pending downloads periodically. Open **AppBridge → Apps** to see progress or choose **Retry downloads**. For Steam, wait for the installer and its 32-bit dependencies, then sign in and let Steam check the copied library. The **App data** page shows which settings were applied, which files need to be opened manually and which existing profiles were kept. [Supported apps and data](../appbridge.md)

## Return to Windows or recover the startup menu

Remove the USB after shutdown. Choose **Windows** with **W** in GRUB or **Windows Boot Manager** from the one-time firmware menu. If the computer starts Windows automatically, choose **Debian** from that menu. In **AppBridge → Startup**, use **Restore startup menu** only when it reports **Windows first** and you want to restore the Debian menu. If the startup status is unverified, use the firmware menu.

When [reporting a problem](https://github.com/DJDalgo/debian-move/issues/new), include the image version, the last screen reached and the error text. Remove private names, paths, drive identifiers and keys from screenshots and logs.
