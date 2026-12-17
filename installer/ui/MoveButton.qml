import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Button {
    id: control
    required property var theme
    property string symbol: ""
    property bool highlightedAction: false
    property bool flatAction: false
    property color ink: highlightedAction ? "white" : theme.textColor
    property bool small: false
    implicitHeight: small ? 36 : 44
    implicitWidth: content.implicitWidth + (small ? 24 : 34)
    focusPolicy: Qt.StrongFocus
    hoverEnabled: true
    opacity: enabled ? 1 : .52
    contentItem: Item {
        Row {
            id: content
            anchors.centerIn: parent
            spacing: 8
            MoveIcon {
                visible: control.symbol.length > 0
                name: control.symbol
                implicitWidth: control.small ? 16 : 19
                ink: control.ink
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: control.text
                textFormat: Text.PlainText
                font.pixelSize: control.small ? 13 : 15
                font.weight: Font.DemiBold
                color: control.ink
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
    background: Rectangle {
        radius: 10
        color: control.highlightedAction ? Qt.darker(control.theme.buttonColor, control.down ? 1.23 : control.hovered ? 1.11 : 1)
               : control.down ? control.theme.lineColor : control.hovered ? control.theme.infoTint
               : control.flatAction ? "transparent" : control.theme.panelColor
        border.color: control.visualFocus ? (control.highlightedAction ? "#ffacbf" : control.theme.info)
                    : control.highlightedAction || control.flatAction ? "transparent" : control.theme.lineColor
        border.width: control.visualFocus ? 3 : 1
        Behavior on color { ColorAnimation { duration: 95 } }
    }
}
