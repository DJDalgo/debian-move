import QtQuick
import QtQuick.Layouts
Rectangle {
    id: card
    required property var theme
    property int padding: width < 540 ? 14 : 20
    property int gap: 12
    default property alias elements: body.data
    Layout.fillWidth: true
    implicitHeight: body.implicitHeight + padding*2
    border.color: theme.lineColor
    radius: 15
    color: theme.panelColor
    ColumnLayout {
        id: body
        width: Math.max(0, card.width - 2*card.padding)
        x: card.padding
        y: card.padding
        spacing: card.gap
    }
}
