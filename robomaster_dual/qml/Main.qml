import QtQuick
import QtQuick.Window
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Effects
import RoboMaster 1.0
ApplicationWindow {
    id: window
    objectName: "mainWindow"
    visible: false
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint | Qt.WindowSystemMenuHint
    width: 1280; height: 800
    minimumWidth: 640; minimumHeight: 480
    title: "RoboMaster Dual · DT07 / VT13 · "+AppState.value.version
    color: videoFullscreen ? "#000000" : Theme.bg
    property bool compact: width < 1000
    property bool canResizeEdges: window.visibility === Window.Windowed && !AppState.value.capturing && !window.videoFullscreen
    property bool videoFullscreen: AppState.value.fullscreen
    property bool capturingNow: AppState.value.capturing
    property bool hudActive: true
    property bool hudHovered: screenshotBtn.hovered || recordBtn.hovered || fullscreenBtn.hovered || fullscreenVideoBtn.hovered || fullscreenCaptureBtn.hovered || fullscreenSettingsBtn.hovered
    property bool fullscreenHudVisible: !videoFullscreen || (!AppState.value.capturing && (hudActive || hudHovered || AppState.value.settingsOpen || !AppState.value.hasFrame))
    property real drawerProgress: AppState.value.settingsOpen ? 1 : 0
    function keyText(action, fallback) {
        var map = AppState.value.shortcuts
        return (map && map[action]) ? map[action] : fallback
    }
    function linkPhaseText(phase) {
        return ({connected:"已连接", opening:"连接中", closing:"断开中", paused:"已暂停", error:"连接异常", ambiguous:"请选择串口"})[phase] || "未连接"
    }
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
        height: window.videoFullscreen ? 0 : (window.compact ? 70 : 78)
        anchors { left: parent.left; right: parent.right; top: parent.top }
        color: Theme.panel
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.border }
        MouseArea {
            id: titleDragArea
            objectName: "titleDragArea"
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton
            property real pressX: 0
            property real pressY: 0
            property bool moving: false
            onPressed: function(mouse) {
                pressX = mouse.x
                pressY = mouse.y
                moving = false
            }
            onPositionChanged: function(mouse) {
                if (!moving && pressed && !AppState.value.capturing && !AppState.value.windowFullscreen) {
                    if (Math.abs(mouse.x - pressX) >= 4 || Math.abs(mouse.y - pressY) >= 4) {
                        moving = true
                        window.startSystemMove()
                    }
                }
            }
            onReleased: moving = false
            onDoubleClicked: {
                if (AppState.value.capturing) return
                if (AppState.value.windowFullscreen) bridge.toggleWindowFullscreen()
                else if (window.visibility === Window.Maximized) window.showNormal()
                else window.showMaximized()
            }
        }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: window.compact ? 16 : 22
            anchors.rightMargin: window.compact ? 14 : 18
            spacing: window.compact ? 10 : 14
            Image {
                objectName: "brandIcon"
                Layout.preferredWidth: 42
                Layout.preferredHeight: 42
                source: "icons/app-icon.png"
                sourceSize.width: 96
                sourceSize.height: 96
                mipmap: true
                smooth: true
            }
            ColumnLayout {
                spacing: 2
                LabelText { text: "RoboMaster Dual"; font.pixelSize: window.compact ? 17 : 19; font.weight: Font.DemiBold }
                LabelText { text: "DUAL LINK CONSOLE"; font.pixelSize: 10; font.letterSpacing: 2; color: Theme.muted }
            }
            Rectangle { visible: !window.compact; width: 1; height: 30; color: Theme.border; Layout.leftMargin: 6; Layout.rightMargin: 6 }
            ColumnLayout {
                visible: !window.compact; spacing: 3
                LabelText { text: "当前控制源"; font.pixelSize: 11; color: Theme.muted }
                LabelText { text: AppState.value.source ? AppState.value.source.toUpperCase()+" · "+(AppState.value.source === "dt07" ? "优先链路" : "备用链路") : "等待设备"; font.pixelSize: 13; color: AppState.value.ready ? Theme.good : Theme.muted; font.weight: Font.Medium }
            }
            Item { Layout.fillWidth: true }
            RowLayout {
                visible: !window.compact; spacing: 8
                Repeater {
                    model: ["dt07", "vt13"]
                    delegate: AbstractButton {
                        id: devPill
                        required property string modelData
                        property var linkInfo: AppState.value[modelData]
                        property bool connected: linkInfo.phase === "connected"
                        objectName: "headerDevice_" + modelData
                        hoverEnabled: true
                        implicitHeight: 32
                        implicitWidth: pillRow.implicitWidth + 20
                        Accessible.name: modelData.toUpperCase() + " 设备状态"
                        ToolTip.visible: hovered
                        ToolTip.delay: 400
                        ToolTip.text: modelData.toUpperCase() + " · " + window.linkPhaseText(linkInfo.phase) + (linkInfo.path ? " (" + linkInfo.path + ")" : "") + " · 点击管理设备"
                        onClicked: bridge.openSettingsTab("devices")
                        background: Rectangle {
                            radius: 9
                            color: devPill.down ? Theme.selected : devPill.hovered ? Theme.raised : "transparent"
                            border.color: devPill.hovered || devPill.activeFocus ? Theme.border : "transparent"
                            border.width: 1
                        }
                        contentItem: Item {
                            Row {
                                id: pillRow
                                anchors.centerIn: parent
                                spacing: 6
                                Rectangle {
                                    width: 7; height: 7; radius: 3.5
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: devPill.connected ? Theme.good : devPill.linkInfo.phase === "error" ? Theme.danger : Theme.muted
                                }
                                LabelText {
                                    text: devPill.modelData.toUpperCase()
                                    color: devPill.connected ? Theme.ink : Theme.muted
                                    font.pixelSize: 12
                                    font.weight: devPill.connected ? Font.Medium : Font.Normal
                                }
                            }
                        }
                    }
                }
            }
            ActionButton {
                objectName: "videoButton"
                symbol: "video"
                text: window.width < 780 ? "" : AppState.value.videoRunning ? "断开图传" : "连接图传"
                Accessible.name: "连接或断开图传"
                Accessible.description: "图传 · " + window.keyText("video", "F9")
                onClicked: bridge.toggleVideo()
            }
            ThemeSwitch {}
            ActionButton {
                objectName: "settingsButton"
                symbol: "settings"
                Accessible.name: "工作台设置"
                Accessible.description: (AppState.value.update.phase === "available" ? "设置 · 有新版本可用 · " : "设置 · ") + window.keyText("settings", "Esc")
                onClicked: bridge.toggleSettings()
                Rectangle {
                    visible: AppState.value.update.phase === "available"
                    width: 8; height: 8; radius: 4
                    color: Theme.accent
                    border.color: Theme.panel; border.width: 1
                    anchors { top: parent.top; right: parent.right; topMargin: 6; rightMargin: 6 }
                }
            }
            Rectangle {
                width: 1; height: 24
                color: Theme.border
                Layout.leftMargin: 2; Layout.rightMargin: 2
            }
            RowLayout {
                id: windowControls
                objectName: "windowControls"
                spacing: 4
                AbstractButton {
                    id: winMinBtn
                    objectName: "winMinimizeButton"
                    implicitWidth: 34; implicitHeight: 34
                    hoverEnabled: true
                    Accessible.name: "最小化"
                    ToolTip.visible: hovered; ToolTip.delay: 600; ToolTip.text: "最小化"
                    onClicked: window.showMinimized()
                    background: Rectangle {
                        radius: 8
                        color: winMinBtn.down ? Theme.selected : winMinBtn.hovered ? Theme.raised : "transparent"
                    }
                    contentItem: Item {
                        Rectangle {
                            anchors.centerIn: parent
                            width: 11; height: 1.6; radius: 0.8
                            color: winMinBtn.hovered ? Theme.ink : Theme.muted
                        }
                    }
                }
                AbstractButton {
                    id: winMaxBtn
                    objectName: "winMaximizeButton"
                    property bool restoredIcon: window.visibility === Window.Maximized || AppState.value.windowFullscreen
                    implicitWidth: 34; implicitHeight: 34
                    hoverEnabled: true
                    Accessible.name: restoredIcon ? "还原窗口" : "最大化"
                    ToolTip.visible: hovered; ToolTip.delay: 600; ToolTip.text: restoredIcon ? "还原" : "最大化"
                    onClicked: {
                        if (AppState.value.windowFullscreen) bridge.toggleWindowFullscreen()
                        else if (window.visibility === Window.Maximized) window.showNormal()
                        else window.showMaximized()
                    }
                    background: Rectangle {
                        radius: 8
                        color: winMaxBtn.down ? Theme.selected : winMaxBtn.hovered ? Theme.raised : "transparent"
                    }
                    contentItem: Item {
                        Rectangle {
                            visible: !winMaxBtn.restoredIcon
                            anchors.centerIn: parent
                            width: 10; height: 10; radius: 2
                            color: "transparent"
                            border.color: winMaxBtn.hovered ? Theme.ink : Theme.muted
                            border.width: 1.5
                        }
                        Item {
                            visible: winMaxBtn.restoredIcon
                            anchors.centerIn: parent
                            width: 11; height: 11
                            Rectangle {
                                x: 2.5; y: 0; width: 8.5; height: 8.5; radius: 1.5
                                color: "transparent"
                                border.color: winMaxBtn.hovered ? Theme.ink : Theme.muted
                                border.width: 1.4
                            }
                            Rectangle {
                                x: 0; y: 2.5; width: 8.5; height: 8.5; radius: 1.5
                                color: winMaxBtn.down ? Theme.selected : winMaxBtn.hovered ? Theme.raised : Theme.panel
                                border.color: winMaxBtn.hovered ? Theme.ink : Theme.muted
                                border.width: 1.4
                            }
                        }
                    }
                }
                AbstractButton {
                    id: winCloseBtn
                    objectName: "winCloseButton"
                    implicitWidth: 34; implicitHeight: 34
                    hoverEnabled: true
                    Accessible.name: "关闭窗口"
                    ToolTip.visible: hovered; ToolTip.delay: 600; ToolTip.text: "关闭"
                    onClicked: window.close()
                    background: Rectangle {
                        radius: 8
                        color: winCloseBtn.down ? "#c9363b" : winCloseBtn.hovered ? "#e5484d" : "transparent"
                    }
                    contentItem: Item {
                        Rectangle {
                            anchors.centerIn: parent
                            width: 12; height: 1.6; radius: 0.8
                            rotation: 45; antialiasing: true
                            color: (winCloseBtn.hovered || winCloseBtn.down) ? "#ffffff" : Theme.muted
                        }
                        Rectangle {
                            anchors.centerIn: parent
                            width: 12; height: 1.6; radius: 0.8
                            rotation: -45; antialiasing: true
                            color: (winCloseBtn.hovered || winCloseBtn.down) ? "#ffffff" : Theme.muted
                        }
                    }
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
        CrosshairOverlay {
            id: crosshairOverlay
            objectName: "crosshairOverlay"
            anchors.fill: parent
            anchors.margins: window.videoFullscreen ? 0 : 1
            z: 0.5
            active: AppState.value.crosshair.enabled && (AppState.value.hasFrame || AppState.value.settingsOpen)
            reticleColor: AppState.value.crosshair.color
            reticleOpacity: AppState.value.crosshair.opacity
            reticleScale: AppState.value.crosshair.scale
            offsetX: AppState.value.crosshair.offsetX
            offsetY: AppState.value.crosshair.offsetY
        }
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
                Rectangle { width: Math.max(42, kVideo.implicitWidth + 16); height: 24; radius: 6; color: "#1c2b42"; LabelText { id: kVideo; anchors.centerIn: parent; text: window.keyText("video", "F9"); color: "#becfea"; font.pixelSize: 11 } }
                LabelText { height: 24; text: "连接或断开图传"; color: "#95a9c7"; font.pixelSize: 12 }
                Rectangle { width: Math.max(42, kWinFs.implicitWidth + 16); height: 24; radius: 6; color: "#1c2b42"; LabelText { id: kWinFs; anchors.centerIn: parent; text: window.keyText("window_fullscreen", "F10"); color: "#becfea"; font.pixelSize: 11 } }
                LabelText { height: 24; text: "页面全屏"; color: "#95a9c7"; font.pixelSize: 12 }
                Rectangle { width: Math.max(42, kVidFs.implicitWidth + 16); height: 24; radius: 6; color: "#1c2b42"; LabelText { id: kVidFs; anchors.centerIn: parent; text: window.keyText("video_fullscreen", "F11"); color: "#becfea"; font.pixelSize: 11 } }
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
            Rectangle {
                id: recordingBadge
                objectName: "recordingBadge"
                visible: AppState.value.recording
                implicitWidth: recRow.implicitWidth + 20; implicitHeight: 30; radius: 8
                color: "#d93c1420"; border.color: "#ff6b7a"
                Row {
                    id: recRow
                    anchors.centerIn: parent
                    spacing: 6
                    Rectangle { width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter; color: "#ff5c6c" }
                    LabelText { text: "REC  " + AppState.value.recordingText; font.pixelSize: 11; font.weight: Font.DemiBold; color: "#ffd2d8" }
                }
            }
            Item { Layout.fillWidth: true }
            Rectangle {
                visible: window.videoFullscreen && viewport.width >= 820
                implicitWidth: shortcutHint.implicitWidth+22; implicitHeight: 30; radius: 8; color: "#b8142133"; border.color: "#2b3d57"
                LabelText { id: shortcutHint; anchors.centerIn: parent; text: window.keyText("capture", "F8") + " 控制 · " + window.keyText("settings", "Esc") + " 设置 · " + window.keyText("window_fullscreen", "F10") + " 页面全屏 · " + window.keyText("video_fullscreen", "F11") + " 退出图传全屏"; color: "#9eb3d1"; font.pixelSize: 11 }
            }
            Rectangle {
                implicitWidth: quality.implicitWidth+22; implicitHeight: 30; radius: 8; color: "#c91c2a3e"; border.color: "#32425a"
                LabelText { id: quality; anchors.centerIn: parent; text: ["原始","540p","720p","1080p"][AppState.value.quality]+" · "+AppState.value.fps+" FPS · "+(AppState.value.decodeHardware ? "硬解" : "软解"); color: "#aebfd8"; font.pixelSize: 11 }
            }
        }
        // Keep compact REC indicator visible even while topHud hides in fullscreen capture.
        Rectangle {
            objectName: "recordingCaptureBadge"
            z: 2
            anchors { top: parent.top; left: parent.left; margins: 18 }
            visible: AppState.value.recording && !window.fullscreenHudVisible
            implicitWidth: recCapRow.implicitWidth + 18; implicitHeight: 28; radius: 8
            color: "#cc3c1420"; border.color: "#ff6b7a"
            Row {
                id: recCapRow
                anchors.centerIn: parent
                spacing: 6
                Rectangle { width: 7; height: 7; radius: 3.5; anchors.verticalCenter: parent.verticalCenter; color: "#ff5c6c" }
                LabelText { text: "REC " + AppState.value.recordingText; font.pixelSize: 11; font.weight: Font.DemiBold; color: "#ffd2d8" }
            }
        }
        TelemetryHud {
            id: telemetryHud
            objectName: "telemetryHud"
            z: 2
            anchors {
                left: parent.left
                top: parent.top
                leftMargin: 18
                topMargin: (window.fullscreenHudVisible || AppState.value.recording) ? 58 : 18
            }
            visible: AppState.value.showTelemetry
            metrics: AppState.value.telemetry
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
                    id: screenshotBtn
                    objectName: "screenshotButton"
                    visible: viewport.width >= 560
                    overlay: true
                    symbol: "camera"
                    implicitWidth: 36
                    implicitHeight: 34
                    enabled: AppState.value.hasFrame
                    Accessible.name: "一键截图"
                    Accessible.description: "一键截图 · " + window.keyText("screenshot", "F12")
                    onClicked: bridge.takeScreenshot()
                }
                ActionButton {
                    id: recordBtn
                    objectName: "recordButton"
                    visible: viewport.width >= 560
                    overlay: true
                    destructive: AppState.value.recording
                    symbol: "record"
                    font.pixelSize: 12
                    text: AppState.value.recording && viewport.width >= 760 ? "停止录屏" : ""
                    implicitHeight: 34
                    enabled: (AppState.value.videoRunning || AppState.value.hasFrame || AppState.value.recording) && !AppState.value.recordingStopping
                    Accessible.name: AppState.value.recording ? "停止录屏" : "开始录屏"
                    Accessible.description: (AppState.value.recording ? "停止录屏" : "开始录屏") + " · " + window.keyText("record_video", "F7")
                    onClicked: bridge.toggleRecording()
                }
                ActionButton {
                    id: fullscreenVideoBtn
                    objectName: "fullscreenVideoButton"
                    visible: window.videoFullscreen
                    overlay: true
                    symbol: "video"
                    font.pixelSize: 12
                    text: viewport.width >= 820 ? (AppState.value.videoRunning ? "断开图传" : "连接图传") : ""
                    implicitHeight: 34
                    Accessible.name: "连接或断开图传"
                    Accessible.description: "图传 · " + window.keyText("video", "F9")
                    onClicked: bridge.toggleVideo()
                }
                ActionButton {
                    id: fullscreenCaptureBtn
                    objectName: "fullscreenCaptureButton"
                    visible: window.videoFullscreen
                    overlay: true
                    primary: true
                    font.pixelSize: 12
                    text: "开始控制  " + window.keyText("capture", "F8")
                    enabled: AppState.value.ready
                    implicitHeight: 34
                    Accessible.name: "开始控制"
                    Accessible.description: "开始键鼠控制 · " + window.keyText("capture", "F8")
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
                    Accessible.description: "设置 · " + window.keyText("settings", "Esc")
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
                    Accessible.description: (window.videoFullscreen ? "退出图传全屏" : "图传全屏") + " · " + window.keyText("video_fullscreen", "F11")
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
                LabelText { Layout.fillWidth: true; text: AppState.value.capturing ? window.keyText("settings", "Esc") + " 打开设置 · 切换窗口自动释放" : AppState.value.ready ? "按 " + window.keyText("capture", "F8") + " 或点击右侧按钮开始" : "请连接 DT07 或 VT13 控制设备"; font.pixelSize: 12; color: Theme.muted }
            }
            ColumnLayout {
                visible: window.width > 900; spacing: 4; Layout.rightMargin: 16
                LabelText { text: "自动路由"; font.pixelSize: 11; color: Theme.muted }
                LabelText { text: AppState.value.source ? AppState.value.source.toUpperCase()+" 已就绪" : "等待可用链路"; font.pixelSize: 12; color: Theme.ink }
            }
            ActionButton {
                objectName: "captureButton"
                text: (AppState.value.capturing ? "停止控制  " : "开始控制  ") + window.keyText("capture", "F8")
                primary: !AppState.value.capturing
                destructive: AppState.value.capturing
                enabled: AppState.value.capturing || AppState.value.ready
                implicitWidth: window.width < 800 ? 146 : 176
                implicitHeight: 46
                onClicked: bridge.toggleCapture()
            }
        }
    }
    Rectangle {
        id: updateBanner
        objectName: "updateBanner"
        property bool inProgress: AppState.value.update.phase === "downloading" || AppState.value.update.phase === "verifying" || AppState.value.update.phase === "extracting" || AppState.value.update.phase === "installing"
        anchors { horizontalCenter: parent.horizontalCenter; top: window.videoFullscreen ? parent.top : header.bottom; topMargin: window.videoFullscreen ? 58 : 10 }
        width: Math.min(window.width - 32, Math.max(updateRow.implicitWidth + 28, inProgress ? 440 : 0))
        height: inProgress ? 58 : 48
        visible: AppState.value.update.bannerVisible && (!window.videoFullscreen || window.fullscreenHudVisible) && !AppState.value.noticeVisible
        radius: 12
        color: Theme.panel
        border.color: Theme.accent
        border.width: 1
        z: 6
        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: 14
            anchors.rightMargin: 8
            anchors.topMargin: 6
            anchors.bottomMargin: 6
            spacing: 5
            RowLayout {
                id: updateRow
                Layout.fillWidth: true
                spacing: 8
                Rectangle { width: 8; height: 8; radius: 4; color: Theme.accent }
                LabelText {
                    id: updateBannerText
                    Layout.maximumWidth: Math.max(150, window.width - 360)
                    text: AppState.value.update.message + (updateBanner.inProgress && AppState.value.update.detail ? " · " + AppState.value.update.detail : "")
                    font.pixelSize: 13
                    font.weight: Font.Medium
                }
                Item { Layout.fillWidth: true }
                ActionButton {
                    objectName: "updateBannerAutoInstall"
                    visible: AppState.value.update.phase === "available" && AppState.value.update.canAutoUpdate
                    text: "自动更新"
                    primary: true
                    font.pixelSize: 12
                    implicitHeight: 32
                    onClicked: bridge.startAutoUpdate()
                }
                ActionButton {
                    objectName: "updateBannerCancel"
                    visible: AppState.value.update.phase === "downloading"
                    text: "取消"
                    font.pixelSize: 12
                    implicitHeight: 32
                    onClicked: bridge.cancelAutoUpdate()
                }
                ActionButton {
                    objectName: "updateBannerUpgrade"
                    visible: AppState.value.update.phase === "available"
                    text: AppState.value.update.canAutoUpdate ? "手动下载" : "前往 GitHub 下载"
                    primary: AppState.value.update.phase === "available" && !AppState.value.update.canAutoUpdate
                    font.pixelSize: 12
                    implicitHeight: 32
                    onClicked: bridge.openUpdateUrl()
                }
                ActionButton {
                    objectName: "updateBannerClose"
                    visible: AppState.value.update.phase === "available"
                    symbol: "close"
                    implicitWidth: 32
                    implicitHeight: 32
                    Accessible.name: "关闭更新提示"
                    Accessible.description: "暂不提示"
                    onClicked: bridge.dismissUpdateBanner()
                }
            }
            Rectangle {
                visible: updateBanner.inProgress
                Layout.fillWidth: true
                Layout.rightMargin: 6
                height: 4
                radius: 2
                color: Theme.raised
                clip: true
                Rectangle {
                    height: parent.height
                    radius: 2
                    color: Theme.accent
                    width: AppState.value.update.progress >= 0 ? parent.width * Math.max(0.03, Math.min(1, AppState.value.update.progress)) : parent.width * 0.35
                    x: AppState.value.update.progress >= 0 ? 0 : bannerPulse.value * (parent.width - width)
                    QtObject {
                        id: bannerPulse
                        property real value: 0
                        SequentialAnimation on value {
                            running: updateBanner.visible && updateBanner.inProgress && AppState.value.update.progress < 0 && !Theme.reduced
                            loops: Animation.Infinite
                            NumberAnimation { from: 0; to: 1; duration: 900; easing.type: Easing.InOutSine }
                            NumberAnimation { from: 1; to: 0; duration: 900; easing.type: Easing.InOutSine }
                        }
                    }
                }
            }
        }
    }
    Rectangle {
        id: noticeToast
        objectName: "noticeToast"
        anchors { horizontalCenter: parent.horizontalCenter; top: window.videoFullscreen ? parent.top : header.bottom; topMargin: window.videoFullscreen ? 14 : 10 }
        width: Math.min(window.width - 48, noticeRow.implicitWidth + 32)
        height: Math.max(40, notice.implicitHeight + 20)
        visible: AppState.value.noticeVisible && (!AppState.value.capturing || AppState.value.noticeLevel !== "info")
        radius: 12
        color: Theme.panel
        border.color: AppState.value.noticeLevel === "error" ? Theme.danger : AppState.value.noticeLevel === "warning" ? Theme.warning : Theme.accent
        border.width: AppState.value.noticeLevel === "info" ? 1 : 1.5
        z: 7
        RowLayout {
            id: noticeRow
            anchors.centerIn: parent
            spacing: 9
            Rectangle {
                width: 8; height: 8; radius: 4
                color: AppState.value.noticeLevel === "error" ? Theme.danger : AppState.value.noticeLevel === "warning" ? Theme.warning : Theme.accent
            }
            LabelText {
                id: notice
                Layout.maximumWidth: Math.max(180, window.width - 120)
                text: AppState.value.notice
                color: AppState.value.noticeLevel === "error" ? Theme.danger : AppState.value.noticeLevel === "warning" ? Theme.warning : Theme.ink
                wrapMode: Text.Wrap
                elide: Text.ElideNone
                font.pixelSize: 13
                font.weight: AppState.value.noticeLevel === "info" ? Font.Normal : Font.Medium
            }
        }
    }
    Rectangle {
        anchors { left: parent.left; right: parent.right; top: window.videoFullscreen ? parent.top : header.bottom; bottom: parent.bottom }
        visible: window.drawerProgress > 0; opacity: window.drawerProgress*.38; color: "#020814"; z: 9
        MouseArea { anchors.fill: parent; onClicked: if (AppState.value.settingsOpen) bridge.toggleSettings() }
    }
    SettingsPanel {
        id: drawer
        objectName: "settingsPanel"
        width: Math.max(320, Math.min(396, window.width-32))
        height: window.videoFullscreen ? window.height-24 : window.height-header.height-28
        x: window.width+16-(width+32)*window.drawerProgress
        y: window.videoFullscreen ? 12 : header.height+12
        visible: window.drawerProgress > 0
        enabled: AppState.value.settingsOpen
        z: 10
        layer.enabled: !AppState.value.software
        layer.effect: MultiEffect { shadowEnabled: true; shadowColor: "#28030a18"; shadowBlur: .8; shadowVerticalOffset: 8 }
    }
    // Native-feel frameless edge & corner resize handles (active only when windowed).
    Item {
        id: resizeHandles
        anchors.fill: parent
        visible: window.canResizeEdges
        z: 50
        readonly property int edge: 5
        readonly property int corner: 10
        MouseArea {
            anchors { top: parent.top; left: parent.left; right: parent.right; leftMargin: resizeHandles.corner; rightMargin: resizeHandles.corner }
            height: resizeHandles.edge
            cursorShape: Qt.SizeVerCursor
            onPressed: window.startSystemResize(Qt.TopEdge)
        }
        MouseArea {
            anchors { bottom: parent.bottom; left: parent.left; right: parent.right; leftMargin: resizeHandles.corner; rightMargin: resizeHandles.corner }
            height: resizeHandles.edge
            cursorShape: Qt.SizeVerCursor
            onPressed: window.startSystemResize(Qt.BottomEdge)
        }
        MouseArea {
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom; topMargin: resizeHandles.corner; bottomMargin: resizeHandles.corner }
            width: resizeHandles.edge
            cursorShape: Qt.SizeHorCursor
            onPressed: window.startSystemResize(Qt.LeftEdge)
        }
        MouseArea {
            anchors { right: parent.right; top: parent.top; bottom: parent.bottom; topMargin: resizeHandles.corner; bottomMargin: resizeHandles.corner }
            width: resizeHandles.edge
            cursorShape: Qt.SizeHorCursor
            onPressed: window.startSystemResize(Qt.RightEdge)
        }
        MouseArea {
            anchors { top: parent.top; left: parent.left }
            width: resizeHandles.corner; height: resizeHandles.corner
            cursorShape: Qt.SizeFDiagCursor
            onPressed: window.startSystemResize(Qt.TopEdge | Qt.LeftEdge)
        }
        MouseArea {
            anchors { top: parent.top; right: parent.right }
            width: resizeHandles.corner; height: resizeHandles.corner
            cursorShape: Qt.SizeBDiagCursor
            onPressed: window.startSystemResize(Qt.TopEdge | Qt.RightEdge)
        }
        MouseArea {
            anchors { bottom: parent.bottom; left: parent.left }
            width: resizeHandles.corner; height: resizeHandles.corner
            cursorShape: Qt.SizeBDiagCursor
            onPressed: window.startSystemResize(Qt.BottomEdge | Qt.LeftEdge)
        }
        MouseArea {
            anchors { bottom: parent.bottom; right: parent.right }
            width: resizeHandles.corner; height: resizeHandles.corner
            cursorShape: Qt.SizeFDiagCursor
            onPressed: window.startSystemResize(Qt.BottomEdge | Qt.RightEdge)
        }
    }
    Rectangle {
        id: windowFrameBorder
        anchors.fill: parent
        z: 100
        color: "transparent"
        border.color: Theme.border
        border.width: window.visibility === Window.Windowed && !window.videoFullscreen ? 1 : 0
    }
}
