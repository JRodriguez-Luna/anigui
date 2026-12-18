// The 3.0 top bar (design/3.0/screens/Main.html header): the logo and the tabs, then at the right
// Private mode (while it's on), the holiday button (while the theme is on), the search box and
// Settings. `bar` is ui/topbar.TopBarModel: this file draws it and hands the clicks back.
import QtQuick
import AniGUI

Rectangle {
    id: root
    implicitHeight: Theme.topBarHeight + 1
    color: Theme.bg2
    readonly property bool searching: bar.current === "search"

    function arrow(event, direction, results) {
        event.accepted = results
        if (results)
            bar.move(direction)
    }

    Component.onCompleted: Theme.apply(bar.tokens)
    Connections {
        target: bar
        function onTokensChanged() { Theme.apply(bar.tokens) }
        function onSearchTextChanged() { if (field.text !== bar.searchText) field.text = bar.searchText }
        function onFocusSearch() { field.forceActiveFocus(); field.selectAll() }
    }

    Rectangle {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 1
        color: Theme.surface4
    }

    Row {
        id: logo
        x: 28
        height: Theme.topBarHeight
        Repeater {
            model: [["Ani", Theme.text], ["GUI", Theme.accent]]
            Text {
                required property var modelData
                anchors.verticalCenter: parent.verticalCenter
                text: modelData[0]
                color: modelData[1]
                font { family: Theme.font; pixelSize: Theme.size20; weight: Font.ExtraBold }
            }
        }
    }

    Row {
        x: logo.x + logo.width + 28
        height: Theme.topBarHeight
        Repeater {
            model: bar.tabs
            Item {
                id: tab
                required property var modelData
                readonly property bool open: bar.current === modelData.key
                width: label.implicitWidth + 2 * Theme.topBarTab
                height: Theme.topBarHeight
                Accessible.role: Accessible.PageTab
                Accessible.name: modelData.label
                Accessible.selected: open

                Text {
                    id: label
                    anchors.centerIn: parent
                    text: tab.modelData.label
                    color: tab.open || area.containsMouse ? Theme.text : Theme.textSecondary
                    font { family: Theme.font; pixelSize: Theme.size14; weight: tab.open ? Font.DemiBold : Font.Medium }
                    Behavior on color { ColorAnimation { duration: Theme.hoverMs; easing.type: Theme.easing } }
                }
                Rectangle {
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                    height: 2
                    color: Theme.accent
                    visible: tab.open
                }
                MouseArea {
                    id: area
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: bar.openTab(tab.modelData.key)
                }
            }
        }
    }

    Row {
        anchors { right: parent.right; rightMargin: 20 }
        height: Theme.topBarHeight
        spacing: 20

        Rectangle {
            visible: bar.privateOn
            anchors.verticalCenter: parent.verticalCenter
            width: privateLabel.implicitWidth + 28
            height: Theme.chipHeight
            radius: height / 2
            color: Theme.privateFill
            border { color: privateArea.containsMouse ? Theme.privateText : Theme.privateLine; width: 1 }
            Accessible.role: Accessible.Button
            Accessible.name: "Private mode"
            Accessible.description: "What you watch isn't saved. Click to turn it off."

            Text {
                id: privateLabel
                anchors.centerIn: parent
                text: "Private mode"
                color: Theme.privateText
                font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold }
            }
            MouseArea {
                id: privateArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: bar.privateClicked()
            }
        }

        Rectangle {
            visible: bar.holidayLabel !== ""
            anchors.verticalCenter: parent.verticalCenter
            width: holidayRow.implicitWidth + 28
            height: Theme.chipHeight
            radius: height / 2
            color: Theme.holidayChipFill
            border { color: holidayArea.containsMouse ? Theme.holidayChipText : Theme.holidayChipLine; width: 1 }
            Accessible.role: Accessible.Button
            Accessible.name: bar.holidayLabel

            Row {
                id: holidayRow
                anchors.centerIn: parent
                spacing: 8
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    size: 16
                    color: Theme.holidayChipText
                    path: "M12 3L6 11h3l-4 6h14l-4-6h3zM12 17v4"
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: bar.holidayLabel
                    color: Theme.holidayChipText
                    font { family: Theme.font; pixelSize: Theme.size13; weight: Font.DemiBold }
                }
            }
            MouseArea {
                id: holidayArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: bar.holidayClicked()
            }
        }

        Rectangle {
            id: searchBox
            readonly property bool open: field.activeFocus || root.searching
            anchors.verticalCenter: parent.verticalCenter
            width: open ? Theme.searchWidthOpen : Theme.searchWidth
            height: Theme.searchHeight
            radius: height / 2
            color: Theme.surface1
            border { color: open ? Theme.accent : Theme.line; width: 1 }

            TextInput {
                id: field
                anchors.fill: parent
                leftPadding: 14 + Theme.topBarIcon + 10
                rightPadding: 14 + hint.width + 10
                verticalAlignment: TextInput.AlignVCenter
                clip: true
                selectByMouse: true
                color: Theme.text
                selectionColor: Theme.accent
                selectedTextColor: Theme.textOnAccent
                font { family: Theme.font; pixelSize: root.searching ? Theme.size14 : Theme.size13; weight: Font.Medium }
                Accessible.role: Accessible.EditableText
                Accessible.name: "Search shows"
                onTextEdited: bar.search(text, false)
                onAccepted: bar.search(text, true)
                Keys.onShortcutOverride: (event) => event.accepted = event.key === Qt.Key_Escape
                Keys.onEscapePressed: {
                    if (text !== "") {              // first Esc: the box empties; the next leaves Search
                        clear()
                        bar.search("", false)
                    } else {
                        root.forceActiveFocus()
                        bar.escape()
                    }
                }
                // on Search, the arrow keys go over the results (← → only once one is selected)
                Keys.onUpPressed: (event) => root.arrow(event, "up", root.searching)
                Keys.onDownPressed: (event) => root.arrow(event, "down", root.searching)
                Keys.onLeftPressed: (event) => root.arrow(event, "left", bar.selecting)
                Keys.onRightPressed: (event) => root.arrow(event, "right", bar.selecting)
            }
            Icon {
                x: 14
                anchors.verticalCenter: parent.verticalCenter
                size: Theme.topBarIcon
                color: searchBox.open ? Theme.textSecondary : Theme.textMuted
                path: "M4 11a7 7 0 1 0 14 0a7 7 0 1 0-14 0M20 20l-3.5-3.5"
            }
            Text {
                anchors { fill: parent; leftMargin: field.leftPadding }
                verticalAlignment: Text.AlignVCenter
                visible: field.text === ""
                text: "Search shows"
                color: Theme.textMuted
                font: field.font
            }
            Text {
                id: hint
                anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                text: searchBox.open ? "Esc" : "⌘K"
                color: Theme.textMuted
                font { family: Theme.font; pixelSize: Theme.size12 }
            }
        }

        IconButton {
            anchors.verticalCenter: parent.verticalCenter
            width: Theme.topBarButton
            height: Theme.topBarButton
            radius: Theme.radiusM
            hoverColor: Theme.surface1
            iconColor: hovered ? Theme.text : Theme.textSecondary
            iconSize: Theme.topBarIcon
            label: "Settings"
            path: "M9 12a3 3 0 1 0 6 0a3 3 0 1 0-6 0M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"
            onClicked: bar.openSettings()
        }
    }
}
