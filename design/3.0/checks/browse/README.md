# Browse (3.0) checked against the wireframe

The pictures here are the 3.0 Browse in the running app, next to `design/3.0/screens/Browse.png`.
All are 1280 × 800 at 2x, made with the verify-anigui skill on its fixture data (invented shows,
generated pictures, no network). The fixture's AniList answers each new set of choices 2 seconds
late, so the placeholders can be seen:

	v start --pref new_look=true --env ANIGUI_FAKE_BROWSE_DELAY=2

| Picture | What it shows |
| --- | --- |
| `Browse-loading.png` | Home's See all on Trending, before AniList answers: 16 placeholders in the cards' places |
| `Browse-trending.png` | Trending once AniList answered: 11 shows, sorted by trending. The fixture's 18+ show is hidden, and the title row says "1 result hidden by your 18+ setting · Show them" |
| `Browse-this-season.png` | See all on Home's "Winter 2027" row: This season, Winter and Year: 2027 chosen, sorted by most popular, the 18+ show hidden |
| `Browse-18-shown.png` | This season after "Show them": Hide 18+ shows is off, and the show is there with its 18+ mark |
| `Browse-genre-format.png` | Trending with Action and Format › TV chosen: 2 shows |
| `Browse-format-menu.png` | the Format menu (a native menu, as Library's Sort and Filter) |
| `Browse-Tab.png` | the Browse tab opened plain: title "Browse", Sort: Most popular, no ‹ Home link |
| `Browse-Tab-trending.png` | Trending's See all: title "Trending", Sort: Trending, ‹ Home link shows |

Also done in the run: two genres clicked one after the other before AniList answered the first;
only the shows for both were shown. A card opened the 3.0 show page, Esc went back to Browse, ⌘[
went back to Home, and from Home's See all again, Esc went back to Home. The first run's `v stop`:
AniGUI quit normally, 0 errors in its log, the developer's own AniGUI data unchanged.

Browse as a top-bar tab (Dec 15, `design/3.0/screens/Browse-Tab.png` and its spec): the top bar is
Home · Browse · Library · Calendar · Stats, and the Browse tab is underlined both when opened from
the tab and from a Home row's See all, as the spec says. `Browse.html` and `Browse.png` still show
the old top bar without Browse and Home underlined; the spec wins. The two pictures above were
taken on the same fixture run, at 1280 × 800 and 2x, with New look on.

Not pictured: AniList unreachable or busy. The fixture can't make it fail;
`tests/test_browse_view.py` checks that the page then says "Couldn't load shows from AniList. Check
your connection, then try again." with "Try again", and that Try again asks again. When AniList
rate-limits AniGUI, it says "AniList is busy right now. Try again in a minute." instead.

## Differences from the wireframe

- Genres are the wireframe's ten chips. Today's Search filter has AniList's other eight too (Ecchi,
  Horror, Mahou Shoujo, Mecha, Music, Psychological, Supernatural, Thriller); Browse doesn't offer
  them. A question in the PR.
- Several genres can be chosen at once (AniList's shows with all of them, as today's Search Genre
  menu). "Any genre" clears them.
- The season switch works without a year: Winter alone is every Winter (AniList answers that;
  checked against AniList itself). Today's Search filter greys Season out until a year is picked.
- The title row's right side shows the 18+ note before "From AniList" when shows are hidden. The
  wireframe has no note; 3.0 Search puts the same note over its results. Here it's on the title
  row, so the grid doesn't move down when AniList answers.
- The placeholders are 3.0 Search's: a dark poster and two bars, 16 of them (Browse.png's two rows).
  The wireframe's "COVER" boxes are its own placeholders for pictures.
- Year, Format and Sort open native menus; the wireframe shows only the buttons. Year lists next
  year back to 1970, as today's Search filter. Sort has Most popular, Top rated, Trending and Newest
  (Search's sorts without "Best match", which needs typed words).
- This season starts on Winter, Year 2027 and Sort: Most popular, the order Home's row has.
- Chips, seasons, pickers and ‹ Home have hover states, as Library's; the wireframe has none.
- The chips come out a little narrower than in the wireframe's browser rendering (Qt draws Inter a
  touch tighter): "Sports" ends about 33 px sooner. Sizes, padding and gaps are the wireframe's.
- Nothing found says "No shows match these choices. Try fewer of them."
- The title, chips, pickers and grid scroll together, as Library's. The wireframe doesn't scroll.
- At most 50 shows, what today's Search filters get from AniList. There's no "load more".
- The fixture's pictures have the show's name printed on them, and the fixture's shows say 2026
  under This season (Winter 2027). Real covers and AniList's answer don't.

## Measurements

Run on the developer's Mac, a 120 Hz screen, with the window in front, on 14 December 2026 (load
average 2 to 4 on 14 cores; a shared lock kept the other PR's suites and benches from running at the
same time). The tool is `tools/bench_browse.py`. It uses the fixtures in a new
temporary folder, the whole window at 1280 × 800 with New look on, and an AniList that answers each
set of choices with 50 shows (what `AniListClient.browse` asks for), 5 of them 18+ and hidden.
It answers only when the tool says, so a choice and its answer are timed apart.

