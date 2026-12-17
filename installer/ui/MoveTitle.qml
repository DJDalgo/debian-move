import QtQuick
import QtQuick.Layouts
ColumnLayout {
    id: root
    required property var theme
    property string eyebrow: ""
    property alias text: heading.text
    property alias subtitle: description.text
    property alias labelName: heading.objectName
    Layout.fillWidth: true
    spacing: 6
    MoveText {
        theme: root.theme
        text: root.eyebrow.toUpperCase()
        visible: text.length > 0
        size: 12
        font.letterSpacing: 1.6
        font.weight: Font.Bold
        color: theme.accent
    }
    MoveText {
        id: heading
        theme: root.theme
        strong: true
        size: root.theme.compact ? 25 : 31
        font.weight: Font.Bold
        font.letterSpacing: -0.5
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }
    MoveText {
        id: description
        theme: root.theme
        visible: text.length > 0
    }
}
