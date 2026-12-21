import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var theme
    required property QtObject controller
    property string preview: ""
    property string result: ""
    Layout.fillWidth: true
    MoveButton {
        theme: panel.theme
        objectName: "diagnosticsButton"
        small: true; flatAction: true
        text: panel.preview ? qsTr("Hide diagnostics") : qsTr("Export diagnostics")
        onClicked: {
            panel.result = ""
            panel.preview = panel.preview ? "" : panel.controller.previewDiagnostics()
        }
    }
    MoveCard {
        theme: panel.theme
        visible: panel.preview.length > 0
        MoveText {
            theme: panel.theme
            text: qsTr("Review what will be saved. The ZIP contains only the checks below. No automatic upload.")
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: 180
            clip: true
            TextArea {
                readOnly: true
                selectByMouse: true
                text: panel.preview
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.WrapAnywhere
                color: panel.theme.textColor
                font.pixelSize: 13
            }
        }
        MoveButton {
            theme: panel.theme; small: true
            text: qsTr("Save ZIP and open folder")
            onClicked: panel.result = panel.controller.exportDiagnostics()
        }
        MoveText {
            theme: panel.theme
            visible: panel.result.length > 0
            text: panel.result + qsTr(" In a live session, copy the ZIP to another drive before restarting.")
        }
    }
}
