<p align="center">
  <img src="docs/assets/debian-move.svg" width="92" height="92" alt="">
</p>
<h1 align="center">Debian Move</h1>
<p align="center"><strong>Install Debian alongside Windows. Keep your folders where they are.</strong></p>
<p align="center">
  <a href="https://github.com/DJDalgo/debian-move/actions/workflows/verify.yml"><img src="https://github.com/DJDalgo/debian-move/actions/workflows/verify.yml/badge.svg" alt="Debian 13 checks"></a>
  <a href="docs/supported-platforms.md"><img src="https://img.shields.io/badge/Debian_13-amd64_%C2%B7_UEFI-bd1748" alt="Debian 13 for amd64 UEFI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-36456e" alt="GPL-3.0-or-later"></a>
</p>
<p align="center">
  <a href="https://github.com/DJDalgo/debian-move/releases">Releases</a> ·
  <a href="docs/wiki/Download-and-boot.md">Make a USB</a> ·
  <a href="docs/wiki/Setup-walkthrough.md">Setup guide</a> ·
  <a href="docs/appbridge.md">AppBridge</a> ·
  <a href="docs/wiki/Troubleshooting.md">Troubleshooting</a>
</p>

Debian Move is an independent setup assistant for people trying Linux on a Windows PC. It installs Debian 13 with GNOME, adds a startup menu and lets you open your existing Windows files from Debian. AppBridge finds installed Windows programs and offers Linux versions or clearly labelled alternatives.

> [!IMPORTANT]
> **1.0 is a test build.** Back up your files to another drive and check that you can restore them. Use a spare PC or disposable virtual machine. Start with existing unallocated space. The resize path is experimental. Older **Setup Preview** images stop at **Review**. Check the release notes for the exact image you download.

![The Debian Move setup assistant, booted from a virtual USB](docs/assets/setup.png)

## Your first installation

1. **Check your PC.** Start with an [eligible x86-64 UEFI computer](docs/supported-platforms.md), one unencrypted Windows installation and at least 32 GiB of usable space. Finish Windows updates and shut Windows down fully.
2. **Boot the USB.** [Verify the ISO and write it to a USB drive](docs/wiki/Download-and-boot.md). Choose **Start Debian Move**. If the screen goes black or freezes, choose **Basic graphics**. On older menus, add `nomodeset` to the Linux boot line.
3. **Choose what to share.** Keep both systems in the startup menu. Select your account, folders and access level. **Use these as my Debian folders** can open Windows Documents directly from Debian Documents when the Debian folder is empty.
4. **Review the apps and disk plan.** Check the proposed sizes, replacements and data imports. Only continue when the drive and backup are correct. A successful installation schedules a restart.
5. **Meet your desktop.** Remove the USB when the machine restarts. Choose Debian or Windows in GRUB. On Debian, open **AppBridge** to see downloads, imports, connected folders and startup status.

| Windows folders | AppBridge after setup |
| --- | --- |
| [![Choose folders and editing access](docs/assets/folders.png)](docs/wiki/Setup-walkthrough.md) | [![AppBridge overview with example progress](docs/assets/appbridge.png)](docs/appbridge.md) |

**Shared folders use one copy of each file.** With editing enabled, changing or deleting a file in either system changes the original. A disconnected folder shows a status message. Keep a separate backup. App settings and game saves imported by AppBridge are one-time copies.

## How AppBridge chooses apps

The offline library contains **5,285 Linux package choices**. Maintained rules target 522 distinct packages. Another 408 same-name suggestions need a manual check. You can search the whole library for a different replacement. These counts describe the catalog, not the number of tested migrations.

| Found on Windows | Offered on Debian | What comes across |
| --- | --- | --- |
| OBS Studio | OBS Studio | Scene layouts and video settings. Reconnect devices and streams. |
| Visual Studio Code | Visual Studio Code from Flathub | Selected editor preferences |
| Microsoft Office | LibreOffice, an alternative | Open existing documents in your shared folders. Check macros and layout. |
| Steam | Steam installer | Optional default library and local saves through Move Gaming |
| TIDAL | High Tide, a community client | Sign in again |

[See all supported data formats, limits and catalog sources](docs/appbridge.md). The installer matches locally. Downloads need a network connection. Your Windows inventory stays on your computer.

## Test results and development

A disposable Windows 11 PC reached both desktops through GRUB. A file written from Debian opened in Windows, and Windows wrote a reply that opened in GNOME Text Editor. The test guest installed all 18 selected packages, including Steam and its 32-bit libraries. [Read the evidence and remaining limits](docs/progress.md).

Move Core uses Rust for discovery and planning. Rust also handles app matching and installation, file scans, copies and settings conversion. Qt Quick provides the interface. Python connects it to Debian’s registry reader, Calamares and system services.

```sh
cargo test --locked --workspace
cargo run --locked -p move-cli -- scan --json --fixture tests/fixtures/unsupported.json
```

[Development setup](docs/development.md) · [Build an image](iso/README.md) · [Release notes](RELEASE-NOTES.md) · [Report a problem](https://github.com/DJDalgo/debian-move/issues/new)

Please remove account names, personal paths, drive identifiers and credentials from reports.

---

Debian Move is an unofficial working title. The Debian Project does not sponsor or endorse this project. Debian is a trademark of Software in the Public Interest, Inc. [Trademark policy](https://www.debian.org/trademark) · [GPL-3.0-or-later](LICENSE)
