import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Dialog {
    id: picker
    required property QtObject setup
    required property var theme
    property string windowsApp: ""
    property var choices: []
    readonly property var guide: windowsApp ? setup.appGuide(windowsApp) : ({message: "", url: ""})
    signal chosen(string windowsApp, var replacement)
    objectName: "libraryPicker"
    parent: Overlay.overlay
    anchors.centerIn: parent
    implicitWidth: 720
    implicitHeight: 650
    width: Math.min(720, parent.width-28)
    height: Math.min(650, parent.height-24)
    padding: width < 550 ? 14 : 22
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { radius: 16; color: picker.theme.panelColor; border.color: picker.theme.lineColor }
    function chooseFor(name) {
        windowsApp = name
        search.clear()
        choices = []
        open()
        search.forceActiveFocus(Qt.TabFocusReason)
    }
    Timer {
        id: delay
        interval: 110
        onTriggered: picker.choices = picker.setup.searchApps(search.text)
    }
    contentItem: ColumnLayout {
        spacing: 11
        RowLayout {
            MoveText {
                theme: picker.theme
                text: qsTr("Choose an alternative for %1").arg(picker.windowsApp)
                size: 19; strong: true
                maximumLineCount: 2; elide: Text.ElideRight
            }
            MoveButton { theme: picker.theme; text: qsTr("Cancel"); small: true; onClicked: picker.close() }
        }
        RowLayout {
            Layout.fillWidth: true
            MoveText {
                theme: picker.theme
                text: picker.guide.message || qsTr("Search the offline library. Choosing an app adds it to your plan without transferring settings.")
                size: 14
            }
            MoveButton {
                theme: picker.theme
                objectName: "vendorGuide"
                visible: !!picker.guide.url
                text: qsTr("Official guide")
                symbol: "link"
                small: true
                onClicked: Qt.openUrlExternally(picker.guide.url)
            }
        }
        TextField {
            id: search
            objectName: "librarySearch"
            Layout.fillWidth: true
            implicitHeight: 40
            placeholderText: qsTr("Search by app name or package ID")
            Accessible.name: placeholderText
            leftPadding: 12
            onTextChanged: {
                picker.choices = []
                delay.restart()
            }
            background: Rectangle { radius: 9; color: picker.theme.canvasColor; border.color: search.activeFocus ? picker.theme.info : picker.theme.lineColor }
        }
        MoveText {
            theme: picker.theme
            text: search.text.trim().length === 0 ? (picker.guide.message
                  ? qsTr("Or choose another app. Settings won’t transfer to a replacement.")
                  : qsTr("Try a name like GIMP, LibreOffice or Krita."))
                : picker.choices.length === 0 && !delay.running ? qsTr("No matches. Try another name.")
                : picker.choices.length >= 60 ? qsTr("Showing 60 apps. Type more to narrow the results.") : ""
            visible: text.length > 0
            size: 14
        }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: picker.choices
            spacing: 3
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { }
            delegate: AbstractButton {
                id: choice
                required property var modelData
                objectName: "libraryChoice" + modelData.package
                width: ListView.view.width - 14
                implicitHeight: row.implicitHeight + 20
                padding: 10
                hoverEnabled: true
                Accessible.name: qsTr("Choose %1").arg(modelData.name)
                background: Rectangle {
                    color: choice.hovered ? picker.theme.infoTint : picker.theme.canvasColor
                    border.color: choice.visualFocus ? picker.theme.info : "transparent"
                    radius: 8
                }
                contentItem: RowLayout {
                    id: row
                    ColumnLayout {
                        spacing: 3
                        MoveText { theme: picker.theme; text: choice.modelData.name; strong: true }
                        MoveText { theme: picker.theme; text: choice.modelData.package.replace(/^flatpak:/,""); size: 13 }
                    }
                    MoveBadge { theme: picker.theme; text: choice.modelData.package.startsWith("flatpak:") ? qsTr("Flathub") : qsTr("Debian") }
                    MoveIcon { name: "plus"; ink: picker.theme.accent }
                }
                onClicked: {
                    picker.chosen(picker.windowsApp, modelData)
                    picker.close()
                }
            }
        }
        MoveText {
            theme: picker.theme; size: 13
            text: qsTr("Explore online in your browser. We don’t upload your app list.")
        }
        RowLayout {
            spacing: 6
            Repeater {
                model: [["WinuxDB","winux"], ["Linux Basecamp","basecamp"], ["AlternativeTo","alternativeto"]]
                MoveButton {
                    required property var modelData
                    theme: picker.theme
                    text: modelData[0]; symbol: picker.width > 570 ? "link" : ""; small: true
                    onClicked: Qt.openUrlExternally(picker.setup.referenceUrl(modelData[1], picker.windowsApp))
                }
            }
        }
    }
}
