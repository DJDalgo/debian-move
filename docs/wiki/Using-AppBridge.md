# Using AppBridge

Open **AppBridge** from the Debian Activities search any time after setup. Its overview shows apps, Windows folders, and app data separately.

## Install apps

Connect Debian to Wi-Fi or Ethernet and finish any browser sign-in the network requires. Choose **Start downloads** when online. AppBridge checks Debian and Flathub separately. You can close the window while downloads continue.

A **native** match is the same app where a Linux edition is available. An **alternative** is a different app that does a similar job. **No automatic match** lists entries that need your own choice. Some are Windows components or updaters you can skip. For unsupported apps, look in Debian’s **Software** app.

## Open your Windows files

Select **Windows files** in AppBridge and open a connected folder. If you chose **Use these as my Debian folders**, a matching empty Debian folder such as Documents can open the selected Windows folder directly. With editing enabled, changing or deleting a shared file affects the Windows original. Use read-only access if you want to browse or copy files without that access.

If the drive is waiting for a Windows check, complete **Verify Windows** in Companion and fully shut down Windows before returning to Debian. An app download can continue even while the folders wait. [Folder troubleshooting](Troubleshooting.md)

## Find copied settings and games

**App data** shows what was imported into an app and what was saved separately. Open **Home → Windows AppBridge** for separate copies. The project preserves existing Linux profiles and excludes passwords, sign-in sessions, and encrypted credentials.

**Move Gaming** can copy a supported Steam library and local saves. Start Steam, sign in, and let it verify its games. Steam may need to download Linux builds, Proton, or other game files. [Supported apps and data](../appbridge.md)

## If an app says it needs attention

Open **Apps** and check the package name, source, and reason. If offered, choose **Finish Debian package setup**, review the administrator prompt, and let configuration finish. For help, go to **Startup → Export diagnostics** and inspect the ZIP before sharing it. [Package recovery](Troubleshooting.md)
