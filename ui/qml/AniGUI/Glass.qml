// A frosted-glass pill (Player.html .glass): the picture behind it blurred 20 px, a light tint
// and a hairline. `backdrop` is the item to blur (the video); with no backdrop it's tint only.
import QtQuick
import QtQuick.Effects

Item {
    id: glass
    property Item backdrop
    property real radius: Theme.radiusL
    default property alias content: holder.data

    ShaderEffectSource {
        id: behind
        visible: false
        sourceItem: glass.backdrop
        live: true
        sourceRect: {
            var p = glass.backdrop ? glass.mapToItem(glass.backdrop, 0, 0) : Qt.point(0, 0)
            return Qt.rect(p.x, p.y, glass.width, glass.height)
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
        visible: glass.backdrop !== null
        source: behind
        autoPaddingEnabled: false
        blurEnabled: true
        blur: 1.0
        blurMax: Theme.glassBlur * 2
        maskEnabled: true
        maskSource: mask
    }

    Rectangle {
        anchors.fill: parent
        radius: glass.radius
        color: Theme.glassFill
        border.color: Theme.glassLine
        border.width: 1
    }

    Item {
        id: holder
        anchors.fill: parent
    }
}
