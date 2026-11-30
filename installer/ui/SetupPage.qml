import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: page
    required property QtObject setup
    required property var theme
    property int step: 0
    property var chosenFolders: []
    property var chosenApps: []
    property var customFolders: []
    property bool advanced: false
    readonly property string moveMode: moveOnly.checked ? "move" : "dual_boot"
    readonly property var profile: setup.profiles[accounts.currentIndex]?.path || null
    readonly property string systemDrive: setup.drives.find(drive => drive.system)?.letter || ""
    readonly property var sharedFolders: (profile && systemDrive
        ? chosenFolders.map(folder => ({drive: systemDrive, path: [...profile, folder]})) : []).concat(customFolders)
    readonly property var plan: setup.proposal.plan || null
    readonly property bool busy: setup.state === "scanning"
    readonly property bool installing: setup.installationState === "scanning"
    readonly property bool installEnabled: !setup.installationLab || step !== 3 || !ready
        || (backup.checked && !plan.windows_shrink)
    readonly property bool ready: setup.state === "complete" && plan !== null
    readonly property var recommendedFolders: setup.profiles.length === 1 && systemDrive
        ? setup.profiles[0].folders.filter(folder => folder === "Documents" || folder === "Downloads") : []
    readonly property string actionText: !ready ? qsTr("Check again")
        : step === 0 ? qsTr("Choose folders") : step === 1 ? qsTr("Choose apps")
        : step === 2 ? qsTr("Review plan") : setup.installationLab ? qsTr("Install Debian") : qsTr("Done")
    spacing: 15
    onStepChanged: {
        if (step !== 3)
            backup.checked = false;
    }

    function begin() {
        step = 0;
        chosenFolders = [];
        chosenApps = [];
        customFolders = [];
        advanced = false;
        dualBoot.checked = true;
        canEdit.checked = false;
        backup.checked = false;
        title.forceActiveFocus(Qt.TabFocusReason);
        setup.prepare();
    }

    function advance() {
        if (!ready) {
            begin();
        } else if (step === 0) {
            step = 1;
            if (space.value !== plan.capacity_gib)
                setup.propose(space.value);
        } else if (step < 3) {
            step++;
            if (step === 3)
                reviewSharing();
        } else if (setup.installationLab) {
            setup.install(backup.checked);
        }
        title.forceActiveFocus(Qt.TabFocusReason);
    }

    function reviewSharing() {
        setup.reviewSharing({mode: moveMode, access: canEdit.checked ? "read_write" : "read_only",
                             profile: profile, folders: sharedFolders});
    }

    function chooseRecommended() {
        chosenFolders = recommendedFolders.slice();
        customFolders = [];
        chosenApps = [];
        canEdit.checked = true;
        step = 3;
        reviewSharing();
        if (space.value !== plan.capacity_gib)
            setup.propose(space.value);
        title.forceActiveFocus(Qt.TabFocusReason);
    }

    function overlaps(drive, path, other) {
        if (other.drive !== drive)
            return false;
        const a = path.join("\\").toLowerCase();
        const b = other.path.join("\\").toLowerCase();
        return a === b || a.startsWith(b + "\\") || b.startsWith(a + "\\");
    }

    function folderPath(folder) {
        return folder.drive + "\\" + folder.path.join("\\");
    }

    FolderPicker {
        id: picker
        parent: Overlay.overlay
        setup: page.setup
        theme: page.theme
        profileIndex: accounts.currentIndex
        onPick: function(drive, path) {
            if (page.sharedFolders.length >= 64) {
                notice = qsTr("You can choose up to 64 folders.");
            } else if (page.sharedFolders.some(folder => page.overlaps(drive, path, folder))) {
                notice = qsTr("This folder overlaps a folder you already chose.");
            } else {
                page.customFolders = [...page.customFolders, {drive: drive, path: path.slice()}];
                close();
            }
        }
    }

    function blockerText(code) {
        switch (code) {
        case "uefi_required":
            return qsTr("Start the USB using the UEFI option in your computer’s startup menu, then check again.");
        case "secure_boot_needs_review":
            return qsTr("This preview needs a computer where it can verify Secure Boot is off. You can still try the Debian desktop.");
        case "windows_not_verified":
            return qsTr("We couldn’t confirm a Windows installation and its startup files on the same drive.");
        case "multiple_windows_installations":
            return qsTr("We found more than one Windows installation. This preview supports one.");
        case "disk_in_use":
            return qsTr("The Windows drive is in use. Close apps using that drive, then check again.");
        case "insufficient_unallocated_space":
            return qsTr("Debian needs at least 32 GiB of space already set aside outside Windows storage.");
        case "requested_capacity_unavailable":
            return qsTr("Choose a smaller amount of space for Debian.");
        default:
            return qsTr("We couldn’t verify the drive layout. You can return to discovery for more details.");
        }
    }

    component Copy: Text {
        Layout.fillWidth: true
        color: page.theme.mutedColor
        font.pixelSize: 15
        wrapMode: Text.WordWrap
        textFormat: Text.PlainText
    }

    Copy {
        visible: page.ready
        text: qsTr("Setup plan · Step %1 of 4").arg(page.step + 1)
        color: page.theme.accent
        font.weight: Font.DemiBold
    }

    Text {
        id: title
        Layout.fillWidth: true
        objectName: "setupHeading"
        text: !page.ready ? qsTr("Check for Windows")
            : page.step === 0 ? qsTr("Give Debian its own space")
            : page.step === 1 ? qsTr("Choose your Windows folders")
            : page.step === 2 ? qsTr("Choose apps for Debian")
            : qsTr("Review your setup plan")
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
        color: page.theme.textColor
        font.pixelSize: 38
        font.weight: Font.Bold
        Accessible.role: Accessible.Heading
    }

    Copy {
        visible: page.busy
        text: qsTr("Looking for Windows startup files and space for Debian…")
    }
    Copy {
        visible: page.setup.state === "error"
        text: qsTr("The Windows check couldn’t start. Try again or return to the Debian desktop.")
    }
    Copy {
        visible: page.setup.state === "complete" && !page.ready
        text: page.blockerText(page.setup.proposal.blocker)
    }
    Repeater {
        model: page.ready ? [] : page.setup.problems
        delegate: Copy {
            required property string modelData
            text: modelData
        }
    }

    ColumnLayout {
        visible: page.ready && page.step === 0
        Layout.fillWidth: true
        spacing: 12
        Copy {
            text: page.plan && page.plan.windows.release === "windows11"
                ? qsTr("Windows 11 found. Debian will use space already set aside on the same drive.")
                : qsTr("Windows 10 found. Debian will use space already set aside on the same drive.")
        }
        ColumnLayout {
            spacing: 0
            RadioButton {
                id: dualBoot
                text: qsTr("Dual-Boot Mode · Keep using Windows and Debian")
                checked: true
            }
            RadioButton {
                id: moveOnly
                objectName: "setupMoveMode"
                text: qsTr("Move Mode · Use Debian day to day")
            }
        }
        RowLayout {
            spacing: 12
            Copy { text: qsTr("Space for Debian"); color: page.theme.textColor }
            SpinBox {
                id: space
                objectName: "debianCapacity"
                from: 32
                to: page.plan ? Math.min(2147483647, page.plan.maximum_gib) : 64
                value: page.plan ? page.plan.capacity_gib : 64
                editable: true
                Accessible.name: qsTr("Space for Debian in GiB")
            }
            Copy { Layout.fillWidth: false; text: qsTr("GiB") }
        }
        Copy { text: qsTr("The plan keeps Windows, its startup files, and its existing partitions.") }
        Button {
            objectName: "setupUseRecommended"
            visible: page.setup.installationLab && page.recommendedFolders.length > 0
            text: qsTr("Review recommended setup")
            onClicked: page.chooseRecommended()
        }
        Copy {
            visible: page.setup.installationLab && page.recommendedFolders.length > 0
            text: qsTr("Use these settings and let Debian edit your Windows %1 folders.").arg(page.recommendedFolders.join(qsTr(" and ")))
        }
    }

    ColumnLayout {
        visible: page.ready && page.step === 1
        Layout.fillWidth: true
        spacing: 10
        Copy {
            text: qsTr("Choose an account and the folders you’d like to open from Debian. The original files stay on the Windows drive.")
        }
        Copy {
            visible: accounts.count === 0
            text: qsTr("We didn’t find a Windows profile. You can still browse eligible data folders on the Windows drive.")
        }
        ComboBox {
            id: accounts
            objectName: "windowsAccounts"
            visible: count > 0
            Layout.preferredWidth: Math.min(330, page.width)
            model: page.setup.profiles
            textRole: "name"
            Accessible.name: qsTr("Windows account")
            onActivated: {
                page.chosenFolders = [];
                page.customFolders = page.customFolders.filter(folder => folder.path[0].toLowerCase() !== "users");
            }
        }
        Repeater {
            model: accounts.currentIndex < 0 || !page.systemDrive ? []
                : (page.setup.profiles[accounts.currentIndex]?.folders || [])
            delegate: CheckBox {
                required property string modelData
                objectName: "setupFolder" + modelData
                text: modelData
                checked: page.chosenFolders.includes(modelData)
                onToggled: {
                    if (checked && page.sharedFolders.length < 64) {
                        const path = [...page.profile, modelData];
                        page.customFolders = page.customFolders.filter(folder => !page.overlaps(page.systemDrive, path, folder));
                        page.chosenFolders = [...page.chosenFolders, modelData];
                    } else if (checked) {
                        checked = false;
                    } else {
                        page.chosenFolders = page.chosenFolders.filter(folder => folder !== modelData);
                    }
                }
            }
        }
        Button {
            objectName: "setupAdvancedFolders"
            text: page.advanced ? qsTr("Hide advanced options") : qsTr("Advanced options")
            enabled: page.setup.drives.length > 0
            onClicked: page.advanced = !page.advanced
        }
        ColumnLayout {
            visible: page.advanced
            Layout.fillWidth: true
            Copy { text: qsTr("Add a personal folder from any available Windows drive.") }
            Button {
                objectName: "setupBrowseFolders"
                text: qsTr("Browse Windows folders")
                onClicked: picker.open()
            }
        }
        Repeater {
            model: page.customFolders
            delegate: RowLayout {
                required property var modelData
                required property int index
                Layout.fillWidth: true
                Copy { text: page.folderPath(modelData) }
                Button {
                    text: qsTr("Remove")
                    Accessible.name: qsTr("Remove %1").arg(page.folderPath(modelData))
                    onClicked: page.customFolders = page.customFolders.filter((_, position) => position !== index)
                }
            }
        }
        CheckBox {
            id: canEdit
            objectName: "setupAllowEditing"
            visible: page.sharedFolders.length > 0
            text: qsTr("Allow editing these files from Debian")
        }
        Copy {
            visible: canEdit.visible
            text: canEdit.checked
                ? qsTr("Changes and deletions apply in both systems. Fully shut down Windows before using these folders in Debian.")
                : qsTr("You can open these files from Debian. Editing is off.")
        }
    }

    ColumnLayout {
        visible: page.ready && page.step === 2
        Layout.fillWidth: true
        spacing: 10
        Copy { text: qsTr("Pick Linux versions or alternatives for the Windows apps you’d like to keep using.") }
        Copy {
            visible: page.setup.apps.length === 0
            text: qsTr("There are no matches for the apps we found. You can choose apps later in Debian.")
        }
        Repeater {
            model: page.setup.apps
            delegate: CheckBox {
                required property var modelData
                objectName: "setupApp" + modelData.package
                text: modelData.match === "native"
                    ? qsTr("%1 · Linux version").arg(modelData.name)
                    : qsTr("%1 · Alternative to %2").arg(modelData.name).arg(modelData.windows_name)
                checked: page.chosenApps.some(app => app.package === modelData.package)
                onToggled: {
                    page.chosenApps = checked ? [...page.chosenApps, modelData]
                        : page.chosenApps.filter(app => app.package !== modelData.package);
                }
            }
        }
        Copy { text: qsTr("App choices are optional. You can add more from Debian later.") }
    }

    ColumnLayout {
        visible: page.ready && page.step === 3
        Layout.fillWidth: true
        spacing: 12
        Copy {
            text: qsTr("Debian space · %1 GiB from space already set aside").arg(page.plan?.capacity_gib || 0)
            color: page.theme.textColor
            font.weight: Font.DemiBold
        }
        Copy {
            text: page.chosenApps.length
                ? qsTr("Apps selected · %1").arg(page.chosenApps.map(app => app.name).join(", "))
                : qsTr("Apps · None selected")
        }
        Copy {
            text: page.moveMode === "move"
                ? qsTr("Move Mode · Use Debian day to day. Your Windows files stay on their original drive.")
                : qsTr("Dual-Boot Mode · Keep using Windows and Debian")
        }
        Copy {
            objectName: "setupReviewFolders"
            text: page.sharedFolders.length
                ? qsTr("Windows folders · %1").arg(canEdit.checked ? qsTr("Read and write") : qsTr("Read-only"))
                : qsTr("Windows folders · None selected")
        }
        Repeater {
            model: page.sharedFolders
            delegate: Copy {
                required property var modelData
                text: page.folderPath(modelData)
            }
        }
        Copy {
            objectName: "setupPreviewStatus"
            visible: !page.setup.installationLab
            text: qsTr("Your plan is ready to review. Installing Debian and connecting the folders require an installation-enabled build.")
            color: page.theme.accent
        }
        CheckBox {
            id: backup
            objectName: "setupBackupAcknowledged"
            visible: page.setup.installationLab && !page.plan?.windows_shrink
            enabled: !page.installing
            text: qsTr("I reviewed this plan and have a backup of my important files.")
        }
        Copy {
            visible: page.setup.installationLab
            text: page.installing ? qsTr("Use the installer window to create your Debian account and finish setup.")
                : page.setup.installationState === "error" ? qsTr("The installer couldn’t open. Check the lab environment and try again.")
                : page.setup.installationState === "complete" ? qsTr("The installer window closed. Its final screen reports whether installation completed.")
                : page.plan?.windows_shrink ? qsTr("Automatic installation with a Windows resize is unavailable in this build.")
                : qsTr("App choices are recorded for review. Install opens the Debian account setup.")
        }
    }
}
