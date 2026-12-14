// AniGUI 3.0's Library (design/3.0/screens/Library): the title and how many shows are on show,
// chips for All, Saved and your lists, Sort and Filter, then your shows as posters with your
// progress. `library` is ui/library_view.LibraryModel, `chips` and `cards` its lists. The grid is
// a GridView: only the rows on screen (and a little past them) have cards. Nothing animates or
// ticks while nothing changes.
import QtQuick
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
        color: area.containsMouse ? Theme.surface1 : "transparent"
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
                color: Theme.pillText
            }
            Text {
                id: label
                anchors.verticalCenter: parent.verticalCenter
                color: Theme.pillText
                font { family: Theme.font; pixelSize: Theme.size13; weight: Font.Medium }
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
                            required property bool locked
                            readonly property bool current: library.chip === key
                            height: Theme.libraryChip
                            width: chipRow.implicitWidth + 2 * Theme.libraryChipPad
                            radius: height / 2
                            color: current ? Theme.text : chipArea.containsMouse ? Theme.hover : Theme.libraryChipFill
                            Accessible.role: Accessible.PageTab
                            Accessible.name: label + (locked ? ", locked" : "")
                            Accessible.checked: current
                            Accessible.onPressAction: library.choose(key)

                            Row {
                                id: chipRow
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
                                onClicked: (mouse) => {
                                    if (mouse.button === Qt.RightButton)
                                        library.chipMenu(chip.key)
                                    else
                                        library.choose(chip.key)
                                }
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
                        onClicked: (x, y) => library.filterMenu(x, y)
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
}
