# Library (3.0) checked against the wireframes

The pictures here are the 3.0 Library in the running app, next to `design/3.0/screens/Library.png`
and, for the Dec 14 follow-ups, `design/3.0/screens/Library-More.png`. All are 1280 × 800, made
with the verify-anigui skill on its fixture data (invented shows, generated pictures, no network):

	v start --pref new_look=true

## The follow-ups (Library-More)

Before these pictures, the run's own throwaway database was given lists the way an AniList import
makes them (▶️ Watching, 📌 Plan to watch, ✅ Completed, ⏸️ On hold), a locked list ("Late night":
Neon Courier only there, Tea House also saved), AniList's details kept for every fixture show but
Paper Crane Requiem and Galaxy Noodle Express, each show's episode list, some episodes watched
(Tidecaller only watched, nothing else), your tags (cozy, rewatch, with friends), Spirit Rail's
movie on this Mac (the fixture already has Starfall Academy's episodes 4 and 5), and four moments.
Then `v restart`.

| Picture | Beside | What it shows |
| --- | --- | --- |
| `Library-More-cards.png` | Library-More.png | All: 11 shows, Tidecaller included (watched only, as 3.0 Search lists it); Neon Courier left out (only in the locked list). "+" after the lists. Each card names the episode Play starts: "Episode 13 next", "Episode 4 next"; "Completed"; "Not started" |
| `Library-More-plus-window.png`, `Library-More-new-list.png` | Library-More.png | "+" opens today's New list window; "Movie night" made, its chip opened, "+" after it |
| `Library-More-filter-genre.png` | Library-More.png (panel) | Filter › Fantasy: "Filter · 1", "5 shows · 1 filter on", and "2 shows have no details to filter by. They stay in." (Paper Crane, Galaxy Noodle) |
| `Library-More-filter.png` | Library-More.png (panel) | The wireframe's state: Fantasy and "Downloaded on this Mac": "Filter · 2", "2 shows · 2 filters on" (Spirit Rail, Starfall Academy). No note: a download is known for every show |
| `Library-More-filter-tag.png` | Library-More.png (panel) | Your tags › cozy: Starfall Academy and Tea House |
| `Library-More-filter-year-menu.png` | Library-More.png (Year) | "Any year ▾" opens a menu of your shows' years; 2025 ticked reads "2025 ▾", "1 show · 2 filters on" |

The three filter pictures were taken again after the review round, on the same seeded data (and a
"Movie night" list, as before), when the genre chip became "Slice of life" as the design writes it
(AniList says "Slice of Life"; what it filters by is unchanged). The Year menu picture is from the
first run and still has "Slice of Life" in the panel behind the menu.

Also checked in the run: Esc closes the panel; a click outside closes it; the grid behind changes
as you tick. Typing an emoji list name through the skill crashed its key simulation (a Qt test-lib
assert in `qasciikey.cpp`, the skill's own typing, not AniGUI), so the list was named in plain
letters; `tests/test_library_view.py` names one with an emoji through today's window.

## Pictures from the first 3.0 Library (PR #27)

`Library-list.png`, `Library-empty-list.png`, `Library-locked-list.png` and
`Library-locked-list-menu.png` were made before the follow-ups: they have no "+" chip and the old
card line ("3 of 24 watched"). The chips, the empty list's words and the locked list's menu are
unchanged. `Library-all.png` and `Library-filter.png` (the native Filter menu) are replaced by
the pictures above.

## Differences from the wireframes

- Chips are All, Saved, then your lists in their order, then "+". The wireframe's Watching, Plan to
  watch and Completed are lists here (AniGUI has no watch status of its own), with the emoji an
  AniList import gives them. A locked list's chip has a padlock before its name.
- Under each poster, the episode Play starts, worked out as Search's "Up next" (Catalog.next_episode
  over the episode list on disk). Two lines the wireframe doesn't have: "Caught up" when there's
  nothing left but AniList says the show is still airing (calling it Completed would be wrong), and
  "Episode 7 watched" when neither an episode list nor AniList's count is on disk to say what's
  next (shows imported from ani-cli's history can be like that). With no episode list on disk,
  AniList's count says what's next, and for an airing show only what has aired (its next episode
  minus one): 9 of 12 aired and 9 watched reads "Caught up", never "Episode 10 next". After a half
  episode (12.5, a recap) comes "Episode 13 next".
- The bar sits inside the poster's rounded corners, as on Continue watching. It shows only when
  the total is known; with nothing watched it's the empty track.
- Filter's Genre lists every genre your shows' kept details have (the wireframe shows six). Year,
  Format and Status open native menus where you can tick more than one; two ticked read "TV +1".
  Your tags lists the tags you've given your shows, the most used first; with none it says "Tag
  shows on their page, under Yours."
- "Clear" shows only while a filter is on. Its colour is the accent, lightened, so a holiday or
  your own accent changes it with the rest (the wireframe's #FF8559).
- The note under the panel counts only shows a ticked detail filter (genre, year, format, status)
  couldn't check; your tags and downloads are known for every show.
- Sort opens a native menu.
- Your 18+ shows have the badge, and their picture is blurred while Hide 18+ shows is on, as on
  Home and Search.
- The title, chips and grid scroll together; the panel holds the grid still while it's open.
- The fixture's pictures have the show's name printed on them. Real covers don't.

## Measurements

Run on the developer's Mac with the window in front, on 14 December 2026 (load average about 2.5
on 14 cores; the screen reported 60 Hz). The tool is `tools/bench_library.py`. It uses 500
generated shows of yours in a new temporary folder: every one with AniList's details kept, eight in
ten in one of 5 lists, two in ten only watched, one in three tagged, one in ten with an episode on
this Mac, the watched ones' episode lists saved.

### Switching to Library, between chips, sorts and filters

`bench_library.py switch --shows 500 --runs 10`: 9 timed passes after an untimed one. Each frame
was checked to show the cards the chip, sort or filter should: none was wrong, none was missing.
Taken again after the review round (at `d260cff`; load average 2.9, the screen reported 120 Hz this
time). The first run's medians, at 60 Hz, in brackets.

| From asking to Library painted (ms) | Handled | Median | p95 | Max | Count |
| --- | --- | --- | --- | --- | --- |
| Library tab, from Home | 24.7 | 27.4 (27.7) | 29.6 | 29.6 | 9 |
| a chip | 15.1 | 18.3 (18.3) | 24.6 | 25.2 | 63 |
| a sort | 16.9 | 21.6 (22.4) | 25.5 | 29.7 | 36 |
| a genre filter | 17.1 | 20.6 (20.5) | 23.6 | 28.9 | 36 |
| one of your tags | 8.9 | 13.7 (14.4) | 22.9 | 22.9 | 18 |
| Downloaded on this Mac | 13.1 | 16.4 (17.4) | 26.6 | 26.6 | 9 |
| a tag and a genre | 7.9 | 13.0 (12.5) | 14.0 | 14.0 | 9 |

All 180 were painted within 100 ms. The first time Library opens it's made: 119 ms (110 the first
run). The "+" chip opens a window, so it isn't a switch and isn't timed. No measurable difference
from the first run: the fixes don't touch these paths.

Reading Library from the store, which Library does as it comes into view (that's why the Library
tab takes longer than a chip), 20 runs:

| Part (ms) | Median | p95 | Max |
| --- | --- | --- | --- |
| `your_shows` (SQL) | 4.5 | 4.8 | 4.8 |
| `list_members` (SQL) | 0.2 | 0.3 | 0.3 |
| `lists` (SQL) | 0.0 | 0.0 | 0.0 |
| kept AniList details (SQL and JSON) | 4.2 | 4.5 | 4.5 |
| saved episode lists, for the card line (SQL and JSON) | 0.6 | 0.8 | 0.8 |
| downloads (SQL, and a file check each) | 0.3 | 0.4 | 0.4 |
| the whole refresh | 12.5 | 13.5 | 13.5 |

Before the follow-ups the whole refresh was 8.4 ms (`owned_shows` 1.9 ms). Library now reads 3.0
Search's query, which also finds where you are in each show and its first list. That query took
8.6 ms at first: a subquery per show looked for its first list, scanning every list item each time
(4.8 ms of it, profiled). It now finds them all in one pass, with the same rows (checked field by
field on these 500 shows): 4.5 ms.

### Scrolling

`bench_library.py scroll --shows 500`: All (500 shows, 16,496 px) moved down and back twice at
1,500 px a second, once a screen refresh. The screen reported 60 Hz this time (16.7 ms a frame):
2,990 frames, median 16.1 ms apart, p99 25.3, max 83.1; 36 frames (1.2 %) over 25 ms. Each frame's
own work 0.4 ms (p99 1.9). PR #27's run was on a 120 Hz screen (108 fps, 12 % of frames over
12.5 ms), so the two aren't compared.

