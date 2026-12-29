import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
Item {
    id: pane
    property string gainDraft: ""
    property string gainYDraft: ""
    property string wheelDraft: ""
    property bool invertDraft: true
    property bool linkGainDraft: true
    property bool wasOpen: false
    function formatNum(v, decimals) {
        var n = Number(v)
        if (!isFinite(n)) return ""
        return Number(n.toFixed(decimals)).toString()
    }
    function parsedOr(text, fallback, lo, hi) {
        var n = Number(text)
        if (!isFinite(n)) return fallback
        return Math.max(lo, Math.min(hi, n))
    }
    function resetInputDraft() {
        gainDraft = AppState.value.gainX || AppState.value.gain
        gainYDraft = AppState.value.gainY || gainDraft
        wheelDraft = AppState.value.wheel
        invertDraft = AppState.value.invertY
        linkGainDraft = AppState.value.linkGain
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
                visible: AppState.value.tab === "input"; Layout.fillWidth: true; spacing: 14
                LabelText { text: "鼠标与滚轮"; font.weight: Font.DemiBold }
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout { Layout.fillWidth: true; spacing: 3; LabelText { Layout.fillWidth: true; text: "锁定 X / Y 轴同步" } LabelText { Layout.fillWidth: true; text: "关闭后可分别调校偏航与俯仰灵敏度"; color: Theme.muted; font.pixelSize: 11 } }
                    Toggle { id: linkGainToggle; objectName: "linkGainToggle"; checked: pane.linkGainDraft; onToggled: { pane.linkGainDraft = checked; if (checked) pane.gainYDraft = pane.gainDraft } Accessible.name: "锁定 X / Y 轴同步" }
                }
                LabelText { text: pane.linkGainDraft ? "鼠标移动倍率" : "X 轴倍率（偏航）"; color: Theme.muted; font.pixelSize: 12 }
                RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    ValueSlider {
                        id: gainSlider
                        objectName: "gainSlider"
                        Layout.fillWidth: true
                        from: 0.1; to: 5.0; stepSize: 0.05
                        value: pane.parsedOr(pane.gainDraft, 1.0, 0.1, 5.0)
                        onMoved: {
                            pane.gainDraft = pane.formatNum(value, 2)
                            if (pane.linkGainDraft) pane.gainYDraft = pane.gainDraft
                        }
                    }
                    Field {
                        id: gain
                        objectName: "gainField"
                        Layout.preferredWidth: 82
                        text: pane.gainDraft
                        onTextEdited: {
                            pane.gainDraft = text
                            if (pane.linkGainDraft) pane.gainYDraft = text
                        }
                        inputMethodHints: Qt.ImhFormattedNumbersOnly
                        Accessible.name: "鼠标移动倍率"
                    }
                }
                LabelText { visible: !pane.linkGainDraft; text: "Y 轴倍率（俯仰）"; color: Theme.muted; font.pixelSize: 12 }
                RowLayout {
                    visible: !pane.linkGainDraft
                    Layout.fillWidth: true; spacing: 10
                    ValueSlider {
                        id: gainYSlider
                        objectName: "gainYSlider"
                        Layout.fillWidth: true
                        from: 0.1; to: 5.0; stepSize: 0.05
                        value: pane.parsedOr(pane.gainYDraft, 1.0, 0.1, 5.0)
                        onMoved: pane.gainYDraft = pane.formatNum(value, 2)
                    }
                    Field {
                        id: gainY
                        objectName: "gainYField"
                        Layout.preferredWidth: 82
                        text: pane.gainYDraft
                        onTextEdited: pane.gainYDraft = text
                        inputMethodHints: Qt.ImhFormattedNumbersOnly
                        Accessible.name: "Y 轴灵敏度倍率"
                    }
                }
                LabelText { text: "滚轮每格数值"; color: Theme.muted; font.pixelSize: 12 }
                RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    ValueSlider {
                        id: wheelSlider
                        objectName: "wheelSlider"
                        Layout.fillWidth: true
                        from: 10; to: 500; stepSize: 5
                        value: pane.parsedOr(pane.wheelDraft, 100, 10, 500)
                        onMoved: pane.wheelDraft = pane.formatNum(value, 0)
                    }
                    Field {
                        id: wheel
                        objectName: "wheelField"
                        Layout.preferredWidth: 82
                        text: pane.wheelDraft
                        onTextEdited: pane.wheelDraft = text
                        inputMethodHints: Qt.ImhFormattedNumbersOnly
                        Accessible.name: "滚轮每格数值"
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout { Layout.fillWidth: true; spacing: 4; LabelText { Layout.fillWidth: true; text: "反转 Y 轴" } LabelText { Layout.fillWidth: true; text: "开启后，向上移动为正"; color: Theme.muted; font.pixelSize: 12 } }
                    Toggle { id: invert; objectName: "invertToggle"; checked: pane.invertDraft; onToggled: pane.invertDraft = checked; Accessible.name: "反转 Y 轴" }
                }
                ActionButton {
                    objectName: "applyInput"
                    text: "应用并保存输入参数"
                    primary: true
                    Layout.fillWidth: true
                    onClicked: {
                        bridge.applyInputAxes(pane.gainDraft, pane.gainYDraft, pane.wheelDraft, pane.invertDraft, pane.linkGainDraft)
                        if (!AppState.value.noticeError) pane.resetInputDraft()
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                RowLayout {
                    Layout.fillWidth: true
                    LabelText { text: "快捷键设置"; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    ActionButton { objectName: "resetShortcutsButton"; text: "恢复默认"; font.pixelSize: 12; implicitHeight: 30; onClicked: bridge.resetShortcuts() }
                }
                Repeater {
                    model: [
                        {id:"capture",label:"开始 / 停止控制",def:"F8"},
                        {id:"settings",label:"打开 / 关闭设置",def:"Esc"},
                        {id:"video",label:"连接 / 断开图传",def:"F9"},
                        {id:"window_fullscreen",label:"页面全屏",def:"F10"},
                        {id:"video_fullscreen",label:"图传全屏",def:"F11"},
                        {id:"screenshot",label:"一键截图",def:"F12"},
                        {id:"record_video",label:"开始 / 停止录屏",def:"F7"},
                        {id:"telemetry",label:"实时性能浮层",def:"F6"}
                    ]
                    delegate: RowLayout {
                        id: shortcutRow
                        required property var modelData
                        property bool listening: AppState.value.recordingShortcut === modelData.id
                        property string boundKey: (AppState.value.shortcuts && AppState.value.shortcuts[modelData.id]) ? AppState.value.shortcuts[modelData.id] : modelData.def
                        Layout.fillWidth: true
                        spacing: 8
                        LabelText { text: shortcutRow.modelData.label; Layout.fillWidth: true; color: Theme.muted; font.pixelSize: 13 }
                        AbstractButton {
                            id: keyCap
                            objectName: "shortcut_" + shortcutRow.modelData.id
                            hoverEnabled: true
                            implicitHeight: 30
                            implicitWidth: Math.max(66, shortcutKey.implicitWidth + 22)
                            Accessible.name: shortcutRow.modelData.label + " 快捷键"
                            ToolTip.visible: hovered
                            ToolTip.delay: 400
                            ToolTip.text: shortcutRow.listening ? "按下新快捷键，或按 Esc 取消" : "点击修改快捷键（默认 " + shortcutRow.modelData.def + "）"
                            onClicked: bridge.startShortcutRecording(shortcutRow.modelData.id)
                            contentItem: LabelText {
                                id: shortcutKey
                                horizontalAlignment: Text.AlignHCenter
                                text: shortcutRow.listening ? "请按键…" : shortcutRow.boundKey
                                font.pixelSize: 12
                                font.weight: shortcutRow.listening ? Font.DemiBold : Font.Medium
                                color: shortcutRow.listening ? Theme.accentInk : Theme.ink
                            }
                            background: Rectangle {
                                radius: 7
                                color: shortcutRow.listening ? Theme.accent : keyCap.hovered ? Theme.selected : Theme.raised
                                border.color: shortcutRow.listening || keyCap.activeFocus ? Theme.accent : Theme.border
                                border.width: shortcutRow.listening || keyCap.activeFocus ? 1.5 : 1
                            }
                        }
                    }
                }
                LabelText { Layout.fillWidth: true; text: "点击按键框后直接按下新快捷键（Esc 取消）。为防赛场误触，禁止裸绑 WASD 等机器人控制键。"; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 11; color: Theme.muted; lineHeight: 1.4 }
            }
            ColumnLayout {
                visible: AppState.value.tab === "display"; Layout.fillWidth: true; spacing: 14
                LabelText { text: "图传显示与解码"; font.weight: Font.DemiBold }
                LabelText { text: "本地显示分辨率"; color: Theme.muted; font.pixelSize: 12 }
                Choice { objectName: "qualityChoice"; Layout.fillWidth: true; model: ["原始分辨率", "540p · 均衡", "720p · 清晰", "1080p · 细节"]; currentIndex: AppState.value.quality; onActivated: bridge.setQuality(currentIndex) }
                LabelText { text: "显示帧率上限"; color: Theme.muted; font.pixelSize: 12 }
                Choice { objectName: "fpsChoice"; Layout.fillWidth: true; model: ["15 FPS", "30 FPS", "60 FPS"]; currentIndex: [15,30,60].indexOf(AppState.value.fps); onActivated: bridge.setFps([15,30,60][currentIndex]) }
                LabelText { text: "画面填充模式"; color: Theme.muted; font.pixelSize: 12 }
                Choice { objectName: "videoFitChoice"; Layout.fillWidth: true; model: ["等比完整（不裁切）", "裁切铺满（无黑边）"]; currentIndex: AppState.value.videoFit === "cover" ? 1 : 0; onActivated: bridge.setVideoFit(currentIndex === 1 ? "cover" : "contain") }
                LabelText { text: "视频解码方式"; color: Theme.muted; font.pixelSize: 12 }
                Choice {
                    objectName: "decodeModeChoice"
                    Layout.fillWidth: true
                    model: ["自动（智能选优 · 推荐）", "多核软解（低延迟 · 0 帧缓冲）", "极速软解（弱机高帧率）", "硬件解码（GPU）"]
                    currentIndex: Math.max(0, ["auto", "software", "fast", "hardware"].indexOf(AppState.value.decodeMode))
                    onActivated: bridge.setDecodeMode(["auto", "software", "fast", "hardware"][currentIndex])
                }
                LabelText {
                    objectName: "decodeBackendStatus"
                    Layout.fillWidth: true
                    text: "当前生效：" + AppState.value.decodeLabel + (AppState.value.hwDecoders.length ? " · 可用硬解：" + AppState.value.hwDecoders.join(" / ") : " · 未检测到硬解后端")
                    wrapMode: Text.Wrap
                    elide: Text.ElideNone
                    font.pixelSize: 11
                    color: Theme.good
                }
                ActionButton { text: "请求图传关键帧"; symbol: "refresh"; Layout.fillWidth: true; onClicked: bridge.requestKeyframe() }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    ActionButton { objectName: "settingsWindowFullscreen"; text: AppState.value.windowFullscreen && !AppState.value.fullscreen ? "退出页面全屏" : "页面全屏"; symbol: AppState.value.windowFullscreen && !AppState.value.fullscreen ? "compress" : "expand"; Layout.fillWidth: true; Accessible.description: "页面全屏 · " + (AppState.value.shortcuts.window_fullscreen || "F10"); onClicked: bridge.toggleWindowFullscreen() }
                    ActionButton { objectName: "settingsFullscreen"; text: AppState.value.fullscreen ? "退出图传全屏" : "图传全屏"; symbol: AppState.value.fullscreen ? "compress" : "expand"; Layout.fillWidth: true; Accessible.description: "图传全屏 · " + (AppState.value.shortcuts.video_fullscreen || "F11"); onClicked: bridge.toggleVideoFullscreen() }
                }
                ActionButton { objectName: "openCaptureDirButton"; symbol: "camera"; text: "打开截图与录像目录"; Layout.fillWidth: true; onClicked: bridge.openCaptureDir() }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                LabelText { text: "遥测与辅助准星"; font.weight: Font.DemiBold }
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout { Layout.fillWidth: true; spacing: 3; LabelText { Layout.fillWidth: true; text: "实时性能遥测浮层" } LabelText { Layout.fillWidth: true; text: "显示 FPS、码率、解码后端与发包率（" + (AppState.value.shortcuts.telemetry || "F6") + "）"; color: Theme.muted; font.pixelSize: 11 } }
                    Toggle { objectName: "telemetryToggle"; checked: AppState.value.showTelemetry; Accessible.name: "实时性能遥测浮层"; onToggled: bridge.setShowTelemetry(checked) }
                }
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout { Layout.fillWidth: true; spacing: 3; LabelText { Layout.fillWidth: true; text: "调试辅助准星" } LabelText { Layout.fillWidth: true; text: "纯本地叠加参考线，支持大小与偏移微调"; color: Theme.muted; font.pixelSize: 11 } }
                    Toggle {
                        objectName: "crosshairToggle"
                        checked: AppState.value.crosshair.enabled
                        Accessible.name: "调试辅助准星"
                        onToggled: bridge.setCrosshair(checked, AppState.value.crosshair.opacity, AppState.value.crosshair.offsetX, AppState.value.crosshair.offsetY, AppState.value.crosshair.color)
                    }
                }
                ColumnLayout {
                    visible: AppState.value.crosshair.enabled
                    Layout.fillWidth: true
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true; spacing: 10
                        LabelText { text: "准星颜色"; color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true }
                        Repeater {
                            model: ["#67e8f9", "#79d9b2", "#ff6b7a", "#ffffff"]
                            delegate: AbstractButton {
                                required property string modelData
                                required property int index
                                objectName: "crosshairColor_" + index
                                implicitWidth: 24; implicitHeight: 24
                                onClicked: bridge.setCrosshair(true, AppState.value.crosshair.opacity, AppState.value.crosshair.offsetX, AppState.value.crosshair.offsetY, modelData)
                                background: Rectangle {
                                    radius: 12
                                    color: modelData
                                    border.color: AppState.value.crosshair.color === modelData ? Theme.accent : Theme.border
                                    border.width: AppState.value.crosshair.color === modelData ? 2.5 : 1
                                }
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        LabelText { text: "准星大小"; color: Theme.muted; font.pixelSize: 12; Layout.preferredWidth: 52 }
                        ValueSlider {
                            id: crosshairSizeSlider
                            objectName: "crosshairSizeSlider"
                            Layout.fillWidth: true
                            from: 0.4; to: 3.0; stepSize: 0.05
                            value: AppState.value.crosshair.scale
                            onMoved: bridge.setCrosshairScale(value)
                        }
                        LabelText { text: Math.round(AppState.value.crosshair.scale * 100) + "%"; font.pixelSize: 11; color: Theme.muted; Layout.preferredWidth: 42; horizontalAlignment: Text.AlignRight }
                    }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        LabelText { text: "透明度"; color: Theme.muted; font.pixelSize: 12; Layout.preferredWidth: 52 }
                        ValueSlider {
                            Layout.fillWidth: true
                            from: 0.1; to: 1.0; stepSize: 0.05
                            value: AppState.value.crosshair.opacity
                            onMoved: bridge.setCrosshair(true, value, AppState.value.crosshair.offsetX, AppState.value.crosshair.offsetY, AppState.value.crosshair.color)
                        }
                        LabelText { text: Math.round(AppState.value.crosshair.opacity * 100) + "%"; font.pixelSize: 11; color: Theme.muted; Layout.preferredWidth: 42; horizontalAlignment: Text.AlignRight }
                    }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        LabelText { text: "X 偏移"; color: Theme.muted; font.pixelSize: 12; Layout.preferredWidth: 52 }
                        ValueSlider {
                            Layout.fillWidth: true
                            from: -120; to: 120; stepSize: 1
                            value: AppState.value.crosshair.offsetX
                            onMoved: bridge.setCrosshair(true, AppState.value.crosshair.opacity, Math.round(value), AppState.value.crosshair.offsetY, AppState.value.crosshair.color)
                        }
                        LabelText { text: AppState.value.crosshair.offsetX + "px"; font.pixelSize: 11; color: Theme.muted; Layout.preferredWidth: 42; horizontalAlignment: Text.AlignRight }
                    }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 8
                        LabelText { text: "Y 偏移"; color: Theme.muted; font.pixelSize: 12; Layout.preferredWidth: 52 }
                        ValueSlider {
                            Layout.fillWidth: true
                            from: -120; to: 120; stepSize: 1
                            value: AppState.value.crosshair.offsetY
                            onMoved: bridge.setCrosshair(true, AppState.value.crosshair.opacity, AppState.value.crosshair.offsetX, Math.round(value), AppState.value.crosshair.color)
                        }
                        LabelText { text: AppState.value.crosshair.offsetY + "px"; font.pixelSize: 11; color: Theme.muted; Layout.preferredWidth: 42; horizontalAlignment: Text.AlignRight }
                    }
                    ActionButton { objectName: "resetCrosshairOffset"; text: "准星偏移归零"; font.pixelSize: 12; implicitHeight: 32; Layout.fillWidth: true; onClicked: bridge.resetCrosshairOffset() }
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
                    color: AppState.value.update.phase === "error" ? Theme.danger : AppState.value.update.phase === "up_to_date" ? Theme.good : (AppState.value.update.phase === "available" || AppState.value.update.busy) ? Theme.accent : Theme.muted
                }
                LabelText {
                    objectName: "updateDetailLabel"
                    visible: AppState.value.update.detail.length > 0
                    Layout.fillWidth: true
                    text: AppState.value.update.detail
                    wrapMode: Text.Wrap
                    elide: Text.ElideNone
                    font.pixelSize: 11
                    color: Theme.muted
                }
                Rectangle {
                    id: settingsUpdateProgress
                    objectName: "updateProgressBar"
                    property bool active: AppState.value.update.phase === "downloading" || AppState.value.update.phase === "verifying" || AppState.value.update.phase === "extracting" || AppState.value.update.phase === "installing"
                    visible: active
                    Layout.fillWidth: true
                    height: 6
                    radius: 3
                    color: Theme.raised
                    clip: true
                    Rectangle {
                        height: parent.height
                        radius: 3
                        color: Theme.accent
                        width: AppState.value.update.progress >= 0 ? parent.width * Math.max(0.03, Math.min(1, AppState.value.update.progress)) : parent.width * 0.35
                        x: AppState.value.update.progress >= 0 ? 0 : settingsPulse.value * (parent.width - width)
                        QtObject {
                            id: settingsPulse
                            property real value: 0
                            SequentialAnimation on value {
                                running: settingsUpdateProgress.visible && AppState.value.update.progress < 0 && !Theme.reduced
                                loops: Animation.Infinite
                                NumberAnimation { from: 0; to: 1; duration: 900; easing.type: Easing.InOutSine }
                                NumberAnimation { from: 1; to: 0; duration: 900; easing.type: Easing.InOutSine }
                            }
                        }
                    }
                }
                ActionButton {
                    objectName: "checkUpdateButton"
                    symbol: "refresh"
                    text: AppState.value.update.phase === "checking" ? "正在检查更新…" : "检查更新"
                    enabled: !AppState.value.update.busy
                    Layout.fillWidth: true
                    onClicked: bridge.checkUpdates()
                }
                ActionButton {
                    objectName: "settingsAutoUpdateButton"
                    visible: (AppState.value.update.phase === "available" || (AppState.value.update.phase === "error" && AppState.value.update.latest.length > 0)) && AppState.value.update.canAutoUpdate
                    primary: true
                    text: AppState.value.update.phase === "error" ? "重新自动下载并安装 v" + AppState.value.update.latest : "自动下载并安装 v" + AppState.value.update.latest
                    Layout.fillWidth: true
                    onClicked: bridge.startAutoUpdate()
                }
                ActionButton {
                    objectName: "cancelUpdateButton"
                    visible: AppState.value.update.phase === "downloading"
                    destructive: true
                    text: "取消自动下载"
                    Layout.fillWidth: true
                    onClicked: bridge.cancelAutoUpdate()
                }
                ActionButton {
                    objectName: "settingsUpgradeButton"
                    visible: AppState.value.update.phase === "available" || AppState.value.update.phase === "downloading" || AppState.value.update.phase === "error"
                    primary: AppState.value.update.phase === "available" && !AppState.value.update.canAutoUpdate
                    text: AppState.value.update.phase === "error" && AppState.value.update.latest.length === 0 ? "打开 GitHub 发布页" : "前往 GitHub 下载压缩包"
                    Layout.fillWidth: true
                    onClicked: bridge.openUpdateUrl()
                }
                LabelText {
                    visible: AppState.value.update.phase === "available" || AppState.value.update.busy || !AppState.value.update.canAutoUpdate
                    Layout.fillWidth: true
                    text: AppState.value.update.canAutoUpdate ? "自动更新会校验 SHA-256 并在退出后自动替换重启，所有个人设置均会保留。" : AppState.value.update.autoUpdateReason
                    wrapMode: Text.Wrap
                    elide: Text.ElideNone
                    font.pixelSize: 11
                    color: Theme.muted
                    lineHeight: 1.4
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
