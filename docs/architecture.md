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

`move-core` owns platform-independent storage observations and diagnostic types. `move-discovery` owns input decoding and the Linux probe. `move-cli` owns source selection, report presentation and exit codes. The Qt application owns presentation and runs the unprivileged CLI asynchronously. It accepts version 1 reports from the selected source and handles probe failures and timeouts independently of the window. PySide6 is a thin frontend bridge. Native C++ remains the target for any Calamares adapter.

Live discovery checks `/sys/firmware/efi` and invokes Debian's `/usr/bin/lsblk` with explicit JSON columns and `--properties-by udev,none`. This limits signature and partition table metadata to existing udev observations. Partition starts are Linux kernel 512-byte sectors converted to bytes. Logical sector sizes are retained separately. Missing observations are represented as null or an explicit unknown status. Devices related through stacked storage can appear more than once in the topology. [Trixie lsblk documentation](https://manpages.debian.org/trixie/util-linux/lsblk.8.en.html), [Linux block partition attributes](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-block)

The [diagnostic schema](../schemas/scan-v1.schema.json) is versioned. All reported sizes are bytes. Treat the diagnostic snapshot as advisory and potentially stale. Default reports omit device paths, mount paths, WWNs and storage UUIDs. `--include-identifiers` explicitly includes them in JSON.

## Installation and runtime milestones

The privileged installer will accept a reviewed versioned plan bound to current device identities, geometry and safety evidence. The planner must distinguish suitability from evidence still missing. The initial execution path will consume existing unallocated space through Calamares and preserve the Windows and EFI partitions. The adapter will have to prove that the jobs Calamares queues match the approved plan before execution.

Runtime will use an installation-specific Linux account, explicitly authorised Windows profile and guarded use of read-only or writable NTFS. The storage backend and runtime will stay separate. Runtime rollback covers integration configuration and mappings. Runtime has no need for partition execution privileges. The first writable driver will be selected after comparative NTFS3 and NTFS-3G tests for safety checks, clean shutdown, Windows filename rules and same-file writes.

See the [Calamares investigation](calamares.md) and [threat model](threat-model.md).
