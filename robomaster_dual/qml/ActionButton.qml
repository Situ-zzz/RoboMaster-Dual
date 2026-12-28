import QtQuick
import QtQuick.Controls.Basic
Button {
    id: control
    property bool primary: false
    property bool destructive: false
    property bool overlay: false
    property string symbol: ""
    implicitHeight: 42
    implicitWidth: Math.max(implicitHeight, content.implicitWidth + 28)
    topPadding: 6
    bottomPadding: 6
    leftPadding: 12
    rightPadding: 12
    hoverEnabled: true
    font.pixelSize: 14
    Accessible.name: text
    ToolTip.visible: hovered && Accessible.description.length > 0 && (text.length === 0 || control.overlay)
    ToolTip.text: Accessible.description
    ToolTip.delay: 600
    contentItem: Item {
        implicitWidth: content.implicitWidth
        implicitHeight: 20
        Row {
            id: content
            spacing: 8
            anchors.centerIn: parent
            Image { visible: control.symbol !== ""; source: control.symbol ? "icons/"+control.symbol+".svg" : ""; width: 18; height: 18; anchors.verticalCenter: parent.verticalCenter; sourceSize.width: 24; sourceSize.height: 24 }
            LabelText {
                visible: text.length > 0
                text: control.text
                height: 20
                font.pixelSize: control.font.pixelSize
                color: control.overlay
                    ? (!control.enabled ? "#7b8da8" : control.destructive ? "#ffadb8" : control.primary ? "#ffffff" : "#e6f0ff")
                    : (!control.enabled ? Theme.muted : control.destructive ? Theme.danger : control.primary ? Theme.accentInk : Theme.ink)
                font.weight: control.primary ? Font.DemiBold : Font.Medium
            }
        }
    }
    background: Rectangle {
        radius: 10
        color: control.overlay
            ? (!control.enabled ? "#99142032" : control.destructive ? "#e0441f2a" : control.primary ? (control.down ? "#2454be" : control.hovered ? "#4478ee" : "#3267df") : control.down ? "#e6243955" : control.hovered ? "#e020324c" : "#cc18263a")
            : (!control.enabled ? Theme.raised : control.destructive ? Theme.selected : control.primary ? (control.down ? Qt.darker(Theme.accent, 1.12) : control.hovered ? Qt.lighter(Theme.accent, 1.07) : Theme.accent) : control.down ? Theme.selected : control.hovered ? Theme.raised : Theme.panel)
        border.color: control.activeFocus ? Theme.accent : !control.enabled || control.primary ? "transparent" : control.overlay ? "#425b7e" : Theme.border
        border.width: control.activeFocus ? 2 : 1
        Behavior on color { enabled: !Theme.changing; ColorAnimation { duration: Theme.reduced ? 0 : 100 } }
    }
    scale: down ? .98 : 1
    Behavior on scale { NumberAnimation { duration: Theme.reduced ? 0 : 80 } }
}
