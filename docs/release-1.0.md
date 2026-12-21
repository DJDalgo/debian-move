# Debian Move 1.0 release checklist

**Release decision** · The project owner confirmed the laptop test and approved GitHub publication. Version 1.0 uses the exact Test 10 Companion and ISO bytes. See the [GitHub release](https://github.com/DJDalgo/debian-move/releases/tag/v1.0.0) for the files and checksums.

## On the laptop

- [ ] Verify a separate backup and record the Companion checksum.
- [ ] Start from Windows. Check the drive, prepare a USB with Rufus, and boot its UEFI entry.
- [ ] Review the disk plan and verify the size after install. Let Windows finish its check and use Companion to verify and fully shut down.
- [ ] Boot each system through the startup menu. Read and edit a disposable shared file in each system.
- [ ] Check the selected Debian and Flathub apps, supported data copies, and Steam if selected. Verify an ordinary Debian update.
- [ ] Test Wi-Fi, graphics, trackpad, shutdown, and restart on the laptop. Record whether Basic graphics was needed.
- [ ] Record any issue and the exact build in the [test record](test10-results.md). Use the [full hardware checklist](laptop-trial.md) for detailed checks.

## Before publishing

- [x] Obtain the project owner’s laptop-test confirmation and approval to publish on GitHub.
- [ ] Verify the final build and write checksums. Include the Windows Companion, matching offline guide, Rufus source archive, and licenses.
- [ ] Confirm the release build and the documentation describe the same setup screens and supported configurations.
- Publish to GitHub and verify every downloadable asset. Salsa publication is separate.
- [ ] Update the README and wikis with the final links and known limitations.

## Draft release summary

Debian Move 1.0 helps you set up Debian 13 alongside Windows. Start in Windows with the Companion to check your system, make a USB, and verify Windows after a resize. The Debian installer guides you through the disk plan, shared folders, and app selection. AppBridge then installs your approved apps and copies supported settings or game data.

Keep a separate backup. Check [supported computers](supported-platforms.md) before installing.
