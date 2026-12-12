// One choice of a few, the chosen one lifted (Show.html's Sub | Dub group). options:
// [{label, value}]; `current` is the chosen value.
import QtQuick

Rectangle {
    id: group
    property var options: []
    property var current
    property string name: ""
    property color offText: Theme.textSecondary
    signal chosen(var value)

    height: Theme.buttonHeight
    width: row.implicitWidth + 8
    radius: Theme.buttonRadius
    color: Theme.pillFill
    Accessible.role: Accessible.Grouping
    Accessible.name: name

    Row {
        id: row
        x: 4
        anchors.verticalCenter: parent.verticalCenter
        Repeater {
            model: group.options
            Rectangle {
                id: seg
                required property var modelData
                readonly property bool on: modelData.value === group.current
                height: Theme.buttonHeight - 8
                width: label.implicitWidth + 28
                radius: Theme.buttonRadius - 3
                color: on ? Theme.segmentOn : (segArea.containsMouse ? Theme.pillFill : "transparent")
                Accessible.role: Accessible.RadioButton
                Accessible.name: modelData.label
                Accessible.checkable: true
                Accessible.checked: on
                Accessible.onPressAction: group.chosen(modelData.value)

                Text {
                    id: label
                    anchors.centerIn: parent
                    text: seg.modelData.label
                    color: seg.on ? Theme.text : group.offText
                    font.family: Theme.font
                    font.pixelSize: Theme.size13
                    font.weight: Font.DemiBold
                }
                MouseArea {
                    id: segArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: group.chosen(seg.modelData.value)
                }
            }
        }
    }
}
