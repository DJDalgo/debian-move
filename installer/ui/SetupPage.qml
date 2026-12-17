import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: page
    required property QtObject setup
    required property var theme
    property int step: 0
    property var chosenFolders: []
    property var customFolders: []
    property bool advanced: false
    property bool useChoices: false
    property bool initialized: false
    property bool planningCapacity: false
    property int maximum: 64
    readonly property string moveMode: moveOnly.checked ? "move" : "dual_boot"
    readonly property var profile: setup.profiles[accounts.currentIndex]?.path || null
    readonly property string systemDrive: setup.drives.find(drive => drive.system)?.letter || ""
    readonly property var sharedFolders: (profile && systemDrive
        ? chosenFolders.map(name => ({drive: systemDrive, path: [...profile, name]})) : []).concat(customFolders)
    readonly property var plan: setup.proposal.plan || null
    readonly property bool busy: setup.state === "scanning"
    readonly property bool installing: setup.installationState === "scanning"
    readonly property bool completed: ["restarting", "installed"].includes(setup.installationState)
    readonly property bool retryScan: ["error", "complete"].includes(setup.installationState)
    readonly property bool shrinking: !!plan?.windows_shrink
    readonly property bool ready: setup.state === "complete" && plan !== null
    readonly property bool installEnabled: (!setup.installationLab || step !== 3 || !ready
        || retryScan || (backup.checked && (!shrinking || resizeApproval.checked))) && !completed
    readonly property var availableFolders: accounts.currentIndex < 0 || !systemDrive ? []
        : setup.profiles[accounts.currentIndex]?.folders || []
    readonly property string actionText: setup.installationState === "installed" ? qsTr("Installed")
        : completed ? qsTr("Restarting…") : installing ? qsTr("Installing…") : retryScan ? qsTr("Scan again")
        : busy ? qsTr("Checking…") : !ready ? qsTr("Check again")
        : step === 0 ? qsTr("Choose folders") : step === 1 ? qsTr("Choose apps")
        : step === 2 ? qsTr("Review plan") : !setup.installationLab ? qsTr("Done")
        : shrinking ? qsTr("Resize and install") : qsTr("Install Debian")
    readonly property var disk: plan?.preserve || null
    readonly property real total: disk ? disk.total_sectors*disk.sector_bytes/1073741824 : 0
    readonly property real windowsSize: disk ? (disk.partitions.find(p => p.uuid === plan.windows.system_uuid)?.sectors || 0)*disk.sector_bytes/1073741824 : 0
    readonly property real reduced: shrinking ? (plan.windows_shrink.original_sectors-plan.windows_shrink.new_sectors)*disk.sector_bytes/1073741824 : 0
    signal resetScroll()
    spacing: 16
    onStepChanged: {
        backup.checked = false
        resizeApproval.checked = false
        resetScroll()
    }
    function begin(resize=false) {
        step = 0
        initialized = false
        chosenFolders = []
        customFolders = []
        advanced = false
        useChoices = false
        planningCapacity = false
        dualBoot.checked = true
        moveOnly.checked = false
        canEdit.checked = false
        mapHome.checked = false
        basicGraphics.checked = setup.basicGraphicsBoot
        backup.checked = false
        resizeApproval.checked = false
        apps.reset()
        setup.prepare(resize)
        resetScroll()
    }
    Connections {
        target: page.setup
        function onChanged() {
            if (!page.ready) return
            if (!page.initialized) {
                page.initialized = true
                page.maximum = page.plan.maximum_gib
                space.value = page.plan.capacity_gib
                if (page.setup.profiles.length === 1) accounts.currentIndex = 0
                else accounts.currentIndex = -1
                if (page.setup.installationLab) {
                    page.chosenFolders = page.availableFolders.slice()
                    canEdit.checked = page.chosenFolders.length > 0
                }
                apps.reset()
            }
            if (page.planningCapacity) {
                page.planningCapacity = false
                page.step = page.useChoices ? 3 : 1
                page.useChoices = false
            }
        }
    }
    function advance() {
        if (!ready || retryScan) {
            begin(setup.resizeOptions)
        } else if (step === 0) {
            if (space.value !== plan.capacity_gib) {
                planningCapacity = true
                setup.propose(space.value)
            } else {
                step = useChoices ? 3 : 1
                useChoices = false
            }
        } else if (step < 3) {
            step++
            if (step === 3) reviewSharing()
        } else if (setup.installationLab) {
            setup.install(backup.checked, apps.selection(), basicGraphics.checked, resizeApproval.checked)
        }
        resetScroll()
    }
    function reviewSharing() {
        setup.reviewSharing({mode: moveMode, access: canEdit.checked ? "read_write" : "read_only",
                             profile: profile, folders: sharedFolders,
                             map_home: chosenFolders.length > 0 && mapHome.checked})
    }
    function chooseRecommended() {
        chosenFolders = availableFolders.slice()
        customFolders = []
        apps.chooseRecommended()
        canEdit.checked = chosenFolders.length > 0
        mapHome.checked = false
        useChoices = true
        reviewSharing()
        advance()
    }
    function overlaps(drive, path, other) {
        if (other.drive !== drive) return false
        const a = path.join("\\").toLowerCase()
        const b = other.path.join("\\").toLowerCase()
        return a === b || a.startsWith(b + "\\") || b.startsWith(a + "\\")
    }
    function folderPath(folder) {
        return folder.drive + "\\" + folder.path.join("\\")
    }

    FolderPicker {
        id: picker
        parent: Overlay.overlay
        setup: page.setup
        theme: page.theme
        profileIndex: accounts.currentIndex
        onPick: function(drive, path) {
            if (page.sharedFolders.length >= 64) {
                notice = qsTr("You can choose up to 64 folders.")
            } else if (page.sharedFolders.some(folder => page.overlaps(drive, path, folder))) {
                notice = qsTr("This folder overlaps a folder you already chose.")
            } else {
                page.customFolders = [...page.customFolders, {drive: drive, path: path.slice()}]
                close()
            }
        }
    }
    function blockerText(code) {
        switch (code) {
        case "uefi_required": return qsTr("Start this USB using the UEFI option in the computer’s startup menu.")
        case "secure_boot_needs_review": return qsTr("This build requires UEFI with Secure Boot off. Check your Windows recovery key and backup before changing firmware settings.")
        case "windows_not_verified": return qsTr("We couldn’t verify Windows and its startup files on the same drive. Check that the drive is fully decrypted and Windows shut down completely.")
        case "multiple_windows_installations": return qsTr("We found more than one Windows installation. Setup needs a single verified Windows installation.")
        case "disk_in_use": return qsTr("The Windows drive is in use. Close any files on it and unmount it in Files before checking again.")
        case "unsupported_disk": return qsTr("Setup needs a supported internal GPT drive with a Windows EFI partition.")
        case "insufficient_unallocated_space":
            if (setup.installationLab && !setup.resizeOptions)
                return qsTr("Debian needs at least 32 GiB in one free area. Check whether Windows can safely make room.")
            return qsTr("We couldn’t verify 32 GiB of usable space. Free up space in Windows and shut it down fully.")
        case "resize_evidence_unverified": return qsTr("We couldn’t verify safe resize limits. Check the drive in Windows and shut it down fully.")
        case "requested_capacity_unavailable": return qsTr("Choose a smaller amount of space for Debian.")
        default: return qsTr("We couldn’t verify the drive layout. Your drive has not been changed.")
        }
    }
    MoveTitle {
        id: title
        theme: page.theme
        labelName: "setupHeading"
        eyebrow: page.busy ? qsTr("Checking Windows") : !page.ready ? qsTr("Setup paused")
            : qsTr("Step %1 of 4").arg(page.step+1)
        text: page.busy ? qsTr("Checking your setup…") : !page.ready ? qsTr("We need to check your drive")
            : [qsTr("Give Debian its own space"), qsTr("Choose your Windows folders"),
               qsTr("Choose apps for Debian"), qsTr("Review your setup plan")][page.step]
        subtitle: !page.ready ? "" :
            [qsTr("Choose how you’ll use Debian and how much room to give it."),
             qsTr("Your files stay on the Windows drive. Choose which folders Debian can open."),
             qsTr("AppBridge will install the apps you approve. You can change any selection."),
             qsTr("Check the storage, file access and apps below before you continue.")][page.step]
    }
    MoveCard {
        theme: page.theme
        visible: page.busy
        RowLayout {
            BusyIndicator { running: page.busy; Layout.preferredHeight: 40; Layout.preferredWidth: 40 }
            MoveText {
                theme: page.theme
                text: page.setup.resizeOptions ? qsTr("Checking the Windows filesystem and calculating resize limits. This can take a few minutes.")
                      : qsTr("Looking for Windows accounts, applications and space for Debian. Your drive is unchanged.")
            }
        }
    }
    MoveNote {
        theme: page.theme
        visible: !page.busy && !page.ready
        warning: true
        text: page.blockerText(page.setup.proposal.blocker || "")
    }
    Repeater {
        model: page.busy ? [] : page.setup.problems
        MoveNote { required property string modelData; theme: page.theme; warning: true; text: modelData }
    }
    MoveButton {
        theme: page.theme
        objectName: "setupResizeOptions"
        visible: page.setup.installationLab && !page.busy && !page.ready && !page.setup.resizeOptions
            && page.setup.proposal.blocker === "insufficient_unallocated_space"
        highlightedAction: true
        text: qsTr("Check Windows resize options")
        onClicked: page.begin(true)
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: page.ready && page.step === 0
        spacing: 15
        MoveCard {
            theme: page.theme
            gap: 10
            MoveText { theme: page.theme; text: qsTr("How do you want to use Debian?"); strong: true; size: 17 }
            GridLayout {
                Layout.fillWidth: true
                columns: page.width < 630 ? 1 : 2
                columnSpacing: 12
                rowSpacing: 8
                ChoiceRow {
                    id: dualBoot
                    theme: page.theme
                    objectName: "setupDualBootMode"
                    checked: true
                    framed: true
                    radio: true
                    text: qsTr("Dual boot")
                    detail: qsTr("Choose Windows or Debian each time you start.")
                Layout.fillHeight: true
                    onClicked: moveOnly.checked = false
                }
                ChoiceRow {
                    id: moveOnly
                    objectName: "setupMoveMode"
                    theme: page.theme
                    framed: true
                    radio: true
                    text: qsTr("Move to Debian")
                    detail: qsTr("Use Debian every day. Windows stays available.")
                    Layout.fillHeight: true
                    onClicked: dualBoot.checked = false
                }
            }
        }
        MoveCard {
            theme: page.theme
            RowLayout {
                MoveIcon { name: "drive"; ink: page.theme.info }
                MoveText {
                    theme: page.theme
                    text: (page.plan?.windows.release === "windows11" ? qsTr("Windows 11") : qsTr("Windows 10"))
                         + qsTr(" drive  ·  %1 GiB").arg(page.total.toFixed(1))
                    strong: true
                    size: 17
                }
                MoveBadge {
                    theme: page.theme
                    tone: page.setup.resizeOptions ? "warn" : "good"
                    text: page.setup.resizeOptions ? qsTr("Resize checked") : qsTr("Free space available")
                }
            }
            RowLayout {
                Layout.fillWidth: true
                MoveText { theme: page.theme; text: qsTr("Space for Debian"); strong: true }
                SpinBox {
                    id: space
                    objectName: "debianCapacity"
                    from: 32
                    to: page.maximum
                    editable: true
                    value: 64
                    implicitHeight: 40
                    Accessible.name: qsTr("Space for Debian in GiB")
                }
                MoveText { theme: page.theme; text: "GiB"; Layout.fillWidth: false; strong: true }
            }
            Slider {
                id: slider
                Layout.fillWidth: true
                implicitHeight: 30
                objectName: "setupCapacitySlider"
                from: space.from
                to: space.to
                value: space.value
                enabled: to > from
                stepSize: 1
                snapMode: Slider.SnapAlways
                Accessible.name: qsTr("Space for Debian in GiB")
                onMoved: space.value = Math.round(value)
                background: Rectangle {
                    x: slider.leftPadding; y: (slider.height - height)/2
                    width: slider.availableWidth; height: 10; radius: 5
                    color: page.theme.lineColor
                    Rectangle {
                        width: parent.width * slider.visualPosition
                        height: parent.height
                        color: page.theme.buttonColor
                        radius: 5
                    }
                }
                handle: Rectangle {
                    width: 23; height: 23; radius: 12
                    x: slider.leftPadding + (slider.availableWidth - width) * slider.visualPosition
                    y: (slider.height-height)/2
                    color: "white"
                    border.width: 4
                    border.color: slider.visualFocus ? page.theme.info : page.theme.buttonColor
                }
            }
            RowLayout {
                Layout.topMargin: -8
                MoveText { theme: page.theme; text: qsTr("32 GiB minimum"); size: 13 }
                MoveText { theme: page.theme; text: qsTr("%1 GiB available").arg(page.maximum); size: 13; Layout.fillWidth: false }
            }
            MoveText {
                theme: page.theme
                size: 14
                text: page.setup.resizeOptions ? qsTr("If this needs a smaller Windows partition, you’ll see both sizes before you approve it.")
                     : qsTr("Only new Debian space will be formatted. The Windows partition will stay the same size.")
            }
            MoveButton {
                theme: page.theme
                visible: page.setup.installationLab && !page.setup.resizeOptions
                small: true; symbol: "drive"
                text: qsTr("Need more space? Check Windows resize")
                onClicked: page.begin(true)
            }
        }
        MoveCard {
            theme: page.theme
            visible: page.setup.installationLab
            padding: 11
            ChoiceRow {
                id: basicGraphics
                objectName: "setupBasicGraphics"
                theme: page.theme
                symbol: "display"
                markRight: true
                text: qsTr("Start with basic graphics")
                detail: checked ? qsTr("Uses nomodeset for boot issues. Desktop animations and gestures may be limited.")
                                : qsTr("Use this if the screen froze during startup. You can also choose it in the boot menu.")
            }
        }
        MoveCard {
            theme: page.theme
            visible: page.setup.installationLab && page.setup.profiles.length === 1 && page.systemDrive !== ""
            gap: 8
            RowLayout {
                MoveText { theme: page.theme; text: qsTr("Prefer a quick setup?"); strong: true; size: 16 }
                MoveButton {
                    theme: page.theme
                    objectName: "setupUseRecommended"
                    text: qsTr("Review defaults")
                    small: true
                    onClicked: page.chooseRecommended()
                }
            }
            MoveText {
                theme: page.theme
                size: 14
                text: qsTr("Share the standard folders with editing, install recommended apps and copy supported data. Game downloads and saves are optional.")
            }
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: page.ready && page.step === 1
        spacing: 15
        MoveCard {
            theme: page.theme
            RowLayout {
                MoveIcon { name: "user"; ink: page.theme.info }
                MoveText { theme: page.theme; text: qsTr("Windows account"); strong: true; size: 17 }
                ComboBox {
                    id: accounts
                    objectName: "windowsAccounts"
                    visible: count > 0
                    Layout.preferredWidth: Math.min(page.width * .46, 300)
                    implicitHeight: 40
                    model: page.setup.profiles
                    textRole: "name"
                    displayText: currentIndex < 0 ? qsTr("Choose an account") : currentText
                    contentItem: Text {
                        leftPadding: 8
                        rightPadding: 24
                        color: page.theme.textColor
                        verticalAlignment: Text.AlignVCenter
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        text: accounts.displayText
                    }
                    Accessible.name: qsTr("Windows account")
                    onActivated: {
                        page.chosenFolders = []
                        page.customFolders = page.customFolders.filter(folder => folder.path[0].toLowerCase() !== "users")
                        mapHome.checked = false
                        apps.reset()
                    }
                }
            }
            MoveText {
                theme: page.theme
                visible: !page.availableFolders.length
                text: accounts.count > 1 && !page.profile ? qsTr("Choose an account above to see its folders.")
                    : qsTr("No standard folders were found. You can still add eligible folders under Advanced.")
            }
            GridLayout {
                visible: page.availableFolders.length > 0
                Layout.fillWidth: true
                columns: page.width < 500 ? 1 : (page.width < 720 ? 2 : 3)
                rowSpacing: 9
                columnSpacing: 10
                Repeater {
                    model: page.availableFolders
                    ChoiceRow {
                        required property string modelData
                        objectName: "setupFolder" + modelData
                        theme: page.theme
                        framed: true
                        text: modelData
                        symbol: "folder"
                        checked: page.chosenFolders.includes(modelData)
                        enabled: checked || page.sharedFolders.length < 64
                        onClicked: {
                            if (checked) {
                                const path = [...page.profile, modelData]
                                page.customFolders = page.customFolders.filter(f => !page.overlaps(page.systemDrive, path, f))
                                page.chosenFolders = [...page.chosenFolders, modelData]
                            } else page.chosenFolders = page.chosenFolders.filter(s => s !== modelData)
                        }
                    }
                }
            }
            RowLayout {
                MoveButton {
                    theme: page.theme
                    objectName: "setupAdvancedFolders"
                    text: page.advanced ? qsTr("Hide advanced") : qsTr("Advanced")
                    small: true
                    onClicked: page.advanced = !page.advanced
                }
                MoveButton {
                    theme: page.theme
                    objectName: "setupBrowseFolders"
                    text: qsTr("Add a folder")
                    small: true
                    symbol: "plus"
                    visible: page.advanced
                    enabled: page.setup.drives.length > 0
                    onClicked: picker.open()
                }
                Item { Layout.fillWidth: true }
                MoveBadge {
                    theme: page.theme
                    visible: page.width > 550 || !page.advanced
                    text: qsTr("%1 selected").arg(page.sharedFolders.length)
                    tone: "info"
                }
            }
            MoveText {
                theme: page.theme
                visible: page.advanced
                size: 14
                text: qsTr("Browse a detected drive or type a folder path. System files and other accounts are protected.")
            }
            Repeater {
                model: page.customFolders
                RowLayout {
                    required property var modelData
                    required property int index
                    MoveIcon { name: "folder"; ink: page.theme.info }
                    MoveText { theme: page.theme; text: page.folderPath(modelData); strong: true }
                    MoveButton {
                        theme: page.theme
                        text: qsTr("Remove")
                        small: true
                        onClicked: page.customFolders = page.customFolders.filter((f, i) => i !== index)
                    }
                }
            }
        }
        MoveCard {
            theme: page.theme
            gap: 7
            visible: page.sharedFolders.length > 0
            ChoiceRow {
                id: canEdit
                objectName: "setupAllowEditing"
                theme: page.theme
                text: qsTr("Allow editing from Debian")
                detail: checked ? qsTr("Both systems use the same files. Changes and deletions in either system are permanent.")
                                : qsTr("Debian can open the shared files, but only Windows can change them.")
                markRight: true
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: page.theme.lineColor; visible: mapHome.visible }
            ChoiceRow {
                id: mapHome
                objectName: "setupMapHome"
                theme: page.theme
                text: qsTr("Use these as my Debian folders")
                detail: qsTr("For example, open Documents to see Windows Documents. Existing Debian files are kept.")
                visible: page.chosenFolders.length > 0
                markRight: true
            }
        }
        MoveNote {
            theme: page.theme
            visible: page.sharedFolders.length > 0
            symbol: "safe"
            text: qsTr("Look in Home → Windows Files. To keep access working, turn off Windows Fast Startup and shut Windows down fully.")
        }
    }
    AppChoices {
        id: apps
        theme: page.theme
        setup: page.setup
        profile: page.profile
        visible: page.ready && page.step === 2
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: page.ready && page.step === 3
        spacing: 14
        MoveNote {
            theme: page.theme
            objectName: "setupPreviewStatus"
            visible: !page.setup.installationLab
            text: qsTr("Preview only. This plan cannot change your computer.")
        }
        MoveNote {
            theme: page.theme
            visible: page.completed || page.installing
            positive: page.completed
            text: page.setup.installationState === "installed" ? qsTr("Debian is installed. Restart from the desktop and remove the USB when the screen goes dark.")
                  : page.completed ? qsTr("Debian is installed. This computer will restart. Remove the USB when the screen goes dark.")
                  : qsTr("Finish creating your account in the installer window. Keep this computer plugged in while setup is running.")
        }
        MoveNote {
            theme: page.theme
            warning: true
            visible: page.setup.installationState === "error" || page.setup.installationState === "complete"
            text: qsTr("Setup closed without a confirmed installation. Check the installer message and scan again before another attempt.")
        }
        MoveCard {
            theme: page.theme
            gap: 9
            RowLayout {
                MoveIcon { name: "drive"; ink: page.theme.info }
                MoveText {
                    theme: page.theme
                    strong: true
                    size: 17
                    text: moveOnly.checked ? qsTr("Move to Debian") : qsTr("Dual boot with Windows")
                }
                MoveBadge { theme: page.theme; text: qsTr("%1 GiB for Debian").arg(page.plan?.capacity_gib || 0) }
            }
            MoveText {
                theme: page.theme
                text: qsTr("Create and format a new Debian partition on the %1 GiB drive. Keep Windows and its startup files.").arg(page.total.toFixed(1))
            }
            MoveNote {
                theme: page.theme
                visible: page.shrinking
                warning: true
                text: qsTr("Windows will shrink from %1 GiB to %2 GiB. Start Windows once after installation to finish its disk check, then fully shut down.").arg(page.windowsSize.toFixed(1)).arg((page.windowsSize-page.reduced).toFixed(1))
            }
            MoveText {
                visible: basicGraphics.checked
                theme: page.theme; text: qsTr("Basic graphics will be used at startup.")
            }
        }
        MoveCard {
            theme: page.theme
            gap: 9
            RowLayout {
                MoveIcon { name: "folder"; ink: page.theme.info }
                MoveText {
                    objectName: "setupReviewFolders"
                    theme: page.theme
                    strong: true
                    size: 17
                    text: !page.sharedFolders.length ? qsTr("No shared Windows folders")
                        : canEdit.checked ? qsTr("Windows folders · Read and write") : qsTr("Windows folders · Read only")
                }
            }
            MoveText {
                theme: page.theme
                visible: page.sharedFolders.length > 0
                text: page.sharedFolders.map(f => page.folderPath(f)).join("    ·    ")
                size: 14
            }
            MoveText {
                theme: page.theme
                visible: page.chosenFolders.length && mapHome.checked
                text: qsTr("Link matching Debian home folders when they are empty.")
            }
            MoveText {
                theme: page.theme
                visible: page.sharedFolders.length && canEdit.checked
                text: qsTr("Changes and deletions affect the original Windows files.")
                color: theme.warm
                size: 14
            }
        }
        MoveCard {
            theme: page.theme
            gap: 8
            RowLayout {
                MoveIcon { name: "apps"; ink: page.theme.info }
                MoveText {
                    theme: page.theme; strong: true; size: 17
                    text: qsTr("AppBridge  ·  %1 apps").arg(apps.packageCount)
                }
                MoveButton {
                    theme: page.theme; text: qsTr("Edit"); small: true; flatAction: true
                    enabled: !page.installing && !page.completed
                    onClicked: page.step = 2
                }
            }
            MoveText {
                theme: page.theme
                size: 14
                visible: apps.chosen.length > 0
                text: apps.chosen.map(a => a.match === "alternative" ? qsTr("%1 for %2").arg(a.name).arg(a.windows_name) : a.name).join("   ·   ")
            }
            MoveText {
                theme: page.theme
                visible: apps.packageCount > 0
                text: apps.usesFlathub ? qsTr("Install automatically from Debian and Flathub after setup. An internet connection is needed. Some apps are provided by third parties.")
                     : qsTr("Install automatically from Debian after setup. Downloads require an internet connection.")
            }
            MoveText {
                theme: page.theme
                visible: apps.importData || apps.gaming
                text: [apps.importData ? qsTr("Copy supported data from %1").arg(page.profile?.[1] || "") : "",
                       apps.gaming ? qsTr("Move Gaming will copy the default Steam library and local saves.") : ""].filter(Boolean).join("   ·   ")
            }
        }
        MoveCard {
            theme: page.theme
            visible: page.setup.installationLab && !page.completed && !page.installing
            gap: 5
            ChoiceRow {
                id: backup
                objectName: "setupBackupAcknowledged"
                theme: page.theme
                text: qsTr("I reviewed this plan and have a backup of my important files.")
            }
            ChoiceRow {
                id: resizeApproval
                objectName: "setupResizeAcknowledged"
                theme: page.theme
                visible: page.shrinking
                text: qsTr("I approve making the Windows partition smaller.")
            }
            MoveText {
                theme: page.theme; size: 14
                text: qsTr("Next, create your Debian account. Setup will restart the computer automatically when it finishes.")
            }
        }
    }
}
