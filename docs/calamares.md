# Calamares integration on Debian 13

The hardware test USB runs a Qt Quick assistant and a separate Calamares account window. The diagnostic image has no storage execution sequence. The hardware build adds a second SquashFS layer with a [dedicated profile](../installer/calamares/lab/profile/settings.conf), a [Python job adapter](../installer/calamares/lab/modules/partition/main.py) and the approved storage operations. The underlying Debian live filesystem is the installation source.

## Before the account window

1. [Move Core](../crates/move-core/src/plan.rs) checks the Windows evidence and proposes one ext4 root partition. Existing unallocated space takes priority. A Windows shrink needs additional NTFS evidence and an explicit choice.
2. The [assessment helper](../installer/assessment/live.py) receives only the requested whole GiB count for a size test. It collects fresh evidence in a private mount namespace, asks Move Core for the plan and resolves the system partition from that scan. The [NTFS probe](../installer/assessment/ntfs.py) runs a noninteractive read-only test for the exact number of bytes. A smaller suggestion requires its own check. The assistant compares the returned proposal with the one on screen.
3. The user reviews storage, file access, apps and graphics, acknowledges a backup and approves any Windows resize separately. [The launcher](../installer/calamares/lab/launch.py) validates the record, creates an exclusive root-owned approval file and launches the bundled profile. The GUI cannot supply command lines or device paths to the size helper.

## During installation

The [job queue](../installer/calamares/lab/queue.py) performs these steps in the order specified by the profile.

- **Prepare.** Verify the build, live installation source, selected folders and apps, firmware entry, EFI space and drive. Recompute the proposal and require an exact match. [InstallDisk](../installer/calamares/lab/target.py) binds the reviewed drive to its kernel identity, connection, sequence number and partition parentage.
- **Resize when approved.** [The resize job](../installer/calamares/lab/resize.py) simulates both the GPT edit and NTFS shrink. It repeats geometry, identity and filesystem checks before writing a start marker. NTFS shrinks first. The on-disk boot record must match the cluster-rounded size reported by the simulation before the partition end can change. A write in progress has no process timeout. Any post-write failure needs investigation in Windows before another installation attempt.
- **Allocate.** [The GPT job](../installer/calamares/lab/gpt.py) checks for overlap and residual signatures, appends the reviewed Linux partition with a fresh UUID and checks the resulting table. Only that new partition is formatted. [The handoff](../installer/calamares/handoff.py) supplies the root and existing EFI mounts to Calamares.
- **Install and configure.** Calamares mounts the target, unpacks Debian and configures the machine ID, filesystem table, user and login manager. Move adds the selected folder mappings, boot menu and startup services. Calamares builds the initramfs and installs the bootloader.
- **Verify and finish.** Move checks the Windows startup files and firmware entry, Debian loader, GRUB configuration and Windows selection helper. It stages [AppBridge](appbridge.md), unmounts and requests a restart. Closing or cancelling an installer window alone does not count as success. The completion record must match the approval digest.

## After a shrink

Windows may schedule a filesystem check. Start Windows from the menu, let it finish and fully shut down. Debian can then connect approved folders and retry deferred data imports. Unverified, hibernated or dirty volumes stay unavailable for writes. The installed sharing service has no partitioning role.

See the [guest test procedure](testing.md), [development results](progress.md) and [threat model](threat-model.md).
