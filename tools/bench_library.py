"""Time the 3.0 Library (ui/library_view.QuickLibraryPage) with 500 shows of yours.

    .venv/bin/python tools/bench_library.py switch [--shows 500] [--runs 10]
    .venv/bin/python tools/bench_library.py scroll [--shows 500] [--speed 1500]
    .venv/bin/python tools/bench_library.py idle [--shows 500] [--seconds 10]

Everything runs on the test fixtures (tests/ui_fakes.py: generated pictures, no network) in a new
temporary folder; your own AniGUI data and settings are never read. The window is real and visible
at 1280×800, New look on: measure on a quiet Mac with the window in front (macOS slows windows it
hides).

What is measured:
- switch: from asking until Library's next frame is painted into the window. "open Library": the
  top bar's Library tab from Home (the first time also makes the page; that one is reported apart).
  "chip": each chip in turn (All, Saved, your 5 lists). "sort" and "filter": a sort chosen, a genre
  ticked. Each frame is checked to show the cards that the chip, sort or filter should. Also: reading
  your shows from the store (and the SQL statements that takes).
- scroll: All's grid moved down to its end and back twice at a steady speed, once per screen refresh
  as a trackpad moves it; the interval between frames Qt Quick rendered.
- idle: process CPU time / wall time, and frames drawn by Library, with Library open and still.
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
GENRES = ("Action", "Adventure", "Comedy", "Drama", "Fantasy", "Mystery", "Romance", "Sci-Fi", "Slice of Life", "Sports")
FORMATS = ("TV", "TV", "TV", "MOVIE", "ONA", "OVA")
STATUSES = ("FINISHED", "FINISHED", "RELEASING", "NOT_YET_RELEASED")
LISTS = ("Watching", "Plan to watch", "Completed", "On hold", "Dropped")       # as core/importer.py makes them


def parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("mode", choices=("switch", "scroll", "idle"))
    p.add_argument("--shows", type=int, default=500, help="how many of your shows")
    p.add_argument("--runs", type=int, default=10, help="switch: times round every chip, the first untimed")
    p.add_argument("--speed", type=float, default=1500.0, help="scroll: px a second")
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
    return [f"{statistics.median(values):.1f}", f"{pct(values, 0.95):.1f}", f"{max(values):.1f}", str(len(values))] \
        if values else ["–", "–", "–", "0"]


def fill(ctx, count: int) -> None:
    """Your shows, every one with AniList's details kept: one in five each watched part way, watched
    several episodes, saved, in one of your lists (as an AniList import makes them), rated. One in
    seven is 18+. Every show is also in one of the lists, so each chip has about a fifth of them."""
    from core.anilist import Media
    store = ctx.store
    lists = [store.create_list(name) for name in LISTS]
    for i in range(count):
        title = f"{ADJECTIVES[i % len(ADJECTIVES)]} {NOUNS[i // len(ADJECTIVES) % len(NOUNS)]}"
        if i >= len(ADJECTIVES) * len(NOUNS):
            title += f" Season {i // (len(ADJECTIVES) * len(NOUNS)) + 1}"
        anime_id, anilist_id, cover = f"bench-{i}", 10_000 + i, f"fake://cover/{i % 12}"
        store.upsert_show(anime_id, title, cover)
        store.set_anilist_match(anime_id, anilist_id, 1.0)
        episodes = 12 + i % 13
        ctx.catalog.keep_media(Media(anilist_id, None, None, title, None, (), cover, f"#{(i * 2654435761) % 0xFFFFFF:06x}",
                                     None, "", episodes, STATUSES[i % len(STATUSES)], FORMATS[i % len(FORMATS)],
                                     (GENRES[i % len(GENRES)], GENRES[(i * 3 + 1) % len(GENRES)]), None, "FALL",
                                     2000 + i % 26))
        kind = i % 5
        if kind == 0:
            store.record_progress(anime_id, str(1 + i % 12), 600, 1400)
        elif kind == 1:
            for ep in range(1, 1 + i % episodes):
                store.mark_watched(anime_id, str(ep))
        elif kind == 2:
            store.set_in_library(anime_id, True)
        elif kind == 4:
            store.set_rating(anime_id, 1 + i % 10)
        store.add_to_list(lists[i % len(lists)], anime_id)
        if i % 7 == 0:
            store.set_maturity(anilist_id, True, ("Nudity",))


def window():
    """The whole window on its own data, New look on, Home open."""
    os.environ["ANIGUI_HOME"] = tempfile.mkdtemp(prefix="anigui-bench-library-")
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
    pump(1.5)
    return ctx, win


def pump(seconds: float) -> None:
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def cpu_seconds() -> float:
    t = os.times()
    return t.user + t.system


class Painted:
    """Times from an action to Library's next frame painted into the window."""

    def __init__(self, page) -> None:
        from PySide6.QtCore import QEvent, QEventLoop, QObject, Qt, QTimer
        self.page, self.t0, self.rendered, self.painted = page, 0.0, None, None
        self.loop = QEventLoop()
        self.guard = QTimer(singleShot=True, interval=2000)
        self.guard.timeout.connect(self.loop.quit)
        outer = self

        class Paints(QObject):
            def eventFilter(self, _obj, event):
                if event.type() == QEvent.Type.Paint and outer.rendered is not None and outer.painted is None:
                    outer.painted = time.perf_counter()
                    outer.loop.quit()
                return False
        self.filter = Paints()
        page.installEventFilter(self.filter)
        page.quickWindow().afterRendering.connect(self._rendered, Qt.ConnectionType.DirectConnection)

    def _rendered(self) -> None:
        if self.t0 and self.rendered is None:
            self.rendered = time.perf_counter()

    def time(self, action) -> tuple[float, float] | None:
        """(handled, painted) ms after `action()`; None if no frame came within 2 s."""
        self.rendered = self.painted = None
        self.t0 = time.perf_counter()
        action()
        handled = (time.perf_counter() - self.t0) * 1000
        if self.painted is None:
            self.guard.start()
            self.loop.exec()
            self.guard.stop()
        t0, self.t0 = self.t0, 0.0
        return (handled, (self.painted - t0) * 1000) if self.painted is not None else None


