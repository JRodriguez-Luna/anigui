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

Also done in the run: two genres clicked one after the other before AniList answered the first;
only the shows for both were shown. A card opened the 3.0 show page, Esc went back to Browse, ⌘[
went back to Home, and from Home's See all again, Esc went back to Home. The top bar underlines
Home all along (Browse.png). `v stop`: AniGUI quit normally, 0 errors in its log, the developer's
own AniGUI data unchanged.

Not pictured: AniList unreachable. The fixture can't make it fail;
`tests/test_browse_view.py` checks that the page then says "Couldn't load shows from AniList. Check
your connection, then try again." with "Try again", and that Try again asks again.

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

`bench_browse.py switch --runs 10`, 5 times (each a new process). Each run has 9 timed passes after
an untimed one. Each frame was checked to draw what it should: the 16 placeholders and no card after
a choice, and the 45 shown cards and no placeholder after an answer. None was wrong, and none was
missing. AniList was asked 71 times in each run (once for the first See all, then once for each
choice and each See all again), so no frame came from a cache. The table gives the median of the 5
runs' medians, and the range of their p95 and max.

| From … to Browse painted (ms) | Handled | Painted median | p95 | Max | Count |
| --- | --- | --- | --- | --- | --- |
| a choice → the placeholders (genre, season, year, format, sort) | 3.7 | 8.9 | 10.6–11.1 | 11.7 | 5 × 45 |
| AniList's answer → the grid | 7.1 | 9.5 | 11.8–12.6 | 13.3 | 5 × 45 |
| See all from Home, the page already made | 16.6 | 27.2 | 32.7–33.8 | 33.8 | 5 × 18 |

All 540 were painted within 100 ms. The first See all makes the page: 127 ms to its first frame
painted (123 to 129 ms over 6 runs). The fade from Home (320 ms) is still going then; it's not counted.

What bounds them:
- A choice: handled in 3.8 ms, rendered at 8.4 ms, painted at 9.1 ms (a sixth run that also reports
  when Qt Quick rendered). The wait between handling and rendering matches the Qt Quick view's
  update timer, which collects changes for 5 ms before it draws. An answer takes longer than that
  to handle, and its frame is rendered 1.5 ms after handling ends.
- An answer: in a page on its own (25 answers of 50 shows), handling took 3.6 ms. Of that, 3.3 ms was
  the grid making the cards on screen as their rows go in, and 0.13 ms was `browse_view()`, which
  checks the 50 shows for 18+. In the whole window, handling takes 7 ms. The extra hasn't been
  broken down.
- See all again: about 17 ms goes to handling it, mostly the fade's snapshot of the page you're
  leaving (`motion.crossfade`). That snapshot also renders Browse, which is why "rendered" (17.3 ms)
  comes before "handled" ends (18.2 ms).

### Idle

`bench_browse.py idle --seconds 10`, twice, with Browse open and still, its 45 cards drawn and their
pictures in:

| Case | CPU % | Browse frames |
| --- | --- | --- |
| Trending | 0.0, 0.1 | 0, 0 |
| This season | 0.1, 0.0 | 0, 0 |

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
