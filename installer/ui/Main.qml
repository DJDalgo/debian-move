import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

MoveShell {
    id: window
    required property QtObject discovery
    required property QtObject setup
    property bool showDiscovery: false
    property bool showSetup: false
    readonly property bool scanning: discovery.state === "scanning"
    readonly property bool scanned: discovery.state === "complete"
    readonly property var disks: (discovery.report.devices || []).filter(device => device.kind === "disk")
    readonly property var findings: discovery.report.findings || []
    readonly property bool demo: !setup.installationLab
    sections: [[qsTr("Welcome"),"start"], [qsTr("System check"),"display"],
               [qsTr("Storage"),"drive"], [qsTr("Windows files"),"folder"],
               [qsTr("AppBridge"),"apps"], [qsTr("Review"),"review"]]
    current: showSetup ? setupPage.step+2 : showDiscovery ? 1 : 0
    contextLabel: demo ? qsTr("1.0   /   Preview only") : qsTr("1.0   /   Debian 13")
    locked: scanning || setupPage.busy || setupPage.installing || setupPage.completed
    onClosing: function(event) {
        if (setupPage.installing)
            event.accepted = false
    }
    function toStep(i) {
        if (locked || i >= current) return
        if (showSetup && setupPage.retryScan && i >= 2) i = 1
        showSetup = i >= 2
        showDiscovery = i >= 1
        if (i >= 2) setupPage.step = i-2
        scroll.contentY = 0
    }
    onSectionRequested: function(index) { toStep(index) }
    function sizeText(bytes) {
        if (bytes < 1073741824) return Math.round(bytes/1048576) + " MiB"
        const unit = bytes >= 1099511627776 ? 1099511627776 : 1073741824
        const value = Number(bytes / unit).toLocaleString(Qt.locale(), "f", 1)
        return value + (unit === 1073741824 ? " GiB" : " TiB")
    }
    function findingText(code) {
        switch (code) {
        case "uefi_not_verified": return qsTr("Start this USB in UEFI mode to install.")
        case "no_disks_observed": return qsTr("No drives were detected.")
        case "non_gpt_disk": return qsTr("A drive uses an unsupported partition table.")
        case "bitlocker_signature": return qsTr("An encrypted Windows volume was detected. Setup cannot resize or share an encrypted drive.")
        case "complex_storage": return qsTr("A drive uses a storage layout that needs manual review.")
        case "ntfs_candidate": return qsTr("Windows-compatible storage found. The next step checks Windows and its startup files.")
        default: return qsTr("This computer needs an additional storage check.")
        }
    }

    Flickable {
        id: scroll
        parent: window.workArea
        anchors.fill: parent
        contentHeight: mainBody.implicitHeight + 2 * mainBody.y
        contentWidth: width
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {
            policy: scroll.contentHeight > scroll.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        }
        clip: true
        ColumnLayout {
            id: mainBody
            width: window.pageWidth
            x: (parent.width-width)/2
            y: Math.min(42, Math.max(19, (window.height-445)*.1))
            spacing: 19

            ColumnLayout {
                Layout.fillWidth: true
                visible: !window.showDiscovery
                spacing: 18
                MoveCard {
                    theme: window
                    padding: window.height > 750 ? 30 : 20
                    color: window.dark ? "#282944" : "#eeefff"
                    border.color: window.dark ? "#414460" : "#e0e2f6"
                    gap: 7
                    WelcomeArt {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.preferredHeight: Math.max(114, Math.min(221, window.height*0.27))
                        Layout.preferredWidth: Math.min(window.pageWidth-60, height*2.15)
                    }
                    MoveText {
                        theme: window
                        horizontalAlignment: Text.AlignHCenter
                        text: qsTr("Make Debian feel like home")
                        strong: true
                        font.weight: Font.Bold
                        size: window.compact ? 24 : 32
                        font.letterSpacing: -.55
                    }
                    MoveText {
                        theme: window
                        text: qsTr("Keep Windows, open your files in Debian and bring along the apps you use.")
                        horizontalAlignment: Text.AlignHCenter
                        Layout.alignment: Qt.AlignHCenter
                        Layout.maximumWidth: 530
                        size: 16
                    }
                }
                MoveCard {
                    theme: window
                    gap: 15
                    Repeater {
                        model: [
                            ["drive", qsTr("Make space for Debian"), qsTr("Use free space or review a resize option if your drive supports it.")],
                            ["folder", qsTr("Choose Windows folders"), qsTr("Open them in either system and choose whether Debian can edit them.")],
                            ["apps", qsTr("Set up your apps"), qsTr("AppBridge finds Linux versions and suggests alternatives for you to review.")]
                        ]
                        RowLayout {
                            required property var modelData
                            spacing: 14
                            Rectangle {
                                color: window.tint
                                radius: 11
                                implicitWidth: 40
                                implicitHeight: 40
                                MoveIcon { anchors.centerIn: parent; name: modelData[0]; ink: window.accent }
                            }
                            ColumnLayout {
                                spacing: 1
                                MoveText { theme: window; strong: true; text: modelData[1] }
                                MoveText { theme: window; size: 14; text: modelData[2] }
                            }
                        }
                    }
                }
                MoveNote {
                    theme: window
                    symbol: "safe"
                    text: window.demo
                        ? qsTr("This preview lets you explore setup without changing any drives.")
                        : qsTr("Back up your important files first. Nothing will be written to your drive until you confirm the plan.")
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: window.showDiscovery && !window.showSetup
                spacing: 18
                MoveTitle {
                    theme: window
                    eyebrow: qsTr("System check")
                    text: window.scanning ? qsTr("Checking this computer…") :
                          window.scanned ? qsTr("Your computer at a glance") : qsTr("We couldn’t read the drives")
                    subtitle: window.discovery.fixture ? qsTr("Showing an example computer. No physical drives were scanned.")
                                                       : qsTr("This first check reads information about your drives. It makes no changes.")
                }
                BusyIndicator { running: visible; visible: window.scanning; Layout.alignment: Qt.AlignHCenter }
                MoveNote {
                    objectName: "scanError"
                    theme: window
                    visible: window.discovery.state === "error"
                    warning: true
                    text: qsTr("Try scanning again. You can also use the Debian desktop without installing.")
                }
                MoveCard {
                    theme: window
                    visible: window.scanned
                    RowLayout {
                        spacing: 12
                        MoveIcon { name: "display"; ink: window.info; implicitWidth: 26 }
                        MoveText {
                            objectName: "firmwareSummary"
                            theme: window
                            strong: true
                            size: 17
                            text: (window.discovery.report.firmware === "uefi" ? qsTr("UEFI observed") : qsTr("UEFI unavailable"))
                                  + "   ·   " + window.sizeText(window.disks.reduce((n, d) => n + d.size_bytes, 0))
                                  + qsTr(" total storage")
                        }
                        MoveBadge { theme: window; text: qsTr("Read-only"); tone: "good" }
                    }
                    Repeater {
                        model: window.disks
                        ColumnLayout {
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            spacing: 9
                            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: window.lineColor }
                            RowLayout {
                                MoveIcon { name: "drive"; ink: window.mutedColor }
                                MoveText {
                                    theme: window; strong: true
                                    text: (modelData.removable ? qsTr("Removable drive") : qsTr("Drive %1").arg(index+1))
                                        + "   ·   " + (modelData.partition_table || qsTr("Unknown layout")).toUpperCase()
                                }
                                MoveText { theme: window; Layout.fillWidth: false; text: window.sizeText(modelData.size_bytes) }
                            }
                            Flow {
                                Layout.fillWidth: true
                                Layout.preferredHeight: implicitHeight
                                spacing: 8
                                Repeater {
                                    model: modelData.children || []
                                    MoveBadge {
                                        required property var modelData
                                        theme: window
                                        tone: modelData.filesystem === "ntfs" ? "info" : "quiet"
                                        text: (modelData.filesystem || qsTr("Partition")).toUpperCase() + "  " + window.sizeText(modelData.size_bytes)
                                    }
                                }
                            }
                        }
                    }
                }
                Repeater {
                    model: window.scanned ? [...new Set(window.findings.map(item => item.code))] : []
                    MoveNote {
                        required property string modelData
                        theme: window
                        warning: modelData !== "ntfs_candidate"
                        text: window.findingText(modelData)
                    }
                }
                MoveText {
                    theme: window
                    visible: window.scanned && !window.demo
                    text: qsTr("Next we’ll check the Windows installation, look for your apps and work out how much space is available. You’ll review the plan before installing.")
                }
            }
            SetupPage {
                id: setupPage
                Layout.fillWidth: true
                visible: window.showSetup
                setup: window.setup
                theme: window
                onResetScroll: scroll.contentY = 0
            }
        }
        Connections {
            target: window
            function onActiveFocusItemChanged() {
                const child = window.activeFocusItem
                if (!child || !child.activeFocus || !child.visible || !child.parent) return
                let ancestor = child.parent
                while (ancestor && ancestor !== mainBody) ancestor = ancestor.parent
                if (!ancestor || child.height > scroll.height) return
                const point = child.mapToItem(scroll.contentItem, 0, 0)
                if (point.y < scroll.contentY)
                    scroll.contentY = Math.max(0, point.y-12)
                else if (point.y+child.height > scroll.contentY+scroll.height)
                    scroll.contentY = Math.max(0, point.y+child.height-scroll.height+12)
            }
        }
    }

    RowLayout {
        parent: window.footerArea
        anchors.fill: parent
        spacing: 9
        MoveButton {
            objectName: "backButton"
            theme: window
            text: qsTr("Back")
            symbol: "back"
            small: window.compact
            flatAction: true
            visible: window.showDiscovery
            enabled: !window.locked
            onClicked: window.toStep(window.current-1)
        }
        Item { Layout.fillWidth: true }
        MoveButton {
            theme: window
            text: window.demo ? qsTr("Close") : qsTr("Try Debian")
            small: window.compact
            visible: !window.showDiscovery || (!window.compact && !window.showSetup)
            enabled: !window.locked
            onClicked: Qt.quit()
        }
        MoveButton {
            id: primary
            objectName: "primaryButton"
            theme: window
            text: window.showSetup ? setupPage.actionText
                : window.showDiscovery ? qsTr("Scan again") : qsTr("Get started")
            highlightedAction: !prepare.visible
            small: window.compact && prepare.visible
            symbol: prepare.visible ? "sync" : ""
            enabled: !window.locked && (!window.showSetup || setupPage.installEnabled)
            onClicked: {
                if (window.showSetup) {
                    if (setupPage.ready && setupPage.step === 3 && window.demo) Qt.quit()
                    else setupPage.advance()
                } else {
                    window.showDiscovery = true
                    scroll.contentY = 0
                    window.discovery.scan()
                }
            }
            Component.onCompleted: forceActiveFocus(Qt.TabFocusReason)
        }
        MoveButton {
            id: prepare
            objectName: "planSetupButton"
            theme: window
            highlightedAction: true
            text: qsTr("Continue")
            enabled: !window.locked
            visible: window.showDiscovery && !window.showSetup && window.scanned
            onClicked: {
                window.showSetup = true
                scroll.contentY = 0
                setupPage.begin()
            }
        }
    }
}
