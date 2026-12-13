// A 44 px button (Show.html): the accent one ("Resume episode 6"), or a light one on any surface
// ("In library"), or an outlined one (Main.html's Details and +). An optional icon sits before the
// text; with no text it's the icon alone.
import QtQuick

Rectangle {
    id: button
    property string text: ""
    property string iconPath: ""
    property string iconFill: ""
    property bool primary: false
    property bool outlined: false
    property color textColor: primary ? Theme.textOnAccent : Theme.text
    property int padding: primary ? 20 : outlined ? 18 : 16
    signal clicked()

    height: Theme.buttonHeight
    width: row.implicitWidth + 2 * padding
    radius: Theme.buttonRadius
    color: primary ? (area.containsMouse ? Qt.lighter(Theme.accent, 1.08) : Theme.accent)
                   : (area.containsMouse ? Theme.segmentOn : outlined ? Theme.outlineFill : Theme.pillFill)
    border { color: Theme.glassLine; width: outlined ? 1 : 0 }
    opacity: enabled ? 1 : 0.5
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.onPressAction: if (enabled) button.clicked()

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 8
        Icon {
            visible: button.iconPath !== "" || button.iconFill !== ""
            anchors.verticalCenter: parent.verticalCenter
            path: button.iconPath
            fillPath: button.iconFill
            color: button.textColor
            size: 18
        }
        Text {
            visible: button.text !== ""
            anchors.verticalCenter: parent.verticalCenter
            text: button.text
            color: button.textColor
            font.family: Theme.font
            font.pixelSize: Theme.size14
            font.weight: button.primary ? Font.Bold : Font.DemiBold
            textFormat: Text.PlainText
        }
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        enabled: button.enabled
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
}
