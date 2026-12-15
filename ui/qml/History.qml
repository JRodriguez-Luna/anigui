// AniGUI 3.0's Stats › History (design/3.0/screens/Stats-History): today's Timeline on the left (by
// day, newest first; a row opens its show) and Moments on the right (a frame plays from that
// second; right-click for today's note and delete). The Stats title and the Numbers | History
// switch above it are ui/stats_view.py's. `history` is ui/history_view.HistoryModel, `timeline`
// and `moments` its lists. Both columns scroll on their own; nothing ticks while nothing changes.
import QtQuick
import AniGUI

Rectangle {
    id: root
    width: 1280
    height: 700
    color: Theme.bg

    readonly property real momentWidth: Math.floor((Theme.momentsWidth - Theme.momentsGap) / 2)
    readonly property real momentHeight: Math.round(momentWidth * 9 / 16)

    Component.onCompleted: Theme.apply(history.tokens)
    Connections {
        target: history
        function onTokensChanged() { Theme.apply(history.tokens) }
    }

    component Label: Text {               // Stats-History.html .label
        color: Theme.textSecondary
        font { family: Theme.font; pixelSize: Theme.size11; weight: Font.DemiBold; letterSpacing: 0.06 * Theme.size11
               capitalization: Font.AllUppercase }
        textFormat: Text.PlainText
        Accessible.role: Accessible.Heading
    }

    component Aside: Text {               // the muted words at a heading's right
        color: Theme.textMuted
        font { family: Theme.font; pixelSize: Theme.size12 }
        textFormat: Text.PlainText
    }

    component Empty: Text {
        width: parent.width
        color: Theme.textSecondary
        font { family: Theme.font; pixelSize: Theme.size13 }
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }

    // -- the timeline --------------------------------------------------------------------------------
    Item {
        id: left
        x: Theme.pagePad
        width: root.width - 2 * Theme.pagePad - Theme.momentsWidth - Theme.historyGap
        height: root.height

        Item {
            id: timelineHead
            width: parent.width
            height: timelineLabel.implicitHeight
            Label { id: timelineLabel; text: "Timeline" }
            Aside { anchors.right: parent.right; anchors.baseline: timelineLabel.baseline; text: history.privateNote }
        }

        Empty {
            objectName: "timelineEmpty"
            y: timelineHead.height + Theme.historyHeadGap
            visible: history.timelineEmpty !== ""
            text: history.timelineEmpty
        }

        ListView {
            id: list
            objectName: "timeline"
            y: timelineHead.height + Theme.historyHeadGap
            width: parent.width
            height: parent.height - y
            clip: true
            bottomMargin: Theme.pageTop
            spacing: Theme.historyRowGap
            boundsBehavior: Flickable.StopAtBounds
            reuseItems: true
            model: timeline

            section.property: "day"
            section.delegate: Item {
                required property string section
                width: list.width
                height: dayText.implicitHeight + 6 + 4 + (section === history.firstDay ? 0 : Theme.historyHeadGap)
                Text {
                    id: dayText
                    x: Theme.historyRowPadX
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 4
                    text: parent.section
                    color: Theme.historyDay
                    font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold }
                    textFormat: Text.PlainText
                    Accessible.role: Accessible.Heading
                }
            }

            delegate: Rectangle {
                id: row
                required property string key
                required property string what
                required property string title
                required property string picture
                required property string time
                width: list.width
                height: Theme.historyCoverHeight + 2 * Theme.historyRowPadY
                radius: Theme.radiusM
                color: rowArea.containsMouse ? Theme.rowHover : "transparent"
                Accessible.role: Accessible.Button
                Accessible.name: what + ", " + title + ", " + time
                Accessible.onPressAction: history.openRow(key)

                Picture {
                    id: cover
                    x: Theme.historyRowPadX
                    anchors.verticalCenter: parent.verticalCenter
                    width: Theme.historyCoverWidth
                    height: Theme.historyCoverHeight
                    radius: Theme.radiusS
                    source: row.picture
                }
                Column {
                    anchors.left: cover.right
                    anchors.leftMargin: 12
                    anchors.right: when.left
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    Text {
                        width: parent.width
                        text: row.what
                        color: Theme.text
                        font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold }
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }
                    Text {
                        width: parent.width
                        text: row.title
                        color: Theme.textSecondary
                        font { family: Theme.font; pixelSize: Theme.size12 }
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }
                }
                Text {
                    id: when
                    anchors.right: parent.right
                    anchors.rightMargin: Theme.historyRowPadX
                    anchors.verticalCenter: parent.verticalCenter
                    text: row.time
                    color: Theme.textMuted
                    font { family: Theme.font; pixelSize: Theme.size12 }
                    textFormat: Text.PlainText
                }
                MouseArea {
                    id: rowArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: history.openRow(row.key)
                }
            }
        }
    }

    // -- moments -------------------------------------------------------------------------------------
    Item {
        id: right
        x: root.width - Theme.pagePad - Theme.momentsWidth
        width: Theme.momentsWidth
        height: root.height

        Item {
            id: momentsHead
            width: parent.width
            height: momentsLabel.implicitHeight
            Label { id: momentsLabel; text: "Moments" }
            Aside { objectName: "kept"; anchors.right: parent.right; anchors.baseline: momentsLabel.baseline; text: history.kept }
        }

        Empty {
            objectName: "momentsEmpty"
            y: momentsHead.height + Theme.historyHeadGap
            visible: history.momentsEmpty !== ""
            text: history.momentsEmpty
        }

        GridView {
            id: grid
            objectName: "moments"
            visible: history.momentsEmpty === ""
            y: momentsHead.height + Theme.historyHeadGap
            width: parent.width + Theme.momentsGap           // each cell carries the gap at its right
            height: parent.height - y
            clip: true
            bottomMargin: Theme.pageTop
            cellWidth: width / 2
            cellHeight: root.momentHeight + 6 + 2 * 16 + 2 + Theme.momentsGap
            boundsBehavior: Flickable.StopAtBounds
            reuseItems: true
            model: moments

            delegate: Item {
                id: cell
                required property string key
                required property string title
                required property string line
                required property string picture
                width: root.momentWidth
                height: grid.cellHeight
                Accessible.role: Accessible.Button
                Accessible.name: title + ", " + line
                Accessible.onPressAction: history.play(key)

                Picture {
                    id: frame
                    width: root.momentWidth
                    height: root.momentHeight
                    request: Qt.size(root.momentWidth, root.momentHeight)
                    source: cell.picture
                    Rectangle {                          // pointed at: a hairline round the frame
                        anchors.fill: parent
                        radius: parent.radius
                        color: "transparent"
                        border { width: 1; color: Theme.line2 }
                        visible: cellArea.containsMouse
                    }
                }
                Column {
                    y: frame.height + 6
                    width: parent.width
                    spacing: 2
                    Text {
                        width: parent.width
                        text: cell.title
                        color: Theme.text
                        font { family: Theme.font; pixelSize: Theme.size12; weight: Font.DemiBold }
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }
                    Text {
                        width: parent.width
                        text: cell.line
                        color: Theme.textSecondary
                        font { family: Theme.font; pixelSize: Theme.size12 }
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }
                }
                MouseArea {
                    id: cellArea
                    width: parent.width
                    height: frame.height + 6 + 2 * 16 + 2
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: Qt.PointingHandCursor
                    onPressed: (mouse) => { if (mouse.button === Qt.RightButton) history.momentMenu(cell.key) }
                    onClicked: (mouse) => { if (mouse.button === Qt.LeftButton) history.play(cell.key) }
                }
            }

            footer: Text {
                objectName: "hint"
                width: Theme.momentsWidth
                text: history.hint
                color: Theme.textMuted
                font { family: Theme.font; pixelSize: Theme.size12 }
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
            }
        }
    }
}
