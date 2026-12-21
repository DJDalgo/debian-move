# AppBridge

AppBridge reads Windows uninstall records for the machine and selected account, plus identifiable Microsoft Store registrations. It does this locally. It may miss portable apps, cloud-only files, unregistered programs and accounts that were unavailable during setup.

## Choose apps during installation

1. Open **Choose apps for Debian**. Use **Native** to find Linux versions and **Alternatives** to see a replacement alongside the Windows name. **Check first** suggestions share a product name but need your judgment. They start unchecked.
2. Select **No match** to see other registrations. **Find app** searches the offline library. **Change** lets you replace a suggestion. An app you choose manually never inherits another program’s settings.
3. Review the package source. Linux versions of original apps can be packaged by third parties. Flatpaks come from Flathub. Some apps need sign-in or a license.
4. Review **Bring my app data** and select **Move Gaming** separately if you want Steam files. Allow space for the actual game files as well as Debian.
5. Confirm the plan. On the installed system AppBridge installs approved packages in the background and retries pending downloads when the network connects. Close the window at any time and reopen **AppBridge** from Activities. Use **Apps** to check progress and retry downloads. Package installation can continue while Windows folders are unavailable.

![The AppBridge dashboard with example data](assets/appbridge.png)

| Windows app | Choice in AppBridge | Source |
| --- | --- | --- |
| Spotify | Spotify for Linux | [Flathub](https://flathub.org/apps/com.spotify.Client) |
| TIDAL | High Tide, an independent TIDAL client | [Flathub](https://flathub.org/apps/io.github.nokse22.high-tide) |
| Roblox Player | Sober, a community compatibility tool | [Flathub](https://flathub.org/apps/org.vinegarhq.Sober) |
| Roblox Studio | Vinegar, a community compatibility tool | [Flathub](https://flathub.org/apps/org.vinegarhq.Vinegar) |
| Epic Games Launcher or GOG Galaxy | Heroic Games Launcher | [Flathub](https://flathub.org/apps/com.heroicgameslauncher.hgl) |

Sober and Vinegar are community compatibility tools. Their availability does not guarantee game support. Verify individual games and any anti-cheat requirements before switching.

## On the first Debian login

On **Overview**, the number found in Windows includes helpers, updaters and programs without a Linux match. Several programs may use one replacement. Progress counts the distinct packages you approved. **No automatic match** lists the Windows entries without a suggestion. Skip Windows components and look in Software for any app you still need.

**Connect to the internet** lets you open network settings or continue offline. The approved app list stays on this PC. Once you continue and a connection is available, AppBridge checks the package sources. If Wi-Fi uses a sign-in page, finish signing in from the browser. AppBridge checks again when the connection changes. You can close the window and return from Activities.

On **Apps**, use the source filters and **Details** to tell a download problem from a package waiting to finish setup. When another updater holds a lock, let it finish. **Retry downloads** checks outstanding selections again. AppBridge checks the installed version and configuration status before counting an app as installed.

If Debian needs to configure packages, select **Finish Debian package setup**, read the message and authenticate. A dependency repair requires a separate preview and approval. The worker refuses removals and upgrades in that preview. A failing package script may still need individual troubleshooting. [Package recovery and diagnostic export](wiki/Troubleshooting.md#debian-package-setup-was-interrupted)

**Windows files** checks the original drive identity and its current status. A pending Windows check can pause folders and imports while both app sources continue. After checking the drive in Windows and fully shutting down, start Debian. AppBridge tries to reconnect at login. Use **Reconnect** to ask for a new check. Enabling read/write access shares the original files, including edits and deletions.

## App data

The **App data** page distinguishes active settings, copies that still need to be opened, unavailable data and preserved profiles. Look under **Home → Windows AppBridge** for the files. Imports are one-time copies. They do not keep two application profiles synchronized. Close apps until the import finishes. Existing user files take priority.

| Windows application | Imported or saved | What you still need to do |
| --- | --- | --- |
| OBS Studio | Scene layouts and video settings | Reconnect sources, plugins and streaming accounts. |
| Visual Studio Code | Selected editor preferences | Install extensions, tools and workspace settings separately. |
| Git | Author name and email | Configure authentication and signing again. |
| qBittorrent | Queue and speed preferences | Add your torrents again. |
| Obsidian | Notes and supported attachments in eligible local vaults under the selected account | Open the imported vault. Plugins and hidden settings stay behind. |
| Syncthing | List of folder labels | Pair this computer and verify each folder before enabling sync. |
| RetroArch | Supported local save files and states | Choose matching cores and content. |
| Kodi | Selected playback settings | Reconnect media sources and add-ons. |
| mpv | Selected playback preferences | Add any scripts yourself. |
| VLC | Playback settings and local Music playlists | Check playlist paths against your Music folder. |
| Audacity | Preferences, macros and supported project files | Open the saved projects and check audio devices. |
| HandBrake | Supported custom encoding presets | Check codecs and output paths. |
| Chrome, Edge, Brave, Chromium and Vivaldi | HTTP and HTTPS bookmarks from supported local profiles | Check the bookmarks bar or import the saved HTML file. |
| Firefox | Bookmark backup files | [Restore a chosen backup](https://support.mozilla.org/en-US/kb/restore-bookmarks-from-backup-or-move-them) only if you want to replace current bookmarks. |
| GIMP, LibreOffice, Inkscape and Krita | Selected brushes, templates or palettes | Check the app’s resource manager. |
| KeePassXC | Encrypted databases directly in Documents | Bring the existing key or password. |

This is a selective import. Windows executables, registry commands, saved browser sessions, sync identities and stream keys are never needed to install Linux packages. Back up originals. After a resize the import waits for the selected Windows volume to pass the safety checks. Start Windows, allow its check to finish, shut it down fully and return to Debian.

## Move Gaming

**Move Gaming** is available when setup detects Steam. It queues Steam's Debian installer and copies the standard Steam library from the Windows system volume, including `steamapps/common` and app manifests. It also copies Steam's local `remote` save folders and the selected Windows user's `Documents\My Games` files. Games and saves stored in custom libraries, on secondary drives, or under other game-specific paths need a separate transfer.

AppBridge enables 32-bit Debian packages for the Steam installer. Steam needs an internet connection to finish setup. The copied library and supported Steam saves are connected to Steam's default Debian folders. Sign in to Steam to verify game files and restore Steam Cloud saves. Native Linux builds and Proton may need additional downloads. Files copied from My Games stay in **Windows AppBridge** because each game chooses its own save location. [Debian Steam package](https://packages.debian.org/trixie/steam-installer) · [Steam library and saves](https://help.steampowered.com/en/faqs/view/4BD4-4528-6B2E-8327) · [Steam game-file verification](https://help.steampowered.com/en/faqs/view/0C48-FCBD-DA71-93EB)


## Where the suggestions come from

The [maintained rules](../apps/appbridge-catalog.json) cover 522 distinct packages. The [additional library](../apps/appbridge-library.tsv) contains 4,763 choices, including 408 same-name suggestions. Together these are 1,840 Debian packages and 3,445 stable x86-64 Flatpaks. A package being listed does not establish that it runs on your hardware or that it can read Windows data.

The picker links to [WinuxDB](https://winuxdb.com/apps) and [Linux Basecamp](https://linuxbasecamp.com/apps). Its local index covers 335 and 49 public reference pages respectively, including overlap and multiple versions. For 353 of the 384 page titles the matcher finds a package. The others have separate setup or compatibility advice. [AlternativeTo](https://alternativeto.net/) opens for individual research under its [terms](https://alternativeto.net/about/terms/). We do not redistribute its database. Links only open when clicked. The selected Windows account, search text and inventory are never embedded in outgoing URLs.

## Review a local app inventory

In a disposable Debian guest, install `python3-hivex` and use an authorized, offline copy of the Windows registry hives. Omit the paths to see synthetic sample data. Keep the inventory private.

```sh
python3 apps/debian_move_apps.py scan \
  --software /path/to/Windows/System32/config/SOFTWARE \
  --user-hive /path/to/profile/NTUSER.DAT \
  --json > move-apps.json
python3 apps/debian_move_apps.py install --plan move-apps.json
```

The second command simulates package installation. Review the choices before adding `--apply`. Repeat `--package NAME` to select specific packages. This utility works with application plans. Use the installer and the desktop AppBridge window for folder sharing and data imports.

## Refresh the library

Use a Debian 13 amd64 build guest with Debian main and contrib, AppStream metadata, a configured system Flathub remote and a locally downloaded [WinGet index](https://cdn.winget.microsoft.com/cache/source2.msix). Use a normal account and refreshed package metadata. Install `python3-apt`, `python3-yaml`, `appstream` and `flatpak` in the guest. The app itself works offline during discovery and planning.

```sh
python3 tools/export-app-metadata.py --check
python3 tools/export-app-metadata.py --winget source2.msix --output .work/metadata
python3 tools/build-app-library.py .work/metadata --out .work/new-library.tsv
diff -u apps/appbridge-library.tsv .work/new-library.tsv
```

Review the diff, package IDs, ambiguous names and licensing before replacing the library. Rebuild the Rust CLI because the package allowlist is compiled into it. Run `bash tools/check-debian.sh` and test the updated ISO in a disposable virtual machine. Never run a command supplied by a Windows registration or a directory website.
