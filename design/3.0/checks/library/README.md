# Library (3.0) checked against the wireframe

The pictures here are the 3.0 Library in the running app, next to `design/3.0/screens/Library.png`.
All are 1280 × 800 at 2x, made with the verify-anigui skill on its fixture data (invented shows,
generated pictures, no network):

	v start --pref new_look=true

Before the pictures, the run's own throwaway database was given lists the way an AniList import
makes them (▶️ Watching, 📌 Plan to watch, ✅ Completed, ⏸️ On hold), a locked list ("Late
night", holding one show), an empty one ("Rewatch someday"), every fixture show in one of them,
AniList's details kept for each, and Starfall Academy's episodes 1 to 3 watched. Then `v restart`.

| Picture | What it shows |
| --- | --- |
| `Library-all.png` | All, sorted by Recently watched: 11 shows. Neon Courier is only in the locked list, so All leaves it out, as today's All shows does |
| `Library-list.png` | the ▶️ Watching chip: 3 shows |
| `Library-filter.png` | All with Filter › Genre › Action ticked: 2 shows, "Filter · 1" |
| `Library-empty-list.png` | the empty list: today's words for it |
| `Library-locked-list.png`, `Library-locked-list-menu.png` | the locked list's chip with its lock, and its right-click menu: today's list menu, with "Remove Touch ID lock" |

Not pictured: opening the locked list. On this Mac Touch ID is there, so clicking the chip asks
for it in a system window that only the developer can answer. `tests/test_library_view.py` checks
that the chip asks with today's words ("open your list “Late night”"), stays on All when the answer
is no, and opens the list when it's yes. Also checked in the run: right-clicking a card in a list
gives today's "Remove from Watching", and clicking a card opens the 3.0 show page.

## Differences from the wireframe

- Chips are All, Saved, then your lists in their order. The wireframe's Watching, Plan to watch,
  Completed and On hold are lists here (AniGUI has no watch status of its own), with the emoji an
  AniList import gives them.
- There's no "+" chip. Where making a new list goes is a question in the PR.
- A locked list's chip has a padlock before its name.
- Under each poster: how far you are, in the show page's words ("3 of 24 watched"), not "Episode 2
  next". With no total known (no AniList details kept and no saved episode list), it says "2
  episodes watched", "Started" or "Not started".
- The bar sits inside the poster's rounded corners, as on Continue watching. It shows only when the
  total is known; with nothing watched it's the empty track.
- Sort and Filter open native menus. The wireframe shows only the buttons. Filter has Genre, Year,
  Format and Status, each listing what your shows' kept details have, and "Clear filters".
- With filters on, the button reads "Filter · 1" with an accent outline.
- When a filter is on and some shows have no details to check it against, the count says so: "12
  shows · 3 without details to filter by". Those shows stay in.
- Filtered down to nothing, Library says "No shows here match these filters." with "Clear filters".
- Your 18+ shows have the badge, and their picture is blurred while Hide 18+ shows is on, as on
  Home and Search.
- The title, chips and grid scroll together. The wireframe doesn't scroll.
- The fixture's pictures have the show's name printed on them. Real covers don't.

## Measurements

Run on the developer's Mac, a 120 Hz screen, with the window in front, on 14 December 2026. The tool
is `tools/bench_library.py`. It uses 500 generated shows of yours in a new temporary folder, every
one with AniList's details kept and in one of 5 lists.

### Switching to Library and between chips

`bench_library.py switch --shows 500 --runs 10`: 9 timed passes after an untimed one. Each frame was
checked to show the cards the chip, sort or filter should. None was wrong, and none was missing.

| From asking to Library painted (ms) | Handled | Median | p95 | Max | Count |
| --- | --- | --- | --- | --- | --- |
| Library tab, from Home | 19.5 | 22.3 | 23.7 | 23.7 | 9 |
| a chip | 15.9 | 19.0 | 22.5 | 26.2 | 63 |
| a sort | 16.2 | 20.8 | 25.4 | 29.5 | 36 |
| a genre filter | 16.0 | 19.0 | 23.2 | 23.4 | 36 |

All 144 were painted within 100 ms. The first time Library opens it's made: 97 ms. "Handled" is
the time until the click has been dealt with, before Qt Quick draws. In a profile of a chip switch
(offscreen, 8 ms), about 4 ms was the grid making the cards on screen, 2 ms the window's check for
shows only in locked lists (one query per list), and 2 ms `library_view()` over 500 shows.

Reading Library from the store on a refresh (Library coming into view, or your lists changing),
20 runs:

| Part (ms) | Median | p95 | Max |
| --- | --- | --- | --- |
| `owned_shows` (SQL) | 1.9 | 4.0 | 4.0 |
| `list_members` (SQL) | 0.2 | 0.5 | 0.5 |
| `lists` (SQL) | 0.0 | 0.1 | 0.1 |
| kept AniList details (SQL and JSON) | 3.9 | 7.7 | 7.7 |
| the whole refresh | 8.4 | 14.4 | 14.4 |

A chip, sort or filter doesn't read the store again. It works from what the last refresh read.

### Scrolling

`bench_library.py scroll --shows 500`: All (500 shows, 16,496 px) moved down and back twice at
1,500 px a second, once a screen refresh, as a trackpad moves it.

| Run | fps | Median frame (ms) | p99 (ms) | Max (ms) | Slow frames, over 12.5 ms |
| --- | --- | --- | --- | --- | --- |
| as built | 108 | 8.3 | 24.3 | 44.4 | 594 of 4,894 |
| pictures off (a test, not shipped) | 110 | 8.3 | 23.6 | 25.9 | 518 of 4,927 |
| cards not reused (a test, not shipped) | 110 | 8.3 | 23.3 | 25.6 | 519 of 4,922 |

Each frame's own work is 0.1 ms (p99 0.8), and each move 0.2 ms (p99 1.2). About 2.4 frames are
slow for each new row that comes into view. Turning the pictures off or not reusing cards barely
changes that, so neither is the cause. The same tool gives Home 114 fps with 6 to 8 % slow frames
(`design/3.0/checks/home/README.md`), so Library is a little behind it. What causes the slow frames
isn't known yet: it isn't in the frame work this tool measures.

### Idle CPU

`bench_library.py idle --shows 500 --seconds 10`, Library open and still.

| Case | CPU % | Library frames |
| --- | --- | --- |
| All | 0.0 | 0 |
| a list | 0.1 | 0 |
| a filter on | 0.0 | 0 |

### Launch

Library is made the first time it opens: `tests/test_library_view.py` and
`tests/test_lazy_pages.py` check that it isn't made at launch, and launch doesn't load
`ui/library_view.py` at all. `bench_home.py launch --runs 5`, New look on, Home's first paint (ms):
`origin/v3` 690 (671 to 699), this branch 700 (674 to 721). The ranges overlap, and the branch runs
no new code at launch.
