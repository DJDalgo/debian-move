# Development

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

The locked crates.io development build can be run with `--offline` after fetching dependencies. The eventual Debian source package must use the Debian crate registry and packaging tools, with its transitive dependencies checked against the packaged versions. The current lock file is for this source workspace. [Trixie Rust](https://packages.debian.org/trixie/rustc), [Clap](https://packages.debian.org/trixie/librust-clap-dev), [Serde](https://packages.debian.org/trixie/librust-serde-dev), [Serde JSON](https://packages.debian.org/trixie/librust-serde-json-dev), [PySide6](https://packages.debian.org/trixie/python3-pyside6.qtquick)
