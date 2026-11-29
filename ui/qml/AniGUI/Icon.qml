// An icon from the design's SVG paths (24×24 grid): strokes 1.8 px, round caps and joins, white.
import QtQuick
import QtQuick.Shapes

Shape {
    id: icon
    property string path: ""             // stroked
    property string fillPath: ""         // filled (play, pause, next)
    property color color: Theme.white
    property int size: Theme.icon
    width: size
    height: size
    preferredRendererType: Shape.CurveRenderer
    transform: Scale { xScale: icon.size / 24; yScale: icon.size / 24 }

    ShapePath {
        strokeColor: icon.path ? icon.color : "transparent"
        strokeWidth: Theme.iconStroke
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        joinStyle: ShapePath.RoundJoin
        PathSvg { path: icon.path || "M0 0" }
    }
    ShapePath {
        strokeColor: "transparent"
        fillColor: icon.fillPath ? icon.color : "transparent"
        PathSvg { path: icon.fillPath || "M0 0" }
    }
}
