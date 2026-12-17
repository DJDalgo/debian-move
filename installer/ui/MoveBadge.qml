import QtQuick
import QtQuick.Layouts
Rectangle {
    id: badge
    required property var theme
    property alias text: label.text
    property string tone: "info"
    implicitHeight: 26
    implicitWidth: label.implicitWidth + 20
    radius: 8
    color: tone === "good" ? theme.goodTint : tone === "warn" ? theme.warmTint
           : tone === "accent" ? theme.tint : tone === "quiet" ? theme.canvasColor : theme.infoTint
    Text {
        id: label
        anchors.centerIn: parent
        color: badge.tone === "good" ? badge.theme.good : badge.tone === "warn" ? badge.theme.warm
               : badge.tone === "accent" ? badge.theme.accent : badge.tone === "quiet" ? badge.theme.mutedColor : badge.theme.info
        font.pixelSize: 12
        font.weight: Font.DemiBold
        textFormat: Text.PlainText
    }
}
