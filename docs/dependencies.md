# Debian 13 dependency audit

The versions below are the Debian 13 amd64 candidates inspected during the first milestone. The recorded build manifest is authoritative for a particular image.

| Dependency | Debian 13 version examined | Role |
| --- | --- | --- |
| `rustc`, `cargo` | 1.85.1+dfsg1-1+deb13u1 | Core, discovery and CLI. Development source crates are pinned by Cargo.lock. |
| `util-linux` | 2.41.5-0+deb13u1 | Read-only `lsblk` JSON inventory from sysfs and udev. |
| `python3-pyside6.qtquick` | 6.8.2.1-4 | Qt event handling and process bridge for the diagnostic GUI. |
| Qt Quick modules | 6.8.2+dfsg-7 | Declarative UI. |
| `calamares` | 3.3.14-1 | Engine and native module interfaces. The preview loads no installation jobs. |
| `calamares-settings-debian` | 13.0.13-1 | Reference Debian profile for future install jobs. |
| `libkpmcore12` | 24.12.3-2 | Partition engine used by Calamares. Reviewed-plan integration is pending. |
| `live-build` | 1:20250505+deb13u1 | Hybrid image construction. |
| `gnome-shell-extensions-extra` | 20250312-1 | Provides the GNOME 48 No Overview extension for the live session's startup. |
| `ntfs-3g` | 1:2022.10.3-5+deb13u3 | Included for later driver experiments. Current discovery uses neither NTFS driver. |
| `libhivex-bin` | 1.3.24-1+b10 | Included for later offline registry work. Current discovery reads no hive. |

Phase 1 uses only Debian `main` for live packages. PySide6 is the UI bridge because matching Qt 6.8 packages are available in Trixie and can run the same window on a development host. The native adapter will use C++ and the packaged Calamares CMake interfaces. Cargo currently consumes a locked development registry and can reuse a pre-populated offline cache.

`cargo metadata --offline --locked --format-version 1` reported 27 registry packages. Their metadata offers MIT, Apache-2.0 or BSL-1.0 licenses. One package also requires Unicode-3.0 for data, and one offers the Unlicense as an alternative to MIT. Debian source packaging still needs a file-level copyright and packaged dependency review.

[Debian Rust package](https://packages.debian.org/trixie/rustc), [Qt declarative source](https://packages.debian.org/source/trixie/qt6-declarative), [PySide6 package](https://packages.debian.org/trixie/python3-pyside6.qtquick), [Calamares package](https://packages.debian.org/trixie/calamares), [KPMcore source](https://packages.debian.org/source/trixie/kpmcore), [live-build package](https://packages.debian.org/trixie/live-build)

## NTFS driver investigation

On Linux 6.12, in-kernel NTFS3 provides journal replay, ownership and permission options, and the `windows_names` mount option. Exclude its `force` option from any permitted runtime mount. Trixie's NTFS-3G provides a separate mountability probe that reports hibernation, unclean shutdown, exclusive use and other failure states. It also has a `windows_names` mount option and documents a read-only outcome for some Windows shutdown states. A probe result alone cannot establish a safe writable state. Candidate drivers still need tests for refusing unsafe state, actual mount flags, filename handling, and bidirectional file integrity before selecting a writable driver. [Linux 6.12 NTFS3](https://www.kernel.org/doc/html/v6.12/filesystems/ntfs3.html), [Trixie NTFS-3G](https://manpages.debian.org/trixie/ntfs-3g/ntfs-3g.8.en.html), [NTFS-3G probe](https://manpages.debian.org/trixie/ntfs-3g/ntfs-3g.probe.8.en.html)
