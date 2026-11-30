import QtQuick
import QtQuick.Controls.Basic as Controls

Controls.Button {
    id: button
    required property color foreground
    required property color surface
    required property color outline
    required property color focusColor

    implicitHeight: 44
    implicitWidth: Math.max(108, label.implicitWidth + 32)
    horizontalPadding: 16
    focusPolicy: Qt.StrongFocus
    opacity: enabled ? 1 : 0.6

    contentItem: Text {
        id: label
        text: button.text
        textFormat: Text.PlainText
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: 14
        font.weight: Font.DemiBold
        color: button.foreground
    }

    background: Rectangle {
        radius: 8
        color: button.down ? Qt.darker(button.surface, 1.15)
                           : button.hovered ? Qt.darker(button.surface, 1.06)
                                            : button.surface
        border.color: button.visualFocus ? button.focusColor : button.outline
        border.width: button.visualFocus ? 2 : 1
    }
}
