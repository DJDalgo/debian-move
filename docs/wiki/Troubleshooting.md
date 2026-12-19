# Troubleshooting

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

## Windows files are missing or read-only

1. Open **AppBridge → Windows files** and **Home → Windows Files**. Read **Reconnect Windows files.txt** if present. Standard Debian folders only link when you choose that option and the destination is empty.
2. If you resized Windows, start Windows first and let its drive check finish. If it was hibernated, resume that session. Save your work and use `shutdown /s /t 0` in Windows Command Prompt. [Microsoft’s full shutdown guide](https://learn.microsoft.com/en-us/troubleshoot/windows-client/setup-upgrade-and-drivers/fast-startup-causes-system-hibernation-shutdown-fail)
3. Return to Debian and check AppBridge. Use **Reconnect** if offered. If a volume remains unsafe, [check the drive in Windows](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/chkdsk). Avoid forcing a writable mount.
4. Check the exact account, folder and access level you selected. Cloud placeholders must be downloaded in Windows before Debian can read their contents. An advanced selection must be a personal folder on a verified drive.

## An app or its settings are missing

Connect to the internet, open **AppBridge → Apps** and use **Retry downloads**. For Steam, wait for the installer and its 32-bit dependencies, then sign in and let Steam check the copied library. The **App data** page shows which settings were applied, which files need to be opened manually and which existing profiles were kept. [Supported apps and data](../appbridge.md)

## Return to Windows or recover the startup menu

Remove the USB after shutdown. Choose **Windows** with **W** in GRUB or **Windows Boot Manager** from the one-time firmware menu. If the computer starts Windows automatically, choose **Debian** from that menu. In **AppBridge → Startup**, use **Restore startup menu** only when it reports **Windows first** and you want to restore the Debian menu. If the startup status is unverified, use the firmware menu.

When [reporting a problem](https://github.com/DJDalgo/debian-move/issues/new), include the image version, the last screen reached and the error text. Remove private names, paths, drive identifiers and keys from screenshots and logs.
