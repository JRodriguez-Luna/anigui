// AniGUI 3.0's Home (design/3.0/screens/Main, and Main-Christmas while a holiday package is on).
// `home` is ui/home_view.HomeModel (the hero, the holiday look, what you can do) and `rows` its
// HomeRowsModel. The page is one virtualised list: the hero is its header, then a HomeRow for each
// row. The holiday's decorations load only while a package is on; nothing ticks or animates while
// nothing changes.
import QtQuick
import AniGUI

Rectangle {
    id: root
    width: 1280
    height: 800
    color: Theme.bg

    readonly property real contentWidth: width - 2 * Theme.pagePad
    readonly property string playPath: "M7 4v16l13-8z"
    readonly property string plusPath: "M12 5v14M5 12h14"
    readonly property string checkPath: "m5 12 5 5L20 7"
    property bool userMoved: false      // until you scroll, the page stays at its top as the hero arrives

    Component.onCompleted: Theme.apply(home.tokens)
    Connections {
        target: home
        function onTokensChanged() { Theme.apply(home.tokens) }
    }

    ListView {
        id: page
        objectName: "home"
        anchors.fill: parent
        topMargin: Theme.pageTop
        bottomMargin: Theme.pageTop
        spacing: Theme.sectionGap
        boundsBehavior: Flickable.StopAtBounds
        cacheBuffer: 600
        model: rows
        header: hero
        onMovementStarted: root.userMoved = true
        onOriginYChanged: if (!root.userMoved) contentY = originY - topMargin

        delegate: HomeRow {
            required key
            required title
            required kind
            required seeAll
            required subtitled
            required cards
            width: page.width
            contentWidth: root.contentWidth
            instant: !home.drawn
            onOpened: (cardKey) => home.openCard(key, cardKey)
            onMenu: (cardKey) => home.cardMenu(key, cardKey)
            onHovered: (cardKey, inside) => home.hoverCard(key, cardKey, inside)
            onSeeAllClicked: home.seeAll(key)
        }
    }

    Component {
        id: hero
        Item {
            width: page.width
            height: home.hasHero ? Theme.heroHeight + Theme.sectionGap : 0
            visible: home.hasHero

            Item {
                id: box
                objectName: "hero"
                x: Theme.pagePad
                width: root.contentWidth
                height: Theme.heroHeight
                Accessible.role: Accessible.Grouping
                Accessible.name: home.heroTitle

                // the key art at hero size, its cover colour until it's in
                Picture {
                    anchors.fill: parent
                    radius: Theme.radiusL
                    color: home.heroColor !== "" ? Qt.darker(home.heroColor, 2.4) : Theme.heroFill
                    source: home.heroArt
                    instant: !home.drawn
                    // steps of 64 px across, the height in proportion, so its round corners aren't cropped off
                    request: Qt.size(Math.ceil(width / 64) * 64, Math.round(Math.ceil(width / 64) * 64 * height / Math.max(1, width)))
                }
                // so the words read on any picture: darker behind them, the art clear on the right
                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusL
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0.0; color: Theme.heroScrim }
                        GradientStop { position: 0.45; color: Qt.rgba(14 / 255, 15 / 255, 19 / 255, 0.45) }
                        GradientStop { position: 0.75; color: "transparent" }
                    }
                }
                Loader {
                    objectName: "snow"
                    anchors.fill: parent
                    source: home.holiday.snow ? "AniGUI/HolidaySnow.qml" : ""
                }

                Column {
                    x: Theme.heroInset
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: Theme.heroBottom
                    width: Math.min(520, parent.width - 2 * Theme.heroInset)
                    spacing: 10

                    Text {
                        text: home.heroKicker
                        color: Theme.accent
                        font { family: Theme.font; pixelSize: Theme.size12; weight: Font.DemiBold
                               capitalization: Font.AllUppercase; letterSpacing: 0.08 * Theme.size12 }
                        textFormat: Text.PlainText
                    }
                    Text {
                        width: parent.width
                        text: home.heroTitle
                        color: Theme.text
                        font { family: Theme.font; pixelSize: Theme.size34; weight: Font.ExtraBold
                               letterSpacing: -0.02 * Theme.size34 }
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }
                    Text {
                        text: home.heroMeta
                        color: Theme.textSecondary
                        font { family: Theme.font; pixelSize: Theme.size13 }
                        textFormat: Text.PlainText
                    }
                    Row {
                        spacing: 10
                        topPadding: 6
                        ActionButton {
                            primary: true
                            text: home.heroPlay
                            iconFill: root.playPath
                            onClicked: home.playHero()
                        }
                        ActionButton {
                            outlined: true
                            text: "Details"
                            onClicked: home.heroDetails()
                        }
                        ActionButton {
                            outlined: true
                            width: Theme.buttonHeight
                            padding: 0
                            iconPath: home.heroSaved ? root.checkPath : root.plusPath
                            Accessible.name: home.heroSaved ? "Remove from Saved" : "Add to library"
                            onClicked: home.heroSave()
                        }
                    }
                }
            }
        }
    }

    // the holiday's lights hang under the top bar, over the page
    Loader {
        objectName: "lights"
        anchors { left: parent.left; right: parent.right; top: parent.top }
        source: home.holiday.lights ? "AniGUI/HolidayLights.qml" : ""
    }
}
