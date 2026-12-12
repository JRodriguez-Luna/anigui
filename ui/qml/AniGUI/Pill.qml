// A rounded label (Show.html .pill): genres and studio on the header, content notes, small badges
// on a still ("New", "Filler") with a smaller height and radius.
import QtQuick

Rectangle {
    id: pill
    property alias text: label.text
    property color textColor: Theme.pillText
    property int size: Theme.size12
    property int weight: Font.Normal
    property int padding: 12
    height: Theme.pillHeight
    width: label.implicitWidth + 2 * padding
    radius: height / 2
    color: Theme.pillFill

    Text {
        id: label
        anchors.centerIn: parent
        color: pill.textColor
        font.family: Theme.font
        font.pixelSize: pill.size
        font.weight: pill.weight
        textFormat: Text.PlainText
    }
}
