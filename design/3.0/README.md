# AniGUI 3.0 design

The owner's design for the 3.0 interface, copied from his design artifacts so every session
(and pstack) builds from the same picture. The artifacts stay the source: if a wireframe
changes there, this copy is refreshed.

- `DESIGN.md`: the software design (targets, architecture, UI system, rollout). Its two
  diagrams didn't survive the export and show as "[embedded content]".
- `screens/*.png`: each screen at 1280×800, rendered at 2x. Look at these before building.
- `screens/*.html`: the same screens as pages that open in any browser, for exact sizes,
  colours and spacing (read the inline styles).
- `screens/convert.py`: turns the canvas files back into these pages if the wireframes change.

## Building a screen (for every agent)

1. Read this README, then only the screen files the task names. Leave the other screens alone.
2. The `.html` file is the source of truth: copy sizes, colours, spacing and text from its inline
   styles; never estimate them from the PNG. Use the `Theme.qml` token that holds each value, and
   add a token when none does.
3. If the screen has a spec below, every line of it must hold. Where the spec and the picture
   disagree, the spec wins; say so in the PR.
4. Put a screenshot of your result, at 1280×800, in the PR, next to the screen's PNG, so the
   developer can compare them.

| Screen | File | What it covers |
| --- | --- | --- |
| Home | `Main` | Top bar, featured hero, Continue Watching, Trending |
| Home at Christmas | `Main-Christmas` | The same Home with a holiday package on: lights, snow, red accent, the countdown button |
| Show | `Show` | Header tinted with the cover colour, Resume, Sub/Dub, episode grid with progress |
| Player | `Player` | Full picture, never dimmed; gradient only behind the controls; glass controls; Skip intro |
| Search | `Search` | Library results instantly, AniList results as they arrive |
| Library | `Library` | List tabs, sort, filter, poster grid with progress |
| Loading | `Loading` | How a poster card and the Play button behave moment by moment, and what 3.0 never shows |
| Library, follow-ups | `Library-More` | Dec 14: the "+" chip for a new list; Filter with Your tags and "Downloaded on this Mac"; cards say the episode Play starts |
| Stats · History | `Stats-History` | Dec 14: Stats gets a History view, today's Timeline and Moments side by side |
| Browse, from See all | `Browse` | Dec 15: Browse as Trending's See all leaves it: the same page as the tab, with Sort: Trending picked |
| Browse tab | `Browse-Tab` | Dec 15: Browse as its own top-bar tab, opened plain: genre chips (with More), season, year, format and sort, from AniList. Spec below |

## Reading the wireframes

- They are wireframes: layout, sizes, hierarchy, colour and states. Text in brackets
  (`[Year]`, `[Genre]`) and "Show title" / "Episode title" are placeholders for real data.
- Boxes labelled COVER, STILL, KEY ART or VIDEO are where images go; their dashed borders mark
  the placeholder, not a border to draw.
- Small caps notes in a corner ("TINTED WITH THE COVER'S COLOUR", "KEY ART · HERO SIZE") are
  notes to the builder, not UI.
- The Loading screen is a spec, not a screen: it sets the timing rules every screen follows.

## Tokens seen in the wireframes

| Use | Value |
| --- | --- |
| Background | `#08090B` (player), `#0E0F13`, `#121318` |
| Surfaces | `#1A1C22`, `#1C1E25`, `#1F2128`, `#24262E` |
| Lines and placeholders | `#2A2C34`, `#3A3D47` |
| Text: primary, secondary, muted | `#EDEEF1`, `#A3A6B0`, `#8A8E9A` |
| Accent (AniGUI orange) and text on it | `#FF7A3D`, `#1A0E07` |
| Font | Inter (system font when missing) |

`DESIGN.md` → "UI system" has the type scale, spacing, radii and motion rules; the 3.0
`Theme.qml` should hold all of these in one place, and holiday colours swap the accent tokens.

## Navigation: a top bar (decided Dec 2026)

The developer chose a top bar over the sidebar. Every screen except the Player has it:
- the logo, then the tabs Home · Library · Calendar · Stats (the open one underlined in the accent)
- a floating search box at the right (⌘K); on the Search screen that box is the search field
- a gear button for Settings; the version line (AniGUI and ani-cli versions) moves to Settings › About
- lists (Saved and the developer's own) are chips at the top of Library
- a holiday button (like "27 days to Christmas") sits left of search, only while a holiday is on

## Holidays are packages, not drawing code

A holiday is a folder of assets: pictures (lights, garland, edges), its accent colours (a swap of
the accent tokens in Theme.qml) and its effects (snow with Qt Quick particles, twinkle as an
opacity fade). Nothing is painted by app code. Effects pause while the window is in the
background or a video plays, and with Reduce motion on the decorations stay still. Pictures are
drawn for AniGUI or come from asset packs whose licence allows use in an app.

## Changed since the wireframes

- Player (Nov 28, 2026): the developer removed the episode-list button and picture in picture (the
  floating window). The bottom-right group is subtitles and full screen only. `Player.png` still
  shows the old buttons.
- Player (Dec 13, 2026): the developer removed the mini-player. Leaving a show pauses the
  episode; coming back shows it in its place, paused. Close player is in the menu.

## Decided

- Top bar, not the sidebar (above).
- The external-player options (IINA, the mpv window) stay in 3.0, as a choice in Settings.
- Sub/Dub is chosen on the show page, not in the player.

## Specs

### Browse (`Browse-Tab`, `Browse`; Dec 15)

Browse is one page with one title. Two ways open it, and the only difference is which choices
start picked.

- The top bar reads Home · Browse · Library · Calendar · Stats, with Browse between Home and
  Library. The Browse tab is underlined whenever the page is open, however it was opened.
- The Browse tab exists only while New look is on. With New look off, the top bar is unchanged.
- The title is always "Browse". There is no "← Home" link and no per-row title ("Trending",
  "This season"); Esc and ⌘[ go back, as they do now.
- Opened from the tab: Any genre, Any season, Year: Any, Format: Any, Sort: Most popular.
  Clicking the tab while on Browse goes back to this, at the top.
- Opened from Home's Trending See all: the same, with Sort: Trending picked (`Browse.png`).
- Opened from Home's This season See all: the current season and year picked, Sort: Most popular.
- The rest of the page (chips with More, season switch, pickers, grid, messages) is as built.
