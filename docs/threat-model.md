# Threat model

Debian Move must protect Windows and Debian bootability, partition boundaries, original personal files, user privacy and privileged installer state. Storage metadata, offline registry hives, filesystem entries, and fixture/report JSON cross untrusted input boundaries.

| Risk | Diagnostic preview control | Required before storage execution or integration |
| --- | --- | --- |
| Unintended storage writes | No mount, filesystem repair, partition or boot commands. The live build disables GNOME media automount and hides the stock Calamares launcher. | Review the complete plan and backup acknowledgement, require fresh device validation, block unrelated writes and confirm target partitions were newly created. |
| Missing or stale metadata | Read udev without direct probing fallback. Unobserved state remains unknown. An NTFS candidate and UEFI observation cannot establish installation eligibility. | Bind identity, unambiguous stable IDs, current mounts, current geometry, firmware and safe free space to the exact reviewed operations. Guard against device substitution immediately before execution. |
| Hibernation, dirty NTFS or BitLocker | Surface observed BitLocker signatures. The preview never enables write access. | Validate clean full shutdown and filesystem safety through supported tooling. Refuse uncertain writes or resizing. Keep recovery keys outside Move. |
| Hostile names and structured input | Fixed executable and arguments, bounded fixtures and reports, escaped JSON, plain-text UI and static errors. No undisclosed privilege elevation. | Limit registry reads to profile metadata. Resolve paths relative to verified directory handles and reject reparse points and escapes. Review mappings and privilege boundaries. |
| Accidental privacy exposure | UUIDs, WWNs and path details are omitted by default. No Windows registry access, telemetry or default report persistence. Kernel names, sizes and findings remain visible. | Keep reports redacted and avoid dumping Calamares global storage. Verify that only the authorised Linux account can access selected profile folders. |
| Missing source or folder collision | The diagnostic preview creates no destinations. | Fail closed when a mount is absent. Never cover existing Linux data or silently accept writes to a fallback folder. Separate configuration rollback from storage changes. |

The live desktop remains a general-purpose recovery environment. Keep the prototype isolated from personal disks, including when using a terminal or disk utility.

The separate application inventory tool opens explicitly selected registry hive files as a regular user with hivex write mode disabled. It reports only uninstall metadata and excludes executable registry values from the plan. APT runs as a separate operation after plan review and explicit apply. The package catalog bounds its arguments, and APT uses its existing repository trust configuration.

## Trust boundaries in the hardware trial

The hardware installer is separate from the diagnostic preview. A live session can read private Windows data and, after review, write to the selected disk. Keep other drives disconnected. The companion, installer, installed services and recovery tool each check their own inputs.

| Component | What the user approves | Limits |
| --- | --- | --- |
| Windows Companion | A read-only check, individual Windows actions, an optional sign-in reminder and a separate USB write in Rufus | The app pins the ISO and Rufus digests. The small helper only accepts named operations and rechecks the Windows volume. A reminder opens the verification screen. It expires after seven days. The local build lacks a publisher signature. Compare the digest through a trusted channel. |
| Installer | A specific layout, backup acknowledgement and any shrink, recovery or marker approval | The target and free range are checked again. The recovery records on the existing EFI partition are hints. Their checksums can detect damage, but a person with physical access could replace both copies. Current disk evidence must agree. |
| Original files | Specific folders for the selected Debian account and an access level | Read/write includes deletions. Windows access controls do not isolate data from someone with administrative access to the Debian installation or boot media. Shared folders are not a backup. |
| AppBridge | The selected applications and optional data and gaming transfers | An installed program or copied game can execute code when opened. Trust its publisher before using it. A package source or update added later by the owner can affect APT selection. Existing personal profiles take precedence over imports. |
| Recovery update | A review of the detected local plan followed by an explicit apply | The archive executes as administrator. Verify the entire file before either command. The private backup of the replaced files is sensitive. It cannot restore a partition layout or personal files. |
| Support | A preview and a local export | Default exports use categories, reason codes and counts. Keep raw logs, local plans and crash dumps private. Review the archive before sharing it. |

See the [laptop checklist](laptop-trial.md) and [technical test record](progress.md) for what has actually been exercised.
