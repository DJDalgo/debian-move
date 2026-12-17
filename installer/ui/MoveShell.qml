import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ApplicationWindow {
    id: shell
    property bool dark: Qt.styleHints.colorScheme === Qt.ColorScheme.Dark
    property string product: "Debian Move"
    property string subheading: qsTr("Setup assistant")
    property var sections: []
    property int current: 0
    property bool navigate: false
    property bool locked: false
    property string contextLabel: ""
    signal sectionRequested(int index)

    readonly property alias workArea: work
    readonly property alias footerArea: foot
    readonly property color canvasColor: dark ? "#161925" : "#f5f6fa"
    readonly property color panelColor: dark ? "#212538" : "#ffffff"
    readonly property color textColor: dark ? "#f7f7ff" : "#1a1e35"
    readonly property color mutedColor: dark ? "#b9c1d9" : "#565f78"
    readonly property color lineColor: dark ? "#414760" : "#dce0eb"
    readonly property color accent: dark ? "#ff91b3" : "#ae144b"
    readonly property color buttonColor: dark ? "#b82254" : "#b7124e"
    readonly property color tint: dark ? "#43233c" : "#fce9f1"
    readonly property color good: dark ? "#72e0c3" : "#08715e"
    readonly property color goodTint: dark ? "#143c3c" : "#dff6ed"
    readonly property color warm: dark ? "#ffd28c" : "#88440b"
    readonly property color warmTint: dark ? "#48341f" : "#fff0d9"
    readonly property color info: dark ? "#b8c2ff" : "#4153a3"
    readonly property color infoTint: dark ? "#2d3556" : "#e9edff"
    readonly property bool compact: width < 870
    readonly property real gutter: width < 800 ? 18 : (width < 1080 ? 30 : 44)
    readonly property real sideWidth: compact ? 68 : Math.min(256, Math.round(width * 0.225))
    readonly property real pageWidth: Math.min(960, work.width - 2 * gutter)
    palette.window: canvasColor
    palette.windowText: textColor
    palette.text: textColor
    palette.buttonText: textColor
    palette.button: panelColor
    palette.base: panelColor
    palette.highlight: buttonColor
    palette.highlightedText: "white"
    palette.placeholderText: mutedColor
    palette.light: lineColor
    palette.mid: lineColor
    palette.dark: mutedColor
    color: canvasColor
    title: product
    width: Math.min(1150, Screen.desktopAvailableWidth || 1150)
    height: Math.min(790, Screen.desktopAvailableHeight || 790)
    minimumHeight: 420
    minimumWidth: 560
    visible: true

    Rectangle {
        id: rail
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
        width: shell.sideWidth
        color: "#1c2039"
        clip: true
        // Layered arcs are deliberately quiet behind the product controls.
        Item {
            anchors { bottom: parent.bottom; left: parent.left }
            width: parent.width
            height: Math.min(240, parent.height * .32)
            clip: true
            visible: !shell.compact
            Repeater {
                model: 4
                Rectangle {
                    required property int index
                    width: 302 + index*57
                    height: width
                    radius: width/2
                    border.color: "#383953"
                    border.width: 1
                    color: "transparent"
                    x: -width/2 - 12
                    y: parent.height + 144 - height/2
                }
            }
        }
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: shell.compact ? 9 : 15
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: shell.height < 550 ? 0 : 13
                Layout.leftMargin: shell.compact ? 7 : 6
                spacing: 11
                MoveIcon { name: "brand"; implicitWidth: 35 }
                ColumnLayout {
                    visible: !shell.compact
                    Layout.fillWidth: true
                    spacing: 1
                    Text {
                        text: shell.product
                        color: "white"
                        font.pixelSize: shell.width < 950 ? 17 : 19
                        font.weight: Font.Bold
                    }
                    Text { text: shell.subheading; color: "#b1bad6"; font.pixelSize: 13 }
                }
            }
            Item { Layout.preferredHeight: Math.min(58, Math.max(12, (shell.height - 460) / 4)) }
            Repeater {
                model: shell.sections
                AbstractButton {
                    id: nav
                    required property int index
                    required property var modelData
                    readonly property bool here: index === shell.current
                    readonly property bool visited: !shell.navigate && index < shell.current
                    Layout.fillWidth: true
                    Layout.preferredHeight: shell.height < 550 ? 38 : 49
                    Layout.bottomMargin: shell.height < 550 ? 3 : 7
                    text: modelData[0]
                    Accessible.name: text
                    enabled: !shell.locked && (shell.navigate || visited)
                    focusPolicy: Qt.StrongFocus
                    hoverEnabled: true
                    onClicked: shell.sectionRequested(index)
                    ToolTip.visible: hovered && shell.compact
                    ToolTip.text: text
                    background: Rectangle {
                        radius: 11
                        color: nav.here ? "#383953" : nav.hovered && nav.enabled ? "#2c304b" : "transparent"
                        border.color: nav.visualFocus ? "#ff91b3" : "transparent"
                        border.width: 2
                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: nav.here
                            width: 3
                            height: 22
                            color: "#ff7fa1"
                            radius: 1.5
                        }
                    }
                    contentItem: RowLayout {
                        spacing: 12
                        MoveIcon {
                            Layout.leftMargin: shell.compact ? 14 : 13
                            implicitWidth: 21
                            name: nav.visited && !shell.compact ? "done" : nav.modelData[1]
                            ink: nav.here ? "#ff92ae" : nav.visited ? "#6fdbbf" : "#b0b7d1"
                        }
                        Text {
                            visible: !shell.compact
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            text: nav.text
                            color: nav.here ? "white" : "#c1c8df"
                            font.pixelSize: 15
                            font.weight: nav.here ? Font.DemiBold : Font.Normal
                        }
                    }
                }
            }
            Item { Layout.fillHeight: true }
            Text {
                visible: !shell.compact && shell.contextLabel && shell.height >= 585
                text: shell.contextLabel
                color: "#c5cbe1"
                font.pixelSize: 12
                Layout.leftMargin: 13
                Layout.bottomMargin: 8
                Layout.fillWidth: true
                wrapMode: Text.Wrap
            }
            AbstractButton {
                id: appearance
                text: shell.dark ? qsTr("Light mode") : qsTr("Dark mode")
                Accessible.name: text
                hoverEnabled: true
                Layout.fillWidth: true
                Layout.preferredHeight: 39
                focusPolicy: Qt.StrongFocus
                onClicked: shell.dark = !shell.dark
                background: Rectangle {
                    radius: 9
                    color: appearance.hovered ? "#383953" : "transparent"
                    border.color: appearance.visualFocus ? "#ff91b3" : "transparent"
                }
                contentItem: RowLayout {
                    spacing: 12
                    MoveIcon {
                        Layout.leftMargin: 14
                        name: shell.dark ? "sun" : "moon"
                        ink: "#cbd2e9"
                        implicitWidth: 19
                    }
                    Text { visible: !shell.compact; Layout.fillWidth: true; color: "#d8dff7"; font.pixelSize: 14; text: appearance.text }
                }
            }
        }
    }

    Item {
        id: work
        anchors { top: parent.top; left: rail.right; right: parent.right; bottom: footer.top }
        clip: true
    }
    Rectangle {
        id: footer
        anchors { left: rail.right; right: parent.right; bottom: parent.bottom }
        color: shell.panelColor
        height: shell.height < 570 ? 62 : 79
        Rectangle { width: parent.width; height: 1; color: shell.lineColor }
        Item {
            id: foot
            anchors.centerIn: parent
            width: shell.pageWidth
            height: parent.height
        }
    }
}
