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

# The 3.0 player's CPU (2026-12-11, M4 Pro, on battery)

Same clip. The whole app, AniGUI's window visible, controls hidden, 30 s per run. Median of 5
rounds that took turns, so every row saw the same Mac. `tools/qt_player_bench.py` measured it.

| | CPU | Range | Draws/s |
| --- | --- | --- | --- |
| `v3` before | **17.4 %** | 16.6–18.5 | 24.2 |
| + mpv's drawing timers off | 15.0 % | 14.1–15.4 | 24.1 |
| + position asked 4 times a second | 12.8 % | 12.3–13.7 | 24.6 |
| + hidden controls hold still | **12.4 %** | 11.8–13.6 | 24.0 |
| `v3` before, Sharper picture on | 24.1 % | 22.7–28.2 | 24.2 |
| All three, Sharper picture on | 16.1 % | 15.7–17.5 | 24.0 |
| Today's player before / after | 15.7 / 15.6 % | 15.3–17.1 | |

No frames dropped. The Mac itself drifted by 3 points over the morning, so compare rows, not
days. Beside IINA, minutes apart: 10.7 % to IINA's 11.1 % (3 runs), later 13.6 % (1 run) to
15.4 % (3 runs).

## What it means

- The 24 % that started this was measured with the developer's Sharper picture on (the bench
  copied the setting). IINA doesn't run those shaders. The bench now leaves them off.
- 8 % isn't reachable with this picture on this clip: the bare video, with no AniGUI around it,
  takes 9.6 %. The app with no picture takes 3.6 %.
- How frames reach the screen doesn't matter. Bare video (medians of 3): QQuickWidget 9.5 %, a
  Qt Quick window inside the main window 9.1 %, its own window 9.3 %, swap interval 0 9.6 %.
  The threaded render loop gave no result in 3 of 3 tries (it froze in the spike too).
- mpv options that keep the picture don't help (`hwdec-threads`, scripts off: within 0.3).
  `profile=fast` saves 1 point and changes the picture.
- A covered window reads about 3 points low: macOS doesn't draw it.
