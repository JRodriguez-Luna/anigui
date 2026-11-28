// AniGUI 3.0 player spike: the picture is never dimmed; a soft gradient sits behind the bottom
// 30% only, and the controls float on glass pills (concepts A + B). They fade after 2.5 s still.
// Keys: Space pause · ← → 10 s · F full screen · B blur on/off · D diagnostics · Esc leave full screen
import QtQuick
import QtQuick.Window
import AniGUI.Spike

Window {
    id: win
    width: 1280
    height: 720
    visible: true
    color: "#08090B"
    title: "AniGUI 3.0 player spike"

    property bool controlsShown: true
    property bool blurOn: true
    property bool diagOn: true
    readonly property bool keepControls: video.paused || seek.dragging || overControls

    property bool overControls: false

    function clock(s) {
        if (!(s >= 0)) return "–:––"
        s = Math.floor(s)
        var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60
        return (h > 0 ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (sec < 10 ? "0" : "") + sec
    }
    function poke() {
        controlsShown = true
        hideTimer.restart()
    }

    MpvItem {
        id: video
        objectName: "video"
        anchors.fill: parent
    }

    Timer {
        id: hideTimer
        interval: 2500
        running: true
        onTriggered: if (!win.keepControls) win.controlsShown = false
    }

    MouseArea {                                   // the whole window: wake the controls
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        cursorShape: win.controlsShown ? Qt.ArrowCursor : Qt.BlankCursor
        onPositionChanged: win.poke()
        onClicked: { video.togglePause(); win.poke() }
        onDoubleClicked: win.visibility = (win.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen)
    }

    Item {
        id: chrome
        anchors.fill: parent
        opacity: win.controlsShown || win.keepControls ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }

        Rectangle {                               // concept A: gradient behind the bottom 30% only
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: parent.height * 0.30
            gradient: Gradient {
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, 0.62) }
            }
        }

        Glass {                                   // title pill
            backdrop: video; blur: win.blurOn; radius: 22
            x: 20; y: 20; height: 44
            width: titleText.implicitWidth + 32
            Text {
                id: titleText
                anchors.centerIn: parent
                text: spike.title
                color: "white"
                font.pixelSize: 14
                font.weight: Font.DemiBold
            }
            HoverHandler { onHoveredChanged: win.overControls = hovered }
        }

        Glass {                                   // Skip intro (shown for the first 90 s, as a sample)
            visible: video.position > 3 && video.position < 90
            backdrop: video; blur: win.blurOn; radius: 22
            anchors { right: parent.right; rightMargin: 32; bottom: seek.top; bottomMargin: 18 }
            width: 140; height: 44
            Text { anchors.centerIn: parent; text: "Skip intro"; color: "white"; font.pixelSize: 14; font.weight: Font.DemiBold }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: video.seekBy(85) }
            HoverHandler { onHoveredChanged: win.overControls = hovered }
        }

        Item {                                    // seek bar
            id: seek
            property bool dragging: seekArea.pressed
            anchors { left: parent.left; right: parent.right; leftMargin: 32; rightMargin: 32; bottom: bar.top; bottomMargin: 14 }
            height: 18
            readonly property real frac: video.duration > 0 ? Math.min(1, video.position / video.duration) : 0
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width; height: seekArea.containsMouse || seek.dragging ? 6 : 4; radius: height / 2
                color: Qt.rgba(1, 1, 1, 0.28)
                Behavior on height { NumberAnimation { duration: 120 } }
                Rectangle { width: parent.width * seek.frac; height: parent.height; radius: parent.radius; color: "#FF7A3D" }
            }
            Rectangle {
                x: parent.width * seek.frac - 7; anchors.verticalCenter: parent.verticalCenter
                width: 14; height: 14; radius: 7; color: "white"
            }
            MouseArea {
                id: seekArea
                anchors.fill: parent
                anchors.topMargin: -8; anchors.bottomMargin: -8
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                function go(mx) { if (video.duration > 0) video.seekTo(Math.max(0, Math.min(1, mx / width)) * video.duration) }
                onPressed: (m) => go(m.x)
                onPositionChanged: (m) => { if (pressed) go(m.x); win.poke() }
            }
        }

        Item {
            id: bar
            anchors { left: parent.left; right: parent.right; leftMargin: 32; rightMargin: 32; bottom: parent.bottom; bottomMargin: 24 }
            height: 52

            Glass {
                backdrop: video; blur: win.blurOn
                anchors.left: parent.left
                height: 52
                width: leftRow.implicitWidth + 8
                Row {
                    id: leftRow
                    anchors.centerIn: parent
                    spacing: 2
                    IconButton {
                        label: video.paused ? "Play" : "Pause"
                        fillPath: video.paused ? "M7 4v16l13-8z" : "M7 4h3.5v16H7zM13.5 4H17v16h-3.5z"
                        onClicked: video.togglePause()
                    }
                    IconButton { label: "Back 10 seconds"; path: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"; onClicked: video.seekBy(-10) }
                    IconButton { label: "Forward 10 seconds"; path: "M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5"; onClicked: video.seekBy(10) }
                    IconButton { label: "Volume"; path: "M4 9v6h4l5 4V5L8 9zM16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12" }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        leftPadding: 6; rightPadding: 12
                        text: win.clock(video.position) + " / " + win.clock(video.duration)
                        color: Qt.rgba(1, 1, 1, 0.86)
                        font.pixelSize: 13
                        font.features: { "tnum": 1 }
                    }
                }
                HoverHandler { onHoveredChanged: win.overControls = hovered }
            }

            Glass {
                backdrop: video; blur: win.blurOn
                anchors.right: parent.right
                height: 52
                width: rightRow.implicitWidth + 8
                Row {
                    id: rightRow
                    anchors.centerIn: parent
                    spacing: 2
                    IconButton { label: "Subtitles"; path: "M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM10 10.5a2 2 0 1 0 0 3M17 10.5a2 2 0 1 0 0 3" }
                    IconButton { label: "Episodes"; path: "M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01" }
                    IconButton {
                        label: "Full screen"; path: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"
                        onClicked: win.visibility = (win.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen)
                    }
                }
                HoverHandler { onHoveredChanged: win.overControls = hovered }
            }
        }
    }

    Rectangle {                                   // diagnostics (D)
        visible: win.diagOn
        anchors { right: parent.right; top: parent.top; margins: 16 }
        width: diag.implicitWidth + 24
        height: diag.implicitHeight + 20
        radius: 10
        color: Qt.rgba(0, 0, 0, 0.62)
        Text {
            id: diag
            anchors.centerIn: parent
            color: "white"
            font.family: "Menlo"
            font.pixelSize: 12
            lineHeight: 1.25
            text: "Stream lookup  " + spike.lookup
                + "\nFirst frame    " + spike.firstFrame
                + "\nCPU (app)      " + spike.cpu
                + "\nUI frames/s    " + spike.uiFps
                + "\nVideo          " + (video.stats.size || "–") + " " + (video.stats.codec || "") + " @ " + (video.stats.fps || 0) + " fps"
                + "\nDecoding       " + (video.stats.hwdec || "–")
                + "\nDropped        " + (video.stats.drops !== undefined ? video.stats.drops : "–")
                + "\nRenders/s      " + (video.stats.rendersPerSec !== undefined ? video.stats.rendersPerSec + "  (video " + video.stats.videoPerSec + ")" : "–")
                + "\nGlass blur     " + (win.blurOn ? "on" : "off") + "   (B)"
                + (spike.status ? "\n\n" + spike.status : "")
        }
    }

    Item {
        focus: true
        anchors.fill: parent
        Keys.onPressed: (e) => {
            if (e.key === Qt.Key_Space) { video.togglePause(); win.poke() }
            else if (e.key === Qt.Key_Left) { video.seekBy(-10); win.poke() }
            else if (e.key === Qt.Key_Right) { video.seekBy(10); win.poke() }
            else if (e.key === Qt.Key_F) win.visibility = (win.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen)
            else if (e.key === Qt.Key_Escape && win.visibility === Window.FullScreen) win.visibility = Window.Windowed
            else if (e.key === Qt.Key_B) win.blurOn = !win.blurOn
            else if (e.key === Qt.Key_D) win.diagOn = !win.diagOn
            else return
            e.accepted = true
        }
    }
}
