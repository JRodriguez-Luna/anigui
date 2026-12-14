// One of your shows in Search's library section (Search.html): the cover, the title and where you
// are with it. The cover colour shows at once and the picture fades in (Picture); the accent ring
// while the arrow keys are on it.
import QtQuick

Item {
    id: card
    property string title: ""
    property string subtitle: ""
    property string cover: ""
    property string color: ""                   // the cover's colour, until the picture is in
    property bool selected: false
    signal activated()

    height: Theme.libraryCoverHeight + 2 * Theme.libraryCardPad
    Accessible.role: Accessible.Button
    Accessible.name: title
    Accessible.description: subtitle
    Accessible.onPressAction: card.activated()

    Rectangle {
        anchors.fill: parent
        radius: Theme.libraryCardRadius
        color: area.containsMouse ? Theme.surface1 : Theme.libraryCardFill
        border { color: card.selected ? Theme.accent : "transparent"; width: Theme.focusRing }
    }
    Picture {
        id: picture
        x: Theme.libraryCardPad
        anchors.verticalCenter: parent.verticalCenter
        width: Theme.libraryCoverWidth
        height: Theme.libraryCoverHeight
        request: Qt.size(Theme.libraryCoverWidth, Theme.libraryCoverHeight)
        source: card.cover
        color: card.color !== "" ? card.color : Theme.surface2
    }
    Column {
        anchors { left: picture.right; leftMargin: Theme.libraryCoverGap; right: parent.right
                  rightMargin: Theme.libraryCardPad; verticalCenter: parent.verticalCenter }
        spacing: 4
        Text {
            width: parent.width
            text: card.title
            color: Theme.text
            font { family: Theme.font; pixelSize: Theme.size14; weight: Font.DemiBold }
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
        Text {
            width: parent.width
            text: card.subtitle
            color: Theme.textSecondary
            font { family: Theme.font; pixelSize: Theme.size12 }
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: card.activated()
    }
}
