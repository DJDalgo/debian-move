# Development progress

## Windows resize, Debian installation and writable folders on one test disk

- Move Core now accepts optional NTFS resize evidence and plans exact sector lengths. It uses an existing gap first. The new tests cover using adjacent space, retaining the Windows start, refusing a mismatched NTFS size, and preferring existing space. The bootable preview still uses its existing read-only workflow.
- A read-only probe on the disposable Windows 11 disk reported a 53,687,091,200-byte partition and a theoretical minimum of 18,707,955,712 bytes. The test refused execution without backup acknowledgement, matched the reviewed plan against fresh evidence, and passed an exact simulation. The lab then shortened the Windows partition to 37,580,963,840 bytes using `ntfsresize` and `sfdisk`. SHA-256 confirmed that the EFI, Microsoft Reserved and recovery partitions were unchanged immediately after the resize.
- Native Windows booted from the resized disk and reopened the original Documents and Downloads files. Two Windows starts left the consistency check pending in this fixture, so the native NTFS safeguard continued to refuse write access. Windows Setup recovery ran `chkdsk C: /f` on the identified virtual volume and reported no filesystem problems. The Debian safety check then passed. [Debian ntfsresize manual](https://manpages.debian.org/trixie/ntfs-3g/ntfsresize.8.en.html) · [Microsoft chkdsk documentation](https://learn.microsoft.com/windows-server/administration/windows-commands/chkdsk)
- Calamares completed all 17 jobs on that same disk. It installed Debian 13 to a 48 GiB ext4 partition in a separate existing gap using the same partition-table backend as the resize. GPT verification found no errors. Calamares verified the saved Windows startup files and both firmware entries.
- Debian booted from its installed partition with the builder and live ISO removed. On first login, the ordinary Debian account found both approved Windows folders under **Windows Files**. `findmnt` reported a read/write mount. Both original test files opened, and the account created and read a new file in Windows Downloads without configuring a mount.
- After the installed Debian system shut down, the same disk reached the Windows sign-in screen through native Windows Boot Manager.
- All 16 Rust tests and 11 setup tests passed on Windows. Rust formatting, Clippy and the Qt keyboard walkthrough passed. The lab NTFS check compiled on Debian 13 with `-Wall -Wextra -Werror`.

The combined run still required separate reviewed stages and a native Windows consistency check. It did not allocate Debian in the space freed by Windows shrink, and the published ISO still stops at Review. The installer needs a safe handoff across the Windows check before this can run as one guided setup.

## Writable Windows folders and Advanced options

- The installer records Move Mode or Dual-Boot Mode along with read-only or read/write access. The folder picker browses eligible NTFS drives by Windows letter and carries full Windows paths into Review. The current preview still performs only planning and read-only assessment. [Guided setup](setup-preview.md)
- The Debian 13 runtime exercised both writable modes on a disposable Windows 11 copy. An ordinary Debian account appended to the original Documents file, created and renamed a file with a Unicode name in an Advanced folder, and deleted a temporary file. It could neither create `CON.txt` nor follow a Windows junction. A second Debian account was denied file access.
- Windows booted the same copy, opened the original file and the file Debian created, appended its own text to the original, and created another file in the Advanced folder. Debian's installed system service read both Windows edits, reconnected both mounts after a cold boot, and unmounted them cleanly on stop. `findmnt` showed `rw`, `nosuid`, `nodev`, `noexec` and `nosymfollow`.
- Debian’s compiled NTFS safeguard rejected the synthetic hibernation header and left both clean and hibernated test image checksums unchanged. A privileged read-only scan verified the genuine `C:` mapping and browsed it without exposing the protected `Windows` folder. A synthetic case exercises a differently lettered Windows drive and an additional data drive with a matching GPT identity.
- All 14 Rust tests, formatting and Clippy passed on Windows. Ten setup tests passed. The offscreen Qt smoke covered choosing Move Mode, adding `D:\Archive\Photos` through Advanced options, and reviewing read/write access. The Windows app suite passed five tests and skipped the Linux-only registry case on Windows.
- The [folder sharing preview ISO](../dist/folder-sharing-preview/debian-13-move-folder-sharing-amd64.iso) has SHA-256 `e0676f20348e867086faef985392f3619936c3d0fbc9c5cb4973efb965b74692`. The Debian build guest and Windows workspace agreed on the checksum. The boot records showed hybrid GPT and a UEFI El Torito image.
- The updated ISO booted from a read-only virtual USB. The live GUI picked Documents and `C:\Move Projects\Round trip`, then showed both paths, Move Mode and read/write access in Review. `qemu-img compare` found every guest-visible byte unchanged after the walkthrough. [Advanced picker](../dist/folder-sharing-preview/advanced-folder.png) · [Setup review](../dist/folder-sharing-preview/sharing-review.png)

## Guided setup milestone

- The Qt setup review has four steps for Debian capacity, Windows folders, app choices and a plain-language summary. The fixture-backed keyboard flow passed on Qt 6.8.2.1. The live check uses local Polkit authorization for the read-only helper.
- On a disposable 64 GiB GPT fixture, the Linux helper found the synthetic Windows 11 registry, matching startup partition and one Windows profile with Documents and Downloads. Move Core proposed 53 GiB from existing unallocated space and retained four existing partition records. Linux and Windows passed all fourteen Rust tests and Clippy. GRUB accepted the generated Windows menu syntax.
- The developer-only worker compiled against Debian 13's KPMcore 24.12.3 and created the planned ext4 partition in the tagged VM. The overlap and replay cases were refused. The four existing partitions retained their GPT records and SHA-256 hashes.
- A separate read-only bind-mount test exposed the same NTFS file identities and contents and rejected writes. Post-write assessment still found the Windows profile and both folders.
- The installed-system folder service started, stopped and started again in the Debian test guest. It kept the Windows volume read-only, denied access to a second test account and connected the selected folders after a clean reboot.
- The NTFS health check compiled with Debian's libntfs-3g 2022.10.3. It accepted a clean NTFS fixture, rejected a hibernation header and rejected a FAT partition. The clean and hibernated regular-file images retained their checksums after inspection.
- The guided image booted from a read-only virtual USB under UEFI and completed its Polkit-authorized assessment. On the genuine Windows 11 fixture, the four-step flow carried the reviewed 48 GiB, Documents, Downloads and Chromium selection into the summary. QEMU verified that every guest-visible byte was unchanged after the preview. The [verified preview ISO](../dist/setup-preview/debian-13-move-amd64.iso) has SHA-256 `2ed3e37cccc4e4d29bd13cd46b2e27b4205214d1ca75d04bb39b8c5701f02628`. The [setup review screenshot](../dist/setup-preview/setup-review.png) shows the last step.
- Seven development tests cover the plan handoff, approved profile locations, persistent folder configuration and matching UEFI entries to the approved startup partition. The Qt smoke passed on Windows after the launcher fix.
- The new assessment, setup, storage lab and handoff live under `installer/`, with fixtures and checks in `tests/`. [Guided setup and verification](setup-preview.md)

Windows 11 Pro was deployed from the supplied ISO and started its desktop in a separate disposable VM. After full shutdown, the NTFS health gate accepted the test volume. Move Core found 60 GiB of unallocated space and proposed 48 GiB while preserving all four existing partition records. Both test files were readable on NTFS, and the app catalog offered Chromium for Microsoft Edge.

Calamares installed Debian into that 48 GiB extent on a fresh overlay. The four original GPT records were unchanged. The overlay map showed that the installer allocated no blocks in Windows data, Microsoft Reserved or recovery partitions. The job retained the Windows startup files and registered both operating systems in UEFI. The installed disk booted Debian 13 on its own, and the ordinary Debian account opened both original Windows files through the active read-only service.

The same installed disk booted the Windows 11 desktop through native Windows Boot Manager. Both test files opened again from the Windows account with their original contents. The first GRUB test surfaced a BCD error because the EFI chainloader used Debian’s partition as its root device. The corrected Move Core plan selects the verified EFI partition before the handoff. It reached the Windows kernel in both tests. QEMU showed corrupted output with GRUB’s graphical terminal and a blank screen with its text terminal. The GRUB menu path still needs a readable Windows desktop test.

The two retained Windows lab images use compressed QCOW2. `qemu-img compare` verified that the compressed Windows base and the compressed Debian installation each contain the same guest-visible bytes as their originals. The compressed overlay uses the compressed base directly. Cleanup removed the old image copies, discarded build and test disks, and regenerable caches. The workspace fell from 58.74 GiB to about 15.25 GiB, including the verified preview and the fixtures needed to reproduce the lab.

## Resize preflight

In a fresh preview VM, QEMU exposed the compact Windows test disk as read-only. `lsblk` confirmed that the tagged Windows disk and its partitions were read-only and unmounted. Debian's `ntfsresize --info --no-progress-bar` reported 53,687,091,200 partition bytes and a theoretical minimum of 18,707,955,712 bytes. With `--no-action --size`, a simulation at 37,580,963,840 bytes (35 GiB) succeeded and the 17,179,869,184-byte (16 GiB) case failed because it was smaller than the data already stored. The test needed no file relocations at 35 GiB. QEMU recorded 474,333,184 bytes read and zero writes to the Windows image across these checks. [Debian 13 ntfsresize manual](https://manpages.debian.org/trixie/ntfs-3g/ntfsresize.8.en.html)

Automatic resizing remains outside the installer preview. The next storage milestone requires a reviewable resize proposal, a test that relocates allocated data, and a disposable-guest installation that verifies the resized filesystem, the unchanged EFI and recovery partitions, and Windows startup after its scheduled consistency check.

## 0.1.0 alpha 1, diagnostic milestone

| Area | Status |
| --- | --- |
| Architecture and safety | Architecture, threat model, dependency audit, platform matrix, data integrity strategy and repository rules are in place. |
| Storage CLI | Implemented. The default source is a synthetic GPT fixture. Explicit Linux discovery reports firmware, topology, geometry and observed signatures. |
| Qt preview | Implemented. The welcome screen and read-only discovery use the actual CLI. PySide6 6.8.2.1 passed the offscreen success and error cases on Windows. |
| Live image | Built and boot-tested with Trixie live-build. QEMU started the ISO from virtual USB in UEFI mode with networking disabled. |
| Windows app setup | Implemented separately from the live image. It inventories supplied offline hives, maps apps to a limited Debian package catalog and can apply a reviewed APT plan. |
| Windows and deployment | Windows/profile identification, installation planning, partition execution and shared folders are pending. |

### Files

- Workspace and CLI in `Cargo.toml`, `Cargo.lock` and `crates/`.
- Version 1 diagnostic contract in `schemas/`. Synthetic input, CLI/discovery and Qt checks are under `tests/` and the Rust crates.
- Qt welcome and discovery in `installer/ui/`. Image build, desktop startup configuration and QEMU harness in `iso/` and `tests/vm/`.
- Offline Windows app inventory and package setup in `apps/`, with tests in `tests/apps/` and hands-on instructions in [the app setup guide](windows-apps.md).
- Repository rules in `AGENTS.md`, GitLab verification in `.gitlab-ci.yml`, and supporting documents under `docs/`.

### Verification

- Rust 1.85.1 on Windows. `cargo test --offline --locked --workspace` passed all eleven tests. `cargo clippy --offline --locked --workspace --all-targets -- -D warnings` passed. A cross-target `cargo check` verified compilation of the Linux-specific branch.
- `python tests/ui/smoke.py --cli target/debug/debian-move.exe` passed with the workspace-local PySide6 6.8.2.1 bindings. It loaded QML, used Space to start a scan, confirmed the synthetic report, and exercised a missing-fixture error.
- Ubuntu WSL failed at VM creation with `HCS_E_SERVICE_NOT_AVAILABLE`. A checksum-verified Debian 13 cloud image then booted under portable QEMU 11.1.0 with UEFI and a disposable local overlay. Debian's packaged `lsblk` exposed the expected JSON metadata. No physical host device was attached.
- On Debian 13, all eleven Rust tests, formatting and Clippy passed. The native unprivileged scan reported UEFI, the 36 GiB GPT guest disk and its partition geometry. ShellCheck and desktop-file validation passed, and APT resolved every live image package name.
- `python3 -m unittest discover -s tests/apps` passed all six tests in Debian with the hivex source package's empty test template. These checks covered native and alternative matches, plan validation, both registry scopes, malformed input and unchanged hive hashes. The tool simulated Geany and installed Debian's 7-Zip from a synthetic registry plan inside the test guest. The synthetic hive checksum remained identical afterward.
- The first image had an optical UEFI boot entry only, and the optical smoke exposed GNOME's first-run tour in front of the window. A cached binary rebuild restored an incomplete chroot. A fresh build with both GRUB targets, the GNOME startup settings, and a mandatory layout check produced the hybrid image. The SHA-256 was verified on the Debian builder and again in the Windows workspace.
- The original diagnostic build produced a hybrid ISO, a SHA-256 manifest, an installed package manifest and a build log. Its ISO SHA-256 was `cb116670c1ffc5b0765eb90ddcd93b0ee3b1e1649cb1f679cf889c51b12cf24a`. The guided preview supersedes that local artifact.
- QEMU 11.1.0 with WHPX and Debian's OVMF 2025.02-8+deb13u1 booted the read-only virtual USB. Selecting the GRUB live entry opened the Debian Move welcome screen automatically. Space started discovery, which reported UEFI and the blank 4 GiB virtual disk. **Try Debian** opened the GNOME desktop, and the application launcher reopened Debian Move. The validation guest used fresh OVMF variables, a disposable scratch image and no network. After shutdown, `qemu-img map` reported the entire scratch disk as unallocated and zero-filled.

### Safety and next milestone

Live discovery uses read-only metadata and the preview's Calamares sequence is empty. Signatures alone are insufficient to establish a Windows installation, available space or filesystem health. Secure Boot, language selection, and end-to-end data integrity remain unverified or pending. CI configuration is local to the workspace and has not run on GitLab. The supplied directory had no Git repository.

The next implementation milestone is read-only Windows installation and profile evidence on synthetic virtual-disk fixtures. Validate metadata provenance, registry field boundaries and reparse points before exposing the results to the planner. Once the installer has a safe target and an authorised profile, integrate the tested app suggestions with its review flow.
