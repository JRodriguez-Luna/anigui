// A Continue watching card (Main.html): a 16:9 picture with your progress along its bottom, the
// show's title under it and "Ep 6 · 9 min left" at the right. The cover colour shows at once.
import QtQuick

Item {
    id: card
    property string title: ""
    property string subtitle: ""
    property string picture: ""
    property string color: ""
    property real progress: -1            // 0..1; below 0: no bar
    property bool mature: false
    property size request: Qt.size(256, 144)
    property bool instant: false                    // Picture.instant
    signal activated()
    signal menuRequested()
    signal hovered(bool inside)

    width: 230
    height: still.height + 8 + name.height
    Accessible.role: Accessible.Button
    Accessible.name: title
    Accessible.description: subtitle
    Accessible.onPressAction: card.activated()

    Picture {
        id: still
        width: card.width
        height: Math.round(width * 9 / 16)
        request: card.request
        instant: card.instant
        source: card.picture
        color: card.color !== "" ? card.color : Theme.surface2

        // the bar sits inside the rounded corners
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
        y: still.height + 8
        width: card.width - left.implicitWidth - 8
        text: card.title
        color: Theme.text
        font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold }
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    Text {
        id: left
        y: name.y
        anchors.right: parent.right
        text: card.subtitle
        color: Theme.textSecondary
        font { family: Theme.font; pixelSize: Theme.size13 }
        textFormat: Text.PlainText
    }
    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: Qt.PointingHandCursor
        onContainsMouseChanged: card.hovered(containsMouse)
        onPressed: (mouse) => { if (mouse.button === Qt.RightButton) card.menuRequested() }
        onClicked: (mouse) => { if (mouse.button === Qt.LeftButton) card.activated() }
    }
}
