// Measuring only: the video and a one-line readout, no controls.
import QtQuick
import QtQuick.Window
import AniGUI.Spike

Window {
    width: 1280
    height: 720
    visible: true
    color: "#08090B"
    title: "AniGUI 3.0 player spike (bare)"
    MpvItem { objectName: "video"; anchors.fill: parent }
    Text {
        x: 16; y: 16
        color: "white"
        font.pixelSize: 12
        text: "CPU " + spike.cpu + "   UI fps " + spike.uiFps + "   " + spike.firstFrame
    }
}
