# Christmas package: placeholder art

Every picture in this folder is a stand-in, written by hand for AniGUI from the shapes in
`design/3.0/screens/Main-Christmas.html`. None comes from an asset pack. The developer needs to
supply or approve the final art before the 3.0 Christmas look ships.

| File | What it is | Where it shows |
| --- | --- | --- |
| `lights.svg` | The wire and four bulbs, 208 × 30, repeated across the page | Along the top of Home, under the top bar |
| `lights-glow.svg` | A soft glow around each bulb | Over the lights; its opacity fades in and out (the twinkle) |
| `flake.svg` | One snowflake, a soft white dot | Each falling flake (Qt Quick Particles) in Home's hero |
| `snow-still.svg` | The wireframe's snow, 1216 × 220 | In the hero instead of falling snow, with Reduce motion on |

`manifest.json` holds the colour tokens (the accent swap and the countdown button), the kicker
over the hero, and the effects' numbers. Final art can replace these files under the same names,
or the manifest can point at new ones in this folder.
