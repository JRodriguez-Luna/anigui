// AniGUI 3.0's Show screen (design/3.0/screens/Show). `show` is ui/show_view.ShowModel (state in,
// actions out) and `episodes` its EpisodeListModel. The page scrolls as one: the tinted header,
// the tabs and the toolbar are the grid's header, so the grid stays virtualised however long the
// show is (One Piece: one list, no pages). Once the header has scrolled away a compact bar keeps
// Back and Play in reach. Nothing animates or ticks while nothing changes.
import QtQuick
import AniGUI

Rectangle {
    id: root
    width: 1280
    height: 800
    color: Theme.bg

    readonly property string backPath: "m15 18-6-6 6-6"
    readonly property string playPath: "M7 4v16l13-8z"
    readonly property string checkPath: "m5 12 5 5L20 7"
    readonly property string plusPath: "M12 5v14M5 12h14"
    readonly property string listPath: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"
    readonly property string gearPath: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"

    // the grid: as many columns of at least 200 px as fit, the tiles stretched to fill the row
    readonly property int columns: Math.max(2, Math.floor((width - 2 * Theme.pagePad + Theme.tileGap)
                                                          / (Theme.tileMinWidth + Theme.tileGap)))
    readonly property real tileWidth: (width - 2 * Theme.pagePad - (columns - 1) * Theme.tileGap) / columns
    readonly property size stillRequest: Qt.size(Math.ceil(tileWidth / 64) * 64, Math.ceil(tileWidth / 64) * 36)
    readonly property real scrolled: grid.contentY - grid.originY
    readonly property bool compact: grid.headerItem !== null && scrolled > grid.headerItem.heroHeight - Theme.stickyHeight

    // which 100-episode range is on screen (the chips; the stills load a range at a time)
    function rangeOf(row) {
        var r = 0
        for (var i = 0; i < show.ranges.length; i++)
            if (show.ranges[i].row <= row) r = i
        return r
    }
    // a row brought into view sits this far below the top, clear of the sticky bar; the range
    // probe looks just below it, so it reads the row you were taken to
    readonly property int rowInset: Theme.stickyHeight + 12
    readonly property int topRow: grid.count ? grid.indexAt(Theme.pagePad + 4, grid.contentY + rowInset + 4) : -1
    readonly property int bottomRow: grid.count ? grid.indexAt(Theme.pagePad + 4, grid.contentY + grid.height - 8) : -1
    readonly property int currentRange: rangeOf(Math.max(0, topRow))
    readonly property int lastRange: bottomRow >= 0 ? rangeOf(bottomRow) : currentRange
    onCurrentRangeChanged: show.rangeInView(currentRange)
    onLastRangeChanged: show.rangeInView(lastRange)

    // until you scroll, the page stays at its top while the header settles (the toolbar and
    // details arrive after the first paint; a grid keeps its rows still and would push the header up)
    property bool userMoved: false

    function toTop() { grid.contentY = grid.originY }
    function stayAtTop() { if (!userMoved) toTop() }

    // another tab: the tabs stay where they were (or just under the compact bar)
    property real keepScroll: 0
    function keepTabs() { grid.contentY = grid.originY + keepScroll }

    function bringIntoView(row, mode) {
        userMoved = true
        grid.positionViewAtIndex(row, mode)
        if (mode === GridView.Beginning)
            grid.contentY = Math.max(grid.originY, grid.contentY - rowInset)
    }

    Connections {
        target: show
        function onAccentChanged() { Theme.accent = show.accent }
        function onScrollTo(row) {
            if (row < 0) { root.userMoved = false; root.toTop() }
            else root.bringIntoView(row, GridView.Center)
        }
        function onBowPop() { bow.pop() }
        function onTabChanged() {
            var hero = grid.headerItem ? grid.headerItem.heroHeight : 0
            root.keepScroll = Math.min(root.scrolled, hero - Theme.stickyHeight)
            Qt.callLater(root.keepTabs)
        }
    }
    Component.onCompleted: Theme.accent = show.accent

    GridView {
        id: grid
        objectName: "grid"
        anchors.fill: parent
        model: show.tab === "episodes" ? episodes : null
        cellWidth: root.tileWidth + Theme.tileGap
        cellHeight: Math.round(root.tileWidth * 9 / 16) + Theme.tileText + Theme.tileRowGap
        boundsBehavior: Flickable.StopAtBounds
        reuseItems: true
        cacheBuffer: cellHeight * 2
        header: pageHeader
        footer: pageFooter
        onMovementStarted: root.userMoved = true

        delegate: Item {
            id: cell
            required property string number
            required property string title
            required property string watch
            required property real fraction
            required property string busy
            required property bool upNext
            required property bool playing
            required property string still
            required property bool hit
            required property string kind
            required property string upcoming
            required property bool christmas
            required property string saved
            required property string label
            required property bool isNew
            width: grid.cellWidth
            height: grid.cellHeight

            EpisodeTile {
                objectName: "tile-" + cell.number
                x: Theme.pagePad
                width: root.tileWidth
                height: grid.cellHeight - Theme.tileRowGap
                request: root.stillRequest
                number: cell.number
                title: cell.title
                watch: cell.watch
                fraction: cell.fraction
                busy: cell.busy
                upNext: cell.upNext
                playing: cell.playing
                still: cell.still
                hit: cell.hit
                kind: cell.kind
                upcoming: cell.upcoming
                christmas: cell.christmas
                saved: cell.saved
                label: cell.label
                isNew: cell.isNew
                tileArt: show.tileArt
                tileColor: show.tileColor
                holiday: show.holiday
                onActivated: show.playEpisode(cell.number)
                onMenuRequested: show.episodeMenu(cell.number)
                onPointer: (inside) => show.hoverEpisode(cell.number, inside)
            }
        }
    }

    // -- everything above the grid ------------------------------------------------------------------
    Component {
        id: pageHeader
        Column {
            id: page
            width: grid.width
            property alias heroHeight: hero.height
            property alias libraryButton: libraryButton
            onHeightChanged: if (!root.userMoved) Qt.callLater(root.stayAtTop)

            Rectangle {                                     // tinted with the cover's colour
                id: hero
                objectName: "hero"
                width: parent.width
                height: Math.max(Theme.headerTop + Theme.coverHeight + Theme.headerBottom,
                                 Theme.headerTop + info.implicitHeight + Theme.headerBottom + 4)
                color: show.wash

                Item {
                    id: back
                    x: Theme.pagePad - 4
                    y: 16
                    width: backRow.implicitWidth + 12
                    height: 32
                    Accessible.role: Accessible.Button
                    Accessible.name: "Back"
                    Accessible.onPressAction: show.back()
                    Row {
                        id: backRow
                        x: 4
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 4
                        Icon {
                            anchors.verticalCenter: parent.verticalCenter
                            path: root.backPath
                            color: backArea.containsMouse ? Theme.text : show.tintText
                            size: 18
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: "Back"
                            color: backArea.containsMouse ? Theme.text : show.tintText
                            font.family: Theme.font
                            font.pixelSize: Theme.size13
                        }
                    }
                    MouseArea {
                        id: backArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: show.back()
                    }
                }

                Picture {
                    id: cover
                    objectName: "cover"
                    x: Theme.pagePad
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: Theme.headerBottom
                    width: Theme.coverWidth
                    height: Theme.coverHeight
                    request: Qt.size(Theme.coverWidth, Theme.coverHeight)
                    source: show.coverSource
                    color: show.coverColor !== "" ? show.coverColor : show.washRaised
                }

                Column {
                    id: info
                    anchors.left: cover.right
                    anchors.leftMargin: 28
                    anchors.right: parent.right
                    anchors.rightMargin: Theme.pagePad
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: Theme.headerBottom + 4
                    spacing: 10

                    Text {
                        objectName: "title"
                        width: parent.width
                        text: show.title
                        color: Theme.text
                        font.family: Theme.font
                        font.pixelSize: Theme.size34
                        font.weight: Font.ExtraBold
                        font.letterSpacing: -0.02 * Theme.size34
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }
                    Row {
                        spacing: 8
                        visible: show.meta !== "" || show.mature
                        Pill {
                            visible: show.mature
                            anchors.verticalCenter: parent.verticalCenter
                            text: "18+"
                            height: 20
                            radius: 5
                            padding: 7
                            color: Theme.mature
                            textColor: Theme.white
                            size: Theme.size11
                            weight: Font.Bold
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: show.meta
                            color: show.tintText
                            font.family: Theme.font
                            font.pixelSize: Theme.size13
                            textFormat: Text.PlainText
                        }
                    }
                    Row {
                        spacing: 8
                        visible: show.genres.length > 0
                        Repeater {
                            model: show.genres
                            Pill { required property string modelData; text: modelData }
                        }
                    }
                    Row {
                        topPadding: 8
                        spacing: 10
                        ActionButton {
                            primary: true
                            iconFill: root.playPath
                            text: show.playLabel
                            enabled: show.playEnabled
                            onClicked: show.play()
                        }
                        Item {
                            visible: show.rewatching
                            width: stopText.implicitWidth + 8
                            height: Theme.buttonHeight
                            Accessible.role: Accessible.Button
                            Accessible.name: "Stop rewatching"
                            Accessible.onPressAction: show.stopRewatch()
                            Text {
                                id: stopText
                                anchors.centerIn: parent
                                text: "Stop rewatching"
                                color: stopArea.containsMouse ? Theme.text : show.tintText
                                font.family: Theme.font
                                font.pixelSize: Theme.size13
                                font.underline: stopArea.containsMouse
                            }
                            MouseArea {
                                id: stopArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: show.stopRewatch()
                            }
                        }
                        Segmented {
                            name: "Audio"
                            options: [{ label: "Sub", value: false }, { label: "Dub", value: true }]
                            current: show.dub
                            offText: show.tintText
                            onChosen: (value) => show.setDub(value)
                        }
                        ActionButton {
                            id: libraryButton
                            iconPath: show.inLibrary ? root.checkPath : root.plusPath
                            text: show.inLibrary ? "In library" : "Add to library"
                            enabled: show.canSave
                            onClicked: show.toggleLibrary()
                        }
                        ActionButton {
                            iconPath: root.listPath
                            text: show.listsText
                            enabled: show.canSave
                            onClicked: show.openLists()
                        }
                    }
                }
            }

            Item {                                          // Episodes · Details · Related
                width: parent.width
                height: Theme.tabsHeight
                Tabs {
                    x: Theme.pagePad
                    options: [{ label: "Episodes", value: "episodes" }, { label: "Details", value: "details" },
                              { label: "Related", value: "related" }]
                    current: show.tab
                    onChosen: (value) => show.setTab(value)
                }
                Text {
                    objectName: "watched"
                    anchors.right: parent.right
                    anchors.rightMargin: Theme.pagePad
                    anchors.verticalCenter: parent.verticalCenter
                    text: show.status !== "" ? show.status : show.watchedLine
                    color: Theme.textSecondary
                    font.family: Theme.font
                    font.pixelSize: Theme.size13
                }
                Rectangle {
                    anchors.bottom: parent.bottom
                    width: parent.width
                    height: 1
                    color: Theme.surface4
                }
            }

            Column {                                        // the grid's toolbar
                visible: show.tab === "episodes" && (show.paged || show.hasFillers)
                x: Theme.pagePad
                width: parent.width - 2 * Theme.pagePad
                topPadding: 20
                spacing: 12
                Row {
                    spacing: 10
                    Rectangle {
                        visible: show.paged
                        width: 160
                        height: 30
                        radius: 7
                        color: Theme.surface1
                        border.color: jumpInput.activeFocus ? Theme.line2 : Theme.line
                        TextInput {
                            id: jumpInput
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            verticalAlignment: TextInput.AlignVCenter
                            color: Theme.text
                            selectionColor: Theme.accent
                            font.family: Theme.font
                            font.pixelSize: Theme.size13
                            validator: IntValidator { bottom: 1; top: 99999 }
                            Accessible.role: Accessible.EditableText
                            Accessible.name: "Jump to episode"
                            onAccepted: show.jump(text)
                            onTextEdited: show.editJump()
                            Text {
                                visible: !jumpInput.text && !jumpInput.activeFocus
                                anchors.verticalCenter: parent.verticalCenter
                                text: "Jump to episode"
                                color: Theme.textMuted
                                font: jumpInput.font
                            }
                        }
                    }
                    Text {
                        visible: show.jumpError !== ""
                        anchors.verticalCenter: parent.verticalCenter
                        text: show.jumpError
                        color: Theme.accent
                        font.family: Theme.font
                        font.pixelSize: Theme.size13
                        font.weight: Font.DemiBold
                    }
                    Toggle {
                        visible: show.hasFillers
                        text: "Hide fillers"
                        checked: show.hideFillers
                        onToggled: (on) => show.setHideFillers(on)
                    }
                    Toggle {
                        visible: show.hasFillers
                        text: "Skip fillers"
                        checked: show.skipFillers
                        onToggled: (on) => show.setSkipFillers(on)
                    }
                }
                ListView {                                  // 1–100 · 101–200 · …
                    visible: show.paged
                    width: parent.width
                    height: 30
                    orientation: ListView.Horizontal
                    spacing: 6
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: show.ranges
                    delegate: Rectangle {
                        id: chip
                        required property var modelData
                        required property int index
                        readonly property bool on: index === root.currentRange
                        width: chipText.implicitWidth + (modelData.here ? 34 : 24)
                        height: 30
                        radius: 7
                        color: on ? Theme.segmentOn : (chipArea.containsMouse ? Theme.surface3 : Theme.surface1)
                        border.color: on ? Theme.line2 : Theme.line
                        Accessible.role: Accessible.Button
                        Accessible.name: "Episodes " + modelData.label
                        Accessible.onPressAction: root.bringIntoView(chip.modelData.row, GridView.Beginning)
                        Row {
                            anchors.centerIn: parent
                            spacing: 6
                            Rectangle {
                                visible: chip.modelData.here
                                anchors.verticalCenter: parent.verticalCenter
                                width: 6
                                height: 6
                                radius: 3
                                color: Theme.accent
                            }
                            Text {
                                id: chipText
                                text: chip.modelData.label
                                color: chip.on ? Theme.text : Theme.textSecondary
                                font.family: Theme.font
                                font.pixelSize: Theme.size12
                                font.weight: Font.DemiBold
                            }
                        }
                        MouseArea {
                            id: chipArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.bringIntoView(chip.modelData.row, GridView.Beginning)
                        }
                    }
                }
            }

            Text {
                visible: show.tab === "episodes" && show.message !== ""
                x: Theme.pagePad
                width: parent.width - 2 * Theme.pagePad
                topPadding: 24
                text: show.message
                color: Theme.textSecondary
                font.family: Theme.font
                font.pixelSize: Theme.size15
                wrapMode: Text.WordWrap
                textFormat: Text.PlainText
            }

            Loader {
                active: show.tab === "details"
                visible: active
                sourceComponent: detailsTab
            }
            Loader {
                active: show.tab === "related"
                visible: active
                sourceComponent: relatedTab
            }
            Item { width: 1; height: show.tab === "episodes" ? 20 : 40 }
        }
    }

    // -- under the grid: Up next ----------------------------------------------------------------------
    Component {
        id: pageFooter
        Item {
            width: grid.width
            height: card.visible ? card.height + 64 : 40
            Rectangle {
                id: card
                visible: show.tab === "episodes" && !!show.upNext.title
                x: Theme.pagePad
                y: 12
                width: Math.min(680, grid.width - 2 * Theme.pagePad)
                height: 92
                radius: Theme.radiusL
                color: Theme.surface1
                border.color: Theme.line
                Picture {
                    id: nextCover
                    x: 14
                    anchors.verticalCenter: parent.verticalCenter
                    width: 46
                    height: 64
                    radius: Theme.radiusS
                    request: Qt.size(46, 64)
                    source: show.upNext.cover || ""
                    color: show.upNext.color || Theme.surface3
                }
                Column {
                    anchors.left: nextCover.right
                    anchors.leftMargin: 14
                    anchors.right: startButton.left
                    anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 3
                    Text {
                        width: parent.width
                        text: show.upNext.title || ""
                        color: Theme.text
                        font.family: Theme.font
                        font.pixelSize: Theme.size15
                        font.weight: Font.Bold
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: show.upNext.sub || ""
                        color: Theme.textMuted
                        font.family: Theme.font
                        font.pixelSize: Theme.size12
                        elide: Text.ElideRight
                    }
                }
                ActionButton {
                    id: startButton
                    anchors.right: parent.right
                    anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    primary: true
                    iconFill: root.playPath
                    text: show.upNext.button || ""
                    onClicked: show.startNext()
                }
            }
        }
    }

    // -- Details: the synopsis, content, fillers, yours, and this show's settings -------------------------
    Component {
        id: detailsTab
        Column {
            x: Theme.pagePad
            width: Math.min(780, root.width - 2 * Theme.pagePad)
            topPadding: 28
            spacing: 26

            Column {
                width: parent.width
                spacing: 10
                visible: show.facts !== "" || show.synopsis !== ""
                Text {
                    text: show.facts
                    visible: text !== ""
                    color: Theme.textSecondary
                    font.family: Theme.font
                    font.pixelSize: Theme.size13
                    textFormat: Text.PlainText
                }
                TextEdit {
                    width: parent.width
                    text: show.synopsis
                    readOnly: true
                    selectByMouse: true
                    selectionColor: Theme.accent
                    wrapMode: TextEdit.Wrap
                    color: Theme.text
                    font.family: Theme.font
                    font.pixelSize: Theme.size15
                    textFormat: TextEdit.PlainText
                }
            }

            Column {                                            // Content: what AniList's tags say
                width: parent.width
                spacing: 10
                visible: show.contentNotes.length > 0
                SectionTitle { text: "Content" }
                Repeater {
                    model: show.contentNotes
                    Row {
                        required property var modelData
                        spacing: 12
                        width: parent.width
                        Pill {
                            id: notePill
                            text: modelData.title
                            textColor: modelData.color
                            weight: Font.DemiBold
                        }
                        Text {
                            width: parent.width - notePill.width - 12
                            anchors.verticalCenter: notePill.verticalCenter
                            text: modelData.text
                            color: Theme.textSecondary
                            font.family: Theme.font
                            font.pixelSize: Theme.size13
                            wrapMode: Text.WordWrap
                            textFormat: Text.PlainText
                        }
                    }
                }
                Text {
                    width: parent.width
                    text: "From AniList, where fans rate how big a part of the show each tag is, from 0 to 100. 18+ means nudity rated 70+ or sexual violence rated 60+, or AniList marks the show adult."
                    color: Theme.textMuted
                    font.family: Theme.font
                    font.pixelSize: Theme.size12
                    wrapMode: Text.WordWrap
                }
            }

            Text {
                visible: show.fillerNote !== ""
                text: show.fillerNote
                color: Theme.filler
                font.family: Theme.font
                font.pixelSize: Theme.size13
                font.weight: Font.DemiBold
                textFormat: Text.PlainText
            }

            Rectangle {                                         // yours: rating, tags and a note
                visible: show.hasYours
                width: parent.width
                height: yours.implicitHeight + 36
                radius: Theme.radiusL
                color: Theme.surface1
                border.color: Theme.line
                Column {
                    id: yours
                    x: 18
                    y: 18
                    width: parent.width - 36
                    spacing: 12
                    Row {
                        spacing: 10
                        SectionTitle { id: yoursTitle; text: "Yours" }
                        Text {
                            anchors.baseline: yoursTitle.baseline
                            text: "only on this Mac"
                            color: Theme.textMuted
                            font.family: Theme.font
                            font.pixelSize: Theme.size12
                        }
                    }
                    Flow {
                        width: parent.width
                        spacing: 10
                        Stars { id: stars }
                        Text {
                            height: 28
                            verticalAlignment: Text.AlignVCenter
                            text: show.rating ? (show.rating / 2) + " / 5" : "Rate it"
                            color: Theme.textMuted
                            font.family: Theme.font
                            font.pixelSize: Theme.size12
                        }
                        Item { width: 8; height: 28 }
                        Repeater {
                            model: show.tags
                            Pill {
                                id: tagChip
                                required property string modelData
                                text: modelData + "  ×"
                                color: tagArea.containsMouse ? Theme.segmentOn : Theme.pillFill
                                Accessible.role: Accessible.Button
                                Accessible.name: "Remove tag " + modelData
                                Accessible.onPressAction: show.removeTag(tagChip.modelData)
                                MouseArea {
                                    id: tagArea
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: show.removeTag(tagChip.modelData)
                                }
                            }
                        }
                        Rectangle {
                            width: 130
                            height: 28
                            radius: 14
                            color: Theme.surface2
                            border.color: tagInput.activeFocus ? Theme.line2 : Theme.line
                            TextInput {
                                id: tagInput
                                anchors.fill: parent
                                anchors.leftMargin: 12
                                anchors.rightMargin: 12
                                verticalAlignment: TextInput.AlignVCenter
                                color: Theme.text
                                selectionColor: Theme.accent
                                font.family: Theme.font
                                font.pixelSize: Theme.size12
                                Accessible.role: Accessible.EditableText
                                Accessible.name: "Add a tag"
                                onAccepted: { show.addTag(text); text = "" }
                                Text {
                                    visible: !tagInput.text && !tagInput.activeFocus
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: "+ Add a tag"
                                    color: Theme.textMuted
                                    font: tagInput.font
                                }
                            }
                        }
                    }
                    Rectangle {
                        width: parent.width
                        height: 76
                        radius: Theme.radiusM
                        color: Theme.surface2
                        border.color: noteEdit.activeFocus ? Theme.line2 : Theme.line
                        TextEdit {
                            id: noteEdit
                            anchors.fill: parent
                            anchors.margins: 10
                            text: show.note
                            color: Theme.text
                            selectionColor: Theme.accent
                            wrapMode: TextEdit.Wrap
                            font.family: Theme.font
                            font.pixelSize: Theme.size13
                            textFormat: TextEdit.PlainText
                            Accessible.role: Accessible.EditableText
                            Accessible.name: "A note for yourself"
                            onTextChanged: if (activeFocus) show.editNote(text)
                            Text {
                                visible: !noteEdit.text && !noteEdit.activeFocus
                                width: parent.width
                                text: "A note for yourself: why you liked it, where you stopped, who recommended it…"
                                color: Theme.textMuted
                                font: noteEdit.font
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }

            Column {                                            // this show's playback settings
                visible: show.canSave
                spacing: 10
                SectionTitle { text: "Playback for this show" }
                Row {
                    spacing: 10
                    Segmented {
                        name: "Quality"
                        options: show.qualities
                        current: show.quality
                        onChosen: (value) => show.setQuality(value)
                    }
                    ActionButton {
                        iconPath: root.gearPath
                        text: "Skipping and subtitles…"
                        Accessible.name: "Settings for this show"
                        onClicked: show.openSettings()
                    }
                }
            }
        }
    }

    // -- Related: the seasons, related shows and recommendations ------------------------------------
    Component {
        id: relatedTab
        Column {
            x: Theme.pagePad
            width: root.width - 2 * Theme.pagePad
            topPadding: 28
            spacing: 30

            Column {
                width: parent.width
                spacing: 12
                visible: show.seasons.length > 0
                Row {
                    spacing: 10
                    SectionTitle { id: seasonsTitle; text: "Seasons" }
                    Text {
                        anchors.baseline: seasonsTitle.baseline
                        text: show.seasonsCount
                        color: Theme.textMuted
                        font.family: Theme.font
                        font.pixelSize: Theme.size13
                    }
                }
                ListView {
                    width: parent.width
                    height: 152
                    orientation: ListView.Horizontal
                    spacing: 12
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: show.seasons
                    delegate: Rectangle {
                        id: season
                        required property var modelData
                        width: 150
                        height: 150
                        radius: Theme.radiusM
                        color: Theme.surface2
                        border.width: modelData.current ? 2 : 1
                        border.color: modelData.current ? Theme.accent : (seasonArea.containsMouse ? Theme.line2 : Theme.line)
                        Accessible.role: Accessible.Button
                        Accessible.name: modelData.label + ", " + modelData.line
                        Accessible.onPressAction: show.openMedia(season.modelData.id)
                        Picture {
                            x: 8
                            y: 8
                            width: 134
                            height: 74
                            radius: Theme.radiusS
                            request: Qt.size(134, 74)
                            source: season.modelData.picture
                            color: season.modelData.color !== "" ? Qt.darker(season.modelData.color, 1.4) : Theme.surface3
                            opacity: season.modelData.upcoming ? 0.55 : 1
                        }
                        Column {
                            x: 10
                            y: 88
                            width: 130
                            spacing: 3
                            Text {
                                width: parent.width
                                text: season.modelData.label
                                color: Theme.text
                                font.family: Theme.font
                                font.pixelSize: Theme.size13
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }
                            Text {
                                text: season.modelData.sub
                                color: Theme.textMuted
                                font.family: Theme.font
                                font.pixelSize: Theme.size11
                            }
                            Rectangle {
                                width: parent.width
                                height: 3
                                radius: 1.5
                                color: Theme.surface3
                                Rectangle {
                                    width: parent.width * season.modelData.fraction
                                    height: 3
                                    radius: 1.5
                                    color: season.modelData.done ? Theme.good : Theme.accent
                                }
                            }
                            Text {
                                width: parent.width
                                text: season.modelData.line
                                color: season.modelData.done ? Theme.good : (season.modelData.current ? Theme.accent : Theme.textMuted)
                                font.family: Theme.font
                                font.pixelSize: Theme.size11
                                elide: Text.ElideRight
                            }
                        }
                        MouseArea {
                            id: seasonArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: season.modelData.current ? Qt.ArrowCursor : Qt.PointingHandCursor
                            onClicked: show.openMedia(season.modelData.id)
                        }
                    }
                }
                Flow {
                    width: parent.width
                    spacing: 8
                    visible: show.extras.length > 0
                    Text {
                        height: Theme.pillHeight
                        verticalAlignment: Text.AlignVCenter
                        text: "Movies and specials:"
                        color: Theme.textMuted
                        font.family: Theme.font
                        font.pixelSize: Theme.size12
                    }
                    Repeater {
                        model: show.extras
                        Pill {
                            id: extra
                            required property var modelData
                            text: modelData.label
                            color: extraArea.containsMouse ? Theme.segmentOn : Theme.pillFill
                            Accessible.role: Accessible.Button
                            Accessible.name: modelData.label
                            Accessible.onPressAction: show.openMedia(extra.modelData.id)
                            MouseArea {
                                id: extraArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: show.openMedia(extra.modelData.id)
                            }
                        }
                    }
                }
            }

            CardRow { title: "Related"; cards: show.related }
            CardRow { title: "You might also like"; cards: show.recs }

            Text {
                visible: show.seasons.length === 0 && show.related.length === 0 && show.recs.length === 0
                text: "Nothing related yet."
                color: Theme.textSecondary
                font.family: Theme.font
                font.pixelSize: Theme.size15
            }
        }
    }

    component SectionTitle: Text {
        color: Theme.text
        font.family: Theme.font
        font.pixelSize: Theme.size15
        font.weight: Font.Bold
    }

    component CardRow: Column {
        id: row
        property string title: ""
        property var cards: []
        visible: cards.length > 0
        width: parent ? parent.width : 0
        spacing: 12
        SectionTitle { text: row.title }
        ListView {
            width: row.width
            height: 275
            orientation: ListView.Horizontal
            spacing: 16
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: row.cards
            delegate: PosterCard {
                required property var modelData
                title: modelData.title
                subtitle: modelData.subtitle
                cover: modelData.cover
                color: modelData.color
                badge: modelData.badge
                mature: modelData.mature
                onActivated: show.openMedia(modelData.id)
                onMenuRequested: show.suggestionMenu(modelData.id)
            }
        }
    }

    // five stars; the left half of a star is a half. Your rating again clears it.
    component Stars: Item {
        id: stars
        readonly property int step: 26
        property int hover: 0
        readonly property int shown: hover > 0 ? hover : show.rating
        width: 5 * step - 4
        height: 28
        function at(x) {
            var i = Math.max(0, Math.min(4, Math.floor(x / step)))
            return i * 2 + ((x - i * step) < 11 ? 1 : 2)
        }
        Row {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            Repeater {
                model: 5
                Item {
                    id: star
                    required property int index
                    width: 22
                    height: 22
                    Accessible.role: Accessible.Button
                    Accessible.name: "Rate " + (index + 1) + " of 5"
                    Accessible.onPressAction: show.setRating(show.rating === (star.index + 1) * 2 ? 0 : (star.index + 1) * 2)
                    Text {
                        anchors.centerIn: parent
                        text: "★"
                        color: Qt.rgba(1, 1, 1, 0.2)
                        font.pixelSize: 22
                    }
                    Item {
                        clip: true
                        height: parent.height
                        width: stars.shown >= (star.index + 1) * 2 ? parent.width
                             : (stars.shown === star.index * 2 + 1 ? parent.width / 2 : 0)
                        Text {
                            x: (star.width - implicitWidth) / 2
                            anchors.verticalCenter: parent.verticalCenter
                            text: "★"
                            color: stars.hover > 0 ? Qt.lighter(Theme.star, 1.15) : Theme.star
                            font.pixelSize: 22
                        }
                    }
                }
            }
        }
        MouseArea {
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onPositionChanged: (mouse) => stars.hover = stars.at(mouse.x)
            onExited: stars.hover = 0
            onClicked: (mouse) => {
                var value = stars.at(mouse.x)
                show.setRating(value === show.rating ? 0 : value)
            }
        }
    }

    // -- the compact bar, once the header has scrolled away -------------------------------------------
    Rectangle {
        id: sticky
        objectName: "sticky"
        width: parent.width
        height: Theme.stickyHeight
        color: Theme.bg2
        opacity: root.compact ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.stateMs; easing.type: Theme.easing } }
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: Theme.surface4
        }
        Row {
            x: Theme.pagePad - 4
            anchors.verticalCenter: parent.verticalCenter
            spacing: 14
            Item {
                width: stickyBack.implicitWidth + 12
                height: 36
                anchors.verticalCenter: parent.verticalCenter
                Accessible.role: Accessible.Button
                Accessible.name: "Back"
                Accessible.onPressAction: show.back()
                Row {
                    id: stickyBack
                    x: 4
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 4
                    Icon {
                        anchors.verticalCenter: parent.verticalCenter
                        path: root.backPath
                        color: stickyBackArea.containsMouse ? Theme.text : Theme.textSecondary
                        size: 18
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "Back"
                        color: stickyBackArea.containsMouse ? Theme.text : Theme.textSecondary
                        font.family: Theme.font
                        font.pixelSize: Theme.size13
                    }
                }
                MouseArea {
                    id: stickyBackArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: show.back()
                }
            }
            Picture {
                anchors.verticalCenter: parent.verticalCenter
                width: 26
                height: 38
                radius: 4
                request: Qt.size(26, 38)
                source: show.coverSource
                color: show.coverColor !== "" ? show.coverColor : Theme.surface3
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.max(120, root.width - 2 * Theme.pagePad - 360)
                Text {
                    width: parent.width
                    text: show.title
                    color: Theme.text
                    font.family: Theme.font
                    font.pixelSize: Theme.size15
                    font.weight: Font.Bold
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                }
                Text {
                    width: parent.width
                    text: (show.paged && show.ranges.length > root.currentRange
                           ? "Episodes " + show.ranges[root.currentRange].label + (show.upNextText ? " · " : "") : "")
                          + show.upNextText
                    color: Theme.textMuted
                    font.family: Theme.font
                    font.pixelSize: Theme.size12
                    elide: Text.ElideRight
                }
            }
        }
        ActionButton {
            anchors.right: parent.right
            anchors.rightMargin: Theme.pagePad
            anchors.verticalCenter: parent.verticalCenter
            height: 38
            primary: true
            iconFill: root.playPath
            text: show.playShort
            enabled: show.playEnabled
            onClicked: show.play()
        }
    }

    // a scroll position that shows only while scrolling
    Rectangle {
        anchors.right: parent.right
        anchors.rightMargin: 3
        width: 6
        radius: 3
        color: Qt.rgba(1, 1, 1, 0.32)
        y: grid.visibleArea.yPosition * grid.height
        height: Math.max(28, grid.visibleArea.heightRatio * grid.height)
        opacity: grid.moving ? 1 : 0
        visible: opacity > 0 && grid.visibleArea.heightRatio < 1
        Behavior on opacity { NumberAnimation { duration: Theme.stateMs; easing.type: Theme.easing } }
    }

    // holiday: a bow pops out of In library
    Text {
        id: bow
        text: "🎀"
        font.pixelSize: 34
        opacity: 0
        scale: 0
        function pop() {
            var button = grid.headerItem ? grid.headerItem.libraryButton : null
            if (!button) return
            var p = button.mapToItem(root, button.width / 2, 0)
            x = p.x - width / 2
            y = p.y - height
            popAnimation.restart()
        }
        SequentialAnimation {
            id: popAnimation
            ParallelAnimation {                             // springs up past full size, settles, fades
                NumberAnimation { target: bow; property: "scale"; from: 0; to: 1.25; duration: Theme.bowMs * 0.35; easing.type: Theme.easing }
                NumberAnimation { target: bow; property: "opacity"; from: 0; to: 1; duration: Theme.hoverMs }
            }
            NumberAnimation { target: bow; property: "scale"; to: 1; duration: Theme.bowMs * 0.25; easing.type: Theme.easing }
            PauseAnimation { duration: Theme.bowMs * 0.1 }
            NumberAnimation { target: bow; property: "opacity"; to: 0; duration: Theme.bowMs * 0.3 }
        }
    }
}
