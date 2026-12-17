import QtQuick 2.15
import calamares.slideshow 1.0

Presentation {
    id: presentation
    Slide {
        Rectangle {
            anchors.fill: parent
            color: "#f5f6fa"
            Column {
                width: Math.min(508, parent.width - 50)
                anchors.centerIn: parent
                spacing: 16
                Image {
                    source: "move.png"
                    width: 64
                    height: 64
                    anchors.horizontalCenter: parent.horizontalCenter
                }
                Text {
                    width: parent.width
                    text: qsTr("Setting up Debian")
                    color: "#1a1e35"
                    font.pixelSize: 26
                    font.weight: Font.DemiBold
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                }
                Text {
                    width: parent.width
                    text: qsTr("Keep your computer plugged in and leave the USB connected. Large app libraries can take a while to copy.")
                    font.pixelSize: 16
                    color: "#565f78"
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                }
                Rectangle {
                    width: parent.width
                    radius: 12
                    color: "#e5e9fe"
                    height: tip.implicitHeight + 30
                    Text {
                        id: tip
                        anchors.centerIn: parent
                        width: parent.width - 32
                        text: qsTr("Setup will restart this computer. Remove the USB when the screen goes dark, then choose Debian. Open AppBridge after signing in to check your apps and files.")
                        color: "#353b77"
                        font.pixelSize: 15
                        wrapMode: Text.WordWrap
                        horizontalAlignment: Text.AlignHCenter
                    }
                }
            }
        }
    }
}
