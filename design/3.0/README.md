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

| Screen | File | What it covers |
| --- | --- | --- |
| Home | `Main` | Sidebar, featured hero, Continue Watching, Trending |
| Show | `Show` | Header tinted with the cover colour, Resume, Sub/Dub, episode grid with progress |
| Player | `Player` | Full picture, never dimmed; gradient only behind the controls; glass controls; Skip intro |
| Search | `Search` | Library results instantly, AniList results as they arrive |
| Library | `Library` | List tabs, sort, filter, poster grid with progress |
| Loading | `Loading` | How a poster card and the Play button behave moment by moment, and what 3.0 never shows |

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

## Changed since the wireframes

- Player (Nov 28, 2026): the owner removed the episode-list button and picture in picture (the
  floating window). The bottom-right group is subtitles and full screen only; the mini-player
  has expand and close. `Player.png` still shows the old buttons.

## Still open (ask the owner)

- Keep the sidebar (as drawn), or a top bar with floating search?
- Keep the external-player options (IINA, mpv window) in 3.0, or only the built-in player?
