// One episode (Show.html's grid): the still with its badges and progress bar, then "Episode 6 ·
// 9 min left" and the title. The ring marks Up next and the one playing (accent) or the one you
// jumped to (white). No still: the show's banner, darkened, with the number. Coming soon is faded
// and can't be played. "Starting…" shows only after 400 ms, so a fast start never flashes it.
import QtQuick

Item {
    id: tile
    property string number: ""
    property string title: ""
    property string watch: "new"          // new | progress | watched
    property real fraction: 0
    property string busy: ""
    property bool upNext: false
    property bool playing: false
    property string still: ""
    property bool hit: false
    property string kind: ""              // filler | recap
    property string upcoming: ""
    property bool christmas: false
    property string saved: ""
    property string label: ""
    property bool isNew: false
    property string tileArt: ""
    property string tileColor: ""
    property bool holiday: false
    property size request: Qt.size(320, 180)
    property bool busyShown: false
    signal activated()
    signal menuRequested()
    signal pointer(bool inside)

    readonly property bool soon: upcoming !== ""
    readonly property bool watched: watch === "watched"
    readonly property bool lit: upNext || playing || busy !== ""
    readonly property bool hovered: area.containsMouse

    implicitHeight: stillBox.height + Theme.tileText
    Accessible.role: Accessible.Button
    Accessible.name: label + (title ? ": " + title : "")
    Accessible.onPressAction: if (!soon) tile.activated()

    onBusyChanged: {
        busyShown = false
        if (busy !== "") busyTimer.restart(); else busyTimer.stop()
    }
    Timer {
        id: busyTimer
        interval: Theme.busyDelayMs
        onTriggered: tile.busyShown = true
    }

    Picture {
        id: stillBox
        width: tile.width
        height: Math.round(width * 9 / 16)
        request: tile.request
        source: tile.still !== "" ? tile.still : tile.tileArt
        color: tile.tileColor !== "" ? Qt.darker(tile.tileColor, 2.6) : Theme.surface2
        opacity: tile.soon ? 0.35 : 1

        Rectangle {                                     // no still: the banner, darkened, and the number
            visible: tile.still === ""
            anchors.fill: parent
            radius: parent.radius
            color: tile.tileArt !== "" ? Qt.rgba(8 / 255, 8 / 255, 12 / 255, 0.62) : "transparent"
            Text {
                anchors.centerIn: parent
                text: tile.number
                color: Qt.rgba(1, 1, 1, 0.92)
                font.family: Theme.font
                font.pixelSize: Theme.size34
                font.weight: Font.Black
            }
        }
    }

    Row {                                               // New, Filler / Recap, Christmas
        x: 8
        y: 8
        spacing: 6
        Pill {
            visible: tile.isNew
            text: "New"
            height: 22
            radius: Theme.radiusS
            padding: 8
            color: Theme.accent
            textColor: Theme.textOnAccent
            size: Theme.size11
            weight: Font.Bold
        }
        Pill {
            visible: tile.kind !== ""
            text: tile.kind === "filler" ? "Filler" : "Recap"
            height: 22
            radius: Theme.radiusS
            padding: 8
            color: tile.kind === "filler" ? Theme.filler : Theme.recap
            textColor: tile.kind === "filler" ? Theme.fillerText : Theme.recapText
            size: Theme.size11
            weight: Font.Bold
        }
        Pill {
            visible: tile.christmas && tile.holiday
            text: "🎄 Christmas"
            height: 22
            radius: Theme.radiusS
            padding: 8
            color: Qt.rgba(10 / 255, 10 / 255, 15 / 255, 0.78)
            textColor: Theme.text
            size: Theme.size11
            weight: Font.Bold
        }
    }
    Pill {                                              // Downloads
        visible: tile.saved !== ""
        anchors.right: stillBox.right
        anchors.rightMargin: 8
        y: 8
        text: tile.saved
        height: 22
        radius: Theme.radiusS
        padding: 8
        color: Qt.rgba(10 / 255, 10 / 255, 15 / 255, 0.78)
        textColor: tile.saved === "⬇ Saved" ? Theme.good : Theme.white
        size: Theme.size11
        weight: Font.Bold
    }
    Pill {
        visible: tile.soon
        anchors.horizontalCenter: stillBox.horizontalCenter
        anchors.bottom: stillBox.bottom
        anchors.bottomMargin: 10
        text: "Coming soon"
        height: 22
        radius: Theme.radiusS
        padding: 8
        color: Qt.rgba(10 / 255, 10 / 255, 15 / 255, 0.78)
        textColor: Theme.accent
        size: Theme.size11
        weight: Font.Bold
    }

    Rectangle {                                         // how far you are
        readonly property bool shown: tile.watched || tile.watch === "progress" || (tile.playing && tile.fraction > 0)
        visible: shown
        x: 4
        y: stillBox.height - 3
        height: 3
        radius: 1.5
        width: (stillBox.width - 8) * (tile.watched ? 1 : Math.max(0.04, Math.min(1, tile.fraction)))
        color: tile.watched && !tile.playing ? Theme.watchedBar : Theme.accent
    }

    Loader {                                            // pointing at it: play
        active: tile.hovered && !tile.soon && !tile.busyShown
        anchors.fill: stillBox
        sourceComponent: Rectangle {
            radius: Theme.radiusM
            color: Theme.scrim
            Rectangle {
                anchors.centerIn: parent
                width: 40
                height: 40
                radius: 20
                color: Theme.accent
                Icon {
                    anchors.centerIn: parent
                    fillPath: "M7 4v16l13-8z"
                    color: Theme.textOnAccent
                    size: 18
                }
            }
        }
    }

    Rectangle {                                         // the ring
        visible: tile.lit || tile.hit || (tile.hovered && !tile.soon)
        anchors.fill: stillBox
        radius: Theme.radiusM
        color: "transparent"
        border.width: tile.lit || tile.hit ? 2 : 1
        border.color: tile.lit ? Theme.accent : (tile.hit ? Theme.text : Theme.line2)
    }

    Text {
        id: line
        y: stillBox.height + 8
        width: tile.width
        text: tile.busyShown ? "Episode " + tile.number + " · " + tile.busy : tile.label
        color: tile.lit ? Theme.accent : (tile.watched || tile.soon ? Theme.textMuted : Theme.textSecondary)
        font.family: Theme.font
        font.pixelSize: Theme.size12
        font.weight: Font.DemiBold
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }
    Text {
        y: line.y + line.height + 2
        width: tile.width
        text: tile.title
        color: tile.watched || tile.soon ? Theme.textSecondary : Theme.text
        font.family: Theme.font
        font.pixelSize: Theme.size13
        font.weight: Font.DemiBold
        elide: Text.ElideRight
        textFormat: Text.PlainText
    }

    MouseArea {
        id: area
        width: tile.width
        height: tile.height
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: tile.soon ? Qt.ArrowCursor : Qt.PointingHandCursor
        onContainsMouseChanged: tile.pointer(containsMouse)
        onPressed: (mouse) => { if (mouse.button === Qt.RightButton) tile.menuRequested() }   // (a Mac menu opens on press)
        onClicked: (mouse) => { if (mouse.button === Qt.LeftButton && !tile.soon) tile.activated() }
    }
}
