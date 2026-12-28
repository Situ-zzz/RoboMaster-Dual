import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Item {
    id: pane
    property string gainDraft: ""
    property string wheelDraft: ""
    property bool invertDraft: true
    property bool wasOpen: false
    function resetInputDraft() {
        gainDraft = AppState.value.gain
        wheelDraft = AppState.value.wheel
        invertDraft = AppState.value.invertY
    }
    Component.onCompleted: resetInputDraft()
    Connections {
        target: bridge
        function onChanged() {
            if (AppState.value.settingsOpen && !pane.wasOpen) pane.resetInputDraft()
            pane.wasOpen = AppState.value.settingsOpen
        }
    }
    Rectangle { anchors.fill: parent; color: Theme.panel; radius: 16; border.color: Theme.border }
    ColumnLayout {
        id: heading
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 24 }
        spacing: 16
        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                LabelText { Layout.fillWidth: true; text: "工作台设置"; font.pixelSize: 21; font.weight: Font.DemiBold }
                LabelText { Layout.fillWidth: true; text: "设备、输入与显示，尽在掌握"; font.pixelSize: 12; color: Theme.muted }
            }
            ActionButton { objectName: "closeSettings"; symbol: "close"; Accessible.name: "关闭设置"; Accessible.description: "关闭设置"; onClicked: bridge.toggleSettings() }
        }
        Rectangle {
            Layout.fillWidth: true; height: 42; radius: 10; color: Theme.raised
            RowLayout {
                anchors.fill: parent; anchors.margins: 4; spacing: 4
                Repeater {
                    model: [{key:"devices",label:"设备连接"},{key:"input",label:"键鼠输入"},{key:"display",label:"显示外观"}]
                    delegate: AbstractButton {
                        required property var modelData
                        Layout.fillWidth: true; Layout.fillHeight: true
                        objectName: "tab_"+modelData.key
                        contentItem: Item {
                            Row {
                                anchors.centerIn: parent
                                spacing: 5
                                LabelText { text: modelData.label; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 12; font.weight: Font.Medium; color: AppState.value.tab === modelData.key ? Theme.accent : Theme.muted }
                                Rectangle { visible: modelData.key === "display" && AppState.value.update.phase === "available"; width: 6; height: 6; radius: 3; anchors.verticalCenter: parent.verticalCenter; color: Theme.accent }
                            }
                        }
                        background: Rectangle { radius: 7; color: AppState.value.tab === modelData.key ? Theme.panel : "transparent"; border.color: parent.activeFocus ? Theme.accent : "transparent" }
                        onClicked: bridge.setTab(modelData.key)
                    }
                }
            }
        }
    }
    ScrollView {
        id: scroll
        objectName: "settingsScroll"
        anchors { left: parent.left; right: parent.right; top: heading.bottom; bottom: footer.top; topMargin: 22; leftMargin: 24; rightMargin: 24; bottomMargin: 16 }
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: ScrollBar.AsNeeded
        ColumnLayout {
            id: pages
            width: scroll.availableWidth
            spacing: 20
            property string tab: AppState.value.tab
            onTabChanged: { scroll.contentItem.contentY = 0; pageArrival.restart() }
            SequentialAnimation {
                id: pageArrival
                ParallelAnimation {
                    NumberAnimation { target: pages; property: "opacity"; from: .35; to: 1; duration: Theme.reduced ? 0 : 160; easing.type: Easing.OutCubic }
                    NumberAnimation { target: pages; property: "y"; from: 8; to: 0; duration: Theme.reduced ? 0 : 160; easing.type: Easing.OutCubic }
                }
            }
            ColumnLayout {
                visible: AppState.value.tab === "devices"; Layout.fillWidth: true; spacing: 16
                RowLayout {
                    Layout.fillWidth: true
                    LabelText { text: "控制链路"; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    ActionButton { objectName: "refreshPorts"; symbol: "refresh"; text: "刷新"; implicitHeight: 34; onClicked: bridge.refreshPorts() }
                }
                DeviceCard { profile: "dt07"; Layout.fillWidth: true }
                DeviceCard { profile: "vt13"; Layout.fillWidth: true }
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: routing.implicitHeight+28; radius: 10; color: Theme.selected
                    LabelText { id: routing; anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 } text: "自动路由\nDT07 优先控制，VT13 持续图传。链路切换时清空旧输入，请松开后重新按键。"; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 12; color: Theme.ink; lineHeight: 1.5 }
                }
            }
            ColumnLayout {
                visible: AppState.value.tab === "input"; Layout.fillWidth: true; spacing: 16
                LabelText { text: "鼠标与滚轮"; font.weight: Font.DemiBold }
                LabelText { text: "鼠标移动倍率"; color: Theme.muted; font.pixelSize: 12 }
                Field { id: gain; objectName: "gainField"; Layout.fillWidth: true; text: pane.gainDraft; onTextEdited: pane.gainDraft = text; inputMethodHints: Qt.ImhFormattedNumbersOnly; Accessible.name: "鼠标移动倍率" }
                LabelText { text: "滚轮每格数值"; color: Theme.muted; font.pixelSize: 12 }
                Field { id: wheel; objectName: "wheelField"; Layout.fillWidth: true; text: pane.wheelDraft; onTextEdited: pane.wheelDraft = text; inputMethodHints: Qt.ImhFormattedNumbersOnly; Accessible.name: "滚轮每格数值" }
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout { Layout.fillWidth: true; spacing: 4; LabelText { Layout.fillWidth: true; text: "反转 Y 轴" } LabelText { Layout.fillWidth: true; text: "开启后，向上移动为正"; color: Theme.muted; font.pixelSize: 12 } }
                    Toggle { id: invert; objectName: "invertToggle"; checked: pane.invertDraft; onToggled: pane.invertDraft = checked; Accessible.name: "反转 Y 轴" }
                }
                ActionButton { objectName: "applyInput"; text: "应用输入参数"; primary: true; Layout.fillWidth: true; onClicked: { bridge.applyInput(pane.gainDraft, pane.wheelDraft, pane.invertDraft); if (!AppState.value.noticeError) pane.resetInputDraft() } }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                LabelText { text: "快捷操作"; font.weight: Font.DemiBold }
                Repeater {
                    model: [{key:"F8",label:"开始 / 停止控制"},{key:"Esc",label:"打开 / 关闭设置"},{key:"F9",label:"连接 / 断开图传"},{key:"F10",label:"页面全屏"},{key:"F11",label:"图传全屏"}]
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        LabelText { text: modelData.label; Layout.fillWidth: true; color: Theme.muted }
                        Rectangle { width: Math.max(48, shortcutKey.implicitWidth + 18); height: 28; radius: 6; color: Theme.raised; border.color: Theme.border; LabelText { id: shortcutKey; anchors.centerIn: parent; text: modelData.key; font.pixelSize: 12 } }
                    }
                }
                LabelText { Layout.fillWidth: true; text: "失焦、最小化或链路断开会立即释放控制。"; wrapMode: Text.Wrap; font.pixelSize: 12; color: Theme.muted }
            }
            ColumnLayout {
                visible: AppState.value.tab === "display"; Layout.fillWidth: true; spacing: 16
                LabelText { text: "图传显示"; font.weight: Font.DemiBold }
                LabelText { text: "本地显示分辨率"; color: Theme.muted; font.pixelSize: 12 }
                Choice { objectName: "qualityChoice"; Layout.fillWidth: true; model: ["原始分辨率", "540p · 均衡", "720p · 清晰", "1080p · 细节"]; currentIndex: AppState.value.quality; onActivated: bridge.setQuality(currentIndex) }
                LabelText { text: "显示帧率上限"; color: Theme.muted; font.pixelSize: 12 }
                Choice { objectName: "fpsChoice"; Layout.fillWidth: true; model: ["15 FPS", "30 FPS", "60 FPS"]; currentIndex: [15,30,60].indexOf(AppState.value.fps); onActivated: bridge.setFps([15,30,60][currentIndex]) }
                ActionButton { text: "请求图传关键帧"; symbol: "refresh"; Layout.fillWidth: true; onClicked: bridge.requestKeyframe() }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    ActionButton { objectName: "settingsWindowFullscreen"; text: AppState.value.windowFullscreen && !AppState.value.fullscreen ? "退出页面全屏" : "页面全屏"; symbol: AppState.value.windowFullscreen && !AppState.value.fullscreen ? "compress" : "expand"; Layout.fillWidth: true; Accessible.description: "页面全屏 · F10"; onClicked: bridge.toggleWindowFullscreen() }
                    ActionButton { objectName: "settingsFullscreen"; text: AppState.value.fullscreen ? "退出图传全屏" : "图传全屏"; symbol: AppState.value.fullscreen ? "compress" : "expand"; Layout.fillWidth: true; Accessible.description: "图传全屏 · F11"; onClicked: bridge.toggleVideoFullscreen() }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                LabelText { text: "个性外观"; font.weight: Font.DemiBold }
                RowLayout {
                    Layout.fillWidth: true
                    LabelText { text: "界面主题"; Layout.fillWidth: true }
                    ThemeSwitch {}
                }
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout { Layout.fillWidth: true; spacing: 4; LabelText { Layout.fillWidth: true; text: "减少动画" } LabelText { Layout.fillWidth: true; text: "切换界面时立即完成"; font.pixelSize: 12; color: Theme.muted } }
                    Toggle { objectName: "reduceMotion"; checked: AppState.value.reduceMotion; Accessible.name: "减少动画"; onToggled: bridge.setReduceMotion(checked) }
                }
                LabelText { Layout.fillWidth: true; text: AppState.value.software ? "当前使用软件渲染，可通过正常启动恢复 GPU 渲染。" : "Qt Quick 原生渲染 · 自动适配显示缩放"; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: 12 }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                RowLayout {
                    Layout.fillWidth: true
                    LabelText { text: "软件更新"; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    Rectangle {
                        implicitWidth: versionPill.implicitWidth + 16
                        implicitHeight: 24
                        radius: 7
                        color: AppState.value.update.phase === "available" ? Theme.selected : Theme.raised
                        LabelText {
                            id: versionPill
                            anchors.centerIn: parent
                            font.pixelSize: 11
                            font.weight: Font.Medium
                            color: AppState.value.update.phase === "available" ? Theme.accent : Theme.muted
                            text: AppState.value.update.phase === "available" ? "新版本 v" + AppState.value.update.latest : "v" + AppState.value.version
                        }
                    }
                }
                LabelText {
                    id: updateStatusLabel
                    objectName: "updateStatusLabel"
                    Layout.fillWidth: true
                    text: AppState.value.update.message
                    wrapMode: Text.Wrap
                    elide: Text.ElideNone
                    font.pixelSize: 12
                    color: AppState.value.update.phase === "error" ? Theme.danger : AppState.value.update.phase === "up_to_date" ? Theme.good : AppState.value.update.phase === "available" ? Theme.accent : Theme.muted
                }
                ActionButton {
                    objectName: "checkUpdateButton"
                    symbol: "refresh"
                    text: AppState.value.update.phase === "checking" ? "正在检查更新…" : "检查更新"
                    enabled: AppState.value.update.phase !== "checking"
                    Layout.fillWidth: true
                    onClicked: bridge.checkUpdates()
                }
                ActionButton {
                    objectName: "settingsUpgradeButton"
                    visible: AppState.value.update.phase === "available" || AppState.value.update.phase === "error"
                    primary: AppState.value.update.phase === "available"
                    text: AppState.value.update.phase === "available" ? "前往 GitHub 升级" : "打开 GitHub 发布页"
                    Layout.fillWidth: true
                    onClicked: bridge.openUpdateUrl()
                }
            }
        }
    }
    Rectangle {
        id: footer
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 1 }
        height: 106; radius: 16; color: Theme.panel
        Rectangle { anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 23; rightMargin: 23 } height: 1; color: Theme.border }
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 20; spacing: 8
            ActionButton { objectName: "settingsStart"; Layout.fillWidth: true; text: "返回画面并开始控制"; enabled: AppState.value.ready; primary: true; onClicked: bridge.toggleCapture() }
            LabelText { text: "设置期间控制已释放"; font.pixelSize: 12; color: Theme.muted; Layout.alignment: Qt.AlignHCenter }
        }
    }
}
