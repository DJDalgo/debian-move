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
    readonly property var account: setup.profiles[accounts.currentIndex] || ({})
    function location(name) {
        return account.locations?.[name] || {drive: systemDrive, path: [...(profile || []), name]}
    }
    readonly property var sharedFolders: (profile && systemDrive
        ? chosenFolders.map(name => location(name)) : []).concat(customFolders)
    readonly property var plan: setup.proposal?.plan || null
    readonly property bool busy: setup.state === "scanning"
    readonly property bool installing: setup.installationState === "scanning"
    readonly property bool completed: ["restarting", "installed"].includes(setup.installationState)
    readonly property bool retryScan: ["error", "complete"].includes(setup.installationState)
    readonly property bool shrinking: !!plan?.windows_shrink
    readonly property bool oldMarker: !!setup.signature && setup.signature !== "empty"
    readonly property bool ready: !retryScan && setup.state === "complete" && !!plan && !!disk && !!plan?.windows
        && [512,4096].includes(disk?.sector_bytes) && Number.isInteger(disk?.partitions?.length) && disk.partitions.length >= 2
        && Number.isInteger(plan?.capacity_gib) && plan.capacity_gib >= 32
    readonly property bool installEnabled: (!setup.installationLab || step !== 3 || !ready
        || retryScan || (backup.checked && (!shrinking || resizeApproval.checked)
            && (!oldMarker || signatureApproval.checked) && (!setup.recovering || resumeApproval.checked))) && !completed
    readonly property var availableFolders: accounts.currentIndex < 0 || !systemDrive ? []
        : setup.profiles[accounts.currentIndex]?.folders || []
    readonly property string actionText: setup.installationState === "installed" ? qsTr("Installed")
        : completed ? qsTr("Restarting…") : installing ? qsTr("Installing…") : retryScan ? qsTr("Scan again")
        : busy ? qsTr("Checking…") : !ready ? qsTr("Check again")
        : step === 0 ? qsTr("Choose folders") : step === 1 ? qsTr("Choose apps")
        : step === 2 ? qsTr("Review plan") : !setup.installationLab ? qsTr("Done")
        : shrinking ? qsTr("Resize and install") : qsTr("Install Debian")
    readonly property var disk: plan?.preserve || null
    readonly property real total: ready ? disk?.total_sectors * disk?.sector_bytes/1073741824 : 0
    readonly property real windowsSize: ready ? (disk?.partitions?.find(p => p?.uuid === plan?.windows?.system_uuid)?.sectors || 0)*disk?.sector_bytes/1073741824 : 0
    readonly property real reduced: ready && shrinking ? (plan?.windows_shrink?.original_sectors-plan?.windows_shrink?.new_sectors)*disk?.sector_bytes/1073741824 : 0
    property int countdown: 45
    property bool instructions: false
    Timer {
        interval: 1000; repeat: true
        running: page.setup.installationState === "installed" && page.setup.finishStatus === "idle"
                 && !page.instructions && page.countdown > 0 && (!page.setup.windowsCheck || page.setup.autoWindows)
        onTriggered: {
            if (--page.countdown === 0) page.setup.restart(page.setup.autoWindows)
        }
    }
    onCompletedChanged: if (completed) resetScroll()
    onRetryScanChanged: if (retryScan) resetScroll()
    signal resetScroll()
    spacing: 16
    onStepChanged: {
        backup.checked = false
        resizeApproval.checked = false
        signatureApproval.checked = false
        resumeApproval.checked = false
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
        signatureApproval.checked = false
        resumeApproval.checked = false
        windowsFirst.checked = true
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
                if (!page.setup.resizeProblem)
                    page.step = page.useChoices ? 3 : 1
                page.useChoices = false
            }
        }
    }
    function advance() {
        if (!ready || retryScan) {
            begin(setup.resizeOptions)
        } else if (step === 0) {
            if (space.value !== plan.capacity_gib || shrinking) {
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
            setup.install(backup.checked, apps.selection(), basicGraphics.checked, resizeApproval.checked,
                          signatureApproval.checked, resumeApproval.checked, windowsFirst.checked)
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
        default: return qsTr("We couldn’t verify the drive layout. This scan only reads the drive.")
        }
    }
    MoveTitle {
        id: title
        theme: page.theme
        labelName: "setupHeading"
        eyebrow: page.completed ? qsTr("Setup complete") : page.busy ? qsTr("Checking Windows") : !page.ready ? qsTr("Setup paused")
            : qsTr("Step %1 of 4").arg(page.step+1)
        text: page.completed ? qsTr("Debian is installed") : page.retryScan ? qsTr("Setup did not finish")
            : page.setup.checkingSize ? qsTr("Testing your selected size…")
            : page.busy ? qsTr("Checking your setup…") : !page.ready ? qsTr("We need to check your drive")
            : [qsTr("Give Debian its own space"), qsTr("Choose your Windows folders"),
               qsTr("Choose apps for Debian"), qsTr("Review your setup plan")][page.step]
        subtitle: page.completed || !page.ready ? "" :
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
                text: page.setup.checkingSize ? qsTr("Testing whether Windows can make room for %1 GiB. If needed, we’ll check a smaller option too. This is a read-only test and can take several minutes.").arg(space.value)
                      : page.setup.resizeOptions ? qsTr("Checking the Windows filesystem and calculating resize limits. This can take a few minutes.")
                      : qsTr("Looking for Windows accounts, applications and space for Debian. This scan is read-only.")
            }
        }
    }
    MoveNote {
        theme: page.theme
        objectName: "setupStopped"
        visible: page.retryScan
        warning: true
        text: page.shrinking
            ? qsTr("Setup could not confirm installation. Windows may already be smaller. Do not resize or format the drive yourself. Save diagnostics, then choose Scan again to check the current layout.")
            : qsTr("Setup could not confirm installation. The disk may have changed. Save diagnostics, then choose Scan again before making any more changes.")
    }
    MoveNote {
        theme: page.theme
        objectName: "setupBlocker"
        visible: !page.busy && !page.ready && !page.retryScan && !(page.setup.problems.length
            && page.setup.proposal.blocker === "insufficient_unallocated_space")
        warning: true
        text: page.setup.recovering
            ? qsTr("A previous setup reserved space for Debian. Leave it unallocated. Finish the checks below, then review that same space without shrinking Windows again.")
            : page.blockerText(page.setup.proposal.blocker || "")
    }
    Repeater {
        model: page.busy ? [] : page.setup.problems
        MoveNote { required property string modelData; theme: page.theme; warning: true; text: modelData }
    }
    MoveCard {
        theme: page.theme
        visible: !page.ready && !page.busy && !page.retryScan && (page.setup.problems.some(s => /check|repair|hibernat|cached|dirty|NTFS/i.test(s))
                 || !!page.setup.resizeProblem)
        MoveText { theme: page.theme; strong: true; size: 19; text: qsTr("Check Windows before continuing") }
        MoveText {
            theme: page.theme
            objectName: "windowsCheckHelp"
            text: qsTr("1. Start Windows and open Debian Move Companion → Verify Windows. Without the Companion, open File Explorer → This PC, right-click your Windows drive and choose Properties → Tools → Check.\n2. If Windows needs a repair, schedule a drive check and restart. Choose Windows at each restart until the check finishes.\n3. Sign back in and choose Scan Windows. After a clean result, save your work and choose Shut down fully. Keep Fast Startup off.\n4. Boot this USB again. If the check still fails, save diagnostics before trying again.")
        }
    }
    Repeater {
        model: page.ready && page.step === 0 ? page.setup.warnings : []
        MoveNote { required property string modelData; theme: page.theme; warning: true; text: modelData }
    }
    MoveNote {
        theme: page.theme
        visible: page.setup.recovering && page.ready && !page.completed
        text: qsTr("Use space already prepared. The earlier setup left %1 GiB available. Review it again to resume without shrinking Windows.").arg(page.plan?.capacity_gib || 0)
    }
    MoveButton {
        theme: page.theme
        objectName: "setupResizeOptions"
        visible: page.setup.installationLab && !page.busy && !page.ready && !page.retryScan && !page.setup.recovering && !page.setup.resizeOptions
            && page.setup.proposal.blocker === "insufficient_unallocated_space"
        highlightedAction: true
        text: qsTr("Check Windows resize options")
        onClicked: page.begin(true)
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: page.ready && page.step === 0
        spacing: 15
        MoveNote {
            theme: page.theme
            objectName: "resizeProblem"
            visible: page.setup.resizeProblem.length > 0
            warning: true
            text: qsTr("This size check made no changes. %1").arg(page.setup.resizeProblem)
        }
        RowLayout {
            visible: page.setup.resizeProblem.length > 0
            MoveButton {
                theme: page.theme
                objectName: "useSmallerSize"
                visible: page.setup.alternativeSize > 0
                text: qsTr("Try %1 GiB instead").arg(page.setup.alternativeSize)
                highlightedAction: true
                onClicked: {
                    space.value = page.setup.alternativeSize
                    page.advance()
                }
            }
            MoveButton {
                theme: page.theme
                text: qsTr("Scan again")
                onClicked: page.begin(true)
            }
        }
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
                    tone: page.setup.resizeOptions && !page.setup.recovering ? "warn" : "good"
                    text: page.setup.recovering ? qsTr("Space reserved") : page.setup.resizeOptions ? qsTr("Estimated limit") : qsTr("Free space available")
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
                    enabled: !page.setup.recovering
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
                enabled: to > from && !page.setup.recovering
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
                text: page.setup.resizeOptions && !page.setup.recovering ? qsTr("If Windows needs to shrink, we’ll test this size without changing your drive. You’ll see both sizes before you approve it.")
                     : qsTr("Only new Debian space will be formatted. The Windows partition will stay the same size.")
            }
            MoveButton {
                theme: page.theme
                objectName: "checkMoreSpace"
                visible: page.setup.installationLab && !page.setup.resizeOptions && !page.setup.recovering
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
                visible: !!page.account.cloud?.length || !!page.account.unavailable?.length
                text: qsTr("Some folders are redirected or offline. Cloud-only files need to be downloaded in Windows first. Unavailable folders are left out.") +
                    " " + (page.account.unavailable || []).join(", ")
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
                                const choice = page.location(modelData)
                                page.customFolders = page.customFolders.filter(f => !page.overlaps(choice.drive, choice.path, f))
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
    MoveCard {
        theme: page.theme
        visible: page.completed
        MoveText {
            theme: page.theme; strong: true; size: 21
            text: page.setup.installationState === "restarting" ? qsTr("Restarting • remove the USB when the screen goes dark")
                 : page.setup.windowsCheck ? qsTr("One last drive check in Windows") : qsTr("Start using Debian")
        }
        MoveText {
            theme: page.theme
            text: page.setup.windowsCheck
                ? qsTr("Windows needs to finish a drive check before your files can connect. You can start Debian and download apps while file access and imports wait.")
                : qsTr("Remove the USB when the screen goes dark. Choose Debian, sign in, and open AppBridge to connect to the internet.")
        }
        MoveNote {
            theme: page.theme
            visible: ["manual","error"].includes(page.setup.finishStatus)
            warning: true
            text: qsTr("The one-time boot could not be confirmed. Use the startup menu to choose Windows Boot Manager. If restart is unavailable, use Power Off / Log Out in the desktop menu.")
        }
        MoveText {
            theme: page.theme
            visible: page.setup.windowsCheck
            text: qsTr("1. Remove the USB when the screen goes dark. If the startup menu appears, press W for Windows.\n2. Let any drive check finish. Sign in, open Debian Move Companion and choose Verify Windows. Without it, open This PC → drive Properties → Tools → Check.\n3. Save your work and choose Shut down fully. Turn on the computer and choose Debian. AppBridge will check your folders again.")
        }
        MoveText {
            theme: page.theme
            visible: page.instructions
            text: qsTr("After signing in to Debian, connect to Wi-Fi or Ethernet and open AppBridge. Choose Continue offline to wait for a connection. Under Windows files, use Reconnect to check again. Use Export diagnostics if you need help.")
        }
        Flow {
            Layout.fillWidth: true; spacing: 9
            enabled: page.setup.finishStatus !== "scanning" && page.setup.installationState === "installed"
            MoveButton {
                theme: page.theme; small: true; highlightedAction: true
                text: qsTr("Restart into Windows")
                visible: page.setup.windowsCheck && page.setup.finishStatus === "idle"
                onClicked: page.setup.restart(true)
            }
            MoveButton {
                theme: page.theme; small: true; text: page.setup.finishStatus === "manual" ? qsTr("Restart to menu") : qsTr("Start Debian now")
                onClicked: page.setup.restart(false)
            }
            MoveButton {
                theme: page.theme; small: true; text: page.instructions ? qsTr("Hide instructions") : qsTr("View instructions")
                onClicked: page.instructions = !page.instructions
            }
        }
        MoveText {
            theme: page.theme
            visible: !page.instructions && page.setup.finishStatus === "idle" && (!page.setup.windowsCheck || page.setup.autoWindows)
            text: page.setup.autoWindows ? qsTr("Restarting into Windows in %1 seconds. View instructions to pause.").arg(page.countdown)
                                        : qsTr("Restarting into Debian in %1 seconds. View instructions to pause.").arg(page.countdown)
        }
    }
    ColumnLayout {
        Layout.fillWidth: true
        visible: page.ready && page.step === 3 && !page.completed
        spacing: 14
        MoveNote {
            theme: page.theme
            objectName: "setupPreviewStatus"
            visible: !page.setup.installationLab
            text: qsTr("Preview only. This plan cannot change your computer.")
        }
        MoveNote {
            theme: page.theme
            visible: page.setup.installationState === "restarting" || page.installing
            positive: page.completed
            text: page.setup.installationState === "installed" ? qsTr("Debian is installed. Restart from the desktop and remove the USB when the screen goes dark.")
                  : page.completed ? qsTr("Debian is installed. This computer will restart. Remove the USB when the screen goes dark.")
                  : qsTr("Finish creating your account in the installer window. Keep this computer plugged in while setup is running.")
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
                text: qsTr("Windows will shrink from %1 GiB to %2 GiB. If Windows needs to check the drive, let it finish. Sign in to Windows, shut down fully and start Debian.").arg(page.windowsSize.toFixed(1)).arg((page.windowsSize-page.reduced).toFixed(1))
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
            MoveText {
                theme: page.theme
                text: qsTr("Setup keeps a recovery record in a new folder on the EFI partition. The Debian startup menu will be first. Windows Boot Manager stays available.")
            }
            ChoiceRow {
                id: resumeApproval
                objectName: "resumeApproval"
                visible: page.setup.recovering
                theme: page.theme
                text: qsTr("Resume setup using the verified free space. Do not shrink Windows again.")
            }
            MoveText {
                theme: page.theme
                visible: page.oldMarker || page.shrinking
                text: (page.oldMarker ? qsTr("Space reserved for Debian contains remnants of a previous filesystem (%1).").arg(page.setup.signature)
                                   : qsTr("The exact space can be checked for old filesystem markers only after Windows is smaller."))
                      + " " + qsTr("Removing markers makes old files harder to recover. This applies only to %1 GiB starting at sector %2 on %3.")
                        .arg(page.plan?.capacity_gib || 0).arg(String(page.plan?.debian_root_start_lba || "")).arg(page.disk?.name || "")
            }
            ChoiceRow {
                id: signatureApproval
                objectName: "signatureApproval"
                theme: page.theme
                visible: page.oldMarker || page.shrinking
                text: page.shrinking ? qsTr("If found, remove an old ext2, ext3 or ext4 marker only in this exact space. Otherwise pause for review.")
                      : qsTr("I approve removing the verified old filesystem markers in this space.")
            }
            ChoiceRow {
                id: windowsFirst
                visible: page.shrinking
                theme: page.theme
                checked: true
                text: qsTr("If a drive check is needed, start Windows once after installation. Keep the usual startup menu afterward.")
            }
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
                text: qsTr("Next, create your Debian account. When installation finishes, you’ll see restart choices and instructions.")
            }
        }
    }
    SupportPanel { theme: page.theme; controller: page.setup; visible: !page.installing && !page.busy }
}
