# AniGUI 3.0 — Software Design

Nov 27, 2026 · the developer

3.0 rebuilds the interface on Qt Quick (GPU scene graph) and makes everything local-first: Home paints from disk in under a second, and an episode starts in about 1.5 s when its link is warm, by resolving streams in-process instead of spawning ani-cli each time.

## Targets

Every number below is measured on an M-series MacBook in CI-style timing tests and shown in a hidden Diagnostics panel; a release that misses one doesn't ship.

| Moment | 3.0 budget | How it's met |
| --- | --- | --- |
| Cold launch → Home painted | ≤ 800 ms | Shell + last Home snapshot from disk; network after first paint |
| Warm launch (app in Dock) | ≤ 300 ms | Same, minus Python import cost (lazy imports) |
| Click Play → first frame, link warm | ≤ 1.5 s | Pre-resolved link + mpv already initialised |
| Click Play → first frame, cold | ≤ 3.5 s | In-process resolver, parallel requests, keep-alive |
| Next episode → first frame | ≤ 1.0 s | Resolved and buffered during the credits |
| Scroll and page transitions | 120 fps on ProMotion, never < 60 | Qt Quick scene graph, virtualised lists |
| Cover appears after scroll stops | ≤ 150 ms (placeholder at 0 ms) | Colour placeholder → sized thumbnail → full |
| CPU while idle on Home | \~0% | No timers or animations without a visible change |
| CPU while playing 1080p in-app | No more than IINA on the same Mac (Sharper picture off) | Zero-copy VideoToolbox, controls on GPU, still when hidden; mpv's GPU timers off |
| Memory after an hour of browsing | ≤ 450 MB | Byte-budgeted image caches, textures freed off-screen |

## Why 2.x feels slow

The slowness comes from four structural choices, not from any one bug, so 3.0 changes the structure rather than tuning 2.x further.

| Area | What 2.x does today | What you feel |
| --- | --- | --- |
| Starting an episode | Spawns ani-cli (a bash script) per play, which re-searches the show by title, re-lists episodes, then fetches sources and provider links one after another through curl; 60 s timeout | A pause of several seconds after every Play, longer on a slow provider |
| Drawing the UI | 17 hand-painted QWidget classes, \~250 QPainter paint sites; the player alone is 1,800 lines. Every animation repaints on the CPU | Hover fades and page changes that hitch, CPU spikes while the cursor moves over video |
| Launch | Every page and feature is imported up front (`ui.main_window` pulls in the whole app) | A blank window before Home appears |
| Catalog data | AniList answers are cached, but an expired entry returns nothing, so Home waits on the network | Empty rows on launch after a day away |
| Covers | Full-size posters downloaded and decoded, then cropped per card | Covers popping in late while scrolling |

What 2.x got right and 3.0 keeps: the SQLite store and its data, libmpv embedding with zero-copy decode, AniSkip, signed updates, and the test suite's behaviours (rewritten against the new UI).

## Architecture

&#91;embedded content: 3.0 architecture · 5 layers\]

Each layer only talks to the one below it; the Streams service is the new piece that makes Play fast, and ani-cli drops to a fallback.

## Key decisions

The biggest call is the UI engine: Qt Quick keeps the Python core and the 2.x data while moving all drawing to the GPU.

| Decision | 3.0 choice | Why | Trade-off |
| --- | --- | --- | --- |
| UI engine | Qt Quick (QML) on PySide6 6.12; Python only for view models | GPU scene graph: animations and scrolling never touch Python; virtualised ListView/GridView; one design-token file | The UI layer is rewritten; QML is a new language in the repo |
| UI engine, rejected | SwiftUI native app | Most native feel on macOS | Rewrites the core too, loses the Python tests, harder to port to Windows/Linux later |
| Stream resolving | In-process resolver (allanime provider logic in Python) over one HTTP/2 keep-alive client | No bash/curl process per play; requests run in parallel; the show id is already known, so no search | We own provider breakage; ani-cli stays as an automatic fallback and a nightly CI canary compares the two |
| Work off the UI thread | One asyncio loop on a service thread; view models receive results by signal | The render thread only draws; cancellation is built in (leave a page, its requests stop) | Async code in core; the 2.x QThreadPool jobs are retired |
| Catalog data | Local-first repository: answer from SQLite immediately, refresh in the background, update in place | Home is never empty, and works offline | Rows can be a few hours stale until the refresh lands (shown nowhere; it just updates) |
| Covers | Ask AniList for the size the card shows; store at display size; AniList's cover colour as the placeholder | Less to download and decode; no grey boxes | Two cached sizes per show (card and hero) |
| Player | Keep libmpv + VideoToolbox zero-copy, rendered into a QQuickFramebufferObject | Proven in 2.0.1; controls become GPU layers over the video | mpv render glue is redone for Qt Quick |
| Code layout | Feature modules (home, show, player, library, search, settings), each with its view model, QML and tests | Each screen loads on first visit; easier to change one without touching others | A one-time reshuffle of files |

**Stack: decided, stay on PySide6 + Qt Quick.** Swift would launch faster (about 0.3 s vs 1 s) and use less memory and disk, but Play start, scrolling and playback CPU come out the same, and a rewrite would drop the working core and tests. Tauri + React was also weighed and set aside: embedding mpv in a web view is awkward and would cost player quality.

## Play pipeline

&#91;embedded content: Click to first frame · 2.x vs 3.0\]

3.0 already knows the show's id, so it never searches by title, and it runs the remaining requests in parallel on one connection; most Plays hit a link that was warmed before the click.

## Data and caching

Every screen reads from disk first and treats the network as an update, never as a wait.

