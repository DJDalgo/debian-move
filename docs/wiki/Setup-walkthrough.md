# Follow the setup screens

[Prepare the USB and your backup](Download-and-boot.md) first. Boot the USB, choose **Get started**, check the drive sizes and choose **Continue**. This first check is read-only. You can choose **Try Debian** to explore the live desktop.

![Welcome screen](../assets/setup.png)

## 1. Give Debian its own space

- **Dual boot** keeps Debian and Windows available in the startup menu.
- **Move to Debian** is for using Debian every day. Windows and its files stay on the drive. This option does not reclaim the Windows partition.

Prefer an existing unallocated area of at least 32 GiB. Set **Space for Debian** and allow extra room for downloads, app settings and games. The installer formats only the new Debian partition.

If there is too little space, the hardware installer may offer **Check Windows resize options**. If it already found space, use **Need more space? Check Windows resize**. This starts a check. It can take a few minutes. The proposed Windows size appears at Review before anything is resized. Resizing is experimental. Stop if the size, layout or backup is uncertain.

If you used the graphics fallback, check **Start with basic graphics**. It uses `nomodeset` and may limit gestures and acceleration.

With one eligible profile, **Review defaults** takes you straight to the review screen. This selects the standard folders **with editing enabled**, recommended apps and supported data. You can change these choices at Review. Otherwise select **Choose folders**.

## 2. Choose your Windows folders

![Windows folder choices](../assets/folders.png)

1. Select the Windows account and the folders you want. Check **Allow editing from Debian** carefully. It can be on by default in the installer. Turn it off for read-only access.
2. Select **Use these as my Debian folders** to open Windows Documents from Debian Documents and do the same for other selected standard folders. Existing nonempty Debian folders stay intact. Find all connected shares under **Windows Files**.
3. For additional folders, open **Advanced → Add a folder**. Choose a detected drive, browse or enter the path, then select **Add this folder**. The installer excludes whole drives, protected directories, other profiles and overlapping selections.

**These are the original files.** Editing or deleting a shared file affects both systems. It is not a second copy or a backup. If a folder is unavailable, check [how to reconnect it](Troubleshooting.md).

## 3. Choose apps for Debian

Use **Native** for Linux versions, **Alternatives** for replacements and **Check first** for suggestions requiring your judgment. For an unmatched Windows program, open **No match → Find app**. You can select a different package with **Change**.

Review **Bring my app data**. If Steam was detected, select Steam and **Move Gaming** to include the default library and local saves. These are one-time copies. Check [the list of supported data](../appbridge.md) before relying on an import. Choose **Review plan**.

## 4. Review your setup plan

Check the drive, Windows and Debian sizes, folder paths, editing access, package sources and imports. Use **Edit** or **Back** to make changes. The diagnostic image ends here.

On a spare PC or disposable Windows VM, confirm your backup only after you have verified it. The hardware installer shows **Install Debian** or asks for separate approval to **Resize and install**. Create your Debian account in the installer. Wait for successful completion and the automatic restart. Remove the USB as the computer restarts.

## First startup

- **If Windows was resized**, select Windows first with **W** in GRUB. Let Windows finish checking the drive. Save your work, shut Windows down fully and start Debian. The sharing and import services wait until the volume passes safety checks.
- **If you used existing unallocated space**, select Debian and sign in. Open **AppBridge** to check downloads, data imports, folders and the startup menu. Connect to the internet for package downloads.
- Try a small disposable file in a shared folder before working with important originals. For editable shares, check it from each OS after a full shutdown. Keep your separate backup.

[Startup and file troubleshooting](Troubleshooting.md) · [Results and remaining limits](../progress.md)
