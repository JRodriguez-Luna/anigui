# Home (3.0) checked against the wireframes

`Main.png` and `Main-Christmas.png` here are the 3.0 Home in the running app, next to
`design/3.0/screens/Main.png` and `Main-Christmas.png`. Both are 1280 × 800 at 2x, made with the
verify-anigui skill on its fixture data (invented shows and generated pictures, no network):

	v start --pref new_look=true --pref holiday_theme=off
	v start --pref new_look=true --pref holiday_theme=auto --env ANIGUI_TODAY=2026-12-25

On December 25 the 2.x Christmas card opens over Home first. It was closed with **Thanks!** before
the second picture, because the card shows the Mac account's first name.

## Differences from the wireframes

Both looks:

- The hero shows the featured show's key art. A dark gradient sits behind the words, over the left
  half of the picture, so they stay readable on bright art. The wireframe has a placeholder box.
- The meta line has no "Sub and Dub". AniList doesn't say, and the show page finds out only when
  it looks the show up.
- **+** turns into a check mark when the featured show is already in Saved. In the fixture data,
  Paper Crane Requiem is saved.
- A Continue watching card shows the show's AniList banner, or its cover. The wireframe asks for
  an episode still, which needs a lookup for each show.
- A finished episode reads "Ep 12 · Watched". The wireframe shows only "N min left".
- The fixture has three shows in Continue watching, so the row has room for two more cards.
- The fixture's pictures have the show's name printed on them. Real covers don't.

Christmas:

- The countdown button reads "Merry Christmas!" on December 25. The wireframe's "27 days to
  Christmas" is November 28.
- The snow is Qt Quick Particles, so the flakes are somewhere else in every frame. The wireframe
  is one still frame. With Reduce motion on, Home shows the wireframe's own snow, still.
- The lights stay under the top bar while the page scrolls. The wireframe doesn't scroll.
- The fixture's Christmas shows stand in for `core.holiday.CHRISTMAS_IDS`, which the fixture's
  AniList doesn't know.

## Measurements

Run on the developer's Mac, a 120 Hz screen, with the window in front, on 13 December 2026. The tool
is `tools/bench_home.py`. It uses fixture data in a new temporary folder.

### Launch to Home painted

`bench_home.py launch --runs 7`. Each launch is a new process running `main.main()` with a Home
snapshot and every picture already on disk. The two looks take turns, after one untimed launch each.
Run on 13 December 2026, load average 2.8 on 14 cores.

| Look | Home's first paint (ms) | Every picture on screen drawn (ms) | Window made (ms) |
| --- | --- | --- | --- |
| 2.x | 579 (555 to 618) | 789 (761 to 823) | 416 (398 to 438) |
| 3.0 | 685 (668 to 700) | 685 (668 to 700) | 552 (541 to 569) |

Medians of 7 runs, with the range. The 3.0 Home has its snapshot rows and all 12 pictures on screen
in its first paint. The 2.x Home paints 210 ms before its last picture. The target is 800 ms.

Launch makes only the Home on show. Every other page is made the first time it opens. Before that
change, the same tool measured 908 ms for 3.0 and 741 ms for 2.x's first paint. The pages that were
made and never shown cost 144 ms with New look on (the 2.x Home alone was 69 ms) and 69 ms in 2.x.

What limits the 3.0 number now. Making the window takes 214 ms of `MainWindow.__init__`. The top bar
is the first Qt Quick view, at 116 ms. Of that, 80 ms is Qt Quick setting up OpenGL for the window.
Without a native window that cost moves to the first frame instead, so it isn't saved by moving it.
The Inter font takes 22 ms, and the top bar's QML takes 9 ms. The 3.0 Home's view takes 47 ms.
Loading the font on a thread during the imports would save at most 22 ms. It would mean creating the
`QApplication` before importing the window, so it wasn't done.

### Idle CPU on Home

`bench_home.py idle --seconds 10`, two runs. Process CPU time over wall time, and frames Qt Quick drew.

| Case | CPU % | Frames a second |
| --- | --- | --- |
| Holiday off | 0.0 to 0.4 | 0 |
| Christmas, snow and lights | 13.0 to 14.1 | 118 to 119 |
| Christmas, an episode playing | 0.0 | 0 |

With Christmas on, the snow falls and the lights twinkle at the screen's rate, about 1.1 ms of CPU a
frame. The particles' own sync and render take 0.05 ms a frame, so the cost is the Qt Quick view
drawing a frame into the window 118 times a second. A playing episode, another app in front, a
minimised window or another page pauses both, with no frames at all.

### Scrolling Home

`bench_home.py scroll`, five runs. Home has 17 rows (the fixture's, plus 12 of your lists as rows),
4,200 px, moved down and back twice at 1,500 px a second, once a screen refresh.

| fps | Median frame (ms) | p99 (ms) | Slow frames, over 12.5 ms |
| --- | --- | --- | --- |
| 114 (111 to 117) | 8.3 | 16.3 to 23.4 | 71 to 110 of about 1,280 |

Each frame's own work is 0.1 ms (p99 1.0). The moves that bring a row into view take up to 10 ms,
because the row, its list and about nine cards are made inside the move. The 3.0 show page scrolls
at 116 fps with 6 % slow frames under the same tool. Every picture was already on disk, so no
picture was made during the scroll.
