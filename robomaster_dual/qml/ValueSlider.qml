import QtQuick
import QtQuick.Controls.Basic

Slider {
    id: control
    implicitWidth: 200
    implicitHeight: 28
    leftPadding: 4
    rightPadding: 4
    topPadding: 0
    bottomPadding: 0
    live: true
    hoverEnabled: true
    activeFocusOnTab: true
    opacity: control.enabled ? 1.0 : 0.5

    background: Rectangle {
        x: control.leftPadding
        y: control.topPadding + (control.availableHeight - height) / 2
        implicitWidth: 192
        implicitHeight: 5
        width: control.availableWidth
        height: 5
        radius: 2.5
        color: Theme.border

        Rectangle {
            width: control.visualPosition * parent.width
            height: parent.height
            radius: parent.radius
            color: Theme.accent
            Behavior on color { enabled: !Theme.changing; ColorAnimation { duration: Theme.reduced ? 0 : 100 } }
        }
    }

    handle: Item {
        x: control.leftPadding + control.visualPosition * (control.availableWidth - width)
        y: control.topPadding + (control.availableHeight - height) / 2
        implicitWidth: 16
        implicitHeight: 16
        width: 16
        height: 16

        Rectangle {
            anchors.centerIn: parent
            width: knob.width + 4
            height: knob.height + 4
            radius: width / 2
            color: "transparent"
            border.color: Theme.accent
            border.width: 2
            antialiasing: true
            opacity: control.activeFocus ? 0.45 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.reduced ? 0 : 100 } }
        }

        Rectangle {
            id: knob
            anchors.centerIn: parent
            width: (control.hovered || control.pressed) && control.enabled ? 18 : 16
            height: width
            radius: width / 2
            color: Theme.panel
            border.color: Theme.accent
            border.width: 2
            antialiasing: true
            Behavior on width { NumberAnimation { duration: Theme.reduced ? 0 : 120; easing.type: Easing.OutCubic } }
        }
    }
}
