// A holiday package's snow over Home's hero (Main-Christmas.html), made with Qt Quick Particles and
// the package's flake picture. Loaded only while a package with snow is on, so the particles module
// isn't even read otherwise. `home.effects`: "running" falls, "paused" freezes every flake where it
// is, "still" (Reduce motion) shows the package's still picture of snow instead.
import QtQuick
import QtQuick.Particles

Item {
    id: snow
    readonly property var spec: home.holiday.snow
    readonly property bool still: home.effects === "still"
    clip: true                              // the flakes stay inside the hero

    Image {
        anchors.fill: parent
        visible: snow.still
        source: snow.still ? snow.spec.still : ""
        fillMode: Image.Tile
        horizontalAlignment: Image.AlignLeft
        verticalAlignment: Image.AlignTop
    }

    ParticleSystem {
        id: system
        anchors.fill: parent
        running: !snow.still
        paused: home.effects === "paused"

        ImageParticle {
            source: snow.spec.flake
            color: "white"
            alpha: 0.55
            alphaVariation: 0.2
        }
        Emitter {
            width: parent.width
            height: 1
            y: -8
            emitRate: snow.spec.perSecond
            lifeSpan: snow.spec.lifeMs
            startTime: snow.spec.lifeMs                 // the hero opens with snow already falling
            size: (snow.spec.sizeMin + snow.spec.sizeMax) / 2
            sizeVariation: (snow.spec.sizeMax - snow.spec.sizeMin) / 2
            velocity: AngleDirection { angle: 90; angleVariation: 14; magnitude: 32; magnitudeVariation: 10 }
        }
    }
}
