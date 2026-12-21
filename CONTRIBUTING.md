# Contributing to Debian Move

Clear instructions and good bug reports are as welcome as code. Start with the [user guide](docs/wiki/Home.md) to see how the current setup works.

## Report a problem

Include the exact Test version, computer model or VM, the last screen that worked, and any error code. Mention whether you used existing free space or the resize option and whether either system still starts. If available, use **Export diagnostics** in the installer or AppBridge. Inspect it before sharing and remove personal names, paths, drive identifiers, and credentials.

Report on [GitHub](https://github.com/DJDalgo/debian-move/issues) or [Salsa](https://salsa.debian.org/Sharkfin/debian-move/-/issues).

## Make a change

- Read [development setup](docs/development.md) and [repository instructions](AGENTS.md).
- Keep documentation for both wikis in [docs/wiki](docs/wiki/Home.md).
- Use synthetic fixtures for host tests and disposable guest disks for installation tests.
- Record exactly what passed. Hardware claims need evidence from real hardware.

The [release checklist](docs/release-1.0.md) tracks what remains before 1.0.
