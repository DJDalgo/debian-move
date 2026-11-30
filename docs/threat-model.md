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
