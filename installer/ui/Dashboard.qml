import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

MoveShell {
    id: win
    required property QtObject dashboard
    readonly property var state: dashboard.report
    readonly property int totalApps: state.apps.length
    readonly property int installed: state.apps.filter(a => a.state === "installed").length
    readonly property int remaining: totalApps - installed
    readonly property int failed: state.apps.filter(a => a.state === "failed").length
    readonly property int connected: state.shares.filter(s => s.state === "connected").length
    readonly property int copied: state.data.filter(s => ["imported","copied","preserved"].includes(s.state)).length
    readonly property bool waiting: state.data.some(s => ["waiting_for_windows","source_unavailable"].includes(s.state))
    readonly property bool copying: state.data.some(s => s.state === "copying")
    readonly property bool reconnect: state.sharing && !connected && !copying
        && !state.shares.some(s => s.state === "checking")
    readonly property bool issue: state.error || failed > 0 || state.shares.some(s => s.state === "blocked")
        || state.data.some(s => s.state === "copy_failed") || state.startup === "windows_first" || waiting
    readonly property real fraction: totalApps > 0 ? installed / totalApps : 1
    readonly property string headline: state.error ? qsTr("Setup history unavailable")
        : state.running ? qsTr("Setting up your apps") : issue ? qsTr("A few things to check")
        : remaining ? qsTr("Ready to download") : copying ? qsTr("Copying your data") : qsTr("Welcome to Debian")
    property int section: 0
    property int listPage: 0
    readonly property int perPage: 8
    readonly property var results: {
        const part = query.text.trim().toLowerCase()
        const filter = types.currentIndex
        return state.apps.filter(a => (!part || a.name.toLowerCase().includes(part)
            || a.detail.toLowerCase().includes(part)) && (filter === 0 || filter === 1 && a.state !== "installed"
            || filter === 2 && a.state === "installed" || filter === 3 && a.alternative))
    }
    readonly property int pages: Math.max(1, Math.ceil(results.length / perPage))
    readonly property int pageNumber: Math.min(listPage,pages-1)
    product: qsTr("AppBridge")
    subheading: qsTr("Debian Move")
    sections: [[qsTr("Overview"),"dashboard"], [qsTr("Apps"),"apps"], [qsTr("Windows files"),"folder"],
               [qsTr("App data"),"import"], [qsTr("Startup"),"display"]]
    navigate: true
    current: section
    contextLabel: qsTr("Debian Move   /   1.0")
    onSectionRequested: function(index) { section=index }
    onSectionChanged: pane.contentY = 0

    component Heading: MoveTitle {
        theme: win
        eyebrow: qsTr("AppBridge")
    }
    component Blurb: MoveText { theme: win }
    component Summary: AbstractButton {
        id: tile
        required property int target
        required property string detail
        required property string symbol
        required property color ink
        required property color tileColor
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: 140
        implicitHeight: content.implicitHeight + 36
        hoverEnabled: true
        padding: 18
        focusPolicy: Qt.StrongFocus
        Accessible.name: text + ". " + detail
        onClicked: win.section = target
        background: Rectangle {
            radius: 15
            color: win.panelColor
            border.color: tile.hovered || tile.visualFocus ? tile.ink : win.lineColor
            border.width: tile.visualFocus ? 2 : 1
        }
        contentItem: ColumnLayout {
            id: content
            spacing: 9
            RowLayout {
                Layout.fillWidth: true
                Rectangle {
                    implicitWidth: 38; implicitHeight: 38; radius: 11
                    color: tile.tileColor
                    MoveIcon { name: tile.symbol; anchors.centerIn: parent; ink: tile.ink }
                }
                Item { Layout.fillWidth: true }
                MoveIcon { name: "arrow"; ink: tile.hovered ? tile.ink : win.mutedColor; implicitWidth: 18 }
            }
            Blurb { strong: true; size: 17; text: tile.text }
            Blurb { size: 14; text: tile.detail }
        }
    }

    component Entry: ColumnLayout {
        id: entry
        required property var row
        property string action: ""
        property string detail: row.detail || ""
        property bool accessibleFolder: false
        Layout.fillWidth: true
        spacing: 7
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 4
                Blurb { strong: true; text: entry.row.name; size: 16 }
                Blurb { text: entry.detail; visible: text.length > 0; size: 14 }
            }
            MoveBadge {
                theme: win
                text: entry.row.status
                tone: ["installed","imported","copied","connected"].includes(entry.row.state) ? "good"
                      : ["failed","copy_failed","blocked","disconnected","source_unavailable"].includes(entry.row.state)
                      ? "warn" : entry.row.state === "no_data" ? "quiet" : "info"
            }
            MoveButton {
                theme: win; text: qsTr("Open"); small: true; symbol: "link"
                visible: entry.accessibleFolder && entry.width > 390
                onClicked: win.dashboard.openFolder(entry.action,entry.row.name)
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: win.lineColor }
    }

    Flickable {
        id: pane
        parent: win.workArea
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: body.implicitHeight + 2 * body.y
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {
            policy: pane.contentHeight > pane.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        }
        ColumnLayout {
            id: body
            x: (parent.width-width)/2
            y: Math.min(42, Math.max(19,(win.height-445)*.1))
            width: win.pageWidth
            spacing: 18
            Heading {
                labelName: "dashboardHeading"
                text: [win.headline, qsTr("Your apps"), qsTr("Windows files"), qsTr("Imported data"), qsTr("Startup menu")][win.section]
                subtitle: [
                    qsTr("Follow your setup progress and open your Windows files here."),
                    qsTr("See which apps AppBridge installed and which ones still need a download."),
                    qsTr("These folders show the original files on your Windows drive."),
                    qsTr("AppBridge makes one-time copies of supported data. Existing profiles are kept."),
                    qsTr("Choose an operating system when you turn on your computer.")
                ][win.section]
            }
            MoveNote {
                visible: !!win.state.error
                theme: win
                warning: true
                text: qsTr("Sign in with the account created during setup to view its private migration report.")
            }
            MoveNote {
                theme: win
                visible: win.dashboard.notice.length > 0
                text: win.dashboard.notice
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: win.section === 0 && !win.state.error
                spacing: 17
                MoveCard {
                    theme: win
                    color: win.dark ? "#282944" : "#eeefff"
                    border.color: win.dark ? "#414460" : "#dfe2fb"
                    padding: win.compact ? 20 : 26
                    RowLayout {
                        spacing: win.compact ? 15 : 26
                        Item {
                            Layout.preferredHeight: win.compact ? 94 : 120
                            Layout.preferredWidth: Layout.preferredHeight
                            Canvas {
                                anchors.fill: parent
                                property real amount: win.fraction
                                property color ink: win.fraction >= 1 ? win.good : win.accent
                                property color base: win.dark ? "#454660" : "#d9ddfa"
                                onAmountChanged: requestPaint()
                                onInkChanged: requestPaint()
                                onBaseChanged: requestPaint()
                                onPaint: {
                                    const c = getContext("2d")
                                    c.reset()
                                    c.clearRect(0,0,width,height)
                                    c.lineWidth = 9
                                    c.lineCap = "round"
                                    c.beginPath()
                                    c.arc(width/2,height/2,width/2-6,0,Math.PI*2)
                                    c.strokeStyle = base
                                    c.stroke()
                                    if (amount <= 0) return
                                    c.beginPath()
                                    c.arc(width/2,height/2,width/2-6,-Math.PI/2,Math.PI*2*amount-Math.PI/2)
                                    c.strokeStyle = ink
                                    c.stroke()
                                }
                            }
                            Text {
                                anchors.centerIn: parent
                                font.bold: true
                                color: win.textColor
                                font.pixelSize: win.compact ? 21 : 26
                                text: win.totalApps ? Math.floor(win.fraction*100) + "%" : "—"
                            }
                        }
                        ColumnLayout {
                            spacing: 6
                            Blurb {
                                objectName: "appProgress"
                                text: win.totalApps ? qsTr("%1 of %2 apps installed").arg(win.installed).arg(win.totalApps)
                                                   : qsTr("No apps selected")
                                strong: true; size: win.compact ? 19 : 23
                            }
                            Blurb {
                                text: win.remaining ? win.state.running ? qsTr("You can close this window. Downloads will continue in the background.")
                                      : qsTr("Connect to the internet. AppBridge retries pending downloads automatically.")
                                      : win.totalApps ? qsTr("Open your apps from the GNOME overview. Some apps need you to sign in again.")
                                                     : qsTr("You can add more apps from Software in Debian.")
                            }
                        }
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: win.pageWidth < 575 ? 1 : 3
                    columnSpacing: 14
                    rowSpacing: 12
                    Summary {
                        objectName: "appsTile"
                        target: 1; text: qsTr("Apps"); symbol: "apps"; ink: win.accent; tileColor: win.tint
                        detail: win.failed ? qsTr("%1 need attention").arg(win.failed)
                              : win.remaining ? qsTr("%1 pending").arg(win.remaining) : qsTr("View app history")
                    }
                    Summary {
                        objectName: "foldersTile"
                        target: 2; text: qsTr("Windows files"); symbol: "folder"; ink: win.info; tileColor: win.infoTint
                        detail: !win.state.sharing ? qsTr("None selected")
                            : !win.state.shares.length ? qsTr("Checking connection")
                            : qsTr("%1 of %2 connected").arg(win.connected).arg(win.state.shares.length)
                    }
                    Summary {
                        objectName: "dataTile"
                        target: 3; text: qsTr("App data"); symbol: "import"; ink: win.good; tileColor: win.goodTint
                        detail: win.waiting ? qsTr("Waiting for Windows") : win.copying ? qsTr("Copy in progress")
                            : win.state.data.length ? qsTr("%1 saved collections").arg(win.copied) : qsTr("No imports")
                    }
                }
                MoveNote {
                    theme: win
                    visible: win.state.startup === "windows_first" || !!win.state.basic
                    warning: true
                    text: win.state.startup === "windows_first"
                        ? qsTr("Windows is first in the boot order. Open Startup to restore the menu.")
                        : qsTr("Basic graphics is active. Open Startup for help restoring accelerated graphics.")
                }
                MoveNote {
                    theme: win; warning: win.waiting || win.reconnect
                    text: warning ? qsTr("Start Windows to finish any drive checks, then shut it down fully and start Debian. AppBridge will check again.")
                        : qsTr("You can reopen this window any time. Press the Super key and search for AppBridge.")
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: win.section === 1 && !win.state.error
                spacing: 15
                MoveNote {
                    theme: win; visible: win.remaining > 0
                    warning: win.failed > 0
                    text: win.state.running ? qsTr("AppBridge is running. Please keep this computer online.")
                        : qsTr("Downloads retry every 10 minutes. Check your internet connection and available disk space, or try again now.")
                }
                MoveCard {
                    theme: win
                    RowLayout {
                        TextField {
                            id: query
                            objectName: "dashboardSearch"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 100
                            implicitHeight: 40
                            placeholderText: qsTr("Find an app")
                            Accessible.name: placeholderText
                            leftPadding: 38
                            onTextChanged: win.listPage = 0
                            MoveIcon { name: "search"; ink: win.mutedColor; x: 11; anchors.verticalCenter: parent.verticalCenter; implicitWidth: 18 }
                            background: Rectangle {
                                radius: 9; color: win.canvasColor
                                border.color: query.visualFocus ? win.info : win.lineColor
                            }
                        }
                        ComboBox {
                            id: types
                            objectName: "dashboardFilter"
                            Accessible.name: qsTr("Filter app results")
                            model: [qsTr("All apps"),qsTr("Pending"),qsTr("Installed"),qsTr("Alternatives")]
                            Layout.preferredWidth: 150
                            implicitHeight: 40
                            onCurrentIndexChanged: win.listPage = 0
                        }
                    }
                    Blurb {
                        visible: !win.results.length
                        text: win.totalApps ? qsTr("No apps match this filter.") : qsTr("You didn’t select any apps in setup.")
                    }
                    Repeater {
                        model: win.results.slice(win.pageNumber*win.perPage,(win.pageNumber+1)*win.perPage)
                        Entry { required property var modelData; row: modelData }
                    }
                    RowLayout {
                        visible: win.pages > 1
                        MoveButton {
                            theme: win; text: qsTr("Previous"); small: true; enabled: win.pageNumber > 0
                            onClicked: { win.listPage = win.pageNumber-1; pane.contentY = 0 }
                        }
                        Blurb {
                            horizontalAlignment: Text.AlignHCenter
                            text: qsTr("%1 of %2").arg(win.pageNumber+1).arg(win.pages)
                        }
                        MoveButton {
                            theme: win; text: qsTr("Next"); small: true; enabled: win.pageNumber+1 < win.pages
                            onClicked: { win.listPage = win.pageNumber+1; pane.contentY = 0 }
                        }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: win.section === 2 && !win.state.error
                spacing: 15
                MoveNote {
                    theme: win
                    visible: win.state.sharing && win.connected > 0
                    symbol: "safe"
                    text: win.state.writable ? qsTr("Read and write is on. Editing or deleting a file in Debian also changes it in Windows.")
                                             : qsTr("Read-only access is on. Edit these files in Windows or save a separate copy in Debian.")
                }
                MoveCard {
                    theme: win
                    Blurb {
                        strong: true
                        text: win.state.sharing ? qsTr("Home → Windows Files") : qsTr("No Windows folders selected")
                        size: 18
                    }
                    Blurb {
                        visible: win.state.sharing && !win.state.shares.length
                        text: qsTr("No connection status is available yet. You can try connecting again below.")
                    }
                    Repeater {
                        model: win.state.shares
                        Entry {
                            required property var modelData
                            row: modelData
                            action: "files"
                            accessibleFolder: row.state === "connected"
                            detail: row.detail || (row.mapped ? qsTr("Also linked to your Debian home folder") : "")
                        }
                    }
                }
                MoveNote {
                    theme: win; warning: true
                    visible: win.state.sharing && (win.reconnect || win.connected !== win.state.shares.length)
                    text: win.copying ? qsTr("Folders will reconnect after your first data import finishes.")
                         : qsTr("If Windows left a drive locked, save your work in Windows, turn off Fast Startup and shut it down fully. Then start Debian again.")
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: win.section === 3 && !win.state.error
                spacing: 15
                MoveNote {
                    theme: win
                    visible: win.waiting || win.copying
                    warning: win.waiting
                    text: win.copying ? qsTr("Your import is running. Keep this computer on until it finishes.")
                         : qsTr("Finish any drive checks in Windows and shut it down fully. AppBridge will check again on the next Debian startup.")
                }
                MoveCard {
                    theme: win
                    Blurb {
                        strong: true; size: 18
                        text: win.state.data.length ? qsTr("Home → Windows AppBridge") : qsTr("No supported app data was selected")
                    }
                    Repeater {
                        model: win.state.data
                        Entry {
                            required property var modelData
                            row: modelData
                            action: "data"
                            accessibleFolder: ["copied", "imported", "preserved"].includes(row.state)
                            detail: row.detail ? row.detail
                                : row.state === "copied" ? qsTr("Open this copy or use the app’s import option.")
                                : row.state === "preserved" ? qsTr("An earlier copy was already here.")
                                : row.state === "no_data" ? qsTr("No supported files were found in the default Windows location.")
                                : row.state === "copy_failed" ? qsTr("Check free space and the original files in Windows.")
                                : row.state === "imported" ? qsTr("Connected to the app’s Debian profile.") : ""
                        }
                    }
                }
                MoveNote {
                    theme: win; symbol: "safe"
                    text: qsTr("Sign in to each app again. Passwords, cookies and login tokens aren’t imported.")
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: win.section === 4 && !win.state.error
                spacing: 15
                MoveCard {
                    theme: win
                    RowLayout {
                        MoveIcon { name: "display"; ink: win.info }
                        Blurb { strong: true; size: 18; text: qsTr("Dual boot") }
                        MoveBadge {
                            theme: win
                            text: win.state.startup === "ready" ? qsTr("Menu first")
                                  : win.state.startup === "windows_first" ? qsTr("Windows first") : qsTr("Not verified")
                            tone: win.state.startup === "ready" ? "good" : "warn"
                        }
                    }
                    Blurb {
                        text: win.state.startup === "ready"
                              ? qsTr("Debian’s menu is first in the startup order. Use the arrow keys to select Debian or Windows, then press Enter.")
                              : win.state.startup === "windows_first"
                              ? qsTr("Windows is ahead of Debian. Restoring the menu puts the verified Debian entry first and keeps the remaining entries in order.")
                              : qsTr("AppBridge couldn’t verify the startup order. To switch systems, use your computer’s one-time boot menu and choose Debian or Windows Boot Manager.")
                    }
                    MoveButton {
                        objectName: "restoreStartup"
                        theme: win; text: qsTr("Restore startup menu"); symbol: "sync"
                        visible: win.state.startup === "windows_first"
                        enabled: !win.dashboard.busy
                        onClicked: win.dashboard.request("startup")
                    }
                }
                MoveCard {
                    theme: win
                    Blurb { strong: true; size: 18; text: qsTr("Graphics at startup") }
                    Blurb {
                        text: win.state.basic
                            ? qsTr("Basic graphics is active. It can reduce animation smoothness and disable some gestures. Try the normal graphics option at startup after installing Debian updates.")
                            : qsTr("If your display freezes during startup, choose the basic graphics option in the Debian boot menu. It starts Debian with nomodeset.")
                    }
                    Blurb {
                        text: qsTr("To try this once, highlight Debian and press E. Add nomodeset at the end of the line starting with linux, then press Ctrl+X.")
                    }
                }
            }
        }
    }

    RowLayout {
        parent: win.footerArea
        anchors.fill: parent
        MoveButton {
            theme: win; symbol: "back"; flatAction: true; text: qsTr("Overview"); small: win.compact
            visible: win.section !== 0
            onClicked: win.section=0
        }
        Item { Layout.fillWidth: true }
        MoveButton {
            theme: win; text: qsTr("Close"); small: win.compact
            onClicked: win.close()
        }
        MoveButton {
            objectName: "retryApps"
            theme: win; highlightedAction: true; text: qsTr("Retry downloads"); symbol: "sync"
            small: win.compact
            visible: win.section === 1 && win.remaining > 0 && !win.state.running
            enabled: !win.dashboard.busy
            onClicked: win.dashboard.request("apps")
        }
        MoveButton {
            objectName: "retryFolders"
            theme: win; highlightedAction: true; text: qsTr("Reconnect"); symbol: "sync"
            small: win.compact
            visible: win.section === 2 && win.reconnect
            enabled: !win.dashboard.busy
            onClicked: win.dashboard.request("files")
        }
        MoveButton {
            objectName: "openDashboardFiles"
            theme: win; highlightedAction: true; text: qsTr("Open files"); symbol: "folder"
            small: win.compact
            visible: (win.section === 2 && win.connected > 0) || (win.section === 3 && win.copied > 0)
            onClicked: win.dashboard.openFolder(win.section === 2 ? "files" : "data","")
        }
    }
}
