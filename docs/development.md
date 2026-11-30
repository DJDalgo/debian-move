# Development

Use a disposable Debian 13 amd64 guest for Linux and image-build testing. Development on other systems uses repository fixtures. Work in an ordinary account.

```sh
sudo apt-get update
sudo apt-get install build-essential ca-certificates cargo rustc rustfmt rust-clippy \
  shellcheck desktop-file-utils fonts-cantarell python3-pyside6.qtquick python3-pyside6.qttest \
  qml6-module-qtqml qml6-module-qtqml-models qml6-module-qtqml-workerscript \
  qml6-module-qtquick qml6-module-qtquick-controls qml6-module-qtquick-layouts \
  qml6-module-qtquick-templates qml6-module-qtquick-window qt6-qpa-plugins

cargo fmt --all -- --check
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo test --locked --workspace
cargo build --locked -p move-cli
python3 tests/ui/smoke.py --cli target/debug/debian-move
python3 installer/ui/main.py --cli target/debug/debian-move
```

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
