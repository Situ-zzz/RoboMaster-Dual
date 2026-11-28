pragma Singleton
import QtQuick
QtObject {
    // Convert the Python snapshot once per notification, then share it in QML.
    property var value: bridge.state
}
