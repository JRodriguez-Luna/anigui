// One of Home's rows (Main.html): its title and "See all", then its cards side by side, as many
// across as the design's columns (5 wide cards, 8 posters) and the rest a swipe away. `cards` is
// the row's ui/home_view.HomeCardsModel; what you do comes out as the signals.
import QtQuick

Item {
    id: row
    property string key: ""
    property string title: ""
    property string kind: "poster"          // "wide" | "poster"
    property string seeAll: ""              // "": no See all
    property var cards: null
    property bool subtitled: false          // some cards have a second line ("Up next: episode 5")
    property real contentWidth: 1216        // the page's width inside its padding
    property bool instant: false            // Picture.instant, for the cards
    signal opened(string cardKey)
    signal menu(string cardKey)
    signal hovered(string cardKey, bool inside)
    signal seeAllClicked()

    readonly property bool wide: kind === "wide"
    readonly property int columns: wide ? Theme.wideColumns : Theme.posterColumns
    readonly property real cardWidth: (contentWidth - (columns - 1) * Theme.cardGap) / columns
    // pictures are asked for in steps of 32 px, so a window resized a little reuses them
    readonly property size request: wide ? Qt.size(Math.ceil(cardWidth / 32) * 32, Math.ceil(cardWidth / 32) * 18)
                                         : Qt.size(Math.ceil(cardWidth / 32) * 32, Math.ceil(cardWidth / 32) * 48)
    readonly property real pictureHeight: wide ? Math.round(cardWidth * 9 / 16) : Math.round(cardWidth * 1.5)
    readonly property int textHeight: wide ? 8 + 16 : 6 + 18 + (subtitled ? 16 : 0)

    height: header.height + Theme.rowHeaderGap + list.height
    Accessible.role: Accessible.Grouping
    Accessible.name: title

    Item {
        id: header
        x: Theme.pagePad
        width: row.contentWidth
        height: heading.implicitHeight
        Text {
            id: heading
            text: row.title
            color: Theme.text
            font { family: Theme.font; pixelSize: Theme.size18; weight: Font.Bold }
            textFormat: Text.PlainText
        }
        Text {
            visible: row.seeAll !== ""
            anchors.right: parent.right
            anchors.baseline: heading.baseline
            text: "See all"
            color: seeAllArea.containsMouse ? Theme.text : Theme.textSecondary
            font { family: Theme.font; pixelSize: Theme.size13 }
            Accessible.role: Accessible.Link
            Accessible.name: "See all " + row.title
            MouseArea {
                id: seeAllArea
                anchors.fill: parent
                anchors.margins: -6
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: row.seeAllClicked()
            }
        }
    }

    ListView {
        id: list
        objectName: "row-" + row.key
        x: Theme.pagePad
        y: header.height + Theme.rowHeaderGap
        width: row.contentWidth
        height: row.pictureHeight + row.textHeight
        orientation: ListView.Horizontal
        spacing: Theme.cardGap
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.HorizontalFlick
        reuseItems: true
        model: row.cards
        delegate: row.wide ? wideCard : posterCard
    }

    Component {
        id: wideCard
        WideCard {
            required property string key
            required title
            required subtitle
            required picture
            required color
            required progress
            required mature
            width: row.cardWidth
            request: row.request
            instant: row.instant
            onActivated: row.opened(key)
            onMenuRequested: row.menu(key)
            onHovered: (inside) => row.hovered(key, inside)
        }
    }
    Component {
        id: posterCard
        PosterCard {
            required property string key
            required property string picture
            required title
            required subtitle
            required color
            required mature
            width: row.cardWidth
            height: row.pictureHeight + row.textHeight
            request: row.request
            instant: row.instant
            textGap: 6
            cover: picture
            onActivated: row.opened(key)
            onMenuRequested: row.menu(key)
        }
    }
}
