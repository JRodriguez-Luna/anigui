# 3.0 player spike

mpv drawing inside Qt Quick, with the 3.0 player controls (no dark veil, a gradient behind the
bottom 30%, frosted-glass pills) and a live readout. It answers one question before the 3.0
rewrite starts: does the player stay fast and light on Qt Quick?

## Run it

Double-click `Run spike.command` (plays your latest Continue Watching episode), or:

    .venv/bin/python spikes/v3_player/main.py                 # latest Continue Watching episode
    .venv/bin/python spikes/v3_player/main.py <file or URL>   # anything mpv plays

Keys: Space pause · ← → 10 s · F full screen · B glass blur on/off · D readout on/off.
Closing the window writes the numbers to `results.txt`.

## Pass bar

| Readout | Pass |
| --- | --- |
| First frame (load → first frame) | ≤ 1.5 s once the link is known |
| CPU (app), 1080p playing | within 25 % of IINA on the same clip (see RESULTS.md) |
| Decoding | `videotoolbox` (not `-copy`, not `no`) |
| UI frames/s while moving the mouse | ≈ the display's rate |
| Dropped | stays near 0 |

Compare CPU with blur on and off (B): that's what the glass costs.

## Known

- Qt Quick's threaded render loop froze playback after about a second (mpv's threads call back
  into Python). The spike uses the single-thread loop; `--threaded` tries the other one.
  Rendering on its own thread needs those callbacks in a small native helper.
- "Stream lookup" is still the 2.x way (ani-cli); the in-process resolver is a separate step.
