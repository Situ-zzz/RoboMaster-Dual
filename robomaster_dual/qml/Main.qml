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
    color: Theme.bg
    property bool compact: width < 1000
    property real drawerProgress: AppState.value.settingsOpen ? 1 : 0
    Behavior on drawerProgress {
        NumberAnimation { duration: Theme.reduced ? 0 : AppState.value.settingsOpen ? 220 : 180; easing.type: Easing.OutCubic }
    }
    onDrawerProgressChanged: {
        if (drawerProgress === 0 && !AppState.value.settingsOpen) bridge.drawerClosed()
    }
    Rectangle {
        id: header
        height: window.compact ? 78 : 88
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
            ActionButton { objectName: "settingsButton"; symbol: "settings"; Accessible.name: "工作台设置"; Accessible.description: "设置 · Esc"; onClicked: bridge.toggleSettings() }
        }
    }
    Rectangle {
        id: viewport
        objectName: "videoViewport"
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: controlBar.top; margins: window.width < 800 ? 12 : 20; bottomMargin: 12 }
        radius: 16; color: "#070c16"; border.color: "#25334a"
        VideoSurface { id: video; objectName: "videoSurface"; anchors.fill: parent; anchors.margins: 1; visible: AppState.value.hasFrame }
        Rectangle { visible: !AppState.value.hasFrame; anchors.fill: parent; anchors.margins: 1; radius: 16; gradient: Gradient { GradientStop { position: 0; color: "#101c2e" } GradientStop { position: 1; color: "#080e19" } } }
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
            }
        }
        RowLayout {
            anchors { top: parent.top; left: parent.left; right: parent.right; margins: 18 }
            Rectangle {
                width: badge.implicitWidth+24; height: 30; radius: 8; color: "#c91c2a3e"; border.color: "#32425a"
                LabelText { id: badge; anchors.centerIn: parent; text: "VT13  /  "+(AppState.value.demo ? "离线演示" : "实时图传"); font.pixelSize: 11; font.letterSpacing: .6; color: "#cbd9ee" }
            }
            Item { Layout.fillWidth: true }
            Rectangle { width: quality.implicitWidth+22; height: 30; radius: 8; color: "#c91c2a3e"; LabelText { id: quality; anchors.centerIn: parent; text: ["原始","540p","720p","1080p"][AppState.value.quality]+" · "+AppState.value.fps+" FPS 上限"; color: "#aebfd8"; font.pixelSize: 11 } }
        }
        RowLayout {
            anchors { bottom: parent.bottom; left: parent.left; right: parent.right; margins: 18 }
            spacing: 12
            LabelText { Layout.fillWidth: true; text: AppState.value.hasFrame ? AppState.value.videoSize+"  ·  已解码 "+AppState.value.videoFrames+" 帧" : "DT07 优先控制  /  VT13 图传与备用控制"; font.pixelSize: 11; color: "#97abc8" }
            Rectangle { visible: AppState.value.capturing; width: keyLabel.implicitWidth+22; height: 30; radius: 8; color: "#cc192d43"; LabelText { id: keyLabel; anchors.centerIn: parent; text: AppState.value.keyNames.length ? AppState.value.keyNames.join(" + ") : "键鼠控制中"; color: "#a8e2cd"; font.pixelSize: 12 } }
            ActionButton { symbol: "expand"; implicitWidth: 34; implicitHeight: 32; Accessible.name: "切换全屏"; Accessible.description: "全屏 · F10"; onClicked: bridge.toggleFullscreen() }
        }
        Rectangle { anchors.fill: parent; radius: 16; color: "transparent"; border.color: AppState.value.capturing ? "#75c9ad" : "#283951"; border.width: AppState.value.capturing ? 2 : 1 }
    }
    Rectangle {
        id: controlBar
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: window.width < 800 ? 12 : 20; rightMargin: window.width < 800 ? 12 : 20; bottomMargin: 16 }
        height: 82; radius: 14; color: Theme.panel; border.color: Theme.border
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
        anchors { horizontalCenter: parent.horizontalCenter; top: header.bottom; topMargin: 10 }
        width: Math.min(window.width-64, notice.implicitWidth+36); height: notice.implicitHeight+24
        visible: AppState.value.noticeError
        radius: 12; color: Theme.panel; border.color: Theme.danger; z: 5
        LabelText { id: notice; anchors.centerIn: parent; width: Math.min(implicitWidth, window.width-100); text: AppState.value.notice; color: Theme.danger; wrapMode: Text.Wrap; elide: Text.ElideNone; font.pixelSize: 13 }
    }
    Rectangle {
        anchors { left: parent.left; right: parent.right; top: header.bottom; bottom: parent.bottom }
        visible: window.drawerProgress > 0; opacity: window.drawerProgress*.38; color: "#020814"; z: 9
        MouseArea { anchors.fill: parent; onClicked: if (AppState.value.settingsOpen) bridge.toggleSettings() }
    }
    SettingsPanel {
        id: drawer
        objectName: "settingsPanel"
        width: Math.max(320, Math.min(380, window.width-32))
        height: window.height-header.height-28
        x: window.width+16-(width+32)*window.drawerProgress
        y: header.height+12
        visible: window.drawerProgress > 0
        enabled: AppState.value.settingsOpen
        z: 10
        layer.enabled: !AppState.value.software
        layer.effect: MultiEffect { shadowEnabled: true; shadowColor: "#28030a18"; shadowBlur: .8; shadowVerticalOffset: 8 }
    }
}
