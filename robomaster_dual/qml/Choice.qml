import QtQuick
import QtQuick.Controls.Basic
ComboBox {
    id: box
    implicitHeight: 42
    leftPadding: 12
    rightPadding: 34
    font.pixelSize: 14
    contentItem: LabelText { text: box.displayText; color: box.enabled ? Theme.ink : Theme.muted }
    indicator: Image { source: "icons/chevron.svg"; x: box.width-26; y: (box.height-height)/2; width: 16; height: 16 }
    background: Rectangle { radius: 9; color: Theme.raised; border.color: box.activeFocus ? Theme.accent : Theme.border; border.width: box.activeFocus ? 2 : 1 }
    delegate: ItemDelegate {
        width: box.width
        height: 40
        highlighted: box.highlightedIndex === index
        contentItem: LabelText { text: modelData }
        background: Rectangle { color: highlighted ? Theme.selected : Theme.panel; radius: 6 }
    }
    popup: Popup {
        y: box.height + 6
        width: box.width
        padding: 5
        implicitHeight: Math.min(contentItem.implicitHeight + 10, 260)
        contentItem: ListView { clip: true; implicitHeight: contentHeight; model: box.popup.visible ? box.delegateModel : null; currentIndex: box.highlightedIndex; ScrollIndicator.vertical: ScrollIndicator {} }
        background: Rectangle { color: Theme.panel; radius: 10; border.color: Theme.border }
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.reduced ? 0 : 120 } }
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.reduced ? 0 : 80 } }
    }
}
