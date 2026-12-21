<p align="center">
  <img src="docs/assets/debian-move.svg" width="104" height="104" alt="">
</p>
<h1 align="center">Debian Move</h1>
<p align="center"><strong>Try Debian on your Windows PC. Keep both systems and open the files you already have.</strong></p>
<p align="center">
  <a href="https://github.com/DJDalgo/debian-move/releases/tag/v1.0.0">Download 1.0</a> ·
  <a href="docs/wiki/Download-and-boot.md">Make an installation USB</a> ·
  <a href="docs/wiki/Home.md">Read the guide</a> ·
  <a href="docs/wiki/Troubleshooting.md">Get help</a>
</p>

Debian Move is an independent installer for people moving from Windows to Linux. It sets up a Debian 13 desktop, lets you choose Windows or Debian at startup, and helps you bring over your folders, apps, and supported settings.

> [!IMPORTANT]
> **1.0 is ready.** This release contains the Companion and installer validated by the project owner on a laptop. The installer still displays **1.0 Test 10** because the release preserves the tested binaries. Keep an independent backup before resizing a drive.

## Start here

| Where you are | What to do |
| --- | --- |
| **I’m starting from Windows** | Use [Windows Companion](docs/wiki/Download-and-boot.md) with a spare USB and a separate backup. It includes the Debian installer and Rufus, the tool that writes the USB. |
| **I already installed Test 9** | Use the [offline AppBridge update](docs/wiki/Troubleshooting.md#update-an-existing-test-9-installation). It keeps your Debian installation, app choices, and folder mappings. |
| **I want to see how it works** | Read the [setup walkthrough](docs/wiki/Setup-walkthrough.md) and check [supported computers](docs/supported-platforms.md). |

![Windows Companion on its first screen, offering to check the PC before making a USB](docs/assets/windows-companion.png)

### From Windows to the Debian desktop

1. **Check Windows.** Open Companion, choose **Check this PC**, and run **Scan Windows** when offered. Resolve any drive warnings. Keep a backup on a separate drive and check that you can open it.
2. **Make a USB.** Choose **Make a USB → Use included installer**. In Rufus, confirm the spare USB and choose **DD Image mode** when asked. Rufus erases the selected USB.
3. **Start setup.** Boot from the USB and choose your space, folders, and apps. Use existing free space if available. Resizing Windows requires a separate approval. Check the plan before installing.
4. **Return to Windows if your drive was resized.** Let Windows finish any drive checks. In Companion, select **Verify Windows** and follow its scan and restart prompts. When it passes, save your work and confirm **Shut down fully**.
5. **Start Debian and open AppBridge.** Connect to the internet, then choose **Start downloads**. You can check apps, Windows files, and copied settings independently.

If the USB or installed desktop freezes during startup, choose **Basic graphics**. The [startup help](docs/wiki/Troubleshooting.md#the-usb-wont-start-or-the-screen-freezes) includes the temporary `nomodeset` option for older menus.

## What comes with you

- **Windows folders.** Open approved folders from Debian. If you enable editing, both systems work with the same original files. Edits and deletions apply on both sides.
- **Your apps.** AppBridge offers Linux editions and labels alternatives, such as LibreOffice for Microsoft Office. Review the suggestions before setup installs anything.
- **Supported settings and games.** AppBridge copies selected data once. Choices include some bookmarks and editor settings, plus the default Steam library and supported local saves. Existing Debian profiles stay in place. Some apps need a new sign-in.

[See what AppBridge supports](docs/appbridge.md) · [Fix a setup or app problem](docs/wiki/Troubleshooting.md)

## Project status

The Test 10 VM run completed a 100 GiB resize, reached both desktops, checked that files could be edited in both systems, installed all 18 selected apps, and completed 20 data collections. The project owner then confirmed the flow worked on their laptop. See the [test record](docs/test10-results.md) and [known limitations](RELEASE-NOTES.md).

[Report a problem](https://github.com/DJDalgo/debian-move/issues/new/choose) · [Contribute](CONTRIBUTING.md) · [Development setup](docs/development.md) · [Release notes](RELEASE-NOTES.md) · [Salsa mirror](https://salsa.debian.org/Sharkfin/debian-move)

Debian Move is independent of the Debian Project. Debian is a trademark of Software in the Public Interest, Inc. [Trademark policy](https://www.debian.org/trademark) · [GPL-3.0-or-later](LICENSE)
