"""Time the 3.0 Search (ui/search_view.QuickSearchPage) as you type into the top bar.

    .venv/bin/python tools/bench_search.py typing [--shows 500] [--runs 5] [--gap 150]
    .venv/bin/python tools/bench_search.py idle [--seconds 10]

Everything runs on the test fixtures (tests/ui_fakes.py: generated shows and pictures, no network) in
a new temporary folder; your own AniGUI data and settings are never read. The window is real and
visible at 1280×800, New look on: measure on a quiet Mac with the window in front (macOS slows
windows it hides).

What is measured:
- typing: --shows of your shows (watched, saved, in your lists, rated; AniList's details kept for
  each), then words typed into the top bar one letter every --gap ms (quicker than Search's pause,
  so AniList is asked only after each word). The first pass over the words is untimed (pictures are
  made, QML is compiled). Per key that changes what Search shows: "handled", from sending the key
  until the window has handled it (the bar's text, matching your shows in memory, the models);
  "frame starts", until Qt Quick starts Search's next frame; "rendered", until that frame is
  rendered; "painted", until it is painted into the window. Each frame is checked to show the
  library section for what was typed. Also: reading your shows into Search's index (and the SQL
  statements that takes).
- idle: process CPU time / wall time, and frames drawn by the Search page and by the top bar, with
  Search open on results and nothing moving.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
W, H = 1280, 800
ADJECTIVES = ("Crimson", "Silent", "Starlit", "Hollow", "Golden", "Velvet", "Iron", "Paper", "Neon", "Frozen",
              "Wandering", "Midnight", "Azure", "Broken", "Hidden", "Last", "Little", "Endless", "Burning", "Quiet")
NOUNS = ("Lantern", "Academy", "Garden", "Blade", "Courier", "Requiem", "Orchard", "Detective", "Kingdom", "Tide",
         "Witch", "Express", "Harbor", "Circus", "Archive", "Frontier", "Diaries", "Symphony", "Dragon", "Railway",
         "Saga", "Club", "Spirit", "Crown", "Engine")
SYLLABLES = ("ka", "shi", "tsu", "no", "mi", "ra", "ho", "ku", "se", "ri", "to", "ma", "yu", "ne", "ki", "ro")
KANA = "カシツノミラホクセリトマユネキロ"
WORDS = ("crimson", "lantern", "midnight", "academy", "spirit")


def parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("mode", choices=("typing", "idle"))
    p.add_argument("--shows", type=int, default=500, help="how many of your shows")
    p.add_argument("--runs", type=int, default=5, help="typing: passes over the words, the first untimed")
    p.add_argument("--gap", type=float, default=150.0, help="typing: ms from one key to the next")
    p.add_argument("--seconds", type=float, default=10.0, help="idle: how long to watch")
    return p.parse_args()


ARGS = parse()


def table(rows: list[list], head: list[str]) -> None:
    cells = [head] + [[str(c) for c in r] for r in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(head))]
    for k, r in enumerate(cells):
        print("  ".join(c.rjust(w) if i else c.ljust(w) for i, (c, w) in enumerate(zip(r, widths))))
        if k == 0:
            print("  ".join("-" * w for w in widths))


def pct(values: list[float], q: float) -> float:
    v = sorted(values)
    return v[min(len(v) - 1, int(q * len(v)))] if v else float("nan")


def spread(values: list[float]) -> list[str]:
    return [f"{statistics.median(values):.1f}", f"{pct(values, 0.95):.1f}", f"{max(values):.1f}"] if values \
        else ["–", "–", "–"]


def fill(ctx, count: int) -> None:
    """Your shows: one in five each watched part way, watched (its episodes saved, as a show page
    saves them, so its line can say "Up next"), saved, in one of your lists, rated. One in seven is 18+."""
    from core.anilist import Media
    store = ctx.store
    lists = [store.create_list(name) for name in ("Plan to watch", "On hold", "Favourites")]
    for i in range(count):
        title = f"{ADJECTIVES[i % len(ADJECTIVES)]} {NOUNS[i // len(ADJECTIVES) % len(NOUNS)]}"
        if i >= len(ADJECTIVES) * len(NOUNS):
            title += f" Season {i // (len(ADJECTIVES) * len(NOUNS)) + 1}"
        romaji = " ".join("".join(SYLLABLES[(i * 7 + k * 3 + j) % len(SYLLABLES)] for j in range(3)) for k in range(2))
        native = "".join(KANA[(i + k * 5) % len(KANA)] for k in range(6))
        anime_id, anilist_id, cover = f"bench-{i}", 10_000 + i, f"fake://cover/{i % 12}"
        store.upsert_show(anime_id, title, cover)
        store.set_anilist_match(anime_id, anilist_id, 1.0)
        ctx.catalog.keep_media(Media(anilist_id, None, romaji, title, native, (), cover, f"#{(i * 2654435761) % 0xFFFFFF:06x}",
                                     None, "", 12 + i % 13, "FINISHED", "TV", (), None, "FALL", 2000 + i % 26))
        kind = i % 5
        if kind == 0:
            store.record_progress(anime_id, str(1 + i % 12), 600, 1400)
        elif kind == 1:
            store.mark_watched(anime_id, str(1 + i % 12))
            store.save_episodes(anime_id, [(str(n), f"{anime_id}-{n}", None) for n in range(1, 13 + i % 13)])
        elif kind == 2:
            store.set_in_library(anime_id, True)
        elif kind == 3:
            store.add_to_list(lists[i % len(lists)], anime_id)
        else:
            store.set_rating(anime_id, 1 + i % 10)
        if i % 7 == 0:
            store.set_maturity(anilist_id, True, ("Nudity",))


def window():
    """The whole window on its own data, New look on, Search open with the cursor in the box."""
    os.environ["ANIGUI_HOME"] = tempfile.mkdtemp(prefix="anigui-bench-search-")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    import ui_fakes
    from ui import theme
    from ui.main_window import MainWindow
    theme.apply_theme(app)
    ctx = ui_fakes.fake_context(Path(os.environ["ANIGUI_HOME"]), with_history=False)
    t0 = time.perf_counter()
    fill(ctx, ARGS.shows)
    print(f"data folder: {os.environ['ANIGUI_HOME']} (temporary), {ARGS.shows} shows made in "
          f"{time.perf_counter() - t0:.1f} s; load average {os.getloadavg()[0]:.1f} on {os.cpu_count()} cores")
    ctx.set_pref("new_look", True)
    win = MainWindow(ctx)
    win.resize(W, H)
    win.show()
    win.raise_()
    win.activateWindow()
    pump(1.0)
    win.open_tab("search")
    pump(1.0)
    return ctx, win


def pump(seconds: float) -> None:
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def cpu_seconds() -> float:
    t = os.times()
    return t.user + t.system


# -- typing ----------------------------------------------------------------------------------------------

def index_build(ctx, page) -> None:
    from ui.mature import hiding
    from ui.search_view import mine_index, up_next_ids
    conn = ctx.store._conn()
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    page.refresh_local()
    conn.set_trace_callback(None)
    parts: dict[str, list[float]] = {"your shows (SQL)": [], "kept AniList details (SQL + JSON)": [],
                                     "episode lists, for Up next (SQL + JSON)": [], "matching index (Python)": [],
                                     "refresh_local, all of it": []}
    for _ in range(20):
        t0 = time.perf_counter()
        shows = ctx.store.your_shows()
        t1 = time.perf_counter()
        kept = ctx.catalog.kept_media_many(s.show.anilist_id for s in shows)
        t2 = time.perf_counter()
        saved = ctx.catalog.saved_episodes_many(up_next_ids(shows))
        t3 = time.perf_counter()
        index = mine_index(shows, kept, hiding(ctx), saved)
        t4 = time.perf_counter()
        page.refresh_local()
        t5 = time.perf_counter()
        for name, ms in zip(parts, ((t1 - t0), (t2 - t1), (t3 - t2), (t4 - t3), (t5 - t4))):
            parts[name].append(ms * 1000)
    print(f"\nSearch's index of your shows: {len(index)} shows, {len(kept)} with AniList's details, "
          f"{len(statements)} SQL statements, 20 runs (ms)\n")
    table([[name, *spread(values)] for name, values in parts.items()], ["part", "median", "p95", "max"])


def run_typing() -> None:
    from PySide6.QtCore import QEvent, QEventLoop, QObject, Qt, QTimer
    from PySide6.QtTest import QTest
    from ui.search_view import match

    ctx, win = window()
    page, bar = win.quick_search, win.topbar
    index_build(ctx, page)

    marks: dict[str, list[float]] = {"start": [], "rendered": [], "painted": [], "bar": []}
    loop = QEventLoop()
    guard = QTimer(singleShot=True, interval=1000)
    guard.timeout.connect(loop.quit)

    def mark(name: str) -> None:
        marks[name].append(time.perf_counter())
        if name == "painted":
            loop.quit()

    class Paints(QObject):
        """Search's rendered frame painted into the window (once it has rendered one)."""
        def eventFilter(self, _obj, event):
            if event.type() == QEvent.Type.Paint and marks["rendered"] and not marks["painted"]:
                mark("painted")
            return False
    paints = Paints()
    page.installEventFilter(paints)
    page.quickWindow().afterAnimating.connect(lambda: mark("start"), Qt.ConnectionType.DirectConnection)
    page.quickWindow().afterRendering.connect(lambda: mark("rendered"), Qt.ConnectionType.DirectConnection)
    bar.quickWindow().afterRendering.connect(lambda: mark("bar"), Qt.ConnectionType.DirectConnection)

    def on_screen() -> tuple:
        """What Search shows (a key that leaves it as it was needs no frame)."""
        return (tuple(page.mine.items), tuple(page.found.items),
                *(page.model.get(name) for name in ("pending", "message", "foundTitle", "hint", "selected")))

    timed: list[dict] = []
    unchanged = wrong = 0
    for run in range(ARGS.runs):
        for word in WORDS:
            for n in range(1, len(word) + 1):
                query = word[:n]
                expected = [m.show.anime_id for m in match(page.model.index, query)]
                for times in marks.values():
                    times.clear()
                before = on_screen()
                t0 = time.perf_counter()
                QTest.keyClick(bar, query[-1])
                handled = time.perf_counter() - t0
                changed = on_screen() != before
                if changed and not marks["painted"]:
                    guard.start()
                    loop.exec()
                    guard.stop()
                shown = [c.item.anime_id for c in page.mine.items]
                if page.query() != query or shown != expected:
                    wrong += 1
                elif not changed:
                    unchanged += 1                   # the same cards as for one letter less: nothing to draw
                elif run:
                    rendered = next((t for t in marks["rendered"] if t > t0), None)
                    timed.append({"query": query, "shows": len(shown), "handled": handled * 1000,
                                  "start": (marks["start"][0] - t0) * 1000 if marks["start"] else None,
                                  "rendered": (rendered - t0) * 1000 if rendered else None,
                                  "painted": (marks["painted"][0] - t0) * 1000 if marks["painted"] else None,
                                  "bar": (marks["bar"][0] - t0) * 1000 if marks["bar"] else None})
                rest = ARGS.gap / 1000 - (time.perf_counter() - t0)
                if rest > 0:
                    pump(rest)
            pump(1.2)                                 # the pause: AniList answers, its pictures come in
            QTest.keyClick(bar, Qt.Key.Key_Escape)   # the box empties for the next word
            pump(0.4)

    rate = page.screen().refreshRate() or 60.0
    painted = [t["painted"] for t in timed if t["painted"] is not None]
    missing = sum(1 for t in timed if t["painted"] is None)
    print(f"\ntyping: {len(timed)} keys timed over {ARGS.runs - 1} passes of {', '.join(WORDS)} "
          f"(one key every {ARGS.gap:.0f} ms), {ARGS.shows} of your shows; {unchanged} keys changed nothing on "
          f"screen (no frame needed), {wrong} showed the wrong cards, {missing} drew no frame within 1 s; "
          f"screen {rate:.0f} Hz\n")
    rows = [[name, *spread([t[key] for t in timed if t[key] is not None])]
            for name, key in (("handled (key → models updated)", "handled"), ("frame starts", "start"),
                              ("Search rendered", "rendered"), ("Search painted into the window", "painted"),
                              ("top bar rendered (the letter)", "bar"))]
    table(rows, ["key → (ms)", "median", "p95", "max"])
    for budget in (1000 / 60, 1000 / 120):
        within = sum(1 for v in painted if v <= budget)
        print(f"  painted within {budget:.1f} ms ({1000 / budget:.0f} Hz frame): {within} of {len(painted)}")
    slowest = sorted(timed, key=lambda t: -(t["painted"] or 0))[:5]
    print("  slowest: " + ", ".join(f"“{t['query']}” {t['painted']:.1f} ms ({t['shows']} shows)" for t in slowest
                                    if t["painted"] is not None))
    ctx.shutdown()