# -- switch -------------------------------------------------------------------------------------------------

def store_reads(ctx) -> None:
    conn = ctx.store._conn()
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    ctx.store.your_shows(locked=True)
    ctx.store.list_members()
    conn.set_trace_callback(None)
    parts: dict[str, list[float]] = {"your_shows (SQL)": [], "list_members (SQL)": [], "lists (SQL)": [],
                                     "kept AniList details (SQL + JSON)": [], "refresh, all of it": []}
    page = ctx.win.quick_library
    for _ in range(20):
        t0 = time.perf_counter()
        shows = ctx.store.your_shows(locked=True)
        t1 = time.perf_counter()
        ctx.store.list_members()
        t2 = time.perf_counter()
        ctx.store.lists()
        t3 = time.perf_counter()
        ctx.catalog.kept_media_many(o.show.anilist_id for o in shows)
        t4 = time.perf_counter()
        page.refresh()
        t5 = time.perf_counter()
        for name, s in zip(parts, ((t1 - t0), (t2 - t1), (t3 - t2), (t4 - t3), (t5 - t4))):
            parts[name].append(s * 1000)
    print(f"\nreading Library from the store: {len(shows)} shows, {len(statements)} SQL statements for the two "
          f"queries, 20 runs (ms)\n")
    table([[name, *spread(values)[:3]] for name, values in parts.items()], ["part", "median", "p95", "max"])


def run_switch() -> None:
    from ui.library_view import Filters, LibraryState, library_view
    from ui.mature import hiding
    ctx, win = window()
    ctx.win = win

    def open_library():
        win.topbar.model.tabOpened.emit("library")
    t0 = time.perf_counter()
    open_library()
    made = (time.perf_counter() - t0) * 1000
    page = win.quick_library
    timer = Painted(page)
    pump(2.0)                                    # the first pictures made, every fade over
    store_reads(ctx)
    model = page.model

    def expected() -> list[str]:
        shows, lists, members, kept, aired, saved, downloaded = model._data
        view = library_view(LibraryState(shows, lists, members, kept, aired, saved, downloaded, frozenset(model.hidden()),
                                         hiding(ctx), model.list_id, model.sort, model.filters))
        return [c.key for c in view.cards]

    timed: dict[str, list[float]] = {"open Library (from Home)": [], "chip": [], "sort": [], "filter": []}
    handled: dict[str, list[float]] = {k: [] for k in timed}
    wrong = missing = 0
    chips = [c.key for c in page.chips.items if c.kind != "new"]       # ("+" opens a window: not a switch)
    sorts = ["added", "rating", "title", "watched"]
    for run in range(ARGS.runs):
        cases = [("open Library (from Home)", lambda: (win.open_tab("home"), pump(0.3)), open_library)]
        cases += [("chip", None, lambda k=k: model.choose(k)) for k in chips[1:] + chips[:1]]
        cases += [("sort", None, lambda s=s: model.set_sort(s)) for s in sorts]
        cases += [("filter", None, lambda g=g: model.set_filters(Filters().toggled("genre", g)))
                  for g in ("Action", "Drama", "Fantasy")]
        cases += [("filter", None, lambda: model.set_filters(Filters()))]
        for name, before, action in cases:
            if before:
                before()
            result = timer.time(action)
            if [c.key for c in page.cards.items] != expected():
                wrong += 1
            elif result is None:
                missing += 1
            elif run:
                handled[name].append(result[0])
                timed[name].append(result[1])
            pump(0.25)
    rate = page.screen().refreshRate() or 60.0
    print(f"\nswitch: {ARGS.runs - 1} timed passes (one untimed first), {ARGS.shows} of your shows, "
          f"{len(chips)} chips; {wrong} frames showed the wrong cards, {missing} drew no frame within 2 s; "
          f"screen {rate:.0f} Hz. The first Library open made the page: {made:.0f} ms to make it\n")
    table([[name, *spread(handled[name])[:1], *spread(values)] for name, values in timed.items()],
          ["action → (ms)", "handled", "painted median", "p95", "max", "n"])
    allp = [v for values in timed.values() for v in values]
    print(f"  painted within 100 ms: {sum(1 for v in allp if v <= 100)} of {len(allp)}")
    ctx.shutdown()


