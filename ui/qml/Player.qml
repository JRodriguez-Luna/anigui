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

    readonly property string mode: player.mode                    // theater | full | mini | pop
    readonly property bool small: mode === "mini" || mode === "pop"
    readonly property bool counting: player.countdownSecs >= 0
    property bool shown: true
    property bool overControls: false
    readonly property bool keep: player.paused || player.menuOpen || seekArea.pressed || counting
                                 || overControls || (small && pictureArea.containsMouse)

    function clock(s) {
        if (!(s >= 0)) return "--:--"
        s = Math.floor(s)
        var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60
        return (h > 0 ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (sec < 10 ? "0" : "") + sec
    }
    function poke() { shown = true; hideTimer.restart() }
    function act(name) { poke(); player.act(name) }

    Connections {
        target: player
        function onPoked() { root.poke() }
        function onAccentChanged() { Theme.accent = player.accent }
    }
    Component.onCompleted: { Theme.accent = player.accent; hideTimer.start() }

    Rectangle { anchors.fill: parent; color: Theme.playerBg }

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

    // -- the picture: click pauses, double-click goes full screen, drag moves the small player ------
    MouseArea {
        id: pictureArea
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: root.mode === "full" && !root.shown ? Qt.BlankCursor : Qt.ArrowCursor
        property bool wasHidden: false
        property point pressedAt
        property bool moved: false
        onPositionChanged: (m) => {
            root.poke()
            if (!pressed || !root.small) return
            var g = mapToGlobal(m.x, m.y)
            var dx = g.x - pressedAt.x, dy = g.y - pressedAt.y
            if (!moved && Math.abs(dx) + Math.abs(dy) > 4) {
                moved = true
                if (root.mode === "pop") { player.systemMove(); return }
            }
            if (moved && root.mode === "mini") { player.drag(dx, dy); pressedAt = g }
        }
        onPressed: (m) => {
            wasHidden = !root.shown
            root.poke()
            player.focusHost()
            pressedAt = mapToGlobal(m.x, m.y)
            moved = false
        }
        onReleased: {
            if (!root.small) return
            if (!moved) player.act(root.mode === "pop" ? "play" : "expand")
            else if (root.mode === "pop") player.act("moved")
        }
        onClicked: if (!root.small && !wasHidden) player.act("play")
        onDoubleClicked: {
            if (root.mode === "pop") player.act("popin")
            else if (root.mode !== "mini") player.act("full")
        }
        onExited: if (root.mode === "pop" && !root.keep) root.shown = false
    }

    // -- everything over the picture -------------------------------------------------------------------
    Item {
        id: chrome
        anchors.fill: parent
        opacity: root.shown || root.keep ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.stateMs; easing.type: Theme.easing } }

        Rectangle {                                // concept A: a gradient behind the bottom only
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: root.small ? parent.height * 0.5 : Math.min(Theme.gradientHeight, parent.height * 0.3)
            gradient: Gradient {
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 1.0; color: Theme.gradientBottom }
            }
        }

        // ---- show page and full screen (the design) ----
        Glass {                                    // ‹ Show title · Episode 6
            id: backPill
            visible: !root.small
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
            visible: !root.small && player.paused
            backdrop: video
            anchors.centerIn: parent
            width: 76; height: 76; radius: 38
            Icon { anchors.centerIn: parent; anchors.horizontalCenterOffset: 2; size: 30; fillPath: "M7 4v16l13-8z" }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.act("play") }
        }

        Item {                                     // seek bar
            id: seek
            visible: !root.small
            anchors { left: parent.left; right: parent.right; leftMargin: 32; rightMargin: 32; bottom: parent.bottom; bottomMargin: 92 }
            height: 16
            readonly property real frac: player.duration > 0 ? Math.max(0, Math.min(1, player.position / player.duration)) : 0
            readonly property real bufFrac: player.duration > 0 ? Math.max(0, Math.min(1, player.buffered / player.duration)) : 0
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
            visible: !root.small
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
                        text: root.clock(player.position) + " / " + root.clock(player.duration)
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
                    IconButton { label: "Episodes"; path: "M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01"; onClicked: root.act("list"); onHoveredChanged: root.overControls = hovered }
                    IconButton {
                        label: "Picture in picture"
                        path: "M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM13 11h5a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1z"
                        onClicked: root.act("popout")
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

        // ---- the mini-player and the floating window ----
        Item {
            visible: root.small
            anchors.fill: parent
            IconButton {
                x: 6; y: 6
                label: root.mode === "pop" ? "Back into AniGUI" : "Open the show"
                path: root.mode === "pop" ? "M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7" : "M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"
                onClicked: root.act(root.mode === "pop" ? "popin" : "expand")
            }
            Text {
                visible: root.mode === "pop" && root.width >= 380
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: 19 }
                width: parent.width - 120
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                text: player.title
                color: Theme.timeText
                font { family: Theme.font; pixelSize: Theme.size12; weight: Font.DemiBold }
            }
            IconButton {
                visible: root.mode === "mini"
                anchors { right: parent.right; rightMargin: 46; top: parent.top; topMargin: 6 }
                label: "Picture in picture"
                path: "M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM13 11h5a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1z"
                onClicked: root.act("popout")
            }
            IconButton {
                anchors { right: parent.right; rightMargin: 6; top: parent.top; topMargin: 6 }
                label: "Close the player"
                path: "M6 6l12 12M18 6 6 18"
                onClicked: root.act("close")
            }
            Row {
                anchors.centerIn: parent
                spacing: root.width >= 420 ? 28 : 18
                IconButton {
                    visible: root.mode === "pop" && root.width >= 300
                    anchors.verticalCenter: parent.verticalCenter
                    label: "Back 10 seconds"; path: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"
                    onClicked: root.act("back10")
                }
                Glass {
                    backdrop: video
                    anchors.verticalCenter: parent.verticalCenter
                    width: root.width < 420 ? 56 : 64; height: width; radius: width / 2
                    Icon {
                        anchors.centerIn: parent
                        anchors.horizontalCenterOffset: player.paused ? 2 : 0
                        size: 24
                        fillPath: player.paused ? "M7 4v16l13-8z" : "M7 4h3.5v16H7zM13.5 4H17v16h-3.5z"
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.act("play") }
                }
                IconButton {
                    visible: root.mode === "pop" && root.width >= 300
                    anchors.verticalCenter: parent.verticalCenter
                    label: "Forward 10 seconds"; path: "M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5"
                    onClicked: root.act("fwd10")
                }
            }
            Rectangle {                            // a thin bar along the bottom
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 8 }
                height: 3; radius: 1.5
                color: Theme.seekTrack
                Rectangle { width: parent.width * seek.frac; height: parent.height; radius: parent.radius; color: Theme.accent }
            }
        }
    }

    // -- shown whether or not the controls are --------------------------------------------------------
    Glass {                                        // Skip intro / recap / credits
        id: skipButton
        visible: player.skipLabel !== "" && root.mode !== "mini"
        backdrop: video
        radius: height / 2
        anchors { right: parent.right; rightMargin: 32; bottom: parent.bottom; bottomMargin: root.small ? 16 : 120 }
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
        visible: root.counting && !root.small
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

    Rectangle {                                    // Up next, in the mini-player: one line
        visible: root.counting && root.small
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 8; bottomMargin: 16 }
        height: 30; radius: Theme.radiusS
        color: Theme.surface4
        Text {
            anchors { fill: parent; leftMargin: 10; rightMargin: 10 }
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            text: "Up next: " + player.countdownLabel + " in " + player.countdownSecs + " s"
            color: Theme.text
            font { family: Theme.font; pixelSize: Theme.size12; weight: Font.DemiBold }
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: player.upNext(true) }
    }

    Glass {                                        // short messages ("That's the last episode")
        visible: player.message !== "" && root.mode !== "mini"
        backdrop: video
        radius: height / 2
        anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: root.small ? 52 : 20 }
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
