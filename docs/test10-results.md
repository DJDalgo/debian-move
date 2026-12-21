# What passed in Test 10

The final local build was tested in a disposable Windows 11 NVMe VM and a Debian VM. The physical laptop trial remains pending. Earlier test runs and the full physical test checklist are recorded separately.

| Tested | Observed result |
| --- | --- |
| Windows Companion | Ran a scan before setup, verified the embedded ISO, and opened Rufus. Rufus wrote a bootable virtual USB in DD Image mode. |
| Installer and boot menu | Completed the reviewed 100 GiB resize on a 1 TB virtual drive. Windows completed a full disk check without reported errors, and both systems reached their desktops. |
| Shared files | All six approved folders connected. A disposable file was created in Debian, edited in Windows, and read back in Debian. The original test document retained its checksum. |
| AppBridge | All 18 approved apps installed, including Steam and its 32-bit dependency. AppBridge completed 20 data collections. Debian's package audit and dependency check passed. |
| Test 9 recovery | Found and repaired an intentionally unfinished package. Installed the approved apps and completed a Debian update and reboot. |
| Power | GNOME restart and shutdown passed in the guest. The app queue also recovered after a restart during downloads in an earlier run. |

Earlier runs recorded a Windows VM crash with stop code `0xA` and a stalled shutdown. Their causes remain unresolved. The final drive check passed. Laptop-specific graphics, Wi-Fi, touchpad, power behavior, and game compatibility still need hardware testing.

[Release checklist](release-1.0.md) · [Hardware checklist](laptop-trial.md) · [Troubleshooting](wiki/Troubleshooting.md)
