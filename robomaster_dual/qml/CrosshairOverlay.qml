import QtQuick

Item {
    id: overlay
    property bool active: false
    property color reticleColor: "#67e8f9"
    property real reticleOpacity: 0.75
    property real reticleScale: 1.0
    property int offsetX: 0
    property int offsetY: 0

    readonly property real scaleFactor: Math.max(0.4, Math.min(3.0, reticleScale))
    readonly property int centerX: Math.round(width / 2) + offsetX
    readonly property int centerY: Math.round(height / 2) + offsetY
    readonly property int ringDiameter: Math.max(12, Math.round(28 * scaleFactor))
    readonly property int armGap: Math.max(3, Math.round(8 * scaleFactor))
    readonly property int armLength: Math.max(6, Math.round(16 * scaleFactor))
    readonly property real lineThickness: Math.max(1.2, Math.min(3.4, 1.5 * Math.sqrt(scaleFactor)))
    readonly property real outlineThickness: lineThickness + 1.6
    readonly property int dotDiameter: Math.max(2, Math.round(3 * Math.sqrt(scaleFactor)))
    readonly property color outlineColor: "#99000000"

    visible: active
    opacity: Math.max(0.1, Math.min(1.0, reticleOpacity))
    clip: true

    Item {
        id: reticle
        x: overlay.centerX
        y: overlay.centerY

        // Reference circle with dark contrast backing
        Rectangle {
            width: overlay.ringDiameter + 2
            height: overlay.ringDiameter + 2
            x: -width / 2
            y: -height / 2
            radius: width / 2
            color: "transparent"
            border.color: "#73000000"
            border.width: overlay.outlineThickness
            antialiasing: true
        }
        Rectangle {
            width: overlay.ringDiameter
            height: overlay.ringDiameter
            x: -width / 2
            y: -height / 2
            radius: width / 2
            color: "transparent"
            border.color: overlay.reticleColor
            border.width: Math.max(1, overlay.lineThickness * 0.75)
            opacity: 0.55
            antialiasing: true
        }

        // Crosshair arms dark contrast backing
        Rectangle {
            x: -(overlay.armGap + overlay.armLength + 1)
            y: -overlay.outlineThickness / 2
            width: overlay.armLength + 2
            height: overlay.outlineThickness
            radius: overlay.outlineThickness / 2
            color: overlay.outlineColor
        }
        Rectangle {
            x: overlay.armGap - 1
            y: -overlay.outlineThickness / 2
            width: overlay.armLength + 2
            height: overlay.outlineThickness
            radius: overlay.outlineThickness / 2
            color: overlay.outlineColor
        }
        Rectangle {
            x: -overlay.outlineThickness / 2
            y: -(overlay.armGap + overlay.armLength + 1)
            width: overlay.outlineThickness
            height: overlay.armLength + 2
            radius: overlay.outlineThickness / 2
            color: overlay.outlineColor
        }
        Rectangle {
            x: -overlay.outlineThickness / 2
            y: overlay.armGap - 1
            width: overlay.outlineThickness
            height: overlay.armLength + 2
            radius: overlay.outlineThickness / 2
            color: overlay.outlineColor
        }

        // Crosshair arms colored inner lines
        Rectangle {
            x: -(overlay.armGap + overlay.armLength)
            y: -overlay.lineThickness / 2
            width: overlay.armLength
            height: overlay.lineThickness
            radius: overlay.lineThickness / 2
            color: overlay.reticleColor
        }
        Rectangle {
            x: overlay.armGap
            y: -overlay.lineThickness / 2
            width: overlay.armLength
            height: overlay.lineThickness
            radius: overlay.lineThickness / 2
            color: overlay.reticleColor
        }
        Rectangle {
            x: -overlay.lineThickness / 2
            y: -(overlay.armGap + overlay.armLength)
            width: overlay.lineThickness
            height: overlay.armLength
            radius: overlay.lineThickness / 2
            color: overlay.reticleColor
        }
        Rectangle {
            x: -overlay.lineThickness / 2
            y: overlay.armGap
            width: overlay.lineThickness
            height: overlay.armLength
            radius: overlay.lineThickness / 2
            color: overlay.reticleColor
        }

        // Center dot with dark contrast backing
        Rectangle {
            width: overlay.dotDiameter + 2
            height: overlay.dotDiameter + 2
            x: -width / 2
            y: -height / 2
            radius: width / 2
            color: "#b3000000"
            antialiasing: true
        }
        Rectangle {
            width: overlay.dotDiameter
            height: overlay.dotDiameter
            x: -width / 2
            y: -height / 2
            radius: width / 2
            color: overlay.reticleColor
            antialiasing: true
        }
    }
}
