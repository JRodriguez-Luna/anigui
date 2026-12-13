// A picture over its placeholder colour: the colour shows at once and the picture fades in over
// 120 ms when it arrives (Loading.html). `source` is a key from the page's `pictures`
// (show_view.ShowPictures), which hands back a finished file: cropped to the size asked for, corners
// already rounded, so nothing masks or clips while drawing and Qt decodes it without Python.
// `request` is the size asked for: keep it steady (a bucket, not the live width) so resizing
// doesn't make the picture again. `instant`: a picture already on disk when the page first draws
// is read right away and shown in that first frame, with no fade (Home at launch).
import QtQuick

Rectangle {
    id: pic
    property string source: ""
    property size request: Qt.size(width, height)
    property int arrivals: 0            // pictures.ready for this source: ask for the file again
    property bool instant: false
    radius: Theme.radiusM
    color: Theme.surface2

    Connections {
        target: pictures
        function onReady(key) { if (key === pic.source) pic.arrivals += 1 }
    }

    Image {
        anchors.fill: parent
        source: {
            pic.arrivals                // (read, so the answer is asked again when it changes)
            if (pic.source === "")
                return ""
            const dpr = Screen.devicePixelRatio
            return pictures.file(pic.source, Math.round(pic.request.width * dpr), Math.round(pic.request.height * dpr),
                                 Math.round(1000 * pic.radius / Math.max(1, pic.request.width)))
        }
        sourceSize: pic.request
        asynchronous: !pic.instant
        fillMode: Image.PreserveAspectCrop
        opacity: status === Image.Ready ? 1 : 0
        Behavior on opacity {
            enabled: !pic.instant
            NumberAnimation { duration: Theme.hoverMs; easing.type: Theme.easing }
        }
    }
}
