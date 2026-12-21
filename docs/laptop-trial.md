# Debian Move 1.0 Test 10 · laptop checklist

Use only a spare computer with a separate backup that you have opened and checked. Keep the charger connected throughout setup. Record the last screen, the action you took and what happened. Stop if Windows is encrypted, the drive is failing, a check cannot be verified or you see a partition you did not expect.

## If Test 9 is still on the laptop

- [ ] Keep the existing installation. Follow the [offline AppBridge update](wiki/Troubleshooting.md#update-an-existing-test-9-installation) first. Do not shrink Windows again to fix apps or files.
- [ ] Restart into Debian. Before approving a repair, export the diagnostic ZIP and record the package name, source, step and message. Do not post raw logs, account names or hardware identifiers.
- [ ] If offered, choose **Finish Debian package setup**. Read the prompt and approve only the expected action. If offered a dependency repair, review the proposed packages first. If a package script fails again, record its name and stop repeating the repair.
- [ ] Let both app sources finish. Check that the normal Debian updater opens and completes an update check.

## If starting a separate fresh trial

- [ ] Verify the [supported configuration](supported-platforms.md) and the SHA-256 for **Debian Move Companion.exe**. Use the complete local file. Keep its license and source files beside it. Preserve an independent Windows recovery option and any recovery keys.
- [ ] In Windows, finish pending updates. Create a disposable text file named **Move check** in Documents. Download any cloud-only files you want to test. Record a few apps, preferences and game saves you expect to see.
- [ ] Start the Companion normally. Review **Check this PC** and **Check as administrator** when needed. Resolve Windows warnings, including scheduled checks. Turning off hibernation also turns off Fast Startup. Choose **Scan Windows** and wait for it to pass before starting setup. [Windows hibernation guide](https://learn.microsoft.com/en-us/troubleshoot/windows-client/setup-upgrade-and-drivers/disable-and-re-enable-hibernation)
- [ ] Disconnect the backup disk. Choose **Make a USB** and use the included installer. Confirm the spare USB name and capacity in Rufus. It will be erased. Choose **DD Image mode** if asked and wait for **READY**. Decline any prompt to format it afterward.
- [ ] Try the optional sign-in reminder, then fully shut down. Power on, select the UEFI USB and try normal graphics first. Use **Basic graphics** if it freezes. Record the graphics choice. Stop on repeated SQUASHFS errors, verify the image and rewrite a different USB.
- [ ] Confirm **Dual boot**, your Windows account and the exact disk plan. Prefer existing unallocated space. Check the Windows size remaining after any proposed shrink. If setup sees evidence of an old filesystem, stop unless you are certain the region is disposable. Never clear a partition by hand to make a test pass.
- [ ] Choose read/write Documents and optionally map it to Debian Documents. Select examples from Debian and Flathub, one alternative and supported app data. For Steam, leave enough room for both the games and Debian. Check the final review before confirming.
- [ ] At completion, remove the USB as directed. After resizing, let the installer select Windows for one boot. If the firmware ignores the request, choose Windows in the menu yourself.

## Check the result on either path

- [ ] Allow Windows to finish any drive checks without interruption. Sign in with the original account. If the reminder does not open, launch Companion and choose **Verify Windows**. Run **Scan Windows** and follow any restart instructions. If asked to restart again for a check, choose Windows again in the menu. [Microsoft drive checks](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/chkdsk)
- [ ] Save your work, choose **Shut down fully**, then power on and select Debian. Confirm GRUB still offers both systems. Check Wi-Fi, Ethernet if present, audio, trackpad gestures, display brightness and animations. Record any need for `nomodeset`.
- [ ] At the first internet prompt, try **Continue offline**. Verify that pending downloads wait. Connect to Wi-Fi and complete any browser sign-in. Watch the Debian and Flathub counts independently. Confirm at least one app from each source opens from Activities.
- [ ] Check Windows folders. If a drive check is still required, verify that downloads continue while folders and imports wait. Follow [the error code guidance](wiki/Troubleshooting.md). Do not force a writable mount. Check a fresh diagnostic preview before exporting.
- [ ] Edit only the disposable text file in Debian. Restart from GNOME, choose Windows, read that change and append another line. Fully shut down and check both edits from Debian. Confirm existing Debian documents remain intact.
- [ ] Open a migrated app and check its actual settings. Confirm copies listed separately in **Home → Windows AppBridge**. Sign in again where required. Check that a restart does not duplicate files or replace your existing profile.
- [ ] Test GNOME restart and power off with AppBridge open and again with it closed. Allow package configuration and drive unmounts to finish. If a request stalls, note whether a dialog appeared and use **AppBridge → Startup** to inspect power actions. Export diagnostics after the next boot.

## Report

Keep the trial version, last successful step, error code and observed result together. Remove personal data from photos. Inspect the exported ZIP before sharing it. The [development log](progress.md) records guest evidence separately from hardware results. A public release still needs a hardware review and explicit owner approval.