### A choice, AniList's answer, opening Browse

A choice brings the placeholders at once, but Browse waits 300 ms (`CHOICE_WAIT_MS`) for another
choice before it asks AniList, so quick clicks send one request. "AniList's answer → the grid" starts
when the answer reaches the page, so it doesn't include that wait. The last two rows show what the
wait adds, from the click.

`bench_browse.py switch --runs 10`, 6 times at 120 Hz, each a new process. Three of them went
through a wrapper that only sets the wait, to the same 300 ms. Two more runs reported a 60 Hz screen
and are left out of the table; their medians were within 0.3 ms of these, except See all (16 ms). Each run has 9 timed passes after an untimed one. Each frame was
checked to draw what it should: the 16 placeholders and no card after a choice, and the 45 shown
cards and no placeholder after an answer. None was wrong, and none was missing. AniList was asked 71
times in each run (once for the first See all, then once for each choice and each See all again), so
no frame came from a cache. The table gives the median of the 6 runs' medians, and the range of their
p95 and max.

| From … to Browse painted (ms) | Handled | Painted median | p95 | Max | Count |
| --- | --- | --- | --- | --- | --- |
| a choice → the placeholders (genre, season, year, format, sort) | 3.7 | 9.4 | 10.7–11.3 | 12.6 | 6 × 45 |
| AniList's answer → the grid | 13.4 | 16.2 | 17.9–18.7 | 20.5 | 6 × 45 |
| See all from Home, the page already made | 18.2 | 29.2 | 32.4–34.8 | 34.8 | 6 × 18 |
| a choice → AniList asked (the wait included) | – | 317.6 | 320.1–320.6 | 321.5 | 6 × 45 |
| a choice → its shows painted, AniList answering at once | – | 330.6 | 337.8–339.1 | 341.8 | 6 × 45 |

All 648 frames in the first three rows were painted within 100 ms. The first See all makes the page:
129 ms to its first frame painted (125 to 131 ms over the 6 runs). The fade from Home (320 ms) is
still going then; it's not counted.

What the wait adds: 317.6 ms from a click to AniList being asked, 300 of them the wait itself. The
timer fires 317.2 ms after the click (median of 30, a run that timed each step), and AniList is
asked 0.2 ms after that. Qt's default timer may fire up to 5 % late: in a bare Qt program, a 300 ms
timer fired at 300.1 ms (median of 20, max 317); in the window it's 17 ms late. A click to its shows
painted is 330.6 ms when AniList answers at once. With the real AniList, its answer time comes on
top.

What bounds them:
- A choice: handled in 3.7 ms, rendered at 8.3 ms, painted at 9.4 ms (medians of the 6 runs). The
  wait between handling and rendering matches the Qt Quick view's update timer, which collects
  changes for 5 ms before it draws.
- An answer: 16.2 ms now, 9.5 ms before the wait. The code that handles it is the same. Run with a
  1 ms wait in place of 300 ms (3 runs each, taking turns), the same code paints an answer in 9.5 ms
  (handled in 7.1 ms), and with 300 ms in 16.1 to 16.5 ms (handled in 12.9 to 13.8). The bench
  answered before at once after the placeholders were drawn; the page now sits idle for 300 ms
  first, and handling the same work after that idle takes about 6 ms longer. Why idle makes it
  slower (the Mac lowering the CPU's speed, cold caches) wasn't measured. AniList itself takes
  hundreds of milliseconds to answer, so in use the page is idle before every answer: 16 ms is the
  closer number.
- An answer, broken down (before the wait, in a page on its own, 25 answers of 50 shows): handling
  took 3.6 ms. Of that, 3.3 ms was the grid making the cards on screen as their rows go in, and
  0.13 ms was `browse_view()`, which checks the 50 shows for 18+.
- See all again: about 18 ms goes to handling it, mostly the fade's snapshot of the page you're
  leaving (`motion.crossfade`). That snapshot also renders Browse, which is why "rendered" comes
  before "handled" ends.

### Idle

`bench_browse.py idle --seconds 10`, twice, with Browse open and still, its 45 cards drawn and their
pictures in (run again after the wait was added):

| Case | CPU % | Browse frames |
| --- | --- | --- |
| Trending | 0.0, 0.0 | 0, 0 |
| This season | 0.2, 0.1 | 0, 0 |

### Launch is unchanged

`tools/bench_home.py launch --runs 3`, before (`v3` with PR #28) and after (this branch). The
sides took turns three times, so each look launched 9 times on each side. Browse isn't made or
imported at launch.

| Spawn → Home (ms) | Before: median (range) | After: median (range) |
| --- | --- | --- |
| 3.0 Home, first frame | 712 (696–740) | 709 (703–716) |
| 2.x Home, pictures in | 799 (788–825) | 791 (784–827) |

The two sides differ by less than the spread within each side, so there's no measurable
difference.
