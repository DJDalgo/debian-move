# Setup walkthrough

## Check the computer

Choose **Get started** to see what the preview detects. Choose **Plan Debian setup** to check whether it can verify Windows and propose a layout. You can choose **Try Debian** at any time to explore the live desktop.

## Choose space and mode

- **Dual-Boot Mode** plans for everyday use of both Debian and Windows.
- **Move Mode** plans for everyday use of Debian and keeps the Windows volume that contains your original files.

The space picker uses a contiguous area of at least 32 GiB that is already unallocated on the Windows disk. Free space shown inside the Windows `C:` drive is different from unallocated space outside its partitions. The preview reports the limitation when it cannot find a suitable area.

## Choose folders

Select the Windows account and the standard folders you want to review. Open **Advanced options → Browse Windows folders** to select an eligible drive by letter, browse to a directory, and choose **Add this folder**. You can also enter the full path with the exact folder spelling. Eligible shares are personal data on verified internal NTFS drives. Protected Windows folders, other users' profiles, and links outside the selected folder are excluded.

Read-only is the default. **Allow editing these files from Debian** records permission to edit in the plan. With the installed sharing service, an edit, rename, or deletion changes the original file on NTFS. A writable share requires a full Windows shutdown and a successful filesystem safety check.

## Choose apps

Review the Debian versions and alternatives offered for the Windows apps found in the catalog. App selection is optional. For example, the preview can suggest Chromium for Microsoft Edge. The wizard records choices for the plan.

## Review the plan

Check the mode, Debian space, exact folder paths, access choice, and app list. Use **Back** to revise your choices. The live preview stops here. The development installer and installed folder service were exercised separately in disposable virtual machines. [Verification notes](https://github.com/DJDalgo/debian-move/blob/main/docs/progress.md)
