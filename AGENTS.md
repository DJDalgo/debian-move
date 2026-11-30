# Debian Move development

- Develop in milestones. Verify read-only discovery before introducing a plan, and verify planning in disposable guests before introducing execution.
- Never use host block devices, host Windows mounts or physical disks as development fixtures. Host tests use synthetic JSON. Guest storage tests use local regular-file images and disposable overlays without device passthrough.
- Live discovery requires an explicit CLI switch. Discovery never mounts, repairs or writes to a device. Do not run it as part of host tests.
- Keep storage execution out of the diagnostic build. Later execution must require an explicitly reviewed plan, backup acknowledgement, and a fresh identity, geometry and safety check. Preserve existing partitions and never format an existing Windows or EFI partition.
- Fail closed when filesystem state or device identity is uncertain. Never bypass hibernation, dirty-filesystem or encryption checks.
- Keep private paths, identifiers, credentials and registry contents out of default diagnostics. Treat storage and registry data as untrusted input.
- Use Debian 13 packaged APIs and offline-capable tooling. Run the Rust and UI checks, record exact results in the development progress log, and never claim boot or storage safety without the corresponding guest test.
- Obtain explicit owner approval before publishing commits, packages or images.
