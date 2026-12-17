import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Dialog {
    id: picker
    required property QtObject setup
    required property var theme
    required property int profileIndex
    property var path: []
    property string notice: ""
    readonly property bool busy: setup.folderState === "scanning"
    readonly property string drive: setup.drives[driveChoice.currentIndex]?.letter || ""
    readonly property string displayedPath: drive + "\\" + path.join("\\")
    readonly property bool selectable: path.length > 0 && pathEntry.text === displayedPath
        && (path[0].toLowerCase() !== "users" || path.length > 2)
    signal pick(string drive, var path)

    title: qsTr("Browse Windows folders")
    objectName: "windowsFolderPicker"
    anchors.centerIn: parent
    width: Math.min(parent.width - 32, 620)
    height: Math.min(parent.height - 24, 550)
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    palette.window: theme.panelColor
    palette.windowText: theme.textColor
    palette.text: theme.textColor
    palette.base: theme.panelColor
    palette.button: theme.panelColor
    palette.buttonText: theme.textColor
    palette.highlight: theme.accent

    function navigate(components) {
        notice = "";
        path = components;
        pathEntry.text = displayedPath;
        if (drive)
            setup.browse(drive, path, profileIndex);
    }

    function openPath() {
        let entered = pathEntry.text.replace(/\//g, "\\");
        if (entered.length >= 2 && entered[1] === ":") {
            if (entered.substring(0, 2).toUpperCase() !== drive || (entered.length > 2 && entered[2] !== "\\")) {
                notice = qsTr("Choose that drive from the list first.");
                return;
            }
            entered = entered.substring(2);
        }
        const parts = entered.replace(/^\\|\\$/g, "").split("\\").filter(part => part.length);
        navigate(parts);
    }

    onOpened: {
        if (driveChoice.currentIndex < 0 && setup.drives.length)
            driveChoice.currentIndex = 0;
        if (!busy)
            navigate([]);
        driveChoice.forceActiveFocus(Qt.TabFocusReason);
    }

    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            ComboBox {
                id: driveChoice
                objectName: "folderDriveChoice"
                model: picker.setup.drives
                textRole: "letter"
                enabled: !picker.busy
                Accessible.name: qsTr("Windows drive")
                onActivated: picker.navigate([])
            }
            TextField {
                id: pathEntry
                objectName: "folderPathEntry"
                Layout.fillWidth: true
                placeholderText: qsTr("Windows folder path")
                enabled: !picker.busy
                Accessible.name: placeholderText
                onAccepted: picker.openPath()
            }
            Button {
                text: qsTr("Open")
                enabled: !picker.busy && picker.drive !== ""
                onClicked: picker.openPath()
            }
        }
        Button {
            text: qsTr("Up one folder")
            enabled: !picker.busy && picker.path.length > 0
            onClicked: picker.navigate(picker.path.slice(0, -1))
        }
        Label {
            Layout.fillWidth: true
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            visible: text !== ""
            text: picker.notice || (picker.busy ? qsTr("Opening folder…")
                : picker.setup.folderState === "error" ? qsTr("This folder is unavailable or protected. Open another folder.")
                : !picker.setup.folderNames.length ? qsTr("No subfolders available here.") : "")
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ListView {
                model: picker.setup.folderState === "complete" ? picker.setup.folderNames : []
                delegate: ItemDelegate {
                    id: item
                    required property string modelData
                    objectName: "folderBrowse" + modelData
                    width: ListView.view.width
                    text: modelData
                    contentItem: Label {
                        text: item.text
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        verticalAlignment: Text.AlignVCenter
                    }
                    onClicked: picker.navigate([...picker.path, modelData])
                }
            }
        }
    }

    footer: DialogButtonBox {
        Button {
            text: qsTr("Cancel")
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            enabled: !picker.busy
        }
        Button {
            objectName: "includeWindowsFolder"
            text: qsTr("Add this folder")
            enabled: picker.selectable && picker.notice === "" && picker.setup.folderState === "complete"
            onClicked: picker.pick(picker.drive, picker.path)
        }
    }
}
