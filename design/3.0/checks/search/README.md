# Search (3.0) checked against the wireframe

The pictures here are the 3.0 Search in the running app, next to `design/3.0/screens/Search.png`.
All are 1280 × 800 at 2x, made with the verify-anigui skill on its fixture data (invented shows,
generated pictures, no network):

	v start --pref new_look=true --pref holiday_theme=off

| Picture | What it shows |
| --- | --- |
| `Search-empty.png` | ⌘F, nothing typed yet |
| `Search-typing.png` | "er" typed: your shows in at once, AniList's places held while it answers |
| `Search-finished.png` | the same search once AniList answered |
| `Search-keyboard.png` | ↓ ↓ → : the accent ring on the second AniList result (Return opens it) |
| `Search-hidden-note.png` | "et": AniList found 2 shows not yours, one of them 18+, so its section says "1 result hidden by your 18+ setting · Show them" |
| `Search-your-shows.png` | "a": two shows whose last episode is finished say "Up next · Episode N"; the 18+ show you saved has its badge |

For the last two, the run went: "et" typed, then "Show them" (Hide 18+ shows turned off); Pocket
Dungeon Diaries saved from its show page; Tea House on Cloud Street and Tidecaller opened, so their
episode lists were saved, as any visit to a show page saves them.

## Differences from the wireframe

- The section titles are "In your library" and "From AniList". The wireframe adds "· instant" and
  "· arriving", read here as notes to the builder. When AniList is down and the results come from
  hianime or Miruro, the second title says "From hianime" or "From Miruro".
- The fixture has 4 shows of yours. "er" matches 2 of them and 2 more on AniList, so each section
  has fewer cards than the wireframe's 3 and 5.
- The wireframe shows 5 results and 2 places still waiting at the same time. AniList answers a
  search in one reply, so Search shows 8 waiting places (one row), then every result at once. Each
  cover then shows its AniList colour and fades in, as Loading.html says.
- A section with nothing in it isn't shown. With no match among your shows, AniList's section
  starts at the top.
- Paper Crane Requiem's cover is a plain placeholder. In the fixture it has neither a poster nor
  saved AniList details, so there's no picture and no cover colour. Home's Saved row shows it the
  same way.
- With nothing typed, one line says what Search finds. The wireframe has no empty state.
- The box says "Search shows" until you type, as it does on every page of the top bar.
- The card the arrow keys are on gets an accent ring. The wireframe has no selected state.
- AniList's results get the messages today's Search has: no results, every result hidden by the
  18+ setting, and couldn't search (with "Check the connection" when it's the VPN).
- When some of AniList's results are 18+ and Hide 18+ shows is on, a line under "From AniList" says
  how many, with "Show them", as today's Search does. "Show them" turns Hide 18+ shows off. When
  every result is hidden, the line shows above the message that says so. The wireframe has neither.
- A show whose last episode you finished, with more after it, says "Up next · Episode 13". The next
  episode is the one Continue Watching would play. It needs the show's episode list, which is saved
  when its show page opens; until then the card says "Watching · Episode 12".
- Your 18+ shows have the 18+ badge in the corner of their small cover, as on poster cards. The
  wireframe has no 18+ show of yours.
- A show of yours not linked to AniList yet isn't listed again in AniList's section when one of
  AniList's titles (English, romaji or Japanese) is exactly one of its titles, case, accents and
  punctuation aside. Only whole titles count, so a season 2 never hides behind its season 1. A
  linked show is matched only by its AniList id, so a remake with the same name stays listed.
- The fixture's pictures have the show's name printed on them. Real covers don't.

## Measurements

Run on the developer's Mac, a 120 Hz screen, with the window in front, on 13 December 2026. The tool
is `tools/bench_search.py`. It uses 500 generated shows of yours in a new temporary folder.

### After the follow-ups (14 December 2026)

The bench's shows changed: the 100 watched ones now have their episode lists saved (so their line is
worked out with "Up next"), and one show in 7 is 18+ (so its card has the badge). The same bench
ran on `origin/v3` and on this branch, taking turns, 8 runs of `v3` and 4 of the branch with the
final code (the badge made only on 18+ cards):

| Search painted into the window (ms) | Median of each run | p95 of each run |
| --- | --- | --- |
| `v3` | 8.4, 8.9, 8.8, 8.9, 8.4, 8.9, 9.0, 8.8 | 12.6, 10.6, 11.0, 11.7, 12.3, 11.0, 10.0, 14.1 |
| this branch | 8.7, 8.8, 9.2, 8.7 | 13.5, 10.5, 10.5, 11.0 |

No difference shows: the branch's medians are inside `v3`'s spread from one run to the next. A first
version made the badge (a rectangle and a text) on every library card, hidden when not 18+: 8.7,
8.8, 9.3 and 9.0 ms. It now makes it only on an 18+ card. One run of that first version showed the
wrong text in the box for every key and timed nothing, as the keys never reached the box; the
other 8 runs of the branch and all 8 of `v3`'s were clean.

Reading your shows into Search's index: 11.2 to 11.7 ms for 500 shows, against 9.8 to 10.4 on `v3`.
It is now 3 SQL statements, the third reading the episode lists of the shows whose last episode is
finished (100 here): 0.9 ms. Search now reads it each time it comes into view (as Home does), so an episode list a
show page just saved is used; it still never happens per key.

### PR #25 (13 December 2026)

#### Typing

`bench_search.py typing --shows 500`: 5 words typed one key every 150 ms, 4 timed passes. 48 keys
changed what Search shows; 115 didn't (no frame needed). Every frame was checked to show the right
cards, and no key was sent to the network.

| From the key to (ms) | Median | p95 | Max |
| --- | --- | --- | --- |
| models updated | 4.8 | 7.0 | 7.4 |
| Search's frame starts | 7.9 | 9.5 | 9.5 |
| Search painted into the window | 8.8 | 10.8 | 10.9 |

All 48 were painted within one 60 Hz frame (16.7 ms). 20 of 48 were painted within one 120 Hz frame
(8.3 ms).

What limits it: everything runs one after the other on the UI thread. Most of the key's 4.8 ms is
Qt Quick making the library cards that come into the section. Matching 500 shows takes 0.55 ms.
Then QQuickWidget waits a few ms before it starts a frame. Search's frame renders and paints in
about 1 ms.

Reading your shows into Search's index takes 10.2 ms (p95 13.4) for 500 shows: 2 SQL statements and
2.2 ms of Python. It happens when Search opens and when your shows change, never per key.

#### Idle CPU on Search

`bench_search.py idle --seconds 10`, Search open on "lantern" with results.

| Case | CPU % | Search frames | Top bar frames |
| --- | --- | --- | --- |
| Cursor in the box | 0.5 | 0 | 19 |
| Cursor out of the box | 0.1 | 0 | 0 |

The top bar's frames are its text cursor blinking, which was there before Search.

#### Launch

Search is made the first time it opens: `tests/test_lazy_pages.py` checks it isn't made at launch.
`bench_home.py launch --runs 3`, origin/v3 and this branch taking turns, 6 runs each, New look on,
Home's first paint (ms): v3 664 to 698 (median 682), this branch 673 to 711 (median 692). The
ranges overlap; a rank-sum test finds no difference (U = 11.5, n = 6).
