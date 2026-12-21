# Development

See the [architecture](architecture.md), [Calamares profile](calamares.md), [threat model](threat-model.md) and [guest test procedure](testing.md). The [progress log](progress.md) distinguishes local test images from published builds.

Use a disposable Debian 13 amd64 guest for Linux and image-build testing. Development on other systems uses repository fixtures. Work in an ordinary account.

```sh
sudo apt-get update
sudo xargs -a tools/debian-ci-packages.txt apt-get install -y --no-install-recommends
bash tools/check-debian.sh
python3 installer/ui/main.py --cli target/debug/debian-move
```

The check script uses the same package list as [GitHub Actions](../.github/workflows/verify.yml) and [Salsa](../.gitlab-ci.yml). It runs Rust formatting, Clippy, workspace tests, setup and AppBridge tests, both offscreen Qt suites, GRUB syntax and shell checks, then builds the EFI and NTFS helpers and renders the icon. The optional native registry test needs a disposable empty hivex sample. Never use a user's registry.

To work offline, cache the locked Rust dependencies in the guest once with `cargo fetch --locked` and set `CARGO_NET_OFFLINE=true` before running the checks. The [image builder](../iso/README.md) separately needs a package mirror. Keep generated images, writable overlays and VM logs under ignored build directories.

On Windows use `target/debug/debian-move.exe` and Python with PySide6 6.8.2.1. The GUI starts in synthetic mode unless the caller explicitly supplies `--live`. The fixtures use an object with `schema_version`, a `firmware` enum and an `lsblk` object with `blockdevices`. See [the GPT fixture](../tests/fixtures/basic-gpt.json) for the input layout.

| CLI exit | Meaning |
| --- | --- |
| 0 | Inventory produced, possibly with warnings or unverified fields |
| 2 | Invalid command-line arguments |
| 3 | Unreadable, malformed, unsupported-version or oversized fixture/inventory |
| 4 | Probe failed, tool unavailable, or live scan requested outside Linux |
| 5 | Output write failure |

CLI probe and input errors use the versioned error envelope when `--json` is supplied. Command-line usage errors are handled by Clap.

## Windows Companion and offline update

In the Debian guest, run the [Debian checks](../tools/check-debian.sh) and build the [hardware image](../iso/README.md). Independently verify the hybrid GPT, the inner file hashes and its UEFI boot. Keep the final ISO digest. Build an offline recovery archive from that same source revision with `python3 -B tools/build-recovery.py AppBridge-Recovery.pyz` in the guest. The updater contains the Debian CLI and the connection, import and package services. It must be checked on an installed Debian Move test guest.

On an x64 Windows build machine use PowerShell, a local .NET SDK with Roslyn and .NET Framework 4.8. The WPF project targets the built-in desktop framework. Obtain the [unmodified Rufus 4.16 x64 executable](https://github.com/pbatard/rufus/releases/download/v4.16/rufus-4.16.exe) and [matching source ZIP](https://github.com/pbatard/rufus/archive/refs/tags/v4.16.zip) as `.work/rufus-4.16.exe` and `.work/rufus-4.16-source.zip`. [The release](https://github.com/pbatard/rufus/releases/tag/v4.16) and [source tree](https://github.com/pbatard/rufus/tree/bed2c33669048a432c7135441d8cbcae72fd315f) identify the chosen version. The build checks the executable SHA-256 and Authenticode signer. Packaging additionally checks the source archive hash. If upstream changes the archive, review the change before updating any pins.

```powershell
.\tools\build-windows.ps1 -Test
.\tools\build-windows.ps1 -Iso $verifiedImage -ExpectedSha256 $verifiedDigest
```

The second command takes the previously verified ISO path and digest. It creates **Windows Compatibility** next to the ISO. Keep the licenses, notice and Rufus source with the executable. The combined file must be smaller than 2 GiB. Keep the separate recovery archive alongside the Companion and generate checksums for the delivery files. This local build is unsigned. Windows will ask about **Debian Move Check.exe** for administrative actions. Rufus has a separate publisher verification. The Companion never selects the target device or confirms the write.

Place the five Windows output files in a clean local folder alongside `AppBridge-Recovery.pyz` from the Debian build. Use Python 3.11 or later and the independently recorded ISO and recovery checksums. The first call creates the offline guide and both checksum files. The second verifies all of them without writing. Use `--label` if you set a different build label.

```powershell
python tools/package-trial.py $trialFolder --iso-sha256 $verifiedDigest --recovery-sha256 $recoveryDigest
python tools/package-trial.py $trialFolder --iso-sha256 $verifiedDigest --recovery-sha256 $recoveryDigest --check
```

Record the resulting Companion checksum separately. Verify it against the delivered file again after copying. The packaging check covers the matching installer, update, notices, licenses, and source archive. It cannot authenticate an unsigned executable from an untrusted source.

Exercise Windows actions and the entire boot flow only in disposable guests. See [the test strategy](testing.md). The [hardware checklist](laptop-trial.md) is for owner validation once testing is complete.

## Debian packaging

The locked crates.io development build can be run with `--offline` after fetching dependencies. The eventual Debian source package must use the Debian crate registry and packaging tools, with its transitive dependencies checked against the packaged versions. The current lock file is for this source workspace. [Trixie Rust](https://packages.debian.org/trixie/rustc), [Clap](https://packages.debian.org/trixie/librust-clap-dev), [Serde](https://packages.debian.org/trixie/librust-serde-dev), [Serde JSON](https://packages.debian.org/trixie/librust-serde-json-dev), [PySide6](https://packages.debian.org/trixie/python3-pyside6.qtquick)
