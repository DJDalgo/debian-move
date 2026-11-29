# Debian Move

**Switch your operating system, not your files.**

Debian Move is an unofficial open-source project for installing Debian alongside Windows and accessing the original Windows personal folders from both systems. The current milestone is a read-only guided setup preview.

- Move Core models firmware, block devices, partition geometry and diagnostic findings.
- The discovery CLI and Qt welcome screen run on synthetic data by default. In the live session, the welcome screen requests Linux kernel and udev metadata.
- The Debian 13 live-build configuration starts the welcome screen on GNOME and offers an exit to the live desktop.
- The setup preview checks for Windows and guides you through selecting Debian space, shared folders and apps before reviewing a dual-boot plan. [Guided setup](docs/setup-preview.md)
- The separate Windows app tool can inventory an offline registry hive, suggest Debian packages and apply a reviewed package plan. [App setup guide](docs/windows-apps.md)

The Calamares installer and persistent read-only folder service are being tested in disposable virtual machines. The live preview currently stops at setup review.

```sh
cargo test --locked --workspace
cargo run --locked -p move-cli -- scan
cargo run --locked -p move-cli -- scan --json --fixture tests/fixtures/unsupported.json
```

See [development setup](docs/development.md), [ISO and VM instructions](iso/README.md), [supported platforms](docs/supported-platforms.md) and the [development progress log](docs/progress.md).

Debian Move is the development working title. Resolve permission or choose a public name before publishing. Debian is a trademark of Software in the Public Interest, Inc., whose policy requires permission to use the mark in a product name. [Debian trademark policy](https://www.debian.org/trademark)

Project source is available under [GPL-3.0-or-later](LICENSE).