# -- idle ----------------------------------------------------------------------------------------------------

def run_idle() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    ctx, win = window()
    page, bar = win.quick_search, win.topbar
    QTest.keyClicks(bar, "lantern")
    pump(3.0)                                         # AniList's answer, the pictures in, every fade over
    frames = {"page": 0, "bar": 0}
    page.quickWindow().afterRendering.connect(lambda: frames.__setitem__("page", frames["page"] + 1),
                                              Qt.ConnectionType.DirectConnection)
    bar.quickWindow().afterRendering.connect(lambda: frames.__setitem__("bar", frames["bar"] + 1),
                                             Qt.ConnectionType.DirectConnection)
    rows = []
    for case, focus in (("the cursor in the box", lambda: bar.focus_search()),
                        ("the cursor out of the box", lambda: bar.clearFocus())):
        focus()
        pump(1.0)
        frames.update(page=0, bar=0)
        c0, t0 = cpu_seconds(), time.perf_counter()
        pump(ARGS.seconds)
        wall = time.perf_counter() - t0
        rows.append([case, f"{(cpu_seconds() - c0) / wall * 100:.1f}", frames["page"], frames["bar"]])
    print(f"\nidle: Search open on “lantern” ({len(page.mine.items)} of yours, {len(page.found.items)} from AniList), "
          f"{ARGS.seconds:.0f} s each, {ARGS.shows} of your shows, {W}×{H}\n")
    table(rows, ["case", "CPU %", "Search frames", "top bar frames"])
    ctx.shutdown()


if __name__ == "__main__":
    {"typing": run_typing, "idle": run_idle}[ARGS.mode]()