### Idle CPU

`bench_library.py idle --shows 500 --seconds 10`, Library open and still (after the review round;
the first run had 0.0 to 0.1 % too).

| Case | CPU % | Library frames |
| --- | --- | --- |
| All | 0.0 | 0 |
| a list | 0.0 | 0 |
| a genre filter on | 0.0 | 0 |
| a tag and downloads on | 0.1 | 0 |
| the Filter panel open | 0.0 | 0 |

### Idle CPU while a download makes progress

`bench_library.py download-idle --shows 500 --seconds 10`: Library open and still while a fake
download reports progress (20 times a second to the download manager, which tells the window at
most 4 times a second, as for a real one; it told it 35 to 39 times in each 10 s). Before the
review round (`80bb1f7`) and after (`d260cff`), taking turns, 5 runs each; median CPU % and range.

| Case | Before | After | Library read your shows (before → after) |
| --- | --- | --- | --- |
| "Downloaded on this Mac" off | 0.4 (0.3 to 0.5) | 0.4 (0.3 to 0.5) | 0 → 0 |
| "Downloaded on this Mac" on | 10.0 (9.8 to 10.3) | 1.1 (1.0 to 1.1) | 35 to 37 → 0 |

Before, every progress report with the box ticked read all 500 shows again and redid the page
(10 % of a core for the whole download). Now Library redoes itself only when the set of shows with
an episode on this Mac changes. What's left over "off" is that check: it reads the downloads and
looks for each one's file (50 here) on every report; a profile of the ticked run had nothing else
from AniGUI's Python (0.23 ms a report measured offscreen; the rest of the 0.7 points isn't
accounted for). No frame was drawn in either.

### Launch

Library is made the first time it opens; a New look launch loads none of `ui/library_view.py`,
`ui/search_view.py`, `ui/stats_view.py` or `ui/history_view.py` (checked in a launched window's
`sys.modules`), and `tests/test_lazy_pages.py` checks that no page but Home is made.
`bench_home.py launch --runs 5`, `origin/v3` and this branch taking turns twice, New look's Home
first frame (ms): `origin/v3` 722 (708 to 755) and 705 (701 to 721); this branch 704 (689 to 710)
and 705 (699 to 722). Today's Home: 599 and 592 against 592 and 598. No measurable difference.
