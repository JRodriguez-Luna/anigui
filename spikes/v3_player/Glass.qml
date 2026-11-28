// A frosted-glass pill: a blurred copy of the picture behind it, a light tint and a hairline.
// `backdrop` is the item to blur (the video); `blur` switches the real blur off to compare cost.
import QtQuick
import QtQuick.Effects

Item {
    id: glass
    property Item backdrop
    property bool blur: true
    property real radius: 16
    default property alias content: holder.data

    // what lies behind the pill, re-taken every frame the video changes
    ShaderEffectSource {
        id: behind
        visible: false
        sourceItem: glass.blur ? glass.backdrop : null
        live: true
        hideSource: false
        sourceRect: {
            // re-evaluated whenever the pill moves or resizes
            var p = glass.backdrop ? glass.mapToItem(glass.backdrop, 0, 0) : Qt.point(0, 0)
            return Qt.rect(p.x + 0 * glass.x + 0 * glass.width, p.y + 0 * glass.y + 0 * glass.height,
                           glass.width, glass.height)
        }
    }

    Rectangle {
        id: mask
        anchors.fill: parent
        radius: glass.radius
        visible: false
        layer.enabled: true
    }

    MultiEffect {
        anchors.fill: parent
        visible: glass.blur
        source: behind
        autoPaddingEnabled: false
        blurEnabled: true
        blur: 1.0
        blurMax: 48
        saturation: 0.2
        maskEnabled: true
        maskSource: mask
    }

    Rectangle {                      // tint + hairline (all that shows when blur is off)
        anchors.fill: parent
        radius: glass.radius
        color: glass.blur ? Qt.rgba(0.12, 0.13, 0.15, 0.30) : Qt.rgba(0.12, 0.13, 0.15, 0.55)
        border.color: Qt.rgba(1, 1, 1, 0.16)
        border.width: 1
    }

    Item {
        id: holder
        anchors.fill: parent
    }
}
