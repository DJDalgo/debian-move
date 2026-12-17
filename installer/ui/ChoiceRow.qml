import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

CheckBox {
    id: control
    required property var theme
    property string detail: ""
    property string symbol: ""
    property string tag: ""
    property string tone: "info"
    property bool radio: false
    property bool framed: false
    property bool dense: false
    property bool plain: false
    property bool markRight: false
    readonly property int inset: framed ? 13 : 7
    Layout.fillWidth: true
    implicitWidth: 180
    implicitHeight: Math.max(dense ? 36 : 46, labels.implicitHeight + 2*inset)
    padding: inset
    spacing: 10
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    opacity: enabled ? 1 : 0.62
    Accessible.name: text
    Accessible.description: detail
    indicator: null
    nextCheckState: function() { return radio || !checked ? Qt.Checked : Qt.Unchecked }
    contentItem: RowLayout {
        spacing: 11
        Rectangle {
            Layout.preferredHeight: 20
            Layout.preferredWidth: 20
            Layout.alignment: Qt.AlignVCenter
            visible: !control.markRight
            radius: control.radio ? 10 : 6
            color: control.checked ? control.theme.buttonColor : control.theme.panelColor
            border.width: control.checked ? 0 : 1.4
            border.color: control.hovered ? control.theme.accent : control.theme.mutedColor
            MoveIcon {
                visible: control.checked && !control.radio
                name: "check"
                anchors.centerIn: parent
                implicitWidth: 17
                ink: "white"
                weight: 2.8
            }
            Rectangle {
                visible: control.checked && control.radio
                anchors.centerIn: parent
                width: 8; height: 8; radius: 4; color: "white"
            }
        }
        MoveIcon {
            visible: control.symbol.length > 0
            name: control.symbol
            ink: control.checked ? control.theme.accent : control.theme.mutedColor
            implicitWidth: 21
        }
        ColumnLayout {
            id: labels
            spacing: 3
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            MoveText {
                theme: control.theme
                text: control.text
                strong: !control.plain
                color: theme.textColor
                size: control.dense ? 14 : 15
            }
            MoveText {
                visible: text.length > 0
                theme: control.theme
                text: control.detail
                size: 13
            }
        }
        MoveBadge {
            visible: control.tag.length > 0 && control.width > 370
            theme: control.theme
            text: control.tag
            tone: control.tone
        }
        Rectangle {
            visible: control.markRight
            Layout.preferredWidth: 40
            Layout.preferredHeight: 23
            radius: 12
            color: control.checked ? control.theme.buttonColor : control.theme.mutedColor
            Rectangle {
                x: control.checked ? 20 : 3
                y: 3; width: 17; height: 17; radius: 9
                color: "white"
                Behavior on x { NumberAnimation { duration: 110 } }
            }
        }
    }
    background: Rectangle {
        radius: 10
        color: control.framed && control.checked ? control.theme.tint
               : control.hovered ? control.theme.canvasColor : "transparent"
        border.width: control.visualFocus ? 2 : 1
        border.color: control.visualFocus ? control.theme.info
            : control.framed ? (control.checked ? control.theme.accent : control.theme.lineColor) : "transparent"
    }
}
