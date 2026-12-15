// AniGUI 3.0's Browse (design/3.0/screens/Browse): the page a Home row's See all opens. Back to Home,
// the row's title, genre chips, the season switch, Year, Format and Sort, then AniList's shows as
// posters, placeholders holding their places while AniList answers. `browse` is
// ui/browse_view.BrowseModel, `cards` its shows. The grid is a GridView: only the rows on screen (and
// a little past them) have cards. Nothing animates or ticks while nothing changes.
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
    readonly property real cardHeight: posterHeight + Theme.posterTextGap + 2 * 16 + Theme.libraryLineGap
    // pictures are asked for in steps of 32 px (as on Home), so a window resized a little reuses them
    readonly property size posterRequest: Qt.size(Math.ceil(posterWidth / 32) * 32, Math.ceil(posterWidth / 32) * 48)
    readonly property string chevron: "m6 9 6 6 6-6"

    Component.onCompleted: Theme.apply(browse.tokens)
    Connections {
        target: browse
        function onTokensChanged() { Theme.apply(browse.tokens) }
        function onOpened() { grid.positionViewAtBeginning() }
    }

    // a genre (Browse.html .chip): outlined; chosen, filled white
    component Chip: Rectangle {
        id: chip
        property alias text: label.text
        property bool on: false
        signal clicked(real x, real y)
        height: Theme.browseChip
        width: label.implicitWidth + 2 * Theme.browseChipPad
        radius: height / 2
        color: on ? Theme.text : chipArea.containsMouse ? Theme.surface1 : "transparent"
        border { width: 1; color: on ? Theme.text : Theme.line }
        Accessible.role: Accessible.CheckBox
        Accessible.name: label.text
        Accessible.checkable: true
        Accessible.checked: on
        Accessible.onPressAction: chip.activate()
        function activate() {
            const p = chip.mapToItem(root, 0, chip.height + 4)
            chip.clicked(p.x, p.y)
        }

        Text {
            id: label
            anchors.centerIn: parent
            color: chip.on ? Theme.bg : Theme.pillText
            font { family: Theme.font; pixelSize: Theme.size13; weight: chip.on ? Font.DemiBold : Font.Medium }
            textFormat: Text.PlainText
        }
        MouseArea {
            id: chipArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: chip.activate()
        }
    }

    // Year, Format and Sort (Browse.html .pick, Library's Sort): outlined, 36 high, a chevron
    component Pick: Rectangle {
        id: pick
        property alias text: pickLabel.text
        signal clicked(real x, real y)
        height: Theme.libraryTool
        width: pickRow.implicitWidth + 2 * Theme.libraryToolPad
        radius: Theme.radiusM
        color: pickArea.containsMouse ? Theme.surface1 : "transparent"
        border { width: 1; color: Theme.line }
        Accessible.role: Accessible.ButtonMenu
        Accessible.name: pickLabel.text
        Accessible.onPressAction: pickArea.open()

        Row {
            id: pickRow
            anchors.centerIn: parent
            spacing: 6
            Text {
                id: pickLabel
                anchors.verticalCenter: parent.verticalCenter
                color: Theme.pillText
                font { family: Theme.font; pixelSize: Theme.size13; weight: Font.Medium }
                textFormat: Text.PlainText
            }
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                path: root.chevron
                size: Theme.libraryToolIcon
                color: Theme.pillText
            }
        }
        MouseArea {
            id: pickArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            function open() {
                const p = pick.mapToItem(root, 0, pick.height + 4)
                pick.clicked(p.x, p.y)
            }
            onClicked: open()
        }
    }

    // a link in the accent (Show them, Try again)
    component Link: Text {
        id: link
        signal activated()
        color: linkArea.containsMouse ? Theme.text : Theme.accent
        font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold }
        textFormat: Text.PlainText
        Accessible.role: Accessible.Link
        Accessible.name: text
        Accessible.onPressAction: link.activated()
        MouseArea {
            id: linkArea
            anchors.fill: parent
            anchors.margins: -6
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: link.activated()
        }
    }

    GridView {
        id: grid
        objectName: "grid"
        x: Theme.pagePad
        width: root.contentWidth + Theme.cardGap       // each cell carries the gap at its right
        height: root.height
        topMargin: Theme.browseTop
        bottomMargin: Theme.pageTop
        cellWidth: width / Theme.posterColumns
        cellHeight: root.cardHeight + Theme.libraryCardGap
        boundsBehavior: Flickable.StopAtBounds
        reuseItems: true
        model: cards

        header: Column {
            width: root.contentWidth
            spacing: Theme.browseGap
            bottomPadding: Theme.browseGap

            // ‹ Home
            Item {
                objectName: "back"
                visible: browse.backVisible
                width: backRow.implicitWidth
                height: backRow.implicitHeight
                Accessible.role: Accessible.Link
                Accessible.name: "Back to Home"
                Accessible.onPressAction: browse.back()
                Row {
                    id: backRow
                    spacing: 6
                    Icon {
                        anchors.verticalCenter: parent.verticalCenter
                        path: "m15 18-6-6 6-6"
                        size: 16
                        color: backLabel.color
                    }
                    Text {
                        id: backLabel
                        anchors.verticalCenter: parent.verticalCenter
                        text: "Home"
                        color: backArea.containsMouse ? Theme.text : Theme.textSecondary
                        font { family: Theme.font; pixelSize: Theme.size13 }
                        textFormat: Text.PlainText
                    }
                }
                MouseArea {
                    id: backArea
                    anchors.fill: parent
                    anchors.margins: -4
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: browse.back()
                }
            }

            // the row's title; at the right, where the shows come from (and the 18+ ones hidden)
            Item {
                width: parent.width
                height: title.implicitHeight
                Text {
                    id: title
                    objectName: "title"
                    text: browse.title
                    color: Theme.text
                    font { family: Theme.font; pixelSize: Theme.size28; weight: Font.ExtraBold; letterSpacing: -0.02 * Theme.size28 }
                    textFormat: Text.PlainText
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                Row {
                    anchors.right: parent.right
                    anchors.baseline: title.baseline
                    baselineOffset: from.baselineOffset
                    spacing: 16
                    Row {
                        objectName: "hiddenNote"
                        visible: browse.hiddenNote !== ""
                        Text {
                            text: browse.hiddenNote + " · "
                            color: Theme.textSecondary
                            font { family: Theme.font; pixelSize: Theme.size13 }
                            textFormat: Text.PlainText
                        }
                        Link {
                            text: "Show them"
                            Accessible.name: "Show 18+ results"
                            onActivated: browse.showHidden()
                        }
                    }
                    Text {
                        id: from
                        text: "From AniList"
                        color: Theme.textSecondary
                        font { family: Theme.font; pixelSize: Theme.size13 }
                        textFormat: Text.PlainText
                    }
                }
            }

            // genres: any, or the ones chosen (Browse.html: one line, the rest cut off)
            Row {
                objectName: "genres"
                width: parent.width
                height: Theme.browseChip
                spacing: Theme.libraryChipGap
                clip: true
                Accessible.role: Accessible.Grouping
                Accessible.name: "Genre"
                Chip {
                    text: "Any genre"
                    on: browse.genres.length === 0
                    onClicked: browse.anyGenre()
                }
                Repeater {
                    model: browse.genreChips
                    delegate: Chip {
                        required property var modelData
                        text: modelData.label
                        on: browse.genres.indexOf(modelData.value) >= 0
                        onClicked: browse.toggleGenre(modelData.value)
                    }
                }
                Chip {
                    objectName: "more"
                    text: browse.moreLabel
                    on: browse.moreOn
                    onClicked: (x, y) => browse.moreMenu(x, y)
                }
            }

            // the season switch, Year and Format; Sort at the right
            Item {
                width: parent.width
                height: seasons.height
                Row {
                    spacing: Theme.browsePickGap
                    Rectangle {
                        id: seasons
                        objectName: "seasons"
                        width: seasonRow.implicitWidth + 2 * (Theme.browseSegInset + 1)
                        height: Theme.browseSeg + 2 * (Theme.browseSegInset + 1)
                        radius: Theme.radiusM
                        color: Theme.browseSegFill
                        border { width: 1; color: Theme.surface4 }
                        Accessible.role: Accessible.Grouping
                        Accessible.name: "Season"
                        Row {
                            id: seasonRow
                            x: Theme.browseSegInset + 1
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            Repeater {
                                model: browse.seasons
                                delegate: Rectangle {
                                    id: seg
                                    required property var modelData
                                    readonly property bool on: browse.season === modelData.value
                                    height: Theme.browseSeg
                                    width: segLabel.implicitWidth + 2 * Theme.browseSegPad
                                    radius: Theme.browseSegRadius
                                    color: on ? Theme.line : segArea.containsMouse ? Theme.surface1 : "transparent"
                                    Accessible.role: Accessible.RadioButton
                                    Accessible.name: modelData.label
                                    Accessible.checkable: true
                                    Accessible.checked: on
                                    Accessible.onPressAction: browse.chooseSeason(modelData.value)
                                    Text {
                                        id: segLabel
                                        anchors.centerIn: parent
                                        text: seg.modelData.label
                                        color: seg.on ? Theme.text : Theme.textSecondary
                                        font { family: Theme.font; pixelSize: Theme.size13; weight: seg.on ? Font.DemiBold : Font.Medium }
                                        textFormat: Text.PlainText
                                    }
                                    MouseArea {
                                        id: segArea
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: browse.chooseSeason(seg.modelData.value)
                                    }
                                }
                            }
                        }
                    }
                    Pick {
                        objectName: "year"
                        anchors.verticalCenter: seasons.verticalCenter
                        text: browse.yearLabel
                        onClicked: (x, y) => browse.yearMenu(x, y)
                    }
                    Pick {
                        objectName: "format"
                        anchors.verticalCenter: seasons.verticalCenter
                        text: browse.formatLabel
                        onClicked: (x, y) => browse.formatMenu(x, y)
                    }
                }
                Pick {
                    objectName: "sort"
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: browse.sortLabel
                    onClicked: (x, y) => browse.sortMenu(x, y)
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
            required property bool mature
            width: root.posterWidth
            height: grid.cellHeight

            PosterCard {
                width: root.posterWidth
                height: root.cardHeight
                title: cell.title
                subtitle: cell.subtitle
                subtitleColor: Theme.textSecondary
                cover: cell.picture
                color: cell.color
                mature: cell.mature
                request: root.posterRequest
                textGap: Theme.posterTextGap
                lineGap: Theme.libraryLineGap
                onActivated: browse.open(cell.key)
            }
        }

        // while AniList answers: placeholders in the cards' places (as on Search); or why there's nothing
        footer: Item {
            objectName: "placeholders"
            width: root.contentWidth
            height: browse.placeholders > 0 ? Math.ceil(browse.placeholders / Theme.posterColumns) * grid.cellHeight
                  : empty.visible ? empty.height : 0

            Repeater {
                model: browse.placeholders
                delegate: Column {
                    required property int index
                    x: index % Theme.posterColumns * grid.cellWidth
                    y: Math.floor(index / Theme.posterColumns) * grid.cellHeight
                    width: root.posterWidth
                    spacing: Theme.skeletonGap
                    Accessible.ignored: true
                    Rectangle { width: parent.width; height: root.posterHeight; radius: Theme.radiusM; color: Theme.skeleton }
                    Rectangle { width: parent.width * 0.8; height: 12; radius: Theme.skeletonBarRadius; color: Theme.skeleton }
                    Rectangle { width: parent.width * 0.5; height: 10; radius: Theme.skeletonBarRadius; color: Theme.skeleton }
                }
            }

            Column {
                id: empty
                objectName: "message"
                visible: browse.message !== ""
                width: parent.width
                spacing: 10
                Text {
                    width: parent.width
                    text: browse.message
                    color: Theme.textSecondary
                    font { family: Theme.font; pixelSize: Theme.size15 }
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
                Link {
                    visible: browse.retry
                    text: "Try again"
                    font.pixelSize: Theme.size14
                    onActivated: browse.tryAgain()
                }
            }
        }
    }
}
