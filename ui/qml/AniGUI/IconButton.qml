// A 44×44 button on a glass pill (Player.html .ib): transparent, a light wash on hover.
import QtQuick

Rectangle {
    id: button
    property alias path: icon.path
    property alias fillPath: icon.fillPath
    property alias iconColor: icon.color
    property alias iconSize: icon.size
    property color hoverColor: Theme.hover
    property string label: ""
    readonly property bool hovered: area.containsMouse
    signal clicked()
    width: Theme.iconButton
    height: Theme.iconButton
    radius: Theme.iconButtonRadius
    color: area.containsMouse ? hoverColor : "transparent"
    Behavior on color { ColorAnimation { duration: Theme.hoverMs; easing.type: Theme.easing } }
    Accessible.role: Accessible.Button
    Accessible.name: label

    Icon { id: icon; anchors.centerIn: parent }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
}