| Data | Kept where | Fresh for | When stale |
| --- | --- | --- | --- |
| Trending, This season, Because you watched | SQLite `cache`, plus a Home snapshot written on quit | 6–12 h | Shown at once, refreshed in the background, rows update in place |
| Show details, related, streaming sites | SQLite `cache` | 24 h – 3 days | Same |
| Airing times, schedule | SQLite `cache` | 30 min | Same; the countdown keeps ticking locally |
| Episode list per show | SQLite, new `episodes` table | 1 h for airing shows, 7 days for finished | Same; a new episode slides into the grid |
| Stream links | Memory only, keyed by show, episode, dub/sub | Until the provider's expiry, max 2 h | Re-resolved on Play; never written to disk |
| Covers | Disk at card size (WebP) and hero size; memory as GPU textures | 30 days | Re-downloaded quietly |
| Your progress, library, lists, stats | SQLite, unchanged from 2.x | Always current | — |

**Pre-resolving.** 3.0 resolves a link before you ask for it in three places: the episode under the cursor for 300 ms on a show page, the Continue Watching card under the cursor on Home, and the next episode once the current one passes 80%. Each pre-resolve is one cheap request batch, cancelled if you move away, and limited to two at a time.

**Image pipeline.**

1. The card paints its AniList cover colour at once (0 ms).
2. The card-size image loads from disk, or from AniList's medium cover, decoded off-thread straight to a texture.
3. The hero-size image loads only for the hero and the show header.
4. Textures off-screen for 30 s are freed; the disk copy stays.

**Store migration.** 3.0 opens the 2.x database as is, adds the `episodes` table, and takes the usual backup before migrating, so going back to 2.x keeps working.

## UI system

One token file and twelve components build every screen, so the app looks and moves the same everywhere and a restyle is one file.

**Tokens** (`Theme.qml`): colours (dark surfaces, AniGUI orange accent, holiday accents as a swap of five tokens), type scale (12 / 13 / 15 / 20 / 28 / 40), spacing on a 4 px grid, radii (6 / 10 / 16), elevation, and motion durations.

**Components:** PosterCard, WideCard (continue watching), Row (horizontal virtualised list), Grid, Hero, EpisodeTile, Pill, GlassBar, Sheet (side drawer), Toast, Dialog, Skeleton.

**Motion rules.**

- Durations 120 ms (hover), 200 ms (state), 320 ms (page); one easing curve for everything.
- Animate only opacity, position and scale (GPU-cheap); never layout or blur radius.
- Pages slide 24 px and fade; covers fade in over 120 ms.
- Nothing animates when nothing changes: no idle timers on any screen.
- Reduce Motion in macOS settings turns slides into plain fades.

**Player controls** (concepts A + B from 2.1): no dark full-frame veil; a soft gradient only behind the bottom 30% fades in, and controls sit on frosted-glass pills. The bar and timestamps stay readable on bright scenes; everything fades out after 2.5 s still.

**Screens** (drawn in [AniGUI 3.0 Wireframes](https://claude.ai/artifact/S5dcvtj98nVjrAF9TmsE7k)):

1. Home: hero, Continue Watching, Trending, This Season, Because you watched.
2. Show: header with cover colour wash, Play/Resume, episode grid with progress, details.
3. Player: video, glass controls, episode sheet, Skip intro, AirPlay.
4. Search: instant local results while typing, AniList results as they arrive.
5. Library: lists, filters, sort.
6. Calendar and Stats, carried over from 2.x on the new components.
7. Settings: one sheet, grouped (Playback, Library, Privacy, About).

## Rollout

3.0 is built on a `v3` branch while 2.x keeps getting fixes; nothing reaches `main` until every target above is met.

1. **Foundations** — service thread + asyncio, HTTP/2 client, repository with stale-while-revalidate, Diagnostics panel with the timings. Gate: Home data served from disk in ≤ 50 ms in tests.
2. **Resolver** — in-process resolver, link cache, pre-resolve, ani-cli fallback, nightly canary in CI. Gate: cold resolve ≤ 2.5 s median over 20 shows; fallback works when the resolver is forced to fail.
3. **Shell and Home** — QML window, tokens, components, Home and Show screens with the image pipeline. Gate: cold launch ≤ 800 ms; 120 fps scroll trace.
4. **Player** — mpv in Qt Quick, glass controls, Skip intro, auto-next, media keys. (TV mode is paused; it waits on its own branch and returns after 3.0.) Gate: Play → first frame ≤ 1.5 s warm; CPU during playback no more than IINA's (Dec 2026: 12.4 % vs IINA 13 %; 8 % was out of reach, since bare video alone takes 9.6 %).
5. **Everything else** — Search, Library, Calendar, Stats, Wrapped, Settings, Privacy, downloads, tour. Gate: the 2.x test behaviours pass against 3.0.
6. **Beta** — a test build for you to live with for a week, then the "go". Gate: no regressions you notice; signed release as usual.

## Risks and open questions

- **Provider changes.** Owning the resolver means a provider change breaks Play until it is fixed; the ani-cli fallback and the nightly canary keep that to a slower start, not a failure.
- **QML learning curve.** New language in the repo; mitigated by keeping all logic in Python view models and QML purely visual.
- **mpv inside Qt Quick.** The render glue is the riskiest piece of phase 4; a spike comes first, before any player UI.
- **Size of the rewrite.** Roughly the whole `ui/` folder (\~17,000 lines) is replaced; `core/` mostly stays.
- **Open:** keep the sidebar, or move to a top bar with a floating search? The wireframe shows the sidebar; say if you want the other.
- **Open:** should 3.0 drop the external-player options (IINA, mpv window) to simplify, or keep them?
