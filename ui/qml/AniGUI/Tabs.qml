// Tabs on a line (Show.html's Episodes · Details · Related): the open one bold and underlined in
// the accent. options: [{label, value}].
import QtQuick

Row {
    id: tabs
    property var options: []
    property string current: ""
    signal chosen(string value)
    spacing: 24
    height: Theme.tabsHeight

    Repeater {
        model: tabs.options
        Item {
            id: tab
            required property var modelData
            readonly property bool on: modelData.value === tabs.current
            width: label.implicitWidth
            height: tabs.height
            Accessible.role: Accessible.PageTab
            Accessible.name: modelData.label
            Accessible.selectable: true
            Accessible.selected: on
            Accessible.onPressAction: tabs.chosen(modelData.value)

            Text {
                id: label
                anchors.verticalCenter: parent.verticalCenter
                text: tab.modelData.label
                color: tab.on || area.containsMouse ? Theme.text : Theme.textSecondary
                font.family: Theme.font
                font.pixelSize: Theme.size14
                font.weight: tab.on ? Font.DemiBold : Font.Medium
            }
            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 2
                color: Theme.accent
                visible: tab.on
            }
            MouseArea {
                id: area
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: tabs.chosen(tab.modelData.value)
            }
        }
    }
}
