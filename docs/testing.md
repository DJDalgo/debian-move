# Test and data integrity strategy

Rust tests exercise the JSON decoder, 4 KiB logical sectors, hierarchy, mount observations, encrypted/dynamic/RAID indicators, redaction, malformed input, size limits and CLI status. The Qt smoke test loads the actual QML offscreen, presses Space to start discovery, waits for the real CLI process, checks the report and exercises an unreadable fixture.

The [UEFI smoke procedure](../iso/README.md) uses only a new regular-file scratch disk. Record the image SHA-256, package manifest, QEMU and OVMF versions, welcome auto-launch, the UEFI report, scratch-disk capacity, and exit to GNOME.

## Guest checks before an installation test

Run [the Debian checks](../tools/check-debian.sh) first. Use a disposable Debian 13 QEMU guest with a local sparse filesystem and no drive passthrough. As an ordinary user, run

```sh
python3 -B tests/vm/verify-ntfs-resize.py
```

This creates private sparse NTFS files sized to model a Windows partition on a 1 TB disk. It tests a 100 GiB reduction and an impossible request with 512-byte and 4096-byte sectors. It compares modification times and hashes the allocated extents before and after the probes. The GUI test separately simulates a refusal and a second approved selection. To test the writer as well, pass `--exercise-writer` followed by a new output directory to the resize script in that same isolated guest. It creates regular-file fixtures. It does not write a real partition table.

Use the same guest, with a working CLI build, to run the bounded signature and package recovery tests.

```sh
export PATH="/usr/sbin:$PATH" PYTHONPATH="$PWD"
python3 -B tests/vm/verify-regions.py
sudo unshare --mount --propagation private -- bash tests/vm/verify-package-recovery.sh --disposable-guest
```

The first checks exact changed bytes and refusal on an unapproved region. The second uses a private copy of the package database, under the guest’s own mount namespace. It deliberately pauses an incomplete synthetic install. Never run this fixture against the host.

On a Windows build machine, run `tools\build-windows.ps1 -Test` after obtaining the [pinned build inputs](development.md). This invokes synthetic fixtures and offscreen views only. Use a disposable guest with a virtual removable drive to test Windows checks and Rufus. Compare the written bytes to the installer image, then boot that virtual USB. For physical testing by the owner, use the [laptop checklist](laptop-trial.md).

Use [the sharing test](../tests/vm/verify-multiple-shares.py), [the health test](../tests/vm/verify-ntfs-health.sh) and [the data import test](../tests/vm/verify-app-import.py) inside the isolated guest. The latter requires an empty registry hive fixture. Record which tests ran, any skips and the image hash in the [progress log](progress.md).

## End-to-end test matrix

1. Create a disposable base image and store it read-only. Attach only a copy-on-write overlay to the VM. Capture partition boundaries, types, UUIDs, Windows Boot Manager availability, and EFI contents before any installation.
2. Create Windows-side test files with varied sizes, Unicode, spaces and case combinations. Record relative paths, sizes and SHA-256 hashes from inside Windows. Include system, profile and recovery checks appropriate to the fixture. Test legal Windows media locally without redistributing it.
3. Install Debian into existing unallocated space. Compare the resulting partition table with the approved plan. Verify the old EFI partition and Windows volumes remain present, then actually boot both systems and check the manifest.
4. Verify the selected Debian folders resolve to the original Windows NTFS paths. Change disposable files from Debian, verify those changes in Windows, repeat from Windows and verify in Debian. Test rename and deletion with disposable data. Record any NTFS metadata changes and confirm that integration does not create duplicate personal files.
5. Roll back integration and repeat the original Windows-side hash check. Exercise blocked mount states, unauthorised paths, destination conflicts, interrupted setup and missing drives.
6. Repeat the storage and integrity assertions on a fresh overlay with no existing gap. Exercise the exact size check, both approvals, a real shrink and automatic restart. Let Windows finish its native checks and verify that Debian withholds writes while Windows still needs attention. Repeat on a separate overlay for interruption and failure scenarios. Record results per Windows, Debian, firmware and driver version.
