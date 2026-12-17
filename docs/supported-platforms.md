# Supported configurations for testing

Debian Move targets Debian 13 amd64 with GNOME. The **hardware installer** changes the disk after review. The **diagnostic image** runs the setup assistant through Review only.

| Check | What to use |
| --- | --- |
| Computer | Spare x86-64 PC or disposable virtual machine with UEFI, GPT and Secure Boot off |
| Windows | One unencrypted Windows 10 or 11 installation, an existing Windows Boot Manager firmware entry and an accessible local profile |
| Disk | Internal basic SATA or NVMe drive with a healthy NTFS volume and an existing EFI system partition |
| Space | At least 32 GiB of contiguous usable space. Allow more for games and app data. Existing unallocated space is the preferred test route. |
| Files | Standard profile folders or eligible folders selected under Advanced. Download cloud files to Windows first. |
| Network | Discovery and planning run offline. Additional Debian and Flathub downloads need internet access. |
| Desktop | GNOME, GDM, Wayland support, libinput, Mesa and common graphics, sound and wireless firmware. Hardware compatibility varies. |

Keep a verified external backup. **Do not proceed** with active BitLocker or device encryption, hibernation, a dirty filesystem, an unrecognized drive or an unexpected partition plan. Finish pending Windows checks and shut it down fully. Legacy BIOS installations, ARM devices, RAID/RST, Storage Spaces, dynamic disks and complex multi-boot setups are outside the current target.

A virtual-machine pass does not certify a physical laptop. See [test results](progress.md), [startup help](wiki/Troubleshooting.md) and [the walkthrough](wiki/Setup-walkthrough.md).
