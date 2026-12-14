// A show's poster with its title under it (Related, You might also like, Library): the cover colour
// at once, the cover fading in; a badge ("SEQUEL", "★ 88") and 18+ in the corners; your progress
// along the bottom when `progress` is set (Library.html).
import QtQuick

Item {
    id: card
    property string title: ""
    property string subtitle: ""
    property string cover: ""
    property string color: ""
    property string badge: ""
    property bool mature: false
    property real progress: -1                      // 0..1; below 0: no bar
    property size request: Qt.size(150, 225)       // the picture's size asked for: keep it steady
    property int textGap: 8
    property int lineGap: 2                         // the title to the line under it
    property color subtitleColor: Theme.textMuted
    property bool instant: false                    // Picture.instant
    signal activated()
    signal menuRequested()

    width: 150
    height: poster.height + 50
    Accessible.role: Accessible.Button
    Accessible.name: title
    Accessible.onPressAction: card.activated()

    Picture {
        id: poster
        width: card.width
        height: Math.round(width * 1.5)
        request: card.request
        instant: card.instant
        source: card.cover
        color: card.color !== "" ? card.color : Theme.surface2
        scale: area.containsMouse ? 1.03 : 1
        Behavior on scale { NumberAnimation { duration: Theme.hoverMs; easing.type: Theme.easing } }

        // the bar sits inside the rounded corners (as on WideCard)
        Rectangle {
            visible: card.progress >= 0
            x: Theme.radiusM / 2
            width: parent.width - Theme.radiusM
            anchors.bottom: parent.bottom
            height: 3
            color: Theme.progressTrack
            Rectangle {
                width: parent.width * Math.max(0, Math.min(1, card.progress))
                height: parent.height
                color: Theme.accent
            }
        }
        Pill {
            visible: card.badge !== ""
            x: 8
            y: 8
            text: card.badge
            height: 22
            radius: Theme.radiusS
            padding: 8
            color: Qt.rgba(10 / 255, 10 / 255, 15 / 255, 0.78)
            textColor: Theme.text
            size: Theme.size11
            weight: Font.Bold
        }
        Pill {
            visible: card.mature
            anchors.right: parent.right
            anchors.rightMargin: 8
            y: 8
            text: "18+"
            height: 22
            radius: Theme.radiusS
            padding: 7
            color: Theme.mature
            textColor: Theme.white
            size: Theme.size11
            weight: Font.Bold
        }
    }
    Text {
        id: name
        y: poster.height + card.textGap
        width: card.width
        text: card.title
        color: Theme.text
        font.family: Theme.font
        font.pixelSize: Theme.size13
        font.weight: Font.DemiBold
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    Text {
        y: name.y + name.height + card.lineGap
        width: card.width
        text: card.subtitle
        color: card.subtitleColor
        font.family: Theme.font
        font.pixelSize: Theme.size12
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: Qt.PointingHandCursor
        onPressed: (mouse) => { if (mouse.button === Qt.RightButton) card.menuRequested() }   // (as macOS menus open)
        onClicked: (mouse) => { if (mouse.button === Qt.LeftButton) card.activated() }
    }
}
