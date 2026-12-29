# Stats (3.0) checked against the wireframe

The pictures here are the 3.0 Stats in the running app, next to
`design/3.0/screens/Stats-History.png`. All are 1280 × 800, made with the verify-anigui skill on
its fixture data (invented shows, generated pictures, no network), with the same throwaway data as
`design/3.0/checks/library` (lists, a locked list, some episodes watched, ratings, four moments
with their frames; the saves and list additions moved to yesterday evening):

	v start --pref new_look=true

| Picture | Beside | What it shows |
| --- | --- | --- |
| `Stats-Numbers.png` | (no 3.0 design yet) | The Stats tab opens on Numbers: today's Stats page under the 3.0 header, its own "Your Stats" title hidden, Wrapped at the right |
| `Stats-History.png` | Stats-History.png | History: today's Timeline by day on the left, Moments on the right ("4 kept"). Neon Courier (only in the locked list "Late night") isn't there, and neither is "Added to Late night" for Tea House |
| `Stats-History-moment-menu.png` | Stats-History.png | A moment's right-click: today's menu, "Add a note…" and "Delete this moment". Deleting one left "3 kept", and the database had 3 |
| `Moment-saved-toast.png` | Player.png | Playing, B keeps the frame: "Moment saved: Stats › History" |
| `Stats-History-new-moment.png` | Stats-History.png | Back on Stats › History, that frame is first among the moments |
| `Stats-History-Rows.png` | Stats-History-Rows.png | Dec 29: the timeline with "Kept a moment" (today 9:20 PM) and "Finished the show" (yesterday 10:30 PM) mixed in newest first with the other rows, on a run seeded with the mockup's sample times |

Also checked in the run: clicking a timeline row ("Rated it ★★★★★, Spirit Rail") opened Spirit
Rail's 3.0 show page, and Esc came back to History. Clicking Starfall Academy's moment at 14:32
played episode 4 ("Resuming episode 4 at 14:30", two seconds early as today's Moments does).

## How Numbers and History are put together

3.0 has no Numbers design yet, so Numbers is today's Stats page, the same widget the Stats tab
makes today, wired by the same window code (`MainWindow._make_stats`). The page around it,
`ui/stats_view.QuickStatsPage`, is a plain widget painted in 3.0's background (#0E0F13) with the
header drawn in 3.0's tokens (Inter 28 extra bold, the switch from Stats-History.html), over a
stack of the two views. Today's Stats page is see-through, so it sits on that same colour, and
History's Qt Quick view (`ui/history_view.py`, `ui/qml/History.qml`) clears to it too: switching
moves nothing in the header and shows no seam. Each view is made the first time it's shown: a
Stats tab opened on Numbers never makes History, and the reverse.

## Differences from the wireframe

- The timeline uses today's words: "Saved it", "Rated it ★★★★", "Added to Watching", "Watched
  episodes 1, 2, 3" (the wireframe's "Saved", "Rated ★ 8"). It now also has "Kept a moment" rows
  (at the time the frame was kept) and "Finished the show" rows (at the time the last episode
  finished), sorted with the rest newest first by time within each day (`Stats-History-Rows.png`).
- "Added to <list>" is a row only while that name is one of your open lists. The timeline keeps
  a list's name as it was when the show was added, so a list since locked (opened or not), renamed
  or deleted isn't named (today's 2.x timeline still names a locked list when the show is also in
  an open one).
- Deleting a moment also deletes the copies History made of its frame (not 30 days later). A
  frame asked for before mpv has written it (a moment kept while History is on show) is asked for
  again every half second, five tries in all, so its card fills in.
- Moments: the real frame; under it "Show · Ep 4" and "14:32 · click to watch from here", or your
  note in place of "click to watch from here". With no moments: today's words.
- Pointing at a moment draws a hairline round its frame; pointing at a row fills it, as the
  wireframe's `.row:hover`.
- Both columns scroll on their own; the header and the column headings stay.
- Numbers: today's Stats keeps its own look (2.x surfaces and type) under the 3.0 header. With
  macOS's scroll bars shown, its right edge sits 10 px left of the switch's.
- The fixture's pictures have the show's name printed on them. Real covers don't.

## Measurements

Run on the developer's Mac with the window in front, on 14 December 2026 (load average about 2.3
on 14 cores; the screen reported 60 Hz). The tool is `tools/bench_library.py` (modes `history` and
`history-idle`), on the same 500 generated shows as Library's, with 90 days of history: 800 timeline
entries and 60 moments with their frames.

### Switching

`bench_library.py history --shows 500 --runs 10`: 9 timed passes after an untimed one. Each History
frame was checked to hold every timeline row and moment it should: none was wrong, none missing.

| From the click to the view painted (ms) | Handled | Median | p95 | Max | Count |
| --- | --- | --- | --- | --- | --- |
| Stats on History, from Home | 23.5 | 25.1 | 27.9 | 27.9 | 9 |
| Numbers → History | 21.4 | 22.3 | 24.5 | 24.5 | 9 |
| History → Numbers (its first paint) | 6.2 | 8.9 | 10.5 | 10.5 | 9 |

All 27 were painted within 100 ms. The first Stats open made the page and History: 91 ms; the
first Numbers: 34 ms. Numbers' figures come from today's background job, in 18 ms (max 23) after
the click.

What History's 22 ms is: reading it from the store and laying it out, 7.5 ms (the timeline's SQL
1.8, `history_view()` 4.3), and in a profile of the click about half of the handled time is
formatting 800 rows' times and days (`strftime`, slowed by PySide's import hook on each call) and
`Store.timeline` building its rows. It's a fifth of the 100 ms budget, so it stays as it is.

### Idle CPU

`bench_library.py history-idle --shows 500 --seconds 10`, Stats open and still.

| Case | CPU % | History frames |
| --- | --- | --- |
| History | 0.1 | 0 |
| Numbers | 0.0 | 0 |

### Launch

Stats is made the first time it opens, and History the first time it's shown: a New look launch
loads neither `ui/stats_view.py` nor `ui/history_view.py`, and opening Stats on Numbers loads only
the first. The launch numbers are in `design/3.0/checks/library/README.md`: no measurable
difference from `origin/v3`.
