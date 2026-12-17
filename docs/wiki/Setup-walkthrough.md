# Setup walkthrough

## Check the computer

Choose **Get started** to see what the preview detects. Choose **Plan Debian setup** to check whether it can verify Windows and propose a layout. You can choose **Try Debian** at any time to explore the live desktop.

## Choose space and mode

- **Dual-Boot Mode** plans for everyday use of both Debian and Windows.
- **Move Mode** plans for everyday use of Debian and keeps the Windows volume that contains your original files.

Setup first looks for at least 32 GiB of contiguous space outside the existing partitions. In the hardware installer, choose **Resize Windows if more space is needed** to check how much space the installer can make on a supported Windows drive. Choose a size for Debian and continue through setup. The review shows any Windows resize and asks you to approve it and confirm your backup.

The installer checks the exact new size before making changes. It shortens the Windows partition in place and formats the new Debian partition. After installation, start Windows from the boot menu and let it finish checking its drive. Fully shut down Windows before returning to Debian. The Windows folders reconnect with the approved access once the filesystem passes its safety checks. AppBridge can still install apps during resize setup. App data and Steam saves stay on Windows for later import.

If Windows skips its startup check and Debian shows a reconnect message, use Windows to check the resized drive for errors. [Microsoft disk check instructions](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/chkdsk)

If the live installer had to use basic graphics, setup selects **Start Debian with basic graphics by default**. You can choose a normal Debian boot from the installed startup menu. If the screen freezes with normal graphics, choose **Debian (basic graphics)**.

## Choose folders

Select the Windows account and the standard folders you want to review. Open **Advanced options → Browse Windows folders** to select an eligible drive by letter, browse to a directory, and choose **Add this folder**. You can also enter the full path with the exact folder spelling. Eligible shares are personal data on verified internal NTFS drives. Protected Windows folders, other users' profiles, and links outside the selected folder are excluded.

Read-only is the default. **Allow editing these files from Debian** records permission to edit in the plan. With the installed sharing service, an edit, rename, or deletion changes the original file on NTFS. A writable share requires a full Windows shutdown and a successful filesystem safety check.

Select **Use Windows folders as my Debian folders** to connect selected standard folders such as Documents and Pictures to the matching folders in Home. They follow your read or write choice. Existing Debian folders that contain files are preserved. All shares also appear under **Windows Files** when the Windows drive is available.

## Choose apps

Search for detected Windows apps by name or filter to Linux versions and alternatives. Each choice shows its source, Debian or Flathub, and each alternative shows which Windows app it replaces. Select the Flathub apps you want individually. In the installation-enabled image, you can also copy supported app data and choose **Move Gaming** when Steam is detected. After setup, open **AppBridge** in Debian to see which apps installed and where your copied data is stored. [AppBridge and Move Gaming guide](../appbridge.md)

## Review the plan

Check the mode, Debian space, exact folder paths, access choice, and app list. Use **Back** to revise your choices. The diagnostic preview stops here. The installation-enabled build prompts for a Debian account and schedules a restart after completing setup and unmounting the installed system. You can also restart from the finish screen. If the computer starts the USB again, remove it and select Debian from the computer's boot menu. [Verification notes](../progress.md)
