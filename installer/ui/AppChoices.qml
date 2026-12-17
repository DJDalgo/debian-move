import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: view
    required property QtObject setup
    required property var theme
    required property var profile
    property int page: 0
    function focusOptions() {
        if (library.visible && library.enabled) library.forceActiveFocus(Qt.TabFocusReason)
        else if (copyData.enabled && copyData.visible) copyData.forceActiveFocus(Qt.TabFocusReason)
    }
    readonly property int pageSize: 6
    property var approved: new Set()
    property var replacements: new Map()
    readonly property var inventory: setup.apps.map(a => replacements.has(a.windows_name)
        ? replacements.get(a.windows_name) : a)
    readonly property var matches: inventory.filter(a => a.package)
    readonly property var confirmed: matches.filter(a => a.match !== "candidate")
    readonly property var chosen: matches.filter(a => approved.has(a.windows_name))
    readonly property int packageCount: new Set(chosen.map(a => a.package)).size
    readonly property int alternativeCount: chosen.filter(a => a.match === "alternative").length
    readonly property var recipes: [...new Set(chosen.map(a => a.data_title).filter(Boolean))]
    readonly property bool usesFlathub: chosen.some(a => a.package.startsWith("flatpak:"))
    readonly property bool hasSteam: setup.apps.some(a => a.package === "steam-installer")
    readonly property bool steamSelected: hasSteam && chosen.some(a => a.package === "steam-installer" && !a.manual)
    readonly property bool importData: !!profile && recipes.length > 0 && copyData.checked
    readonly property bool gaming: steamSelected && library.checked
    readonly property var filtered: {
        const q = search.text.trim().toLowerCase()
        const filter = filters.currentIndex
        return inventory.filter(a => {
            if (filter === 0 && !a.package && !q) return false
            if (filter === 1 && a.match !== "native") return false
            if (filter === 2 && a.match !== "alternative") return false
            if (filter === 3 && !a.package?.startsWith("flatpak:")) return false
            if (filter === 4 && a.package) return false
            if (filter === 5 && !approved.has(a.windows_name)) return false
            if (filter === 6 && a.match !== "candidate") return false
            return !q || a.windows_name.toLowerCase().includes(q) || a.name.toLowerCase().includes(q)
        })
    }
    readonly property int pageCount: Math.max(1, Math.ceil(filtered.length/pageSize))
    readonly property int index: Math.min(page,pageCount-1)
    Layout.fillWidth: true
    spacing: 15
    function chooseAll() {
        approved = new Set([...approved, ...confirmed.map(a => a.windows_name)])
    }
    function chooseRecommended() {
        approved = new Set(confirmed.filter(a => !a.manual && !(a.match === "alternative" && a.details))
            .map(a => a.windows_name))
        library.checked = false
        copyData.checked = true
    }
    LibraryPicker {
        id: picker
        setup: view.setup
        theme: view.theme
        onChosen: function(name, item) {
            const next = new Map(view.replacements)
            next.set(name, {windows_name: name, name: item.name, package: item.package,
                match: "alternative", manual: true, details: qsTr("Chosen by you")})
            view.replacements = next
            view.toggle(next.get(name), true)
            filters.currentIndex = 5
            search.text = name
        }
    }
    function reset() {
        approved = new Set()
        replacements = new Map()
        if (setup.installationLab) chooseRecommended()
        page = 0
        search.clear()
        filters.currentIndex = 0
        copyData.checked = true
        library.checked = false
    }
    function selection() {
        return {apps: chosen.map(a => ({windows_name: a.windows_name, package: a.package, manual: !!a.manual})),
                profile: profile, data: importData, gaming: gaming}
    }
    function toggle(a, include) {
        const next = new Set(approved)
        if (include) next.add(a.windows_name)
        else next.delete(a.windows_name)
        approved = next
        if (!steamSelected) library.checked = false
    }
    function appDetail(a) {
        if (!a.package) return setup.appGuide(a.windows_name).message || qsTr("No Linux match yet. Nothing will be installed.")
        const source = a.package.startsWith("flatpak:") ? qsTr("Flathub") : qsTr("Debian")
        const origin = a.match === "native" && a.name !== a.windows_name ? a.windows_name : ""
        return [origin,source,a.data_title || "",a.details || ""].filter(Boolean).join("  ·  ")
    }

    MoveCard {
        theme: view.theme
        gap: 12
        RowLayout {
            MoveIcon { name: "apps"; ink: view.theme.accent; implicitWidth: 24 }
            MoveText {
                theme: view.theme; strong: true; size: 17
                text: qsTr("%1 selected").arg(view.packageCount)
            }
            MoveButton {
                theme: view.theme; small: true; flatAction: true
                objectName: "selectAllApps"
                text: qsTr("Select all")
                enabled: view.confirmed.some(a => !view.approved.has(a.windows_name))
                onClicked: view.chooseAll()
            }
            MoveButton {
                theme: view.theme; small: true; flatAction: true
                objectName: "selectNoApps"
                text: qsTr("Clear")
                enabled: view.chosen.length > 0
                onClicked: { view.approved = new Set(); library.checked = false }
            }
        }
        RowLayout {
            visible: view.setup.apps.length > 0
            MoveText {
                theme: view.theme
                size: 14
                text: qsTr("%1 detected   ·   %2 matched   ·   %3 without a match").arg(view.setup.apps.length)
                    .arg(view.matches.length).arg(view.setup.apps.length-view.matches.length)
            }
            MoveButton {
                theme: view.theme; small: true; symbol: view.hasSteam ? "game" : "import"
                visible: view.steamSelected || (view.recipes.length > 0 && !!view.profile)
                text: view.hasSteam ? qsTr("Data & gaming") : qsTr("App data")
                onClicked: view.focusOptions()
            }
        }
        RowLayout {
            visible: view.setup.apps.length > 0
            spacing: 10
            TextField {
                id: search
                objectName: "setupAppSearch"
                Layout.fillWidth: true
                Layout.minimumWidth: 100
                implicitHeight: 41
                placeholderText: qsTr("Search apps")
                Accessible.name: placeholderText
                leftPadding: 39
                rightPadding: clearButton.visible ? 34 : 10
                onTextChanged: view.page = 0
                background: Rectangle {
                    color: view.theme.canvasColor; radius: 9
                    border.color: search.activeFocus ? view.theme.info : view.theme.lineColor
                    border.width: search.activeFocus ? 2 : 1
                }
                MoveIcon {
                    anchors.verticalCenter: parent.verticalCenter; x: 12
                    name: "search"; ink: view.theme.mutedColor; implicitWidth: 18
                }
                AbstractButton {
                    id: clearButton
                    visible: search.text.length > 0
                    anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                    width: 32; height: 32
                    Accessible.name: qsTr("Clear search")
                    MoveIcon { anchors.centerIn: parent; name: "close"; ink: view.theme.mutedColor; implicitWidth: 17 }
                    onClicked: search.clear()
                }
            }
            ComboBox {
                id: filters
                objectName: "setupAppFilter"
                Accessible.name: qsTr("Filter Windows applications")
                implicitHeight: 41
                Layout.preferredWidth: view.width < 550 ? 148 : 188
                model: [qsTr("Matches"), qsTr("Native"), qsTr("Alternatives"), qsTr("Flatpaks"),
                        qsTr("No match"), qsTr("Selected"), qsTr("Check first")]
                onCurrentIndexChanged: view.page = 0
            }
        }
        MoveNote {
            visible: view.matches.length < view.inventory.length && filters.currentIndex === 0 && !search.text
            theme: view.theme
            text: qsTr("Choose “No match” to find a replacement in the offline app library.")
        }
        MoveNote {
            visible: view.filtered.length === 0
            theme: view.theme
            text: !view.setup.apps.length ? qsTr("No registered Windows apps were found. You can still install apps from Software in Debian.")
                : !view.matches.length && !search.text && filters.currentIndex === 0 ? qsTr("No matches yet. Choose “No match” to see the Windows apps we found.")
                : qsTr("No apps match this search and filter.")
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            Repeater {
                model: view.filtered.slice(view.index*view.pageSize,(view.index+1)*view.pageSize)
                ColumnLayout {
                    id: row
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 3
                    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: view.theme.lineColor }
                    RowLayout {
                        Layout.fillWidth: true
                        ChoiceRow {
                        theme: view.theme
                        objectName: "setupApp" + (row.modelData.package || row.modelData.windows_name)
                        text: row.modelData.match === "alternative"
                             ? qsTr("%1 · Alternative to %2").arg(row.modelData.name).arg(row.modelData.windows_name)
                             : row.modelData.name
                        detail: view.appDetail(row.modelData)
                        tag: !row.modelData.package ? (view.setup.appGuide(row.modelData.windows_name).url
                             ? qsTr("Separate setup") : qsTr("No match"))
                           : row.modelData.match === "candidate" ? qsTr("Check first")
                           : row.modelData.match === "native" ? qsTr("Native") : qsTr("Alternative")
                        tone: !row.modelData.package ? "quiet" : row.modelData.match === "native" ? "good" : "info"
                        checked: view.approved.has(row.modelData.windows_name)
                        enabled: !!row.modelData.package
                        onClicked: view.toggle(row.modelData, checked)
                        }
                        MoveButton {
                            theme: view.theme
                            objectName: "pickFor" + row.modelData.windows_name
                            small: true
                            visible: !row.modelData.package || row.modelData.match !== "native"
                            text: row.modelData.package ? qsTr("Change") : qsTr("Find app")
                            onClicked: picker.chooseFor(row.modelData.windows_name)
                        }
                    }
                }
            }
        }
        RowLayout {
            visible: view.pageCount > 1
            MoveButton {
                theme: view.theme; small: true; text: qsTr("Previous"); enabled: view.index > 0
                onClicked: view.page = view.index - 1
            }
            MoveText {
                theme: view.theme; size: 14
                horizontalAlignment: Text.AlignHCenter
                text: qsTr("%1 of %2").arg(view.index+1).arg(view.pageCount)
            }
            MoveButton {
                theme: view.theme; small: true; text: qsTr("Next"); enabled: view.index+1 < view.pageCount
                onClicked: view.page = view.index + 1
            }
        }
    }

    MoveCard {
        theme: view.theme
        gap: 7
        visible: view.hasSteam || view.recipes.length > 0
        ChoiceRow {
            id: copyData
            objectName: "setupImportAppData"
            theme: view.theme
            text: qsTr("Bring my app data")
            detail: view.profile ? view.recipes.join("  ·  ")
                  : qsTr("Choose an account on the Windows files screen to bring app data.")
            symbol: "import"
            checked: true
            visible: view.recipes.length > 0
            enabled: !!view.profile
            markRight: true
        }
        ChoiceRow {
            id: library
            objectName: "setupMoveGaming"
            theme: view.theme
            text: qsTr("Move Gaming")
            detail: view.steamSelected ? qsTr("Copy the default Steam library, local saves and My Games. Large libraries need extra space and time.")
                    : qsTr("Select Steam above to bring your games and local saves.")
            symbol: "game"
            enabled: view.steamSelected
            visible: view.hasSteam
            markRight: true
        }
        MoveText {
            theme: view.theme; size: 13
            visible: view.importData || view.gaming
            text: qsTr("These are one-time copies. Passwords and sign-ins stay in Windows. Existing profiles are kept.")
        }
    }
    MoveNote {
        theme: view.theme
        visible: view.packageCount > 0
        text: view.usesFlathub
            ? qsTr("Some apps come from Flathub or community publishers. AppBridge will download your selections automatically when you’re online.")
            : qsTr("AppBridge will download your selected Debian apps automatically when you’re online.")
    }
}
