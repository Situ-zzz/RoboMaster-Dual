import QtQuick
import QtQuick.Controls.Basic
AbstractButton {
    id: control
    objectName: "themeSwitch"
    implicitWidth: 78; implicitHeight: 38
    padding: 0
    property bool darkMode: Theme.dark
    property real thumbPosition: thumb.x
    property real sunCenter: sun.x + sun.width/2
    property real moonCenter: moon.x + moon.width/2
    hoverEnabled: true
    Accessible.name: Theme.dark ? "切换浅色模式" : "切换深色模式"
    ToolTip.visible: hovered
    ToolTip.text: Accessible.name
    ToolTip.delay: 500
    onClicked: bridge.toggleTheme()
    background: Rectangle {
        radius: height/2; color: Theme.raised; border.color: control.activeFocus ? Theme.accent : Theme.border
        border.width: control.activeFocus ? 2 : 1
        Rectangle {
            id: thumb
            x: Theme.dark ? control.width-height-3 : 3; y: 3
            width: control.height-6; height: control.height-6; radius: height/2
            color: Theme.accent
            Behavior on x { NumberAnimation { duration: Theme.reduced ? 0 : 160; easing.type: Easing.OutCubic } }
        }
    }
    contentItem: Item {
        Image {
            id: sun
            x: 10; anchors.verticalCenter: parent.verticalCenter
            width: 18; height: 18
            source: Theme.dark ? "icons/sun-muted.svg" : "icons/sun-selected.svg"
            sourceSize.width: 24; sourceSize.height: 24
        }
        Image {
            id: moon
            x: control.width-28; anchors.verticalCenter: parent.verticalCenter
            width: 18; height: 18
            source: Theme.dark ? "icons/moon-selected.svg" : "icons/moon-muted.svg"
            sourceSize.width: 24; sourceSize.height: 24
        }
    }
}
