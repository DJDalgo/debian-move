# Test and data integrity strategy

Rust tests exercise the JSON decoder, 4 KiB logical sectors, hierarchy, mount observations, encrypted/dynamic/RAID indicators, redaction, malformed input, size limits and CLI status. The Qt smoke test loads the actual QML offscreen, presses Space to start discovery, waits for the real CLI process, checks the report and exercises an unreadable fixture.

The [UEFI smoke procedure](../iso/README.md) uses only a new regular-file scratch disk. Record the image SHA-256, package manifest, QEMU and OVMF versions, welcome auto-launch, the UEFI report, scratch-disk capacity, and exit to GNOME.

## Gates for later milestones

1. Create a disposable base image and store it read-only. Attach only a copy-on-write overlay to the VM. Capture partition boundaries, types, UUIDs, Windows Boot Manager availability, and EFI contents before any installation.
2. Create Windows-side test files with varied sizes, Unicode, spaces and case combinations. Record relative paths, sizes and SHA-256 hashes from inside Windows. Include system, profile and recovery checks appropriate to the fixture. Test legal Windows media locally without redistributing it.
3. Install Debian into existing unallocated space. Compare the resulting partition table with the approved plan. Verify the old EFI partition and Windows volumes remain present, then actually boot both systems and check the manifest.
4. Verify the selected Debian folders resolve to the original Windows NTFS paths. Change disposable files from Debian, verify those changes in Windows, repeat from Windows and verify in Debian. Test rename and deletion with disposable data. Record any NTFS metadata changes and confirm that integration does not create duplicate personal files.
5. Roll back integration and repeat the original Windows-side hash check. Exercise blocked mount states, unauthorised paths, destination conflicts, interrupted setup and missing drives.
6. Repeat the storage and integrity assertions independently for future shrink workflows, including interruption and failure scenarios. Record results per Windows, Debian, firmware and driver version.
