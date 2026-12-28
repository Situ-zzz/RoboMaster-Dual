import QtQuick
import QtQuick.Layouts

Rectangle {
    id: hud
    property var metrics: ({})

    readonly property var metricsData: (hud.metrics && typeof hud.metrics === "object") ? hud.metrics : ({})
    readonly property real videoFps: numValue(hud.metricsData, "videoFps", 0)
    readonly property real bitrateMbps: numValue(hud.metricsData, "bitrateMbps", 0)
    readonly property string sourceSize: strValue(hud.metricsData, "sourceSize", "--")
    readonly property string displaySize: strValue(hud.metricsData, "displaySize", "--")
    readonly property int resyncs: intValue(hud.metricsData, "resyncs", 0)
    readonly property int decodeErrors: intValue(hud.metricsData, "decodeErrors", 0)
    readonly property string decodeLabel: strValue(hud.metricsData, "decodeLabel", "软件 (CPU)")
    readonly property bool decodeHardware: Boolean(hud.metricsData.decodeHardware)
    readonly property string controlSource: strValue(hud.metricsData, "controlSource", "")
    readonly property string controlPort: strValue(hud.metricsData, "controlPort", "")
    readonly property real controlHz: numValue(hud.metricsData, "controlHz", 0)
    readonly property bool capturing: Boolean(hud.metricsData.capturing)
    readonly property string videoPhase: strValue(hud.metricsData, "videoPhase", "")

    readonly property bool hasControlLink: hud.controlSource.length > 0 && hud.controlSource !== "未连接" && hud.controlSource !== "--"
    readonly property bool hasVideoIssues: hud.resyncs > 0 || hud.decodeErrors > 0
    readonly property string formattedSize: formatResolution(hud.sourceSize, hud.displaySize)
    readonly property string controlBadgeText: formatControlBadge(hud.controlSource, hud.controlPort, hud.hasControlLink)
    readonly property color statusDotColor: computeStatusColor(hud.videoPhase, hud.capturing, hud.videoFps, hud.hasVideoIssues)
    readonly property string monoFamily: Qt.platform.os === "windows" ? "Consolas" : "DejaVu Sans Mono"

    function numValue(obj, key, fallback) {
        var raw = obj[key]
        if (raw === undefined || raw === null || raw === "") return fallback
        var parsed = Number(raw)
        return isFinite(parsed) ? parsed : fallback
    }

    function intValue(obj, key, fallback) {
        return Math.max(0, Math.round(numValue(obj, key, fallback)))
    }

    function strValue(obj, key, fallback) {
        var raw = obj[key]
        if (raw === undefined || raw === null) return fallback
        var text = String(raw).trim()
        return text.length > 0 ? text : fallback
    }

    function compactResolution(raw) {
        return raw.replace(/\s*[×xX]\s*/g, "×")
    }

    function formatResolution(srcRaw, dstRaw) {
        var src = compactResolution(srcRaw)
        var dst = compactResolution(dstRaw)
        if (src === "--" && dst === "--") return "--"
        if (src === "--") return dst
        if (dst === "--" || dst === src) return src
        return src + " → " + dst
    }

    function formatControlBadge(source, port, linked) {
        if (!linked) return "等待控制"
        var label = source === source.toLowerCase() ? source.toUpperCase() : source
        return port.length > 0 ? label + " · " + port : label
    }

    function computeStatusColor(phase, isCapturing, fps, hasIssues) {
        var p = phase.toLowerCase()
        if (p === "error" || p === "failed") return "#ff9da9"
        if (hasIssues) return "#f2cb86"
        if (isCapturing || p === "streaming" || p === "running" || p === "connected" || fps > 0) return "#79d9b2"
        if (p === "connecting" || p === "opening" || p === "starting" || p === "reconnecting") return "#f2cb86"
        return "#89a0bf"
    }

    color: "#cc121d2e"
    border.color: "#324663"
    border.width: 1
    radius: 10
    implicitWidth: Math.max(224, content.implicitWidth + 24)
    implicitHeight: content.implicitHeight + 24

    ColumnLayout {
        id: content
        anchors {
            left: parent.left
            right: parent.right
            top: parent.top
            margins: 12
        }
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            spacing: 7

            Rectangle {
                width: 7
                height: 7
                radius: 3.5
                color: hud.statusDotColor
                Layout.alignment: Qt.AlignVCenter
            }

            LabelText {
                text: "实时遥测"
                font.pixelSize: 11
                font.weight: Font.DemiBold
                color: "#e6f0ff"
            }

            Item { Layout.fillWidth: true }

            Rectangle {
                implicitWidth: badgeText.implicitWidth + 14
                implicitHeight: 20
                radius: 6
                color: hud.capturing ? "#29463e" : hud.hasControlLink ? "#1d314a" : "#1a273b"
                border.color: hud.capturing ? "#3f7a69" : hud.hasControlLink ? "#365479" : "#2d405b"
                border.width: 1

                LabelText {
                    id: badgeText
                    anchors.centerIn: parent
                    text: hud.controlBadgeText
                    font.pixelSize: 10
                    font.weight: Font.Medium
                    color: hud.capturing ? "#9be7c7" : hud.hasControlLink ? "#c2d8f7" : "#8fa5c4"
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 1
            color: "#263852"
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: 12
            rowSpacing: 6

            LabelText {
                text: "图传帧率"
                font.pixelSize: 11
                color: "#95aac8"
            }
            Text {
                Layout.fillWidth: true
                text: hud.videoFps.toFixed(1) + " FPS"
                font.family: hud.monoFamily
                font.pixelSize: 11
                color: "#e5effe"
                renderType: Text.NativeRendering
                horizontalAlignment: Text.AlignRight
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }

            LabelText {
                text: "图传码率"
                font.pixelSize: 11
                color: "#95aac8"
            }
            Text {
                Layout.fillWidth: true
                text: hud.bitrateMbps.toFixed(2) + " Mbps"
                font.family: hud.monoFamily
                font.pixelSize: 11
                color: "#e5effe"
                renderType: Text.NativeRendering
                horizontalAlignment: Text.AlignRight
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }

            LabelText {
                text: "画面尺寸"
                font.pixelSize: 11
                color: "#95aac8"
            }
            Text {
                Layout.fillWidth: true
                text: hud.formattedSize
                font.family: hud.monoFamily
                font.pixelSize: 11
                color: "#d4e3f8"
                renderType: Text.NativeRendering
                horizontalAlignment: Text.AlignRight
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }

            LabelText {
                text: "解码方式"
                font.pixelSize: 11
                color: "#95aac8"
            }
            LabelText {
                Layout.fillWidth: true
                text: hud.decodeLabel
                font.pixelSize: 11
                font.weight: hud.decodeHardware ? Font.Medium : Font.Normal
                color: hud.decodeHardware ? "#67e8f9" : "#d8e6fa"
                horizontalAlignment: Text.AlignRight
            }

            LabelText {
                text: "重同步 / 错误"
                font.pixelSize: 11
                color: "#95aac8"
            }
            Text {
                Layout.fillWidth: true
                text: hud.resyncs + " / " + hud.decodeErrors
                font.family: hud.monoFamily
                font.pixelSize: 11
                font.weight: hud.hasVideoIssues ? Font.DemiBold : Font.Normal
                color: hud.hasVideoIssues ? "#f2cb86" : "#d4e3f8"
                renderType: Text.NativeRendering
                horizontalAlignment: Text.AlignRight
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }

            LabelText {
                text: "控制发包"
                font.pixelSize: 11
                color: "#95aac8"
            }
            Text {
                Layout.fillWidth: true
                text: hud.controlHz.toFixed(1) + " Hz"
                font.family: hud.monoFamily
                font.pixelSize: 11
                font.weight: hud.capturing ? Font.DemiBold : Font.Normal
                color: hud.capturing ? "#79d9b2" : "#8fa5c4"
                renderType: Text.NativeRendering
                horizontalAlignment: Text.AlignRight
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
        }
    }
}
