# Guided setup preview

Start from the live USB, select **Get started**, then **Plan Debian setup**. Debian Move checks for Windows and its startup files before asking you to choose space, folders and apps. The review shows the proposed changes in plain language. This image prepares a plan. The install action will require a release with the verified Calamares execution path.

The current plan uses at least 32 GiB of contiguous space already set aside on the same GPT drive. It preserves the Windows, EFI, recovery and other existing partitions. Choose a larger amount if the drive already has room. The preview supports one Windows 10 or 11 installation on an internal drive started in UEFI mode. Windows storage encryption, an unknown startup state, and unreadable or inconsistent disk metadata stop planning.

## The four steps

1. **Space** lets you choose how much space Debian would use. Windows keeps its existing size.
2. **Folders** shows supported local profiles and the standard folders Debian Move found. Open **Advanced options** to browse another folder on a detected Windows drive. The drive picker uses the Windows drive letter. Select **Allow editing these files from Debian** to include write access in the plan.
3. **Apps** shows native Debian packages and alternatives using the existing app catalog. The separate app tool can apply a reviewed package plan on Debian 13. [App setup guide](windows-apps.md)
4. **Review** shows the chosen capacity, startup options, folders and apps before any installation action.

## Developer verification

```sh
cargo test --locked --workspace
cargo run --locked -p move-cli -- propose --size-gib 48
python3 -m unittest discover -s tests/setup
python3 tests/ui/smoke.py --cli target/debug/debian-move
```

The standalone proposal defaults to a clearly labelled synthetic fixture. In the live session, a locally authorised helper uses a private mount namespace and read-only mounts. The registry reader runs unprivileged and checks the expected Windows paths without following links. `sfdisk --verify` and `sfdisk --json` supply usable boundaries that the helper cross-checks against the kernel and udev inventory. The proposal includes a GRUB chainloader entry for Windows Boot Manager by FAT volume ID. [Trixie sfdisk](https://manpages.debian.org/trixie/fdisk/sfdisk.8.en.html), [Trixie NTFS-3G](https://manpages.debian.org/trixie/ntfs-3g/ntfs-3g.8.en.html)

The developer-only storage worker calls KPMcore’s existing new-partition operation and runs only in a tagged QEMU fixture. The lab checked that the worker rejected an overlap, created the exact ext4 partition described by the plan, and rejected replay after the partition existed. It compared the partition tables, then verified each of the four original partitions with SHA-256. The Calamares handoff checks the post-write geometry and produces mount records for the new Debian root and the existing EFI partition.

## Windows folders in Move Mode and Dual-Boot Mode

Both modes use the original files on the Windows volume. Move Mode is for using Debian day to day while retaining that volume. The installed service places selected folders under **Windows Files** in the chosen Debian account’s home folder. An edit, rename or deletion on a shared folder changes the original. Read-only is the default. To use editing, fully shut down Windows before starting Debian. If a drive is encrypted, still in use, hibernated, dirty or cannot be verified, Debian Move leaves the writable folders disconnected.

Advanced browsing supports personal folders on positively identified NTFS partitions on internal GPT drives. It excludes whole drives, protected Windows directories, other users’ profiles and unsupported links. A share can contain existing Windows junctions, but following them from Debian is disabled. Windows access controls stay in effect when using Windows. Debian uses the selected Linux account and does not translate Windows ACLs.

The isolated Calamares lab installed Debian alongside Windows 11 from the supplied ISO. The folder service and Windows write-back were checked separately on disposable images. The preview provides the review screens. Starting the installation from the preview, automatic partition resizing and applying the graphical app choices remain development work.
