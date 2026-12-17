import QtQuick
import QtQuick.Layouts
Rectangle {
    id: note
    required property var theme
    property bool warning: false
    property bool positive: false
    property alias text: copy.text
    property string symbol: warning ? "warning" : positive ? "done" : "info"
    Layout.fillWidth: true
    implicitHeight: Math.max(20, copy.implicitHeight)+24
    color: warning ? theme.warmTint : positive ? theme.goodTint : theme.infoTint
    radius: 11
    MoveIcon { x: 14; y: 12; name: note.symbol; ink: copy.color; implicitWidth: 20 }
    Text {
        id: copy
        width: Math.max(0, parent.width - 58)
        x: 44
        anchors.verticalCenter: parent.verticalCenter
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        lineHeight: 1.12
        font.pixelSize: 14
        color: note.warning ? note.theme.warm : note.positive ? note.theme.good : note.theme.info
    }
}
