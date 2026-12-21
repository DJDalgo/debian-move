# Architecture

## Current diagnostic pipeline

```mermaid
flowchart LR
    F[Synthetic fixture] --> D[Move Discovery]
    L[Linux sysfs and udev] --> D
    D --> C[Move Core report]
    C --> CLI[debian-move scan]
    CLI --> Q[Qt welcome and discovery]
```

`move-core` owns platform-independent storage observations and diagnostic types. `move-discovery` owns input decoding and the Linux probe. `move-cli` owns source selection, report presentation and exit codes. The Qt application owns presentation and runs the unprivileged CLI asynchronously. It accepts version 1 reports from the selected source and handles probe failures and timeouts independently of the window. PySide6 is a thin frontend bridge. The Calamares adapter runs in the privileged installer process and delegates layout decisions to the Rust planner.

Live discovery checks `/sys/firmware/efi` and invokes Debian's `/usr/bin/lsblk` with explicit JSON columns and `--properties-by udev,none`. This limits signature and partition table metadata to existing udev observations. Partition starts are Linux kernel 512-byte sectors converted to bytes. Logical sector sizes are retained separately. Missing observations are represented as null or an explicit unknown status. Devices related through stacked storage can appear more than once in the topology. [Trixie lsblk documentation](https://manpages.debian.org/trixie/util-linux/lsblk.8.en.html), [Linux block partition attributes](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-block)

The [diagnostic schema](../schemas/scan-v1.schema.json) is versioned. All reported sizes are bytes. Treat the diagnostic snapshot as advisory and potentially stale. Default reports omit device paths, mount paths, WWNs and storage UUIDs. `--include-identifiers` explicitly includes them in JSON.

## From a plan to an installation

The read-only assessment runs in a private mount namespace. It collects GPT geometry, Windows evidence, profiles, folders and application matches. Move Core plans an aligned Debian root partition. A user who needs to make space can request a separate NTFS limits check and test the selected capacity. The planner only proposes a smaller Windows partition when existing free space is insufficient.

The [Calamares profile](calamares.md) accepts a reviewed plan, backup acknowledgement and any required resize approval. It matches fresh evidence to the review, checks drive identity and simulates a requested shrink before making changes. The diagnostic image omits this execution path.

## Installed system

The sharing service verifies the installed account, volume identities and filesystem state. It mounts approved Windows volumes with NTFS-3G and publishes the selected folders. Mapped home folders use those same files. No background copy reconciles two versions. If a volume becomes unsafe the service withholds access and reports how to reconnect.

[AppBridge](appbridge.md) handles approved packages and supported data imports. Windows app data is copied into separate Linux locations. A scheduled Windows check after a shrink can defer that copy. The startup service tracks the original Windows firmware entry and the Debian boot menu independently of file sharing.

See the [threat model](threat-model.md) and [test procedure](testing.md).
