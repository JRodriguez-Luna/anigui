// A stroke icon drawn from an SVG path (24×24 grid), white by default.
import QtQuick

Image {
    id: icon
    property string path: ""
    property string fillPath: ""          // filled shapes (play, pause, next)
    property color color: "white"
    property int size: 20
    width: size
    height: size
    sourceSize: Qt.size(size * 2, size * 2)
    smooth: true
    source: {
        var c = "rgb(" + Math.round(color.r * 255) + "," + Math.round(color.g * 255) + "," + Math.round(color.b * 255) + ")"
        var svg = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'>"
            + (path ? "<path d='" + path + "' fill='none' stroke='" + c + "' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'/>" : "")
            + (fillPath ? "<path d='" + fillPath + "' fill='" + c + "'/>" : "")
            + "</svg>"
        return "data:image/svg+xml;utf8," + encodeURIComponent(svg)
    }
}
