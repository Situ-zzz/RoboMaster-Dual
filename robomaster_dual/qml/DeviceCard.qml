import QtQuick
import QtQuick.Layouts
Rectangle {
    id: card
    required property string profile
    property var link: AppState.value[profile]
    property bool connected: link.phase === "connected"
    property var portEntries: [{path: "", label: "自动识别"}].concat(
        AppState.value.ports
            .filter(p => p.profile === profile || !p.profile)
            .map(p => ({
                path: p.path,
                label: p.vt13_role === "protocol" ? (p.path + " · Protocol（默认）")
                     : p.vt13_role === "debug" ? (p.path + " · Debug")
                     : p.path
            }))
    )
    implicitHeight: content.implicitHeight + 32
    radius: 12; color: Theme.raised; border.color: Theme.border
    ColumnLayout {
        id: content
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Rectangle {
                Layout.preferredWidth: 34; Layout.preferredHeight: 34
                radius: 10; color: Theme.selected
                Image { anchors.centerIn: parent; width: 19; height: 19; source: "icons/usb.svg" }
            }
            ColumnLayout {
                spacing: 2; Layout.fillWidth: true
                LabelText { Layout.fillWidth: true; text: card.profile.toUpperCase(); font.weight: Font.DemiBold }
                LabelText { Layout.fillWidth: true; text: card.profile === "dt07" ? "优先控制链路" : "图传与备用控制"; font.pixelSize: 12; color: Theme.muted }
            }
            Rectangle {
                implicitWidth: phaseLabel.implicitWidth + 16
                implicitHeight: 25
                radius: 7
                color: Theme.panel
                LabelText {
                    id: phaseLabel
                    anchors.centerIn: parent
                    font.pixelSize: 12
                    color: card.connected ? Theme.good : card.link.phase === "error" ? Theme.danger : Theme.muted
                    text: ({connected:"已连接", opening:"连接中", closing:"断开中", paused:"已暂停", error:"连接异常", ambiguous:"请选择串口"})[card.link.phase] || "未连接"
                }
            }
        }
        Choice {
            id: ports
            objectName: card.profile+"PortChoice"
            Layout.fillWidth: true
            model: card.portEntries.map(e => e.label)
            displayText: (card.profile === "dt07" ? AppState.value.dt07Port : AppState.value.vt13Port) || "自动识别串口"
            enabled: !card.connected && card.link.phase !== "opening" && card.link.phase !== "closing"
            onActivated: bridge.setPort(card.profile, card.portEntries[currentIndex].path)
        }
        Field {
            objectName: card.profile+"PortField"
            Layout.fillWidth: true
            text: card.profile === "dt07" ? AppState.value.dt07Port : AppState.value.vt13Port
            placeholderText: Qt.platform.os === "windows" ? "或手动输入 COM3" : "或手动输入 /dev/ttyACM0"
            enabled: ports.enabled
            onTextEdited: bridge.setPort(card.profile, text)
            Accessible.name: card.profile.toUpperCase()+" 串口"
        }
        LabelText {
            Layout.fillWidth: true; visible: card.link.error.length > 0
            text: card.link.error; color: Theme.danger; font.pixelSize: 12
            wrapMode: Text.Wrap; elide: Text.ElideNone
        }
        ActionButton {
            objectName: card.profile+"Connect"
            Layout.fillWidth: true
            text: card.connected || card.link.phase === "opening" ? "断开连接" : "连接 "+card.profile.toUpperCase()
            enabled: card.link.phase !== "closing"
            primary: !card.connected
            onClicked: bridge.toggleLink(card.profile)
        }
    }
}
