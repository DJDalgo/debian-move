# Supported platform and preview limits

| Area | Current diagnostic preview | First installation target |
| --- | --- | --- |
| Linux | Debian 13 amd64 live-build configuration, GNOME and Qt 6.8 | Debian 13 amd64, ext4 and GNOME |
| Development | Rust 1.85 and Python/PySide6 6.8. Synthetic fixtures can run on Windows and Linux. | Debian 13 in a disposable build guest |
| Firmware | Reports a Linux UEFI observation or unavailable/unknown metadata | UEFI and GPT. Secure Boot requires separate validation. |
| Storage | Block topology and udev signatures | Internal basic SATA/NVMe disks, prepared unallocated space first |
| Windows | NTFS candidates and observed BitLocker or complex-storage indicators | One unencrypted Windows 10 or 11 installation and one authorised local profile |
| Filesystem safety | No health, Fast Startup, hibernation, capacity or shrinkability decision | Fail closed for uncertain or unsafe state |
| Folder integration | Pending | Documents and Downloads from the original filesystem, with rollback |

Legacy firmware, BitLocker, dynamic disks, RAID/RST, Storage Spaces, multiple Windows installations, cloud-only folders, ARM, and complex multi-boot remain outside the initial installation target. The preview can flag some observed indicators and does not comprehensively detect these configurations.
