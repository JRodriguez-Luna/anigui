// A picture from a page's image provider, over its placeholder colour: the colour shows at once
// and the picture fades in over 120 ms when it arrives (Loading.html). The provider rounds the
// corners (the "/r" part), so nothing masks or clips while drawing. `request` is the size asked
// for: keep it steady (a bucket, not the live width) so resizing doesn't load it again.
import QtQuick

Rectangle {
    id: pic
    property string source: ""
    property size request: Qt.size(width, height)
    radius: Theme.radiusM
    color: Theme.surface2

    Image {
        anchors.fill: parent
        source: pic.source ? pic.source + "/r" + Math.round(1000 * pic.radius / Math.max(1, pic.request.width)) : ""
        sourceSize: pic.request
        asynchronous: true
        fillMode: Image.PreserveAspectCrop
        opacity: status === Image.Ready ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.hoverMs; easing.type: Theme.easing } }
    }
}
