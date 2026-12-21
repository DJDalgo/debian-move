# Follow the setup screens

[Prepare the USB and your backup](Download-and-boot.md) first. Boot the USB, choose **Get started**, check the drive sizes and choose **Continue**. This first check is read-only. You can choose **Try Debian** to explore the live desktop.

![Welcome screen](../assets/setup.png)

## 1. Give Debian its own space

- **Dual boot** keeps Debian and Windows available in the startup menu.
- **Move to Debian** is for using Debian every day. Windows and its files stay on the drive. This option does not reclaim the Windows partition.

Prefer an existing unallocated area of at least 32 GiB. Set **Space for Debian** and allow extra room for downloads, app settings and games. The installer formats only the new Debian partition.

If there is too little space, the hardware installer may offer **Check Windows resize options**. If it already found space, use **Need more space? Check Windows resize**. The first check estimates the available space. Choosing **Choose folders** or the recommended setup runs a second read-only test if Windows needs to shrink. It tests the exact size you chose. A large drive can take several minutes.

If the test fails, stay on the storage screen. For some size limits you can select a smaller, separately checked option. Review the [resize code](Troubleshooting.md#windows-resize-stops) before trying again. Setup never changes your choice automatically. Review shows the old and new Windows sizes before any resize. Resizing is experimental. Stop if the size, layout or backup is uncertain.

An unallocated area can still contain an old filesystem signature. Read the separate warning about lost recovery options. Allow clearing only when the exact region is the one you intended to reuse and you know you do not need anything from it. When shrinking Windows, setup can only check the released region after the shrink. If it finds something outside the approval, it stops. Never clear a drive or delete a partition to get past this warning.

If you used the graphics fallback, check **Start with basic graphics**. It uses `nomodeset` and may limit gestures and acceleration.

With one eligible profile, **Review defaults** takes you straight to the review screen. This selects the standard folders **with editing enabled**, recommended apps and supported data. You can change these choices at Review. Otherwise select **Choose folders**.

## 2. Choose your Windows folders

![Windows folder choices](../assets/folders.png)

1. Select the Windows account and the folders you want. Check **Allow editing from Debian** carefully. It can be on by default in the installer. Turn it off for read-only access.
2. Select **Use these as my Debian folders** to open Windows Documents from Debian Documents and do the same for other selected standard folders. Existing nonempty Debian folders stay intact. Find all connected shares under **Windows Files**.
3. For additional folders, open **Advanced → Add a folder**. Choose a detected drive, browse or enter the path, then select **Add this folder**. The installer excludes whole drives, protected directories, other profiles and overlapping selections.

**Editing affects the original files.** Editing or deleting a shared file affects both systems. It is not a second copy or a backup. If a folder is unavailable, check [how to reconnect it](Troubleshooting.md).

## 3. Choose apps for Debian

Use **Native** for Linux versions, **Alternatives** for replacements and **Check first** for suggestions requiring your judgment. For an unmatched Windows program, open **No match → Find app**. You can select a different package with **Change**.

Review **Bring my app data**. If Steam was detected, select Steam and **Move Gaming** to include the default library and local saves. These are one-time copies. Check [the list of supported data](../appbridge.md) before relying on an import. Choose **Review plan**.

## 4. Review your setup plan

Check the drive, Windows and Debian sizes, folder paths, editing access, package sources and imports. Use **Edit** or **Back** to make changes. The diagnostic image ends here.

On a spare PC or disposable Windows VM, confirm your backup only after you have verified it. The hardware installer shows **Install Debian** or asks for separate approval to **Resize and install**. Create your Debian account in the installer. Wait for successful completion and the automatic restart. Remove the USB as the computer restarts.

## First startup

1. Wait for **Debian is installed**. If the screen asks for Windows verification, leave the Windows restart selected. The installer requests one boot into Windows. If you see GRUB, choose **Windows Boot Manager** with **W**. Remove the USB during the restart. If setup used existing space and no check is requested, choose Debian and skip to step 4.
2. Let Windows finish checking the drive. Sign in with the account you used in the Companion. If the reminder does not open, launch the Companion and choose **Verify Windows**. Check the drive, allow the administrator check if needed and run **Scan Windows**. If Windows needs a restart, choose Windows again and let it finish. Without the Companion, use **This PC → Windows drive → Properties → Tools → Error checking**.
3. Once the drive is clear, save your work and choose **Shut down fully**, then confirm the shutdown. Power on, leave the USB disconnected and select Debian in the startup menu. If the PC starts Windows first, see [startup help](Troubleshooting.md#return-to-windows-or-recover-the-startup-menu).
4. Sign in to Debian. Open network settings from **AppBridge**, join the network and choose **Start downloads** once connected. **Start when online** lets the worker wait for a connection. **Continue offline** waits for a new connection. Leave the computer plugged in while the approved apps download. You can reopen AppBridge from Activities.
5. Check **Apps**, **Windows files** and **App data** separately. If a folder is unavailable, read the message at the top. Downloads can continue while Windows still needs a check. If you enabled editing, create a disposable document and verify a change in each system after a full shutdown. Keep your backup.

[Startup and file troubleshooting](Troubleshooting.md) · [Results and remaining limits](../progress.md)
