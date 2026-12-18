// AniGUI 3.0's Search (design/3.0/screens/Search): your shows that match at once, then AniList's
// as they arrive, placeholders holding their places meanwhile. `search` is ui/search_view.SearchModel,
// `mine` and `found` its two card lists; the field is the top bar's. The arrow keys move an accent
// ring over the cards. Nothing animates or ticks while nothing changes.
import QtQuick
import AniGUI

Rectangle {
    id: root
    width: 1280
    height: 800
    color: Theme.bg

    readonly property real contentWidth: width - 2 * Theme.pagePad
    readonly property real mineWidth: (contentWidth - (Theme.libraryColumns - 1) * Theme.libraryGap) / Theme.libraryColumns
    readonly property real posterWidth: (contentWidth - (Theme.posterColumns - 1) * Theme.cardGap) / Theme.posterColumns
    readonly property real posterHeight: Math.round(posterWidth * 1.5)
    readonly property real cellHeight: posterHeight + 40
    // pictures are asked for in steps of 32 px (as on Home), so a window resized a little reuses them
    readonly property size posterRequest: Qt.size(Math.ceil(posterWidth / 32) * 32, Math.ceil(posterWidth / 32) * 48)

    // the card the arrow keys moved to, scrolled into view
    function reveal(item) {
        const top = item.mapToItem(sections, 0, 0).y + sections.y
        if (top < page.contentY)
            page.contentY = Math.max(0, top - Theme.pageTop)
        else if (top + item.height > page.contentY + page.height)
            page.contentY = Math.min(page.contentHeight - page.height, top + item.height + Theme.pageTop - page.height)
    }

    Component.onCompleted: Theme.apply(search.tokens)
    Connections {
        target: search
        function onTokensChanged() { Theme.apply(search.tokens) }
        function onQueryChanged() { page.contentY = 0 }
    }

    component SectionTitle: Text {
        color: Theme.textSecondary
        font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold
               capitalization: Font.AllUppercase; letterSpacing: 0.06 * Theme.size13 }
        textFormat: Text.PlainText
    }

    Text {
        x: Theme.pagePad
        y: Theme.pageTop
        width: root.contentWidth
        visible: search.hint !== ""
        text: search.hint
        color: Theme.textSecondary
        font { family: Theme.font; pixelSize: Theme.size15 }
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }

    Flickable {
        id: page
        objectName: "search"
        anchors.fill: parent
        contentHeight: sections.height + 2 * Theme.pageTop
        boundsBehavior: Flickable.StopAtBounds

        Column {
            id: sections
            x: Theme.pagePad
            y: Theme.pageTop
            width: root.contentWidth
            spacing: Theme.searchGap

            Column {
                objectName: "mine"
                width: parent.width
                visible: mineCards.count > 0
                spacing: Theme.searchTitleGap
                Accessible.role: Accessible.Grouping
                Accessible.name: "In your library"

                SectionTitle { text: "In your library" }
                Grid {
                    columns: Theme.libraryColumns
                    spacing: Theme.libraryGap
                    Repeater {
                        id: mineCards
                        model: mine
                        delegate: LibraryCard {
                            id: card
                            required property string key
                            required property string picture
                            required title
                            required subtitle
                            required color
                            required mature
                            width: root.mineWidth
                            cover: picture
                            selected: search.selected === key
                            onSelectedChanged: if (selected) root.reveal(card)
                            onActivated: search.open(key)
                        }
                    }
                }
            }

            Column {
                objectName: "found"
                width: parent.width
                visible: foundCards.count > 0 || search.pending > 0 || search.message !== "" || search.hiddenNote !== ""
                spacing: Theme.searchTitleGap
                Accessible.role: Accessible.Grouping
                Accessible.name: search.foundTitle

                SectionTitle { text: search.foundTitle }
                // some of AniList's results are 18+ and hidden: say so, and offer to show them
                Row {
                    objectName: "hiddenNote"
                    visible: search.hiddenNote !== ""
                    Text {
                        text: search.hiddenNote + " · "
                        color: Theme.textSecondary
                        font { family: Theme.font; pixelSize: Theme.size13 }
                        textFormat: Text.PlainText
                    }
                    Text {
                        text: "Show them"
                        color: showArea.containsMouse ? Theme.text : Theme.accent
                        font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold }
                        textFormat: Text.PlainText
                        Accessible.role: Accessible.Link
                        Accessible.name: "Show 18+ results"
                        Accessible.onPressAction: search.showHidden()
                        MouseArea {
                            id: showArea
                            anchors.fill: parent
                            anchors.margins: -6
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: search.showHidden()
                        }
                    }
                }
                Grid {
                    columns: Theme.posterColumns
                    spacing: Theme.cardGap
                    Repeater {
                        id: foundCards
                        model: found
                        delegate: Item {
                            id: cell
                            required property string key
                            required property string title
                            required property string subtitle
                            required property string picture
                            required property string color
                            required property bool mature
                            readonly property bool selected: search.selected === key
                            width: root.posterWidth
                            height: root.cellHeight
                            onSelectedChanged: if (selected) root.reveal(cell)

                            Rectangle {
                                x: -Theme.focusRing - 1
                                y: -Theme.focusRing - 1
                                width: root.posterWidth + 2 * (Theme.focusRing + 1)
                                height: root.posterHeight + 2 * (Theme.focusRing + 1)
                                radius: Theme.radiusM + Theme.focusRing + 1
                                color: "transparent"
                                border { color: Theme.accent; width: Theme.focusRing }
                                visible: cell.selected
                            }
                            PosterCard {
                                anchors.fill: parent
                                title: cell.title
                                subtitle: cell.subtitle
                                subtitleColor: Theme.textSecondary
                                cover: cell.picture
                                color: cell.color
                                mature: cell.mature
                                request: root.posterRequest
                                textGap: Theme.posterTextGap
                                onActivated: search.open(cell.key)
                            }
                        }
                    }
                    Repeater {
                        model: search.pending
                        delegate: Column {
                            width: root.posterWidth
                            height: root.cellHeight
                            spacing: Theme.skeletonGap
                            Accessible.ignored: true
                            Rectangle { width: parent.width; height: root.posterHeight; radius: Theme.radiusM; color: Theme.skeleton }
                            Rectangle { width: parent.width * 0.8; height: 12; radius: Theme.skeletonBarRadius; color: Theme.skeleton }
                            Rectangle { width: parent.width * 0.5; height: 10; radius: Theme.skeletonBarRadius; color: Theme.skeleton }
                        }
                    }
                }
                Text {
                    width: parent.width
                    visible: search.message !== ""
                    text: search.message
                    color: Theme.textSecondary
                    font { family: Theme.font; pixelSize: Theme.size14 }
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
                Text {
                    visible: search.fix
                    text: "Check the connection"
                    color: fixArea.containsMouse ? Theme.text : Theme.accent
                    font { family: Theme.font; pixelSize: Theme.size14; weight: Font.DemiBold }
                    Accessible.role: Accessible.Link
                    Accessible.name: text
                    Accessible.onPressAction: search.fixConnection()
                    MouseArea {
                        id: fixArea
                        anchors.fill: parent
                        anchors.margins: -6
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: search.fixConnection()
                    }
                }
            }
        }
    }
}
