import QtQuick
import QtQuick.Controls.Basic
TextField {
    id: field
    implicitHeight: 42
    leftPadding: 12
    rightPadding: 12
    font.pixelSize: 14
    color: Theme.ink
    placeholderTextColor: Theme.muted
    selectionColor: Theme.accent
    selectedTextColor: Theme.accentInk
    selectByMouse: true
    renderType: Text.NativeRendering
    background: Rectangle { radius: 9; color: Theme.raised; border.color: field.activeFocus ? Theme.accent : Theme.border; border.width: field.activeFocus ? 2 : 1 }
}