# -- scroll -------------------------------------------------------------------------------------------------

def run_scroll() -> None:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtQuick import QQuickItem
    ctx, win = window()
    win.open_tab("library")
    page = win.quick_library
    pump(3.0)
    grid = page.rootObject().findChild(QQuickItem, "grid")
    top = grid.property("originY") - grid.property("topMargin")
    end = grid.property("originY") + grid.property("contentHeight") + grid.property("bottomMargin") - grid.property("height")
    view = page.quickWindow()
    rate = page.screen().refreshRate() or 60.0
    budget = 1000 / rate
    step = ARGS.speed / rate
    frames: list[float] = []
    work: list[float] = []
    began: list[float] = []
    made: list[str] = []
    page.pictures.ready.connect(made.append)

    def frame():
        now = time.perf_counter()
        frames.append(now)
        if began:
            work.append((now - began.pop()) * 1000)
    view.afterAnimating.connect(lambda: began.append(time.perf_counter()), Qt.ConnectionType.DirectConnection)
    view.afterRendering.connect(frame, Qt.ConnectionType.DirectConnection)
    pos, direction, trips = [top], [1], [0]
    moves: list[float] = []
    driver = QTimer(interval=max(1, round(budget)), timerType=Qt.TimerType.PreciseTimer)

    def move():
        pos[0] += direction[0] * step
        if pos[0] >= end or pos[0] <= top:
            pos[0] = min(end, max(top, pos[0]))
            direction[0] *= -1
            trips[0] += 1
            if trips[0] >= 4:
                driver.stop()
        m0 = time.perf_counter()
        grid.setProperty("contentY", pos[0])
        moves.append((time.perf_counter() - m0) * 1000)
    driver.timeout.connect(move)
    t0 = time.perf_counter()
    driver.start()
    while driver.isActive():
        pump(0.2)
    wall = time.perf_counter() - t0
    gaps = [(b - a) * 1000 for a, b in zip(frames, frames[1:])]
    print(f"\nscroll: 3.0 Library, All, {len(page.cards.items)} shows, {end - top:,.0f} px down and back twice at "
          f"{ARGS.speed:,.0f} px/s, screen {rate:.0f} Hz ({budget:.1f} ms a frame), "
          f"{len(made)} pictures made while scrolling\n")
    table([[f"{len(frames)}", f"{wall:.1f}", f"{len(frames) / wall:.0f}", f"{statistics.median(gaps):.1f}",
            f"{pct(gaps, 0.99):.1f}", f"{max(gaps):.1f}", f"{sum(1 for g in gaps if g > 1.5 * budget)}",
            f"{statistics.median(work):.1f} / {pct(work, 0.99):.1f} / {max(work):.1f}",
            f"{statistics.median(moves):.1f} / {pct(moves, 0.99):.1f} / {max(moves):.1f}"]],
          ["frames", "seconds", "fps", "median ms", "p99 ms", "max ms", f"slow (> {1.5 * budget:.1f} ms)",
           "frame work ms (median / p99 / max)", "move ms (median / p99 / max)"])
    ctx.shutdown()


# -- idle ---------------------------------------------------------------------------------------------------

def run_idle() -> None:
    from PySide6.QtCore import Qt
    ctx, win = window()
    win.open_tab("library")
    page = win.quick_library
    pump(4.0)                                         # the pictures in, every fade over
    frames = [0]
    page.quickWindow().afterRendering.connect(lambda: frames.__setitem__(0, frames[0] + 1),
                                              Qt.ConnectionType.DirectConnection)
    rows = []
    for case, setup in (("All", lambda: None), ("a list", lambda: page.model.choose(page.chips.items[2].key)),
                        ("a filter on", lambda: page.model.set_filters(page.model.filters.toggled("genre", "Action")))):
        setup()
        pump(2.0)
        frames[0] = 0
        c0, t0 = cpu_seconds(), time.perf_counter()
        pump(ARGS.seconds)
        wall = time.perf_counter() - t0
        rows.append([case, f"{(cpu_seconds() - c0) / wall * 100:.1f}", frames[0]])
    print(f"\nidle: Library open and still, {ARGS.seconds:.0f} s each, {ARGS.shows} of your shows, {W}×{H}\n")
    table(rows, ["case", "CPU %", "Library frames"])
    ctx.shutdown()


if __name__ == "__main__":
    {"switch": run_switch, "scroll": run_scroll, "idle": run_idle}[ARGS.mode]()
