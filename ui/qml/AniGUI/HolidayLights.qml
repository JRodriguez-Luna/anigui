// A holiday package's lights along the top of Home (Main-Christmas.html): one picture repeated
// across, and the twinkle, an opacity fade on the glow picture over it. Loaded only while a package
// with lights is on. `home.effects`: "running" fades, "paused" holds the fade where it is, "still"
// (Reduce motion) never starts it.
import QtQuick

Item {
    id: lights
    readonly property var spec: home.holiday.lights
    readonly property var twinkle: spec.twinkle
    height: spec.height

    Image {
        anchors.fill: parent
        source: lights.spec.picture
        fillMode: Image.TileHorizontally
        horizontalAlignment: Image.AlignLeft
        sourceSize.height: lights.height
        smooth: true
    }
    Image {
        id: glow
        visible: lights.twinkle !== undefined
        anchors.fill: parent
        source: visible ? lights.twinkle.picture : ""
        fillMode: Image.TileHorizontally
        horizontalAlignment: Image.AlignLeft
        sourceSize.height: lights.height
        opacity: visible ? lights.twinkle.high : 0

        SequentialAnimation on opacity {
            running: glow.visible && home.effects !== "still"
            paused: home.effects === "paused"
            loops: Animation.Infinite
            NumberAnimation { to: lights.twinkle.low; duration: lights.twinkle.ms; easing.type: Easing.InOutSine }
            NumberAnimation { to: lights.twinkle.high; duration: lights.twinkle.ms; easing.type: Easing.InOutSine }
        }
    }
}
