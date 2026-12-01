# Debian Move

Debian Move is an unofficial project that helps Windows users plan a move to Debian 13 or prepare to use both operating systems. The goal is to keep personal files in place and open them from either system.

> **Development preview.** The downloadable live image can now boot and properly mount the Windows File and File System onto the Debian Installation. Dual-Booting is also working. Other aspects and a lot of little peices are very unstable and not very functional, but the main inner workings of the Move Enguine and the Installer are functional.

## Download and get started

Download the amd64 ISO and `SHA256SUMS` from [GitHub Releases](https://github.com/DJDalgo/debian-move/releases). The repository is private, so sign in with an account that has access. Use an x86-64 PC with UEFI or try the image in a virtual machine.

1. [Verify the ISO and write it to a USB drive](docs/wiki/Download-and-boot.md). Writing the image erases the selected USB drive.
2. Boot the USB, select **Live system**, then choose **Get started → Plan Debian setup**.
3. [Walk through space, folders, apps, and Review](docs/wiki/Setup-walkthrough.md). Choose **Try Debian** to explore the live desktop.

[Wiki home](docs/wiki/Home.md) · [Troubleshooting and returning to Windows](docs/wiki/Troubleshooting.md)

## What works

| In the live preview | Tested separately in disposable virtual machines |
| --- | --- |
| Detect Windows and propose Debian space from an existing unused area. | Install Debian alongside Windows 11 while retaining its partitions and confirm that both systems start. |
| Pick personal folders, browse eligible Windows drives, and review read-only or editable access. | Open and edit the same original files from both systems. |
| Detect supported Windows apps and review Debian versions or alternatives. | Apply a reviewed Debian package plan with the separate app tool. |

In a combined lab run, Windows was resized and checked before Calamares installed Debian. The installed system started with writable access to the selected Windows folders. The lab used separate reviewed stages and an existing gap for Debian. [Combined lab results](docs/progress.md#windows-resize-debian-installation-and-writable-folders-on-one-test-disk)

The boot and sharing tests covered specific virtual hardware. Check [supported platforms](docs/supported-platforms.md) and the [test results](docs/progress.md) for known limits.

## Develop and test

Move Core handles storage discovery and planning. Qt provides the setup screens, and the Debian 13 live image uses GNOME. These commands use synthetic fixtures by default.

```sh
cargo test --locked --workspace
cargo run --locked -p move-cli -- scan
cargo run --locked -p move-cli -- scan --json --fixture tests/fixtures/unsupported.json
```

See [development setup](docs/development.md), [ISO and VM instructions](iso/README.md), [supported platforms](docs/supported-platforms.md) and the [development progress log](docs/progress.md).

Debian Move is the development working title. Resolve permission or choose a public name before publishing. Debian is a trademark of Software in the Public Interest, Inc., whose policy requires permission to use the mark in a product name. [Debian trademark policy](https://www.debian.org/trademark)

Project source is available under [GPL-3.0-or-later](LICENSE).
