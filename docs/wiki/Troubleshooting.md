# Troubleshooting

## Windows Files shows a reconnect message

Open **Reconnect Windows files.txt** in **Windows Files**. It explains which safety check blocked the mount. Start Windows, resume your session if it was hibernated, save your work, and run `shutdown /s /t 0` from Windows Command Prompt. Start Debian again. If the message returns, use Windows to check the affected drive for errors. Debian reconnects the folders when the checks pass. [Microsoft full shutdown instructions](https://learn.microsoft.com/en-us/troubleshoot/windows-client/setup-upgrade-and-drivers/fast-startup-causes-system-hibernation-shutdown-fail) · [Microsoft disk checking instructions](https://learn.microsoft.com/windows-server/administration/windows-commands/chkdsk)

| What you see | What to check |
| --- | --- |
| The release page gives a 404 or asks you to sign in. | Sign in to GitHub with the account that has been granted repository access, then open [Releases](https://github.com/DJDalgo/debian-move/releases) again. |
| The checksum differs. | Download the ISO and `SHA256SUMS` from the same prerelease and compare them again. |
| The USB is missing from the startup menu. | Check that you wrote the image to the USB, reconnect the drive, and look for its UEFI entry. Try another USB port or use a UEFI virtual machine. |
| The computer shows a Secure Boot error or setup cannot verify the boot state. | Try the preview in a disposable UEFI virtual machine. Secure Boot is outside the verified setup configuration. |
| Planning cannot confirm Windows. | The initial target is one unencrypted Windows 10 or 11 installation on an internal GPT drive. BitLocker, complex storage, and ambiguous layouts can prevent setup planning. Keep your existing Windows settings and use **Try Debian** to explore the desktop. |
| There is no space for Debian. | The preview requires at least 32 GiB of contiguous unallocated space. It cannot shrink Windows for you. |
| An Advanced folder cannot be added. | Check the drive letter and exact folder spelling. Choose a personal data folder on an eligible NTFS drive. System folders, entire drives, other accounts, and linked destinations may be unavailable. |
| An app has no suggestion. | The catalog covers selected Windows desktop apps. You can leave the app unselected and choose software later in Debian. |

## Return to Windows

Shut down the live desktop, unplug the USB, and start the computer again. If the startup menu appears, choose **Windows Boot Manager**. In the dual-boot lab, the native Windows Boot Manager reached the desktop. The GRUB Windows entry still had a display issue in the virtual machine.

When reporting an issue, include the preview version, the screen where it happened, and the exact error text. Remove personal folder paths, account names, drive IDs, and keys from screenshots or logs before sharing them.
