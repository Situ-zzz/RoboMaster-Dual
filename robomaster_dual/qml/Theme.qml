pragma Singleton
import QtQuick
QtObject {
    id: theme
    property bool dark: AppState.value.theme === "dark"
    property bool reduced: AppState.value.reduceMotion
    property bool changing: surfaceAnimation.running
    property int motion: reduced ? 0 : 220
    property color bg: dark ? "#0d1421" : "#f0f4fa"
    property color panel: dark ? "#172132" : "#ffffff"
    property color raised: dark ? "#1e2c41" : "#f3f6fb"
    property color border: dark ? "#2a3b53" : "#dce5f1"
    property color accent: dark ? "#87adff" : "#3267df"
    property color accentInk: dark ? "#112240" : "#ffffff"
    property color selected: dark ? "#243d64" : "#eaf1ff"
    // Choose ink from the animated surface, keeping text readable during theme changes.
    function luminance(c) {
        function linear(v) { return v <= .04045 ? v / 12.92 : Math.pow((v+.055)/1.055, 2.4) }
        return linear(c.r)*.2126 + linear(c.g)*.7152 + linear(c.b)*.0722
    }
    property bool lightSurface: luminance(panel) > .179
    property color ink: surfaceAnimation.running ? (lightSurface ? "#000000" : "#ffffff") : dark ? "#edf3ff" : "#192a43"
    property color muted: surfaceAnimation.running ? ink : dark ? "#adbed7" : "#526680"
    property color good: dark ? "#79d9b2" : "#08775b"
    property color warning: dark ? "#f2cb86" : "#89590b"
    property color danger: dark ? "#ff9da9" : "#b52943"
    Behavior on bg { ColorAnimation { duration: theme.motion } }
    Behavior on panel { ColorAnimation { id: surfaceAnimation; duration: theme.motion } }
    Behavior on raised { ColorAnimation { duration: theme.motion } }
    Behavior on border { ColorAnimation { duration: theme.motion } }
    Behavior on selected { ColorAnimation { duration: theme.motion } }
}
