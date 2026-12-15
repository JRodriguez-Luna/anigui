// AniGUI 3.0's Library (design/3.0/screens/Library and Library-More): the title and how many
// shows are on show, chips for All, Saved, your lists and "+" (a new list), Sort and Filter (its
// panel: genres, year, format, status, your tags, downloaded), then your shows as posters with the
// episode Play starts. `library` is ui/library_view.LibraryModel, `chips` and `cards` its lists.
// The grid is a GridView: only the rows on screen (and a little past them) have cards. Nothing
// animates or ticks while nothing changes.
import QtQuick
import QtQuick.Effects
import AniGUI

Rectangle {
    id: root
    width: 1280
    height: 800
    color: Theme.bg

    readonly property real contentWidth: width - 2 * Theme.pagePad
    readonly property real posterWidth: Math.floor((contentWidth - (Theme.posterColumns - 1) * Theme.cardGap) / Theme.posterColumns)
    readonly property real posterHeight: Math.round(posterWidth * 1.5)
    // pictures are asked for in steps of 32 px (as on Home), so a window resized a little reuses them
    readonly property size posterRequest: Qt.size(Math.ceil(posterWidth / 32) * 32, Math.ceil(posterWidth / 32) * 48)
    property real panelY: 132               // the Filter panel's top (Library-More.html): set below the Filter button as it opens

    Component.onCompleted: Theme.apply(library.tokens)
    Connections {
        target: library
        function onTokensChanged() { Theme.apply(library.tokens) }
        function onChipChanged() { grid.positionViewAtBeginning() }
    }

    // Sort and Filter (Library.html: outlined, 36 high)
    component Tool: Rectangle {
        id: tool
        property alias text: label.text
        property string icon: ""
        property string trailing: ""
        property bool on: false
        signal clicked(real x, real y)
        height: Theme.libraryTool
        width: row.implicitWidth + 2 * Theme.libraryToolPad
        radius: Theme.radiusM
        color: tool.on ? Theme.accentTintLight : area.containsMouse ? Theme.surface1 : "transparent"
        border { width: 1; color: tool.on ? Theme.accent : Theme.line }
        Accessible.role: Accessible.Button
        Accessible.name: label.text
        Accessible.onPressAction: tool.clicked(0, tool.height)

        Row {
            id: row
            anchors.centerIn: parent
            spacing: 6
            Icon {
                visible: tool.icon !== ""
                anchors.verticalCenter: parent.verticalCenter
                path: tool.icon
                size: Theme.libraryToolIcon
                color: tool.on ? Theme.accentText : Theme.pillText
            }
            Text {
                id: label
                anchors.verticalCenter: parent.verticalCenter
                color: tool.on ? Theme.accentText : Theme.pillText
                font { family: Theme.font; pixelSize: Theme.size13; weight: tool.on ? Font.DemiBold : Font.Medium }
                textFormat: Text.PlainText
            }
            Icon {
                visible: tool.trailing !== ""
                anchors.verticalCenter: parent.verticalCenter
                path: tool.trailing
                size: Theme.libraryToolIcon
                color: Theme.pillText
            }
        }
        MouseArea {
            id: area
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                const p = tool.mapToItem(root, 0, tool.height + 4)
                tool.clicked(p.x, p.y)
            }
        }
    }

    GridView {
        id: grid
        objectName: "grid"
        x: Theme.pagePad
        width: root.contentWidth + Theme.cardGap       // each cell carries the gap at its right
        height: root.height
        topMargin: Theme.pageTop
        bottomMargin: Theme.pageTop
        cellWidth: width / Theme.posterColumns
        cellHeight: root.posterHeight + Theme.posterTextGap + 2 * 16 + Theme.libraryLineGap + Theme.libraryCardGap
        boundsBehavior: Flickable.StopAtBounds
        reuseItems: true
        model: cards

        header: Column {
            width: root.contentWidth
            spacing: Theme.libraryRowGap
            bottomPadding: Theme.libraryRowGap

            Item {
                width: parent.width
                height: title.implicitHeight
                Text {
                    id: title
                    text: "Library"
                    color: Theme.text
                    font { family: Theme.font; pixelSize: Theme.size28; weight: Font.ExtraBold; letterSpacing: -0.02 * Theme.size28 }
                    textFormat: Text.PlainText
                    Accessible.role: Accessible.Heading
                }
                Text {
                    objectName: "count"
                    anchors.right: parent.right
                    anchors.baseline: title.baseline
                    text: library.count
                    color: Theme.textSecondary
                    font { family: Theme.font; pixelSize: Theme.size13 }
                    textFormat: Text.PlainText
                }
            }

            Item {
                width: parent.width
                height: Math.max(chipFlow.height, Theme.libraryTool)

                Flow {
                    id: chipFlow
                    objectName: "chips"
                    width: parent.width - tools.width - 2 * Theme.libraryChipGap
                    spacing: Theme.libraryChipGap
                    Accessible.role: Accessible.PageTabList
                    Accessible.name: "Lists"

                    Repeater {
                        model: chips
                        delegate: Rectangle {
                            id: chip
                            required property string key
                            required property string label
                            required property string kind          // all, list, or new (the "+")
                            required property bool locked
                            readonly property bool current: library.chip === key
                            height: Theme.libraryChip
                            width: kind === "new" ? height : chipRow.implicitWidth + 2 * Theme.libraryChipPad
                            radius: height / 2
                            color: current ? Theme.text : chipArea.containsMouse ? Theme.hover : Theme.libraryChipFill
                            Accessible.role: kind === "new" ? Accessible.Button : Accessible.PageTab
                            Accessible.name: label + (locked ? ", locked" : "")
                            Accessible.checked: current
                            Accessible.onPressAction: library.choose(key)

                            Icon {
                                visible: chip.kind === "new"
                                anchors.centerIn: parent
                                path: "M12 5v14M5 12h14"
                                size: Theme.topBarIcon
                                color: chipArea.containsMouse ? Theme.text : Theme.textSecondary
                            }
                            Row {
                                id: chipRow
                                visible: chip.kind !== "new"
                                anchors.centerIn: parent
                                spacing: 6
                                Icon {
                                    visible: chip.locked
                                    anchors.verticalCenter: parent.verticalCenter
                                    // a padlock (24 grid, as the design's icons)
                                    path: "M7 11V8a5 5 0 0 1 10 0v3M6 11h12a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-8a1 1 0 0 1 1-1z"
                                    size: 14
                                    color: chip.current ? Theme.bg : Theme.textSecondary
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: chip.label
                                    color: chip.current ? Theme.bg : Theme.textSecondary
                                    font { family: Theme.font; pixelSize: Theme.size13
                                           weight: chip.current ? Font.DemiBold : Font.Medium }
                                    textFormat: Text.PlainText
                                }
                            }
                            MouseArea {
                                id: chipArea
                                anchors.fill: parent
                                hoverEnabled: true
                                acceptedButtons: Qt.LeftButton | Qt.RightButton
                                cursorShape: Qt.PointingHandCursor
                                onPressed: (mouse) => { if (mouse.button === Qt.RightButton) library.chipMenu(chip.key) }
                                onClicked: (mouse) => { if (mouse.button === Qt.LeftButton) library.choose(chip.key) }
                            }
                        }
                    }
                }

                Row {
                    id: tools
                    anchors.right: parent.right
                    spacing: Theme.libraryChipGap
                    Tool {
                        objectName: "sort"
                        text: "Sort: " + library.sortLabel
                        trailing: "m6 9 6 6 6-6"
                        onClicked: (x, y) => library.sortMenu(x, y)
                    }
                    Tool {
                        objectName: "filter"
                        text: library.filterLabel
                        icon: "M3 5h18l-7 8v6l-4 2v-8z"
                        on: library.filtering
                        onClicked: (x, y) => {
                            root.panelY = y - 4 + Theme.panelGap
                            library.toggleFilter()
                        }
                    }
                }
            }

            // nothing to show: today's words for an empty list, Saved or Library
            Column {
                objectName: "empty"
                visible: library.empty !== ""
                width: parent.width
                spacing: 10
                Text {
                    width: parent.width
                    text: library.empty
                    color: Theme.textSecondary
                    font { family: Theme.font; pixelSize: Theme.size15 }
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
                Text {
                    visible: library.clearable
                    text: "Clear filters"
                    color: clearArea.containsMouse ? Theme.text : Theme.accent
                    font { family: Theme.font; pixelSize: Theme.size14; weight: Font.DemiBold }
                    textFormat: Text.PlainText
                    Accessible.role: Accessible.Link
                    Accessible.name: text
                    Accessible.onPressAction: library.clearFilters()
                    MouseArea {
                        id: clearArea
                        anchors.fill: parent
                        anchors.margins: -6
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: library.clearFilters()
                    }
                }
            }
        }

        delegate: Item {
            id: cell
            required property string key
            required property string title
            required property string subtitle
            required property string picture
            required property string color
            required property real progress
            required property bool mature
            width: root.posterWidth
            height: grid.cellHeight

            PosterCard {
                id: card
                width: root.posterWidth
                height: root.posterHeight + Theme.posterTextGap + 2 * 16 + Theme.libraryLineGap
                title: cell.title
                subtitle: cell.subtitle
                subtitleColor: Theme.textSecondary
                cover: cell.picture
                color: cell.color
                mature: cell.mature
                progress: cell.progress
                request: root.posterRequest
                textGap: Theme.posterTextGap
                lineGap: Theme.libraryLineGap
                onActivated: library.open(cell.key)
                onMenuRequested: library.cardMenu(cell.key)
            }
        }
    }

    // -- the Filter panel (Library-More.html) -----------------------------------------------------

    // a value to tick (Library-More.html .chip); `wide`: a picker, its text at the left
    component FilterChip: Rectangle {
        id: fchip
        property alias text: fchipLabel.text
        property bool on: false
        property bool wide: false
        signal clicked(real x, real y)
        height: Theme.filterChip
        width: wide ? parent.width : fchipLabel.implicitWidth + 2 * Theme.filterChipPad
        radius: height / 2
        color: on ? Theme.accentTint : fchipArea.containsMouse ? Theme.surface1 : "transparent"
        border { width: 1; color: on ? Theme.accent : Theme.line }
        opacity: enabled ? 1 : 0.5
        Accessible.role: wide ? Accessible.ButtonMenu : Accessible.CheckBox
        Accessible.name: text
        Accessible.checkable: !wide
        Accessible.checked: on
        Accessible.onPressAction: fchip.clicked(0, fchip.height)

        Text {
            id: fchipLabel
            x: Theme.filterChipPad
            anchors.verticalCenter: parent.verticalCenter
            color: fchip.on ? Theme.accentText : Theme.pillText
            font { family: Theme.font; pixelSize: Theme.size12; weight: Font.Medium }
            textFormat: Text.PlainText
        }
        MouseArea {
            id: fchipArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                const p = fchip.mapToItem(root, 0, fchip.height + 4)
                fchip.clicked(p.x, p.y)
            }
        }
    }

    component PanelLabel: Text {
        color: Theme.textSecondary
        font { family: Theme.font; pixelSize: Theme.size11; weight: Font.DemiBold; letterSpacing: 0.06 * Theme.size11
               capitalization: Font.AllUppercase }
        textFormat: Text.PlainText
    }

    // open: a press anywhere else closes it, and the grid holds still under it
    MouseArea {
        objectName: "panelOutside"
        anchors.fill: parent
        visible: library.panelOpen
        z: 10
        onPressed: library.closeFilter()
        onWheel: (wheel) => wheel.accepted = true
    }

    // its shadow (0 18px 48px): an item of its own, so the panel shows even where effects can't draw
    RectangularShadow {
        anchors.fill: panel
        visible: panel.visible
        z: 10
        radius: panel.radius
        offset.y: Theme.panelShadowY
        blur: Theme.panelShadowBlur
        color: Theme.panelShadow
    }

    Rectangle {
        id: panel
        objectName: "filterPanel"
        visible: library.panelOpen
        z: 11
        x: root.width - Theme.pagePad - width
        y: root.panelY
        width: Theme.panelWidth
        height: panelColumn.implicitHeight + 2 * Theme.panelPad
        radius: Theme.panelRadius
        color: Theme.panelFill
        border { width: 1; color: Theme.line }
        Accessible.role: Accessible.Dialog
        Accessible.name: "Filter"

        MouseArea {                         // (a press between the chips stays in the panel)
            anchors.fill: parent
            onWheel: (wheel) => wheel.accepted = true
        }

        Column {
            id: panelColumn
            x: Theme.panelPad
            y: Theme.panelPad
            width: parent.width - 2 * Theme.panelPad
            spacing: Theme.panelGap

            Column {
                visible: library.genres.length > 0
                width: parent.width
                spacing: 8
                PanelLabel { text: "Genre" }
                Flow {
                    objectName: "genres"
                    width: parent.width
                    spacing: Theme.filterChipGap
                    Repeater {
                        model: library.genres
                        FilterChip {
                            required property var modelData
                            required property int index
                            text: modelData.label
                            on: modelData.on
                            onClicked: library.toggleOption("genre", index)
                        }
                    }
                }
            }

            Row {
                width: parent.width
                spacing: 10
                Repeater {
                    model: library.pickers
                    Column {
                        required property var modelData
                        width: (panelColumn.width - 20) / 3
                        spacing: 8
                        PanelLabel { text: modelData.title }
                        FilterChip {
                            objectName: "picker-" + modelData.facet
                            wide: true
                            enabled: modelData.enabled
                            text: modelData.label + " ▾"
                            onClicked: (x, y) => library.pickerMenu(modelData.facet, x, y)
                        }
                    }
                }
            }

            Column {
                width: parent.width
                spacing: 8
                PanelLabel { text: "Your tags" }
                Flow {
                    objectName: "tags"
                    visible: library.tags.length > 0
                    width: parent.width
                    spacing: Theme.filterChipGap
                    Repeater {
                        model: library.tags
                        FilterChip {
                            required property var modelData
                            required property int index
                            text: modelData.label
                            on: modelData.on
                            onClicked: library.toggleOption("tag", index)
                        }
                    }
                }
                Text {
                    visible: library.tags.length === 0
                    width: parent.width
                    text: library.noTags
                    color: Theme.textMuted
                    font { family: Theme.font; pixelSize: Theme.size12 }
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
            }

            // "Downloaded on this Mac", under a line
            Item {
                objectName: "downloaded"
                width: parent.width
                height: 1 + 12 + Math.max(Theme.checkBox, downloadedLabel.implicitHeight)
                Accessible.role: Accessible.CheckBox
                Accessible.name: downloadedLabel.text
                Accessible.checkable: true
                Accessible.checked: library.downloaded
                Accessible.onPressAction: library.setDownloaded(!library.downloaded)

                Rectangle { width: parent.width; height: 1; color: Theme.surface4 }
                Rectangle {
                    id: box
                    y: 13 + (parent.height - 13 - height) / 2
                    width: Theme.checkBox
                    height: Theme.checkBox
                    radius: 4
                    color: library.downloaded ? Theme.accent : "transparent"
                    border { width: library.downloaded ? 0 : 1; color: Theme.line2 }
                    Icon {
                        visible: library.downloaded
                        anchors.centerIn: parent
                        path: "M5 12.5l4.5 4.5L19 7.5"
                        size: 14
                        color: Theme.white
                    }
                }
                Text {
                    id: downloadedLabel
                    anchors.left: box.right
                    anchors.leftMargin: 10
                    anchors.verticalCenter: box.verticalCenter
                    text: "Downloaded on this Mac"
                    color: Theme.text
                    font { family: Theme.font; pixelSize: Theme.size13 }
                    textFormat: Text.PlainText
                }
                MouseArea {
                    anchors.fill: parent
                    anchors.topMargin: 1
                    cursorShape: Qt.PointingHandCursor
                    onClicked: library.setDownloaded(!library.downloaded)
                }
            }

            Item {
                width: parent.width
                height: Math.max(noteText.implicitHeight, clearText.implicitHeight)
                Text {
                    id: noteText
                    objectName: "note"
                    width: parent.width - clearText.width - 12
                    text: library.note
                    color: Theme.textSecondary
                    font { family: Theme.font; pixelSize: Theme.size12 }
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
                Text {
                    id: clearText
                    anchors.right: parent.right
                    visible: library.filtering
                    text: "Clear"
                    color: clearPanelArea.containsMouse ? Theme.text : Theme.accentLink
                    font { family: Theme.font; pixelSize: Theme.size12; weight: Font.DemiBold }
                    textFormat: Text.PlainText
                    Accessible.role: Accessible.Link
                    Accessible.name: "Clear filters"
                    Accessible.onPressAction: library.clearFilters()
                    MouseArea {
                        id: clearPanelArea
                        anchors.fill: parent
                        anchors.margins: -6
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: library.clearFilters()
                    }
                }
            }
        }
    }
}
