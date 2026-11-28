import QtQuick

Rectangle {
    id: button
    property alias path: icon.path
    property alias fillPath: icon.fillPath
    property string label: ""
    signal clicked()
    width: 44
    height: 44
    radius: 12
    color: area.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent"
    Behavior on color { ColorAnimation { duration: 120 } }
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
