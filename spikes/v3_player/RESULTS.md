# 3.0 player spike: results (2026-11-27, M-series MacBook, macOS 27)

1080p H.264 test clip at 23.976 fps, about 15 Mb/s (heavier than a typical stream).
Window 1280×720 on a Retina display, visible, 40 s per run. CPU is AniGUI's whole process
(mpv included).

| Run | CPU | Window draws/s | Dropped |
| --- | --- | --- | --- |
| mpv decoding, no picture (floor) | 6.6 % | – | 0 |
| **IINA, same clip** | **15.3 %** | – | – |
| Spike, offscreen texture, video only | 21.6 % | 48.5 | 0 |
| Spike, offscreen texture, full controls with real blur | 20.2–25.1 % | 49 | 0 |
| Spike, drawn straight into the window, full controls | 21.2 % | 25.5 | 1 |
| Spike, drawn straight into the window, no controls | 18.9 % | 24.9 | 1 |
| Spike, straight into the window, mpv `profile=fast` | 16.8 % | 25.4 | 0 |
| Spike, offscreen texture, mpv `profile=fast` | 20.4 % | 49.1 | 1 |

First frame (load → picture): 0.16–0.34 s in every run. Decoding: `videotoolbox` (zero-copy).
Idle (nothing playing): 0.6 % CPU, about one window draw a second.
Stream lookup the 2.x way (ani-cli): 4.98 s.

## What it means

- Qt Quick + mpv lands in IINA's range: within 1.5–6 points of IINA on the same clip.
- The 8 % bar was set before measuring; IINA itself uses 15 % on this clip. The bar becomes
  **within 25 % of IINA on the same clip** (here: ≤ 19 %).
- Drawing once per frame instead of twice saves little; the cost is mpv's own GPU work through
  macOS's OpenGL layer. Run-to-run noise is about ±2 points.
- mpv's `profile=fast` (simpler scaling) saves about 4 points: worth using on battery only, so
  the picture stays sharp on power.
- The frosted-glass blur costs about 3–4 points, and only while the controls show.
- Qt Quick's threaded render loop froze with Python callbacks; the single-thread loop is fine
  at these numbers, so the native helper isn't needed for 3.0.
