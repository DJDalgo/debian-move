import QtQuick
import QtQuick.Layouts
Text {
    required property var theme
    property bool strong: false
    property int size: 15
    font.pixelSize: size
    font.weight: strong ? Font.DemiBold : Font.Normal
    textFormat: Text.PlainText
    color: strong ? theme.textColor : theme.mutedColor
    wrapMode: Text.Wrap
    Layout.fillWidth: true
    lineHeight: 1.12
}
