import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Effects
import RoboMaster 1.0
ApplicationWindow {
    id: window
    objectName: "mainWindow"
    visible: true
    width: 1280; height: 800
    minimumWidth: 640; minimumHeight: 480
    title: "RoboMaster Dual · DT07 / VT13 · "+AppState.value.version
    color: videoFullscreen ? "#000000" : Theme.bg
    property bool compact: width < 1000
    property bool videoFullscreen: AppState.value.fullscreen
    property bool capturingNow: AppState.value.capturing
    property bool hudActive: true
    property bool hudHovered: fullscreenBtn.hovered || fullscreenVideoBtn.hovered || fullscreenCaptureBtn.hovered || fullscreenSettingsBtn.hovered
    property bool fullscreenHudVisible: !videoFullscreen || (!AppState.value.capturing && (hudActive || hudHovered || AppState.value.settingsOpen || !AppState.value.hasFrame))
    property real drawerProgress: AppState.value.settingsOpen ? 1 : 0
    Behavior on drawerProgress {
        NumberAnimation { duration: Theme.reduced ? 0 : AppState.value.settingsOpen ? 220 : 180; easing.type: Easing.OutCubic }
    }
    onDrawerProgressChanged: {
        if (drawerProgress === 0 && !AppState.value.settingsOpen) Qt.callLater(bridge.drawerClosed)
    }
    Timer {
        id: hudTimer
        interval: 3000
        repeat: false
        onTriggered: {
            if (window.videoFullscreen && !window.hudHovered && !AppState.value.settingsOpen && AppState.value.hasFrame) {
                window.hudActive = false
            }
        }
    }
    function wakeHud() {
        hudActive = true
        if (videoFullscreen && !AppState.value.capturing && AppState.value.hasFrame && !AppState.value.settingsOpen && !hudHovered) {
            hudTimer.restart()
        } else {
            hudTimer.stop()
        }
    }
    onVideoFullscreenChanged: wakeHud()
    onCapturingNowChanged: {
        if (!capturingNow && videoFullscreen) wakeHud()
        else if (capturingNow) hudTimer.stop()
    }
    onHudHoveredChanged: {
        if (hudHovered) hudTimer.stop()
        else if (videoFullscreen) wakeHud()
    }
    Connections {
        target: bridge
        function onChanged() {
            if (!window.videoFullscreen) {
                hudTimer.stop()
                window.hudActive = true
            } else if (AppState.value.capturing) {
                hudTimer.stop()
            } else if (!AppState.value.hasFrame || AppState.value.settingsOpen) {
                hudTimer.stop()
                window.hudActive = true
            } else if (window.hudActive && !window.hudHovered && !hudTimer.running) {
                hudTimer.restart()
            }
        }
    }
    Rectangle {
        id: header
        objectName: "headerBar"
        visible: !window.videoFullscreen
        height: window.videoFullscreen ? 0 : (window.compact ? 78 : 88)
        anchors { left: parent.left; right: parent.right; top: parent.top }
        color: Theme.panel
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 24; anchors.rightMargin: 24
            spacing: 16
            Rectangle {
                width: 42; height: 42; radius: 13; color: Theme.accent
                LabelText { anchors.centerIn: parent; text: "R"; font.pixelSize: 25; font.weight: Font.Bold; color: Theme.accentInk }
            }
            ColumnLayout {
                spacing: 3
                LabelText { text: "RoboMaster Dual"; font.pixelSize: window.compact ? 17 : 20; font.weight: Font.DemiBold }
                LabelText { text: "DUAL LINK CONSOLE"; font.pixelSize: 10; font.letterSpacing: 2; color: Theme.muted }
            }
            Rectangle { visible: !window.compact; width: 1; height: 32; color: Theme.border; Layout.leftMargin: 6; Layout.rightMargin: 6 }
            ColumnLayout {
                visible: !window.compact; spacing: 3
                LabelText { text: "当前控制源"; font.pixelSize: 11; color: Theme.muted }
                LabelText { text: AppState.value.source ? AppState.value.source.toUpperCase()+" · "+(AppState.value.source === "dt07" ? "优先链路" : "备用链路") : "等待设备"; font.pixelSize: 13; color: AppState.value.ready ? Theme.good : Theme.muted; font.weight: Font.Medium }
            }
            Item { Layout.fillWidth: true }
            RowLayout {
                visible: !window.compact; spacing: 14
                Repeater {
                    model: ["dt07", "vt13"]
                    delegate: Row {
                        required property string modelData
                        spacing: 6
                        Rectangle { width: 6; height: 6; radius: 3; anchors.verticalCenter: parent.verticalCenter; color: AppState.value[modelData].phase === "connected" ? Theme.good : Theme.muted }
                        LabelText { text: modelData.toUpperCase(); color: Theme.muted; font.pixelSize: 12 }
                    }
                }
            }
            ActionButton { objectName: "videoButton"; symbol: "video"; text: window.width < 780 ? "" : AppState.value.videoRunning ? "断开图传" : "连接图传"; Accessible.name: "连接或断开图传"; Accessible.description: "图传 · F9"; onClicked: bridge.toggleVideo() }
            ThemeSwitch {}
            ActionButton {
                objectName: "settingsButton"
                symbol: "settings"
                Accessible.name: "工作台设置"
                Accessible.description: AppState.value.update.phase === "available" ? "设置 · 有新版本可用 · Esc" : "设置 · Esc"
                onClicked: bridge.toggleSettings()
                Rectangle {
                    visible: AppState.value.update.phase === "available"
                    width: 8; height: 8; radius: 4
                    color: Theme.accent
                    border.color: Theme.panel; border.width: 1
                    anchors { top: parent.top; right: parent.right; topMargin: 6; rightMargin: 6 }
                }
            }
        }
    }
    Rectangle {
        id: viewport
        objectName: "videoViewport"
        anchors {
            left: parent.left
            right: parent.right
            top: window.videoFullscreen ? parent.top : header.bottom
            bottom: window.videoFullscreen ? parent.bottom : controlBar.top
            leftMargin: window.videoFullscreen ? 0 : (window.width < 800 ? 12 : 20)
            rightMargin: window.videoFullscreen ? 0 : (window.width < 800 ? 12 : 20)
            topMargin: window.videoFullscreen ? 0 : (window.width < 800 ? 12 : 20)
            bottomMargin: window.videoFullscreen ? 0 : 12
        }
        radius: window.videoFullscreen ? 0 : 16
        color: window.videoFullscreen ? "#000000" : "#070c16"
        border.color: window.videoFullscreen ? "transparent" : "#25334a"
        border.width: window.videoFullscreen ? 0 : 1
        VideoSurface { id: video; objectName: "videoSurface"; anchors.fill: parent; anchors.margins: window.videoFullscreen ? 0 : 1; visible: AppState.value.hasFrame }
        Rectangle { visible: !AppState.value.hasFrame; anchors.fill: parent; anchors.margins: window.videoFullscreen ? 0 : 1; radius: window.videoFullscreen ? 0 : 16; gradient: Gradient { GradientStop { position: 0; color: "#101c2e" } GradientStop { position: 1; color: "#080e19" } } }
        Column {
            anchors.centerIn: parent
            width: Math.min(580, parent.width-64)
            spacing: 16
            visible: !AppState.value.hasFrame
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 86; height: 86; radius: 26; color: "#172943"; border.color: "#294262"
                Image { anchors.centerIn: parent; width: 36; height: 36; source: "icons/video.svg"; sourceSize.width: 48; sourceSize.height: 48 }
            }
            LabelText { anchors.horizontalCenter: parent.horizontalCenter; width: parent.width; text: AppState.value.videoPhase === "error" ? "图传连接未就绪" : "等待画面接入"; font.pixelSize: window.height < 600 ? 20 : 25; font.weight: Font.DemiBold; color: "#ecf3ff"; horizontalAlignment: Text.AlignHCenter }
            LabelText { width: parent.width; text: AppState.value.videoMessage || "连接 VT13，开启低延迟图传"; color: "#aabbd4"; font.pixelSize: 13; wrapMode: Text.Wrap; elide: Text.ElideNone; horizontalAlignment: Text.AlignHCenter; lineHeight: 1.45 }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 8
                visible: window.height > 600
                Rectangle { width: 42; height: 24; radius: 6; color: "#1c2b42"; LabelText { anchors.centerIn: parent; text: "F9"; color: "#becfea"; font.pixelSize: 11 } }
                LabelText { height: 24; text: "连接或断开图传"; color: "#95a9c7"; font.pixelSize: 12 }
                Rectangle { width: 42; height: 24; radius: 6; color: "#1c2b42"; LabelText { anchors.centerIn: parent; text: "F10"; color: "#becfea"; font.pixelSize: 11 } }
                LabelText { height: 24; text: "页面全屏"; color: "#95a9c7"; font.pixelSize: 12 }
                Rectangle { width: 42; height: 24; radius: 6; color: "#1c2b42"; LabelText { anchors.centerIn: parent; text: "F11"; color: "#becfea"; font.pixelSize: 11 } }
                LabelText { height: 24; text: window.videoFullscreen ? "退出图传全屏" : "图传全屏"; color: "#95a9c7"; font.pixelSize: 12 }
            }
        }
        MouseArea {
            id: videoMouseArea
            objectName: "videoMouseArea"
            anchors.fill: parent
            z: 1
            enabled: !AppState.value.capturing && !AppState.value.settingsOpen
            hoverEnabled: window.videoFullscreen && !AppState.value.capturing
            acceptedButtons: Qt.LeftButton
            onPositionChanged: if (window.videoFullscreen && !AppState.value.capturing) window.wakeHud()
            onDoubleClicked: if (!AppState.value.capturing && !AppState.value.settingsOpen) bridge.toggleVideoFullscreen()
        }
        RowLayout {
            id: topHud
            objectName: "videoTopHud"
            z: 2
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 18 }
            spacing: 10
            opacity: window.fullscreenHudVisible ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.reduced ? 0 : 180; easing.type: Easing.OutCubic } }
            Rectangle {
                id: sourceBadge
                objectName: "videoSourceBadge"
                implicitWidth: badgeRow.implicitWidth+24; implicitHeight: 30; radius: 8; color: "#c91c2a3e"; border.color: "#32425a"
                Row {
                    id: badgeRow
                    anchors.centerIn: parent
                    spacing: 8
                    LabelText { text: "VT13  /  "+(AppState.value.demo ? "离线演示" : "实时图传"); font.pixelSize: 11; font.letterSpacing: .6; color: "#cbd9ee" }
                    Rectangle { visible: window.videoFullscreen; width: 1; height: 12; anchors.verticalCenter: parent.verticalCenter; color: "#3b506f" }
                    Rectangle { visible: window.videoFullscreen; width: 6; height: 6; radius: 3; anchors.verticalCenter: parent.verticalCenter; color: AppState.value.ready ? "#79d9b2" : "#89a0bf" }
                    LabelText { visible: window.videoFullscreen; text: AppState.value.source ? AppState.value.source.toUpperCase()+" 已就绪" : "等待控制设备"; font.pixelSize: 11; color: AppState.value.ready ? "#a8e2cd" : "#9db1ce" }
                }
            }
            Item { Layout.fillWidth: true }
            Rectangle {
                visible: window.videoFullscreen && viewport.width >= 820
                implicitWidth: shortcutHint.implicitWidth+22; implicitHeight: 30; radius: 8; color: "#b8142133"; border.color: "#2b3d57"
                LabelText { id: shortcutHint; anchors.centerIn: parent; text: "F8 控制 · Esc 设置 · F10 页面全屏 · F11 或双击退出图传全屏"; color: "#9eb3d1"; font.pixelSize: 11 }
            }
            Rectangle { implicitWidth: quality.implicitWidth+22; implicitHeight: 30; radius: 8; color: "#c91c2a3e"; border.color: "#32425a"; LabelText { id: quality; anchors.centerIn: parent; text: ["原始","540p","720p","1080p"][AppState.value.quality]+" · "+AppState.value.fps+" FPS 上限"; color: "#aebfd8"; font.pixelSize: 11 } }
        }
        RowLayout {
            id: bottomHud
            objectName: "videoBottomHud"
            z: 2
            anchors { bottom: parent.bottom; left: parent.left; right: parent.right; margins: 18 }
            spacing: 10
            Rectangle {
                id: statusBadge
                objectName: "videoStatusBadge"
                visible: AppState.value.hasFrame && opacity > 0
                opacity: window.fullscreenHudVisible ? 1 : 0
                Layout.maximumWidth: Math.max(160, viewport.width * 0.45)
                implicitWidth: Math.min(Layout.maximumWidth, statusText.implicitWidth + (window.videoFullscreen ? 22 : 0))
                implicitHeight: window.videoFullscreen ? 32 : statusText.implicitHeight
                radius: 8
                color: window.videoFullscreen ? "#c2142133" : "transparent"
                border.color: window.videoFullscreen ? "#2c3f59" : "transparent"
                Behavior on opacity { NumberAnimation { duration: Theme.reduced ? 0 : 180; easing.type: Easing.OutCubic } }
                LabelText {
                    id: statusText
                    anchors { verticalCenter: parent.verticalCenter; left: parent.left; right: parent.right; leftMargin: window.videoFullscreen ? 11 : 0; rightMargin: window.videoFullscreen ? 11 : 0 }
                    text: AppState.value.hasFrame ? AppState.value.videoSize+"  ·  已解码 "+AppState.value.videoFrames+" 帧" : ""
                    font.pixelSize: 11
                    color: window.videoFullscreen ? "#c2d3ec" : "#97abc8"
                }
            }
            Item { Layout.fillWidth: true }
            Rectangle {
                id: keyBadge
                objectName: "keyBadge"
                visible: AppState.value.capturing
                implicitWidth: keyLabel.implicitWidth+22; implicitHeight: 32; radius: 8; color: "#cc192d43"; border.color: "#3b6b64"
                LabelText { id: keyLabel; anchors.centerIn: parent; text: AppState.value.keyNames.length ? AppState.value.keyNames.join(" + ") : "键鼠控制中"; color: "#a8e2cd"; font.pixelSize: 12 }
            }
            RowLayout {
                id: hudActions
                spacing: 8
                opacity: window.fullscreenHudVisible ? 1 : 0
                visible: opacity > 0 && (!window.videoFullscreen || !AppState.value.capturing)
                Behavior on opacity { NumberAnimation { duration: Theme.reduced ? 0 : 180; easing.type: Easing.OutCubic } }
                ActionButton {
                    id: fullscreenVideoBtn
                    objectName: "fullscreenVideoButton"
                    visible: window.videoFullscreen
                    overlay: true
                    symbol: "video"
                    font.pixelSize: 12
                    text: viewport.width >= 760 ? (AppState.value.videoRunning ? "断开图传" : "连接图传") : ""
                    implicitHeight: 34
                    Accessible.name: "连接或断开图传"
                    Accessible.description: "图传 · F9"
                    onClicked: bridge.toggleVideo()
                }
                ActionButton {
                    id: fullscreenCaptureBtn
                    objectName: "fullscreenCaptureButton"
                    visible: window.videoFullscreen
                    overlay: true
                    primary: true
                    font.pixelSize: 12
                    text: "开始控制  F8"
                    enabled: AppState.value.ready
                    implicitHeight: 34
                    Accessible.name: "开始控制"
                    Accessible.description: "开始键鼠控制 · F8"
                    onClicked: bridge.toggleCapture()
                }
                ActionButton {
                    id: fullscreenSettingsBtn
                    objectName: "fullscreenSettingsButton"
                    visible: window.videoFullscreen
                    overlay: true
                    symbol: "settings"
                    implicitWidth: 36
                    implicitHeight: 34
                    Accessible.name: "工作台设置"
                    Accessible.description: "设置 · Esc"
                    onClicked: bridge.toggleSettings()
                }
                ActionButton {
                    id: fullscreenBtn
                    objectName: "fullscreenButton"
                    overlay: true
                    symbol: window.videoFullscreen ? "compress" : "expand"
                    font.pixelSize: 12
                    text: window.videoFullscreen ? "退出全屏" : (viewport.width >= 520 ? "图传全屏" : "")
                    implicitHeight: 34
                    Accessible.name: window.videoFullscreen ? "退出图传全屏" : "图传全屏"
                    Accessible.description: (window.videoFullscreen ? "退出图传全屏" : "图传全屏") + " · F11"
                    onClicked: bridge.toggleVideoFullscreen()
                }
            }
        }
        Rectangle {
            z: 3
            anchors.fill: parent
            radius: window.videoFullscreen ? 0 : 16
            color: "transparent"
            border.color: AppState.value.capturing ? "#75c9ad" : (window.videoFullscreen ? "transparent" : "#283951")
            border.width: AppState.value.capturing ? 2 : (window.videoFullscreen ? 0 : 1)
        }
    }
    Rectangle {
        id: controlBar
        objectName: "controlBar"
        visible: !window.videoFullscreen
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: window.width < 800 ? 12 : 20; rightMargin: window.width < 800 ? 12 : 20; bottomMargin: 16 }
        height: window.videoFullscreen ? 0 : 82; radius: 14; color: Theme.panel; border.color: Theme.border
        RowLayout {
            anchors.fill: parent; anchors.margins: 16; spacing: 14
            Rectangle { width: 44; height: 44; radius: 12; color: AppState.value.capturing ? Theme.selected : Theme.raised; Image { anchors.centerIn: parent; width: 22; height: 22; source: "icons/mouse.svg" } }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 5
                LabelText { text: AppState.value.capturing ? "键鼠控制中" : AppState.value.ready ? "准备就绪" : "控制已释放"; font.pixelSize: 16; font.weight: Font.DemiBold }
                LabelText { Layout.fillWidth: true; text: AppState.value.capturing ? "Esc 打开设置 · 切换窗口自动释放" : AppState.value.ready ? "按 F8 或点击右侧按钮开始" : "请连接 DT07 或 VT13 控制设备"; font.pixelSize: 12; color: Theme.muted }
            }
            ColumnLayout {
                visible: window.width > 900; spacing: 4; Layout.rightMargin: 16
                LabelText { text: "自动路由"; font.pixelSize: 11; color: Theme.muted }
                LabelText { text: AppState.value.source ? AppState.value.source.toUpperCase()+" 已就绪" : "等待可用链路"; font.pixelSize: 12; color: Theme.ink }
            }
            ActionButton { objectName: "captureButton"; text: AppState.value.capturing ? "停止控制  F8" : "开始控制  F8"; primary: !AppState.value.capturing; destructive: AppState.value.capturing; enabled: AppState.value.capturing || AppState.value.ready; implicitWidth: window.width < 800 ? 146 : 176; implicitHeight: 46; onClicked: bridge.toggleCapture() }
        }
    }
    Rectangle {
        id: updateBanner
        objectName: "updateBanner"
        anchors { horizontalCenter: parent.horizontalCenter; top: window.videoFullscreen ? parent.top : header.bottom; topMargin: window.videoFullscreen ? 58 : 10 }
        width: Math.min(window.width - 32, updateRow.implicitWidth + 28)
        height: 46
        visible: AppState.value.update.bannerVisible && (!window.videoFullscreen || window.fullscreenHudVisible) && !AppState.value.noticeError
        radius: 12
        color: Theme.panel
        border.color: Theme.accent
        border.width: 1
        z: 6
        RowLayout {
            id: updateRow
            anchors.fill: parent
            anchors.leftMargin: 14
            anchors.rightMargin: 8
            spacing: 10
            Rectangle { width: 8; height: 8; radius: 4; color: Theme.accent }
            LabelText {
                id: updateBannerText
                Layout.maximumWidth: Math.max(160, window.width - 260)
                text: AppState.value.update.message
                font.pixelSize: 13
                font.weight: Font.Medium
            }
            ActionButton {
                objectName: "updateBannerUpgrade"
                text: "前往 GitHub 升级"
                primary: true
                font.pixelSize: 12
                implicitHeight: 32
                onClicked: bridge.openUpdateUrl()
            }
            ActionButton {
                objectName: "updateBannerClose"
                symbol: "close"
                implicitWidth: 32
                implicitHeight: 32
                Accessible.name: "关闭更新提示"
                Accessible.description: "暂不提示"
                onClicked: bridge.dismissUpdateBanner()
            }
        }
    }
    Rectangle {
        anchors { horizontalCenter: parent.horizontalCenter; top: window.videoFullscreen ? parent.top : header.bottom; topMargin: window.videoFullscreen ? 16 : 10 }
        width: Math.min(window.width-64, notice.implicitWidth+36); height: notice.implicitHeight+24
        visible: AppState.value.noticeError
        radius: 12; color: Theme.panel; border.color: Theme.danger; z: 5
        LabelText { id: notice; anchors.centerIn: parent; width: Math.min(implicitWidth, window.width-100); text: AppState.value.notice; color: Theme.danger; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 13 }
    }
    Rectangle {
        anchors { left: parent.left; right: parent.right; top: window.videoFullscreen ? parent.top : header.bottom; bottom: parent.bottom }
        visible: window.drawerProgress > 0; opacity: window.drawerProgress*.38; color: "#020814"; z: 9
        MouseArea { anchors.fill: parent; onClicked: if (AppState.value.settingsOpen) bridge.toggleSettings() }
    }
    SettingsPanel {
        id: drawer
        objectName: "settingsPanel"
        width: Math.max(320, Math.min(380, window.width-32))
        height: window.videoFullscreen ? window.height-24 : window.height-header.height-28
        x: window.width+16-(width+32)*window.drawerProgress
        y: window.videoFullscreen ? 12 : header.height+12
        visible: window.drawerProgress > 0
        enabled: AppState.value.settingsOpen
        z: 10
        layer.enabled: !AppState.value.software
        layer.effect: MultiEffect { shadowEnabled: true; shadowColor: "#28030a18"; shadowBlur: .8; shadowVerticalOffset: 8 }
    }
}
