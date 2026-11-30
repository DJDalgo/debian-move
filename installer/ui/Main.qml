import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ApplicationWindow {
    id: window
    required property QtObject discovery
    required property QtObject setup
    property bool showDiscovery: false
    property bool showSetup: false
    property bool dark: Qt.styleHints.colorScheme === Qt.ColorScheme.Dark
    readonly property color canvasColor: dark ? "#1a1518" : "#f8f5f5"
    readonly property color panelColor: dark ? "#251e22" : "#ffffff"
    readonly property color textColor: dark ? "#f9edf0" : "#221c20"
    readonly property color mutedColor: dark ? "#c8b6bc" : "#61535a"
    readonly property color lineColor: dark ? "#57414a" : "#e3d7dc"
    readonly property color accent: dark ? "#f38aab" : "#a50e43"
    readonly property color buttonColor: dark ? "#9e1746" : "#a50e43"
    readonly property color tint: dark ? "#39222d" : "#f9e8ee"
    readonly property var devices: discovery.report.devices || []
    readonly property var findings: discovery.report.findings || []
    readonly property var disks: diskRows(devices)

    width: 1000
    height: 680
    minimumWidth: 560
    minimumHeight: 440
    title: qsTr("Debian Move")
    color: canvasColor
    visible: true
    onClosing: function(event) {
        if (setupPage.installing)
            event.accepted = false;
    }

    function formatBytes(bytes) {
        if (bytes >= 1099511627776)
            return qsTr("%1 TiB").arg(Number(bytes / 1099511627776).toLocaleString(Qt.locale(), "f", 1))
        if (bytes >= 1073741824)
            return qsTr("%1 GiB").arg(Number(bytes / 1073741824).toLocaleString(Qt.locale(), "f", 1))
        return qsTr("%1 MiB").arg(Number(bytes / 1048576).toLocaleString(Qt.locale(), "f", 1))
    }

    function diskRows(nodes) {
        return nodes.filter(device => device.kind === "disk");
    }

    function totalBytes() {
        const seen = new Set();
        let size = 0;
        for (const disk of disks) {
            if (!seen.has(disk.kernel_name)) {
                seen.add(disk.kernel_name);
                size += disk.size_bytes;
            }
        }
        return size;
    }

    function findingText(code) {
        switch (code) {
        case "uefi_not_verified": return qsTr("UEFI boot could not be verified.");
        case "no_disks_observed": return qsTr("No disk devices were observed.");
        case "non_gpt_disk": return qsTr("This drive uses an unsupported partition table.");
        case "bitlocker_signature": return qsTr("A BitLocker signature was reported.");
        case "complex_storage": return qsTr("A complex storage layout was reported.");
        case "ntfs_candidate": return qsTr("NTFS was detected. Windows and filesystem health still require verification.");
        default: return qsTr("Additional storage checks are required.");
        }
    }

    function partitionTableName(table) {
        if (table === "gpt")
            return qsTr("GPT partition table");
        if (table === "dos")
            return qsTr("MBR partition table");
        return qsTr("Partition table unknown");
    }

    function firmwareName(value) {
        if (value === "uefi")
            return qsTr("UEFI observed");
        if (value === "legacy_or_unavailable")
            return qsTr("UEFI information unavailable");
        return qsTr("Firmware unknown");
    }

    function beginDiscovery() {
        showDiscovery = true;
        body.contentItem.contentY = 0;
        discoveryTitle.forceActiveFocus(Qt.TabFocusReason);
        discovery.scan();
    }

    component Caption: Text {
        color: window.mutedColor
        font.pixelSize: 14
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
    }

    component SecondaryButton: ActionButton {
        foreground: window.textColor
        surface: window.panelColor
        outline: window.lineColor
        focusColor: window.accent
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 76
            color: window.panelColor
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: window.width < 720 ? 24 : 42
                anchors.rightMargin: anchors.leftMargin
                spacing: 12

                Rectangle {
                    Layout.preferredWidth: 32
                    Layout.preferredHeight: 32
                    color: window.buttonColor
                    radius: 8
                    Rectangle { x: 8; y: 8; width: 12; height: 12; radius: 3; color: "#ffffff" }
                    Rectangle { x: 13; y: 13; width: 12; height: 12; radius: 3; color: "#f4a8c0"; border.color: window.buttonColor }
                }
                Text {
                    text: qsTr("Debian Move")
                    color: window.textColor
                    font.pixelSize: 17
                    font.weight: Font.DemiBold
                }
                Item { Layout.fillWidth: true }
                SecondaryButton {
                    text: window.dark ? qsTr("Light appearance") : qsTr("Dark appearance")
                    onClicked: window.dark = !window.dark
                }
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: window.lineColor }
        }

        ScrollView {
            id: body
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            clip: true

            Item {
                implicitWidth: body.availableWidth
                implicitHeight: content.implicitHeight + 68
                ColumnLayout {
                    id: content
                    y: window.showDiscovery ? 34 : Math.max(34, (body.availableHeight - implicitHeight) / 2 - 12)
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: Math.min(body.availableWidth - (window.width < 720 ? 48 : 84), 980)
                    spacing: 20

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12
                        Caption {
                            Layout.fillWidth: true
                            text: qsTr("Unofficial development preview")
                            font.weight: Font.DemiBold
                        }
                        Caption {
                            visible: window.discovery.fixture
                            text: qsTr("Synthetic example")
                            color: window.accent
                            font.weight: Font.DemiBold
                        }
                    }

                    GridLayout {
                        visible: !window.showDiscovery && !window.showSetup
                        Layout.fillWidth: true
                        columns: window.width < 770 ? 1 : 2
                        columnSpacing: 36
                        rowSpacing: 20

                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            spacing: 15
                            Text {
                                Layout.fillWidth: true
                                text: qsTr("Welcome to\nDebian Move")
                                textFormat: Text.PlainText
                                wrapMode: Text.WordWrap
                                color: window.textColor
                                font.pixelSize: window.width < 770 ? 42 : 50
                                font.weight: Font.Bold
                                Accessible.role: Accessible.Heading
                            }
                            Caption {
                                Layout.fillWidth: true
                                text: qsTr("Install Debian without leaving your digital life behind.")
                                font.pixelSize: 19
                                color: window.textColor
                            }
                            Caption {
                                Layout.fillWidth: true
                                text: qsTr("Debian Move is designed to keep Windows and Debian available on the same computer and share your personal folders. In this preview, you can check your computer’s storage or try the live desktop.")
                                lineHeight: 1.25
                            }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredWidth: 345
                            Layout.preferredHeight: 236
                            color: window.tint
                            border.color: window.lineColor
                            radius: 16
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 20
                                spacing: 10
                                Caption {
                                    Layout.fillWidth: true
                                    text: qsTr("What Debian Move is designed to do")
                                    color: window.accent
                                    font.weight: Font.DemiBold
                                }
                                Repeater {
                                    model: [qsTr("Keep Windows available"), qsTr("Install Debian alongside Windows"), qsTr("Open the same personal files in both")]
                                    delegate: Rectangle {
                                        required property string modelData
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        color: window.panelColor
                                        border.color: window.lineColor
                                        radius: 8
                                        Caption {
                                            anchors.fill: parent
                                            anchors.leftMargin: 12
                                            anchors.rightMargin: 12
                                            verticalAlignment: Text.AlignVCenter
                                            text: parent.modelData
                                            color: window.textColor
                                        }
                                    }
                                }
                            }
                        }
                    }

                    ColumnLayout {
                        visible: window.showDiscovery && !window.showSetup
                        Layout.fillWidth: true
                        spacing: 16

                        Text {
                            id: discoveryTitle
                            Layout.fillWidth: true
                            text: qsTr("Computer discovery")
                            textFormat: Text.PlainText
                            wrapMode: Text.WordWrap
                            color: window.textColor
                            font.pixelSize: 38
                            font.weight: Font.Bold
                            Accessible.role: Accessible.Heading
                        }
                        Caption {
                            Layout.fillWidth: true
                            text: qsTr("This check reads storage and firmware information. Your drives stay unchanged.")
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: window.discovery.state === "scanning"
                            BusyIndicator { running: parent.visible; Layout.preferredWidth: 34; Layout.preferredHeight: 34 }
                            Caption { Layout.fillWidth: true; text: qsTr("Reading storage information…") }
                        }
                        Caption {
                            objectName: "scanError"
                            Layout.fillWidth: true
                            visible: window.discovery.state === "error"
                            text: qsTr("The storage inventory could not be read. Try scanning again or open the live desktop.")
                            color: window.accent
                        }
                        ColumnLayout {
                            visible: window.discovery.state === "complete"
                            Layout.fillWidth: true
                            spacing: 12
                            Caption {
                                objectName: "firmwareSummary"
                                Layout.fillWidth: true
                                text: window.firmwareName(window.discovery.report.firmware)
                                      + (window.disks.length ? qsTr("   •   %1 total disk capacity").arg(window.formatBytes(window.totalBytes())) : "")
                                color: window.textColor
                                font.weight: Font.DemiBold
                            }
                            Repeater {
                                model: window.disks
                                delegate: Rectangle {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    implicitHeight: drive.implicitHeight + 24
                                    color: window.panelColor
                                    border.color: window.lineColor
                                    radius: 9
                                    ColumnLayout {
                                        id: drive
                                        width: parent.width - 28
                                        x: 14
                                        y: 12
                                        spacing: 6
                                        Caption {
                                            Layout.fillWidth: true
                                            text: qsTr("%1   •   %2").arg(modelData.kernel_name).arg(window.formatBytes(modelData.size_bytes))
                                            color: window.textColor
                                            font.weight: Font.DemiBold
                                        }
                                        Caption {
                                            Layout.fillWidth: true
                                            text: window.partitionTableName(modelData.partition_table)
                                        }
                                        Repeater {
                                            model: modelData.children || []
                                            delegate: Caption {
                                                required property var modelData
                                                Layout.fillWidth: true
                                                text: qsTr("%1   •   %2   •   %3").arg(modelData.kernel_name)
                                                    .arg(modelData.filesystem ? modelData.filesystem.toUpperCase() : qsTr("Filesystem unknown"))
                                                    .arg(window.formatBytes(modelData.size_bytes))
                                            }
                                        }
                                    }
                                }
                            }
                            Repeater {
                                model: window.findings
                                delegate: Caption {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    color: window.accent
                                    text: (modelData.severity === "unsupported" ? qsTr("Unsupported") : qsTr("Attention required"))
                                          + " — " + (modelData.device ? modelData.device + " · " : "") + window.findingText(modelData.code)
                                }
                            }
                            Caption {
                                Layout.fillWidth: true
                                text: qsTr("Available space, Windows version, filesystem health and installation compatibility need further checks.")
                            }
                        }
                    }
                    SetupPage {
                        id: setupPage
                        Layout.fillWidth: true
                        visible: window.showSetup
                        setup: window.setup
                        theme: window
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 76
            color: window.panelColor
            Rectangle { width: parent.width; height: 1; color: window.lineColor }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: window.width < 720 ? 24 : 42
                anchors.rightMargin: anchors.leftMargin
                spacing: 10
                SecondaryButton {
                    visible: window.showDiscovery
                    enabled: !setupPage.installing
                    text: qsTr("Back")
                    onClicked: {
                        if (window.showSetup && setupPage.step > 0)
                            setupPage.step--;
                        else if (window.showSetup)
                            window.showSetup = false;
                        else
                            window.showDiscovery = false;
                        primary.forceActiveFocus(Qt.TabFocusReason);
                    }
                }
                Item { Layout.fillWidth: true }
                SecondaryButton {
                    objectName: "tryDebianButton"
                    text: qsTr("Try Debian")
                    enabled: !setupPage.installing
                    onClicked: Qt.quit()
                }
                SecondaryButton {
                    objectName: "planSetupButton"
                    visible: window.showDiscovery && !window.showSetup && window.discovery.state === "complete"
                    text: qsTr("Plan Debian setup")
                    onClicked: {
                        window.showSetup = true;
                        body.contentItem.contentY = 0;
                        setupPage.begin();
                    }
                }
                ActionButton {
                    id: primary
                    objectName: "primaryButton"
                    text: window.showSetup ? setupPage.actionText
                                          : window.showDiscovery ? qsTr("Scan again") : qsTr("Get started")
                    enabled: window.showSetup ? !setupPage.busy && !setupPage.installing && setupPage.installEnabled
                                             : !window.showDiscovery || window.discovery.state !== "scanning"
                    foreground: "#ffffff"
                    surface: window.buttonColor
                    outline: window.buttonColor
                    focusColor: window.dark ? "#fbb1c8" : "#241024"
                    onClicked: {
                        if (window.showSetup) {
                            if (setupPage.ready && setupPage.step === 3 && !window.setup.installationLab)
                                window.showSetup = false;
                            else
                                setupPage.advance();
                            body.contentItem.contentY = 0;
                        } else if (window.showDiscovery) {
                            window.discovery.scan();
                        } else {
                            window.beginDiscovery();
                        }
                    }
                    Component.onCompleted: forceActiveFocus(Qt.TabFocusReason)
                }
            }
        }
    }
}
