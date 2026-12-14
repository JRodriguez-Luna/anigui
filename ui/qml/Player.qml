// The 3.0 player (design/3.0/screens/Player): the picture is never dimmed; a soft gradient sits
// behind the bottom 240 px only, and the controls float on frosted-glass pills. They fade out
// 2.5 s after the mouse stops (not while paused, dragging, hovering them, in the menu or during
// Up next). `player` is ui/quick_player.QuickPlayer: state in, actions out (PlayerHost decides).
import QtQuick
import AniGUI
import AniGUI.Video

Item {
    id: root
    width: 1280
    height: 800

    readonly property string mode: player.mode                    // theater | full
    readonly property bool counting: player.countdownSecs >= 0
    property bool shown: true
    property bool overControls: false
    readonly property bool keep: player.paused || player.menuOpen || seekArea.pressed || counting
                                 || overControls

    function clock(s) {
        if (!(s >= 0)) return "--:--"
        s = Math.floor(s)
        var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60
        return (h > 0 ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (sec < 10 ? "0" : "") + sec
    }
    // Where the controls say you are. It holds still while they're hidden: a bar and a clock
    // nobody sees would still make Qt Quick draw, and mpv draw its picture again.
    property real position: -1
    property real buffered: 0
    Binding on position { when: chrome.visible; value: player.position; restoreMode: Binding.RestoreNone }
    Binding on buffered { when: chrome.visible; value: player.buffered; restoreMode: Binding.RestoreNone }

    function poke() { shown = true; hideTimer.restart() }
    function act(name) { poke(); player.act(name) }

    Connections {
        target: player
        function onPoked() { root.poke() }
        function onAccentChanged() { Theme.accent = player.accent }
    }
    Component.onCompleted: { Theme.accent = player.accent; hideTimer.start() }

    MpvItem {
        id: video
        objectName: "video"
        anchors.fill: parent
    }

    Timer {
        id: hideTimer
        interval: Theme.controlsHideMs
        onTriggered: if (root.keep) restart(); else root.shown = false
    }

    // -- the picture: click pauses, double-click goes full screen ------------------------------------
    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: root.mode === "full" && !root.shown ? Qt.BlankCursor : Qt.ArrowCursor
        property bool wasHidden: false
        onPositionChanged: root.poke()
        onPressed: {
            wasHidden = !root.shown
            root.poke()
            player.focusHost()
        }
        onClicked: if (!wasHidden) player.act("play")
        onDoubleClicked: player.act("full")
    }

    // -- everything over the picture -------------------------------------------------------------------
    Item {
        id: chrome
        objectName: "chrome"
        anchors.fill: parent
        opacity: root.shown || root.keep ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.stateMs; easing.type: Theme.easing } }

        Rectangle {                                // concept A: a gradient behind the bottom only
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: Math.min(Theme.gradientHeight, parent.height * 0.3)
            gradient: Gradient {
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 1.0; color: Theme.gradientBottom }
            }
        }

        Glass {                                    // ‹ Show title · Episode 6
            id: backPill
            backdrop: video
            radius: height / 2
            x: 20; y: 20; height: 46
            width: backRow.implicitWidth + 16 + 10 + 2
            Row {
                id: backRow
                x: 11; anchors.verticalCenter: parent.verticalCenter
                spacing: 8
                Icon { path: "m15 18-6-6 6-6"; anchors.verticalCenter: parent.verticalCenter }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: player.showTitle
                    color: Theme.white
                    font { family: Theme.font; pixelSize: Theme.size14; weight: Font.DemiBold }
                }
                Text {
                    visible: player.episodeTitle !== ""
                    anchors.verticalCenter: parent.verticalCenter
                    text: "· " + player.episodeTitle
                    color: Theme.subtitleText
                    font { family: Theme.font; pixelSize: Theme.size14; weight: Font.Medium }
                }
            }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onContainsMouseChanged: root.overControls = containsMouse
                onClicked: root.act("back")
            }
            Accessible.role: Accessible.Button
            Accessible.name: "Back to " + player.showTitle
        }

        Glass {                                    // paused: a big play in the middle
            visible: player.paused
            backdrop: video
            anchors.centerIn: parent
            width: 76; height: 76; radius: 38
            Icon { anchors.centerIn: parent; anchors.horizontalCenterOffset: 2; size: 30; fillPath: "M7 4v16l13-8z" }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.act("play") }
        }

        Item {                                     // seek bar
            id: seek
            anchors { left: parent.left; right: parent.right; leftMargin: 32; rightMargin: 32; bottom: parent.bottom; bottomMargin: 92 }
            height: 16
            readonly property real frac: player.duration > 0 ? Math.max(0, Math.min(1, root.position / player.duration)) : 0
            readonly property real bufFrac: player.duration > 0 ? Math.max(0, Math.min(1, root.buffered / player.duration)) : 0
            readonly property bool hot: seekArea.containsMouse || seekArea.pressed
            Rectangle {
                id: track
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                height: seek.hot ? 6 : 4
                radius: height / 2
                color: Theme.seekTrack
                Behavior on height { NumberAnimation { duration: Theme.hoverMs; easing.type: Theme.easing } }
                Rectangle { width: parent.width * seek.bufFrac; height: parent.height; radius: parent.radius; color: Theme.seekBuffered }
                Repeater {                         // AniSkip: intro, recap, credits
                    model: player.segments
                    Rectangle {
                        x: track.width * Math.max(0, modelData[0] / Math.max(1, player.duration))
                        width: Math.max(2, track.width * (Math.min(player.duration, modelData[1]) - modelData[0]) / Math.max(1, player.duration))
                        height: parent.height
                        color: Theme.seekSegment
                    }
                }
                Rectangle { width: parent.width * seek.frac; height: parent.height; radius: parent.radius; color: Theme.accent }
            }
            Rectangle {
                x: seek.width * seek.frac - 7; anchors.verticalCenter: parent.verticalCenter
                width: 14; height: 14; radius: 7; color: Theme.white
            }
            Rectangle {                            // the time under the pointer
                visible: seekArea.containsMouse && player.duration > 0
                x: Math.max(0, Math.min(seek.width - width, seekArea.mouseX - width / 2))
                y: -30
                width: hoverTime.implicitWidth + 14; height: 22; radius: Theme.radiusS
                color: Theme.surface4
                Text {
                    id: hoverTime
                    anchors.centerIn: parent
                    text: root.clock(Math.max(0, Math.min(1, seekArea.mouseX / seek.width)) * player.duration)
                    color: Theme.text
                    font { family: Theme.font; pixelSize: Theme.size12; weight: Font.DemiBold; features: { "tnum": 1 } }
                }
            }
            MouseArea {
                id: seekArea
                anchors.fill: parent
                anchors.topMargin: -8; anchors.bottomMargin: -8
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                function go(mx) { if (player.duration > 0) player.seek(Math.max(0, Math.min(1, mx / width)) * player.duration) }
                onPressed: (m) => { player.focusHost(); go(m.x) }
                onPositionChanged: (m) => { if (pressed) go(m.x); root.poke() }
                onContainsMouseChanged: root.overControls = containsMouse
            }
            Accessible.role: Accessible.Slider
            Accessible.name: "Seek"
        }

        Item {                                     // the two glass pills
            anchors { left: parent.left; right: parent.right; leftMargin: 32; rightMargin: 32; bottom: parent.bottom; bottomMargin: 24 }
            height: 54

            Glass {
                id: leftPill
                backdrop: video
                anchors.left: parent.left
                height: 54
                width: leftRow.implicitWidth + 10
                Row {
                    id: leftRow
                    x: 5; anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    IconButton {
                        label: player.paused ? "Play" : "Pause"
                        fillPath: player.paused ? "M7 4v16l13-8z" : "M7 4h3.5v16H7zM13.5 4H17v16h-3.5z"
                        onClicked: root.act("play")
                        onHoveredChanged: root.overControls = hovered
                    }
                    IconButton { label: "Back 10 seconds"; path: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"; onClicked: root.act("back10"); onHoveredChanged: root.overControls = hovered }
                    IconButton { label: "Forward 10 seconds"; path: "M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5"; onClicked: root.act("fwd10"); onHoveredChanged: root.overControls = hovered }
                    IconButton { label: "Next episode"; fillPath: "M5 4v16l11-8z"; path: "M19 4v16"; onClicked: root.act("next"); onHoveredChanged: root.overControls = hovered }
                    IconButton {
                        label: player.muted ? "Unmute" : "Mute"
                        path: player.muted ? "M4 9v6h4l5 4V5L8 9zM22 9l-6 6M16 9l6 6" : "M4 9v6h4l5 4V5L8 9zM16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12"
                        onClicked: root.act("mute")
                        onHoveredChanged: root.overControls = hovered
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        leftPadding: 6; rightPadding: 12
                        text: root.clock(root.position) + " / " + root.clock(player.duration)
                              + (player.sleepText ? "   ☾ " + player.sleepText : "")
                        color: Theme.timeText
                        font { family: Theme.font; pixelSize: Theme.size13; features: { "tnum": 1 } }
                    }
                }
            }

            Glass {
                id: rightPill
                backdrop: video
                anchors.right: parent.right
                height: 54
                width: rightRow.implicitWidth + 10
                Row {
                    id: rightRow
                    x: 5; anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    IconButton {
                        id: menuButton
                        label: "Subtitles and more"
                        path: "M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM10 10.5a2 2 0 1 0 0 3M17 10.5a2 2 0 1 0 0 3"
                        onClicked: {
                            var p = menuButton.mapToItem(root, 0, 0)
                            player.menuAt(p.x, p.y, menuButton.width, menuButton.height)
                            root.act("menu")
                        }
                        onHoveredChanged: root.overControls = hovered
                    }
                    IconButton {
                        label: root.mode === "full" ? "Leave full screen" : "Full screen"
                        path: root.mode === "full" ? "M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5" : "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"
                        onClicked: root.act("full")
                        onHoveredChanged: root.overControls = hovered
                    }
                }
            }
        }
    }

    // -- shown whether or not the controls are --------------------------------------------------------
    Glass {                                        // Skip intro / recap / credits
        id: skipButton
        visible: player.skipLabel !== ""
        backdrop: video
        radius: height / 2
        anchors { right: parent.right; rightMargin: 32; bottom: parent.bottom; bottomMargin: 120 }
        height: 44
        width: skipRow.implicitWidth + 36 + 2
        Row {
            id: skipRow
            anchors.centerIn: parent
            spacing: 8
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "Skip " + player.skipLabel
                color: Theme.white
                font { family: Theme.font; pixelSize: Theme.size14; weight: Font.DemiBold }
            }
            Icon { anchors.verticalCenter: parent.verticalCenter; fillPath: "M5 4v16l11-8z"; path: "M19 4v16" }
        }
        MouseArea {
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onContainsMouseChanged: root.overControls = containsMouse
            onClicked: { root.poke(); player.skip() }
        }
        Accessible.role: Accessible.Button
        Accessible.name: "Skip " + player.skipLabel
    }

    Glass {                                        // Up next
        id: upNext
        visible: root.counting
        backdrop: video
        radius: Theme.radiusL
        anchors { right: parent.right; rightMargin: 32; bottom: parent.bottom; bottomMargin: skipButton.visible ? 176 : 120 }
        width: 280; height: 112
        Column {
            anchors { fill: parent; margins: 16 }
            spacing: 6
            Text {
                text: "Up next in " + player.countdownSecs + " s"
                color: Theme.textSecondary
                font { family: Theme.font; pixelSize: Theme.size12; weight: Font.DemiBold }
            }
            Text {
                width: parent.width
                elide: Text.ElideRight
                text: player.nextTitle || player.countdownLabel
                color: Theme.white
                font { family: Theme.font; pixelSize: Theme.size15; weight: Font.DemiBold }
            }
            Row {
                spacing: 8
                topPadding: 4
                Rectangle {
                    width: playNowText.implicitWidth + 28; height: 32; radius: Theme.radiusM
                    color: Theme.accent
                    Text { id: playNowText; anchors.centerIn: parent; text: "Play now"; color: Theme.textOnAccent; font { family: Theme.font; pixelSize: Theme.size13; weight: Font.Bold } }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: player.upNext(true) }
                }
                Rectangle {
                    width: cancelText.implicitWidth + 28; height: 32; radius: Theme.radiusM
                    color: cancelArea.containsMouse ? Theme.hover : "transparent"
                    border.color: Theme.glassLine; border.width: 1
                    Text { id: cancelText; anchors.centerIn: parent; text: "Cancel"; color: Theme.white; font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold } }
                    MouseArea { id: cancelArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: player.upNext(false) }
                }
            }
        }
    }

    Glass {                                        // short messages ("That's the last episode")
        visible: player.message !== ""
        backdrop: video
        radius: height / 2
        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 20 }
        height: 40
        width: messageText.implicitWidth + 36
        Text {
            id: messageText
            anchors.centerIn: parent
            text: player.message
            color: Theme.white
            font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold }
        }
    }
}
