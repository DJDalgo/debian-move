# Reinstall your Windows apps on Debian

The Debian Move app tool inventories traditional Windows applications from an offline `SOFTWARE` registry hive and, optionally, the `NTUSER.DAT` hive for one authorised profile. It checks the Windows uninstall keys and reports names, versions and publishers. It distinguishes native Linux editions from alternatives and leaves unmatched applications in the report. [Windows uninstall registry metadata](https://learn.microsoft.com/en-us/windows/win32/msi/uninstall-registry-key), [Debian hivex documentation](https://manpages.debian.org/trixie/libhivex-dev/hivex.3.en.html)

| Windows application | Debian package | Recommendation |
| --- | --- | --- |
| Mozilla Firefox | `firefox-esr` | Native Firefox ESR edition |
| VLC, GIMP, Audacity or OBS Studio | `vlc`, `gimp`, `audacity` or `obs-studio` | Native Linux editions |
| Microsoft Office or Microsoft 365 | `libreoffice` | Alternative |
| Google Chrome or Microsoft Edge | `chromium` | Alternative |
| Notepad++ | `geany` | Alternative |

## Scan and review

On Debian 13, install the packaged Python binding, then point the app tool at readable offline hives from a read-only Windows volume or files you have already exported. Run the scan as your regular user. Omit `--user-hive` to inventory system-wide apps only.

```sh
sudo apt-get install python3-hivex
python3 apps/debian_move_apps.py scan \
  --software /path/to/Windows/System32/config/SOFTWARE \
  --user-hive /path/to/authorised/profile/NTUSER.DAT \
  --json > move-apps.json
```

Review each recommendation and the final `packages` list in `move-apps.json`. Running `scan` without any paths shows a labelled synthetic example. A package may have a different edition, interface or file-format behavior on Linux. Test any workflows that depend on Office macros or proprietary extensions.

## Install the reviewed packages

```sh
python3 apps/debian_move_apps.py install --plan move-apps.json
python3 apps/debian_move_apps.py install --plan move-apps.json --apply
```

The first command simulates installation. The second installs the plan as selected, requesting administrator privileges through `sudo` when needed. Repeat `--package NAME` on either command to select a subset of the plan. APT uses the system's configured repositories and authentication rules. The command forbids package removals and accepts package names only from the Debian Move catalog. Synthetic example plans support simulation.

The graphical setup previews matches from system-wide uninstall records. The command-line tool can also check one authorised user’s uninstall records and apply a reviewed package plan. Microsoft Store apps, portable programs and apps that omit uninstall records may be absent. Windows binaries, licences, application settings and app data are outside the current workflow.

## Developer checks

```sh
python3 -m unittest discover -s tests/apps
apt-get source hivex
MOVE_TEST_HIVE_TEMPLATE="$PWD/hivex-1.3.24/images/minimal" \
  python3 -m unittest discover -s tests/apps
```

Use a disposable guest and a Debian source repository for the second check. The tests write synthetic entries to new hive files before scanning those files read-only.
