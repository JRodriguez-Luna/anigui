---
name: verify-anigui
description: Check an AniGUI change in the real, running app on this Mac. Use before saying a change works, when asked to try, run, screenshot or verify AniGUI, or to reproduce a bug someone sees in it. Opens AniGUI on disposable data (never the owner's), clicks and types in it, plays episodes, takes screenshots.
---

# Verify AniGUI in the running app

Passing tests don't show that a person can do the thing. This opens the real app, does what a
person would do, and keeps proof. Use it for anything you can see or click, and for playback.

```sh
v() { python3 .claude/skills/verify-anigui/scripts/verify.py "$@"; }   # from the checkout; define it in every Bash call
v start                                              # opens AniGUI, waits until it's usable
v doctor                                             # right app, right data? exits 1 if not
v click "Starfall Academy" --in "Continue Watching"
v wait Resume
v click "Resume Episode 4"
v player                                             # is the video really moving?
v shot playing                                       # then Read the PNG
v stop                                               # always, even when something failed
```

Every action prints where the app is now (page, dialog in front, player, toast). Look at the result
(`player`, `sql`, `prefs`, a screenshot you Read), not only at a click that went through.
In your report, say what you did and what you saw.

## Fixture or live

| | `start` (fixture, the default) | `start --live` |
|---|---|---|
| Sites | none: `tests/ui_fakes.py`, network off | real AniList, Miruro, hianime |
| Starts with | 3 shows being watched, 2 saved ones, episodes 4 and 5 of "Starfall Academy" as videos | nothing watched |
| Use for | nearly everything: screens, player controls, progress, settings | finding and playing streams, real covers |

Live asks real sites: one or two episodes, not a loop. Start options, for both modes:

- `--fresh`: a first launch, with Setup and Welcome.
- `--pref KEY=VALUE`: a setting to start with (names: `DEFAULTS` in `ui/context.py`).
- `--env KEY=VALUE`: e.g. `ANIGUI_RESOLVER=ani-cli`, `ANIGUI_SOURCE=hianime`.
- `--repo PATH`: another checkout or worktree; the 3.0 player is `--repo <v3 worktree> --pref new_player=true`.
- `--sound`; `--offscreen` (no window and no video).

## Commands

| Command | Example | What it does |
|---|---|---|
| `start` | `v start --pref spoiler_shield=true` | open AniGUI on new data |
| `doctor` | `v doctor` | check it's the right app and data; changes nothing |
| `ui` | `v ui --role card`, `v ui --grep resume` | list what's on screen: kind, name, state (`--all`: also scrolled out) |
| `wait` | `v wait "3 results" --timeout 20` | until a text, button or toast is there (`--gone`: isn't) |
| `click` | `v click Tidecaller --in "Continue Watching" --right` | click by name (`--right`, `--double`) |
| `hover` | `v hover Tidecaller --in "Continue Watching"` | point at something |
| `type` | `v type moon --into "Search for a show" --clear` | type into a field, or wherever the keyboard is |
| `key` | `v key Cmd+F`, `v key Space` | press keys |
| `menu` | `v menu "Go > Stats"` | choose from the menu bar; with no name, list it |
| `scroll` | `v scroll 600` | pixels down (negative: up) |
| `resize` | `v resize 1100 800` | the main window's size |
| `shot` | `v shot settings` | a PNG of every open window |
| `player` | `v player` | ask mpv itself: file, position, paused, and whether it moved |
| `sql` | `v sql "select episode, position from progress"` | the run's database, read-only |
| `prefs` | `v prefs spoiler` | the run's saved settings |
| `log` | `v log -n 20` | the app's output |
| `restart` | `v restart` | quit and reopen on the same data: was it saved? Also picks up code you changed |
| `runs` | `v runs` | list runs; with several going, add `--run ID` to every command |
| `stop` | `v stop`, `v stop --all` | quit and clean up |

Names match whole labels first, then parts. When several match, the error lists them: add `--in`
(a row's title), `--role`, `--window` or `--nth`.

## The player

- 2.x: controls are `btn:play`, `btn:mute`, `btn:close`, `bar`, `skip`… (`v ui --role player`).
- 3.0: `Pause`, `Seek`, `Full screen`, `Back to <show>`, `picture`… The controls fade after 2.5 s
  and then aren't listed; `v hover picture` brings them back. `click` does that by itself.
- `unnamed button` is a control with no accessible name; in the mini-player it's play/pause.

## Good to know

- ⌘2, ⌘F and clicking Search all put the cursor in the search box (since 2.2.1).
- Esc on a show page goes back. Don't press it to close a menu that a click already closed.
- `scroll` swipes like a trackpad. Qt Quick pages (the 3.0 show page) move about a third of the
  pixels asked for; repeat it to go further.
- It sends clicks inside the app, so the person's pointer and keyboard stay theirs.
- Keep the window visible when timing something (macOS slows windows on other Spaces).
- `network is off in fixture mode, refused …` in the log is expected.

## The owner's data, and cleaning up

The app runs in a macOS sandbox that blocks AniGUI's real folders (`~/Library/Application
Support/AniGUI`, its caches, logs and downloads) and real settings, reading included. `doctor` shows
both as blocked. `stop` compares those files' sizes and times with those at `start`, and fails if any
changed. If it does and the owner's own AniGUI wasn't open, the skill has a leak: stop and say so.

`stop` quits AniGUI and deletes the run's temp folder. Proof stays in `shots/verify/<run>/` (ignored by
git): screenshots, `actions.log` (everything done), `app.log`. After a crash or an interrupted session
use `v stop --all`; the next `start` also clears ended runs, and a forgotten AniGUI quits after 30
minutes without a command. Nothing opens Terminal windows.
