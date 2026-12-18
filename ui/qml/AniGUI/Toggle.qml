// An on/off switch with its label in a small pill (2.x's Switch): Hide fillers, Skip fillers.
import QtQuick

Rectangle {
    id: toggle
    property string text: ""
    property bool checked: false
    signal toggled(bool on)

    height: 30
    width: label.implicitWidth + 58
    radius: 7
    color: Theme.surface1
    border.color: area.containsMouse ? Theme.line2 : Theme.line
    Accessible.role: Accessible.CheckBox
    Accessible.name: text
    Accessible.checkable: true
    Accessible.checked: checked
    Accessible.onPressAction: toggle.toggled(!toggle.checked)
    Accessible.onToggleAction: toggle.toggled(!toggle.checked)

    Rectangle {
        id: track
        x: 10
        anchors.verticalCenter: parent.verticalCenter
        width: 26
        height: 15
        radius: height / 2
        color: toggle.checked ? Theme.accent : Theme.line2
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            x: toggle.checked ? parent.width - width - 2 : 2
            width: 11
            height: 11
            radius: width / 2
            color: Theme.text
            Behavior on x { NumberAnimation { duration: Theme.hoverMs; easing.type: Theme.easing } }
        }
    }
    Text {
        id: label
        x: track.x + track.width + 8
        anchors.verticalCenter: parent.verticalCenter
        text: toggle.text
        color: toggle.checked || area.containsMouse ? Theme.text : Theme.textSecondary
        font.family: Theme.font
        font.pixelSize: Theme.size12
        font.weight: Font.DemiBold
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: toggle.toggled(!toggle.checked)
    }
}
