import QtQuick
import QtQuick.Controls.Basic
Switch {
    id: control
    implicitHeight: 30
    implicitWidth: 48
    padding: 0
    indicator: Rectangle {
        width: 48; height: 28; radius: 14
        color: control.checked ? Theme.accent : Theme.border
        border.color: control.activeFocus ? Theme.accent : "transparent"
        border.width: 2
        Rectangle {
            x: control.checked ? 23 : 3; y: 3; width: 22; height: 22; radius: 11
            color: control.checked ? Theme.accentInk : Theme.panel
            Behavior on x { NumberAnimation { duration: Theme.reduced ? 0 : 160; easing.type: Easing.OutCubic } }
        }
        Behavior on color { ColorAnimation { duration: Theme.reduced ? 0 : 160 } }
    }
}
