"""Time the 3.0 Library (ui/library_view.QuickLibraryPage) and 3.0 Stats (ui/stats_view.QuickStatsPage:
Numbers | History) with 500 shows of yours.

    .venv/bin/python tools/bench_library.py switch [--shows 500] [--runs 10]
    .venv/bin/python tools/bench_library.py scroll [--shows 500] [--speed 1500]
    .venv/bin/python tools/bench_library.py idle [--shows 500] [--seconds 10]
    .venv/bin/python tools/bench_library.py download-idle [--shows 500] [--seconds 10]
    .venv/bin/python tools/bench_library.py history [--shows 500] [--runs 10]
    .venv/bin/python tools/bench_library.py history-idle [--shows 500] [--seconds 10]

Everything runs on the test fixtures (tests/ui_fakes.py: generated pictures, no network) in a new
temporary folder; your own AniGUI data and settings are never read. The window is real and visible
at 1280×800, New look on: measure on a quiet Mac with the window in front (macOS slows windows it
hides).

What is measured:
- switch: from asking until Library's next frame is painted into the window. "open Library": the
  top bar's Library tab from Home (the first time also makes the page; that one is reported apart).
  "chip": each chip in turn (All, Saved, your 5 lists; "+" opens a window, so it isn't timed). "sort"
  and "filter": a sort chosen; a genre, one of your tags, "Downloaded on this Mac", a tag and a genre
  together, then none. Each frame is checked to show the cards that the chip, sort or filter should.
  Also: reading your shows from the store (and the SQL statements that takes).
- scroll: All's grid moved down to its end and back twice at a steady speed, once per screen refresh
  as a trackpad moves it; the interval between frames Qt Quick rendered.
- idle: process CPU time / wall time, and frames drawn by Library, with Library open and still.
- download-idle: the same while a download makes progress (a fake one: the download manager hears of
  progress 20 times a second and tells the window at most 4 times, as for a real one), with
  "Downloaded on this Mac" off and on. Also: how often the window heard, and how often Library read
  your shows again.
- history: Stats from Home on History (the first time also makes the page and History; reported
  apart), then the Numbers | History switch both ways: from the click until the view's next frame
  is painted into the window (Numbers is today's Stats: its first paint; its numbers come from a
  background job, timed apart). Each History frame is checked to hold every timeline row and moment.
  Also: reading History from the store.
- history-idle: CPU and frames with Stats open and still, on History and on Numbers.
"""

from __future__ import annotations

import argparse
import datetime as dt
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
    p.add_argument("mode", choices=("switch", "scroll", "idle", "download-idle", "history", "history-idle"))
    p.add_argument("--shows", type=int, default=500, help="how many of your shows")
    p.add_argument("--runs", type=int, default=10, help="switch, history: times round every case, the first untimed")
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


TAGS = ("cozy", "rewatch", "with friends", "comfort", "hype", "slow burn")
MOMENTS = 60


def fill(ctx, count: int) -> None:
    """Your shows, every one with AniList's details kept: one in five each watched part way, watched
    several episodes (its episode list saved, as playing saves it), saved, in one of your lists (as an
    AniList import makes them), rated. One in seven is 18+, one in three has one of your tags, one in
    ten an episode on this Mac. Eight in ten are also in one of the lists, so each chip has about a
    sixth of them; the other two are watched, nothing else (All lists them, as 3.0 Search does). Then
    90 days of history: what you did spread over them, a day of watching for each watched show, and
    60 moments with their frames."""
    from core.anilist import Media
    store = ctx.store
    lists = [store.create_list(name) for name in LISTS]
    frames = Path(os.environ["ANIGUI_HOME"]) / "frames"
    frames.mkdir(exist_ok=True)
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
            store.save_episodes(anime_id, [(str(n), f"{anime_id}-{n}", None) for n in range(1, episodes + 1)])
        elif kind == 2:
            store.set_in_library(anime_id, True)
        elif kind == 4:
            store.set_rating(anime_id, 1 + i % 10)
        if i % 10 not in (5, 6):                    # (those two you've only watched)
            store.add_to_list(lists[i % len(lists)], anime_id)
        if i % 7 == 0:
            store.set_maturity(anilist_id, True, ("Nudity",))
        if i % 3 == 0:
            store.set_tags(anime_id, [TAGS[i % len(TAGS)]])
        if i % 10 == 3:
            video = frames / f"{anime_id}-1.mp4"
            video.write_bytes(b"\0")
            store.add_download(anime_id, "1", str(video), None, None, 1)
        if kind in (0, 1):
            store.log_watch(anime_id, "1", 1400, dt.date.today() - dt.timedelta(days=i % 90))
    from PySide6.QtGui import QColor, QImage
    for k in range(MOMENTS):
        path = frames / f"moment-{k}.jpg"
        img = QImage(640, 360, QImage.Format.Format_RGB32)
        img.fill(QColor(f"#{(k * 2654435761) % 0xFFFFFF:06x}"))
        img.save(str(path), "JPG", 85)
        store.add_moment(f"bench-{k * 7 % count}", str(1 + k % 12), 60.0 * (k + 1), str(path))
    with store._tx() as c:                          # what you did, spread over the last 90 days
        c.execute("UPDATE events SET at = at - (rowid % 90) * 86400 - (rowid % 13) * 3600")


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
    """Times from an action to a page's next frame painted into the window: a Qt Quick view's once it
    has rendered one, any other widget's next paint (`pages`: each page that can be the one painted)."""

    def __init__(self, *pages) -> None:
        from PySide6.QtCore import QEvent, QEventLoop, QObject, Qt, QTimer
        from PySide6.QtQuickWidgets import QQuickWidget
        self.t0, self.rendered, self.painted = 0.0, None, None
        self.loop = QEventLoop()
        self.guard = QTimer(singleShot=True, interval=2000)
        self.guard.timeout.connect(self.loop.quit)
        outer = self

        class Paints(QObject):
            def __init__(self, quick: bool) -> None:
                super().__init__()
                self.quick = quick

            def eventFilter(self, _obj, event):
                if event.type() == QEvent.Type.Paint and outer.t0 and outer.painted is None and (
                        outer.rendered is not None or not self.quick):
                    outer.painted = time.perf_counter()
                    outer.loop.quit()
                return False
        self.filters = []
        for page in pages:
            quick = isinstance(page, QQuickWidget)
            self.filters.append(Paints(quick))
            page.installEventFilter(self.filters[-1])
            if quick:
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
    from ui.search_view import up_next_ids
    parts: dict[str, list[float]] = {"your_shows (SQL)": [], "list_members (SQL)": [], "lists (SQL)": [],
                                     "kept AniList details (SQL + JSON)": [], "saved episode lists (SQL + JSON)": [],
                                     "downloads (SQL + a file check each)": [], "refresh, all of it": []}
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
        ctx.catalog.saved_episodes_many(up_next_ids(shows))
        t5 = time.perf_counter()
        [d for d in ctx.store.downloads() if d.present]
        t6 = time.perf_counter()
        page.refresh()
        t7 = time.perf_counter()
        for name, s in zip(parts, (t1 - t0, t2 - t1, t3 - t2, t4 - t3, t5 - t4, t6 - t5, t7 - t6)):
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

    timed: dict[str, list[float]] = {"open Library (from Home)": [], "chip": [], "sort": [], "filter": [],
                                     "filter: your tag": [], "filter: downloaded": [], "filter: tag and genre": []}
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
        cases += [("filter: your tag", None, lambda t=t: model.set_filters(Filters().toggled_tag(t)))
                  for t in ("cozy", "hype")]
        cases += [("filter: downloaded", None, lambda: model.set_filters(Filters(downloaded=True)))]
        cases += [("filter: tag and genre", None,
                   lambda: model.set_filters(Filters().toggled_tag("rewatch").toggled("genre", "Comedy")))]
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
    from PySide6.QtCore import Qt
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

    pos, direction, trips = [top], [1], [0]
    moves: list[float] = []
    done = [False]

    def frame():
        now = time.perf_counter()
        frames.append(now)
        if began:
            work.append((now - began.pop()) * 1000)
        if done[0]:
            return
        # A trackpad moves the page once per screen refresh. Step it from the render loop's
        # own frames: a QTimer at round(1000 / refreshRate) isn't tied to the screen, and on
        # a 120 Hz screen its rounded 8 ms interval drifts against refresh and drops frames.
        next_pos = pos[0] + direction[0] * step
        if next_pos >= end or next_pos <= top:
            next_pos = min(end, max(top, next_pos))
            direction[0] *= -1
            trips[0] += 1
            if trips[0] >= 4:
                done[0] = True
                return
        pos[0] = next_pos
        m0 = time.perf_counter()
        grid.setProperty("contentY", pos[0])
        moves.append((time.perf_counter() - m0) * 1000)

    view.afterAnimating.connect(lambda: began.append(time.perf_counter()), Qt.ConnectionType.DirectConnection)
    view.afterRendering.connect(frame, Qt.ConnectionType.DirectConnection)
    t0 = time.perf_counter()
    grid.setProperty("contentY", pos[0])
    while not done[0]:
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
    from ui.library_view import Filters
    for case, setup in (("All", lambda: None), ("a list", lambda: page.model.choose(page.chips.items[2].key)),
                        ("a filter on", lambda: page.model.set_filters(page.model.filters.toggled("genre", "Action"))),
                        ("a tag and downloaded on", lambda: page.model.set_filters(
                            Filters(downloaded=True).toggled_tag("cozy"))),
                        ("the Filter panel open", page.model.toggleFilter)):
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


def run_download_idle() -> None:
    from PySide6.QtCore import Qt, QTimer
    from ui.downloads import Job
    ctx, win = window()
    win.open_tab("library")
    page = win.quick_library
    pump(4.0)                                         # the pictures in, every fade over
    frames, heard, reads = [0], [0], [0]
    page.quickWindow().afterRendering.connect(lambda: frames.__setitem__(0, frames[0] + 1),
                                              Qt.ConnectionType.DirectConnection)
    ctx.downloads.changed.connect(lambda: heard.__setitem__(0, heard[0] + 1))
    your_shows = ctx.store.your_shows
    ctx.store.your_shows = lambda *a, **k: reads.__setitem__(0, reads[0] + 1) or your_shows(*a, **k)
    job = Job("bench-downloading", "Downloading", "1", state="saving")
    ctx.downloads.jobs.append(job)
    tick = QTimer(interval=50)
    tick.timeout.connect(lambda: ctx.downloads._on_progress(job, (job.fraction + 0.001) % 0.999))
    tick.start()
    rows = []
    for case, on in (("Downloaded on this Mac off", False), ("Downloaded on this Mac on", True)):
        page.model.setDownloaded(on)
        pump(2.0)
        frames[0] = heard[0] = reads[0] = 0
        c0, t0 = cpu_seconds(), time.perf_counter()
        pump(ARGS.seconds)
        wall = time.perf_counter() - t0
        rows.append([case, f"{(cpu_seconds() - c0) / wall * 100:.1f}", frames[0], heard[0], reads[0]])
    tick.stop()
    print(f"\ndownload-idle: Library open and still while a download makes progress, {ARGS.seconds:.0f} s each, "
          f"{ARGS.shows} of your shows, {W}×{H}\n")
    table(rows, ["case", "CPU %", "Library frames", "progress heard", "shows read"])
    ctx.shutdown()


# -- Stats: Numbers | History ----------------------------------------------------------------------------------

def history_reads(ctx) -> None:
    from ui.history_view import HistoryState, history_view, open_lists
    store = ctx.store
    parts: dict[str, list[float]] = {"timeline (SQL)": [], "moments (SQL)": [], "history_view()": [],
                                     "refresh, all of it": []}
    history = ctx.win.quick_stats.history
    for _ in range(20):
        t0 = time.perf_counter()
        events = tuple(store.timeline())
        t1 = time.perf_counter()
        moments = tuple(store.moments())
        t2 = time.perf_counter()
        history_view(HistoryState(events, moments, dt.date.today(), lists=open_lists(store)))
        t3 = time.perf_counter()
        history.refresh()
        t4 = time.perf_counter()
        for name, s in zip(parts, (t1 - t0, t2 - t1, t3 - t2, t4 - t3)):
            parts[name].append(s * 1000)
    print(f"\nreading History from the store: {len(events)} timeline entries, {len(moments)} moments, 20 runs (ms)\n")
    table([[name, *spread(values)[:3]] for name, values in parts.items()], ["part", "median", "p95", "max"])


def run_history() -> None:
    from ui.history_view import HistoryState, history_view, open_lists
    ctx, win = window()
    ctx.win = win
    t0 = time.perf_counter()
    win.open_stats(view="history")
    made = (time.perf_counter() - t0) * 1000
    stats = win.quick_stats
    history = stats.history
    pump(2.0)                                           # the first pictures made, every fade over
    t0 = time.perf_counter()
    stats.buttons["numbers"].click()
    numbers_made = (time.perf_counter() - t0) * 1000
    numbers = stats.numbers
    computed: list[float] = []
    numbers.stats = None
    began = [0.0]
    real_show = numbers._show

    def show(st):
        real_show(st)
        if began[0]:
            computed.append((time.perf_counter() - began[0]) * 1000)
    numbers._show = show
    pump(2.0)
    timer = Painted(history, numbers.viewport())
    history_reads(ctx)

    def history_right() -> bool:
        view = history_view(HistoryState(tuple(ctx.store.timeline()), tuple(ctx.store.moments()), dt.date.today(),
                                         frozenset(win._hidden_ids()), open_lists(ctx.store)))
        return (stats.stack.currentWidget() is history and [r.key for r in history.timeline.items] ==
                [r.key for r in view.rows] and [c.key for c in history.moments.items] == [c.key for c in view.moments])

    timed: dict[str, list[float]] = {"open Stats on History (from Home)": [], "Numbers → History": [],
                                     "History → Numbers (first paint)": []}
    handled: dict[str, list[float]] = {k: [] for k in timed}
    wrong = missing = 0
    for run in range(ARGS.runs):
        cases = [("open Stats on History (from Home)", lambda: (win.open_tab("home"), pump(0.3)),
                  lambda: win.open_stats(view="history"), history_right),
                 ("History → Numbers (first paint)", None, lambda: stats.buttons["numbers"].click(),
                  lambda: stats.stack.currentWidget() is numbers),
                 ("Numbers → History", None, lambda: stats.buttons["history"].click(), history_right)]
        for name, before, action, right in cases:
            if before:
                before()
            began[0] = time.perf_counter() if name.startswith("History → Numbers") else 0.0
            result = timer.time(action)
            if not right():
                wrong += 1
            elif result is None:
                missing += 1
            elif run:
                handled[name].append(result[0])
                timed[name].append(result[1])
            pump(0.4)
    rate = history.screen().refreshRate() or 60.0
    print(f"\nhistory: {ARGS.runs - 1} timed passes (one untimed first), {ARGS.shows} of your shows; {wrong} frames "
          f"showed the wrong view or rows, {missing} drew no frame within 2 s; screen {rate:.0f} Hz. The first Stats "
          f"open made the page and History: {made:.0f} ms; the first Numbers: {numbers_made:.0f} ms\n")
    table([[name, *spread(handled[name])[:1], *spread(values)] for name, values in timed.items()],
          ["action → (ms)", "handled", "painted median", "p95", "max", "n"])
    allp = [v for values in timed.values() for v in values]
    print(f"  painted within 100 ms: {sum(1 for v in allp if v <= 100)} of {len(allp)}")
    print(f"  Numbers' figures in (its background job, from the click): median {statistics.median(computed):.0f} ms, "
          f"max {max(computed):.0f} ms, {len(computed)} runs" if computed else "  Numbers' figures: none came")
    ctx.shutdown()


def run_history_idle() -> None:
    from PySide6.QtCore import Qt
    ctx, win = window()
    win.open_stats(view="history")
    stats = win.quick_stats
    pump(4.0)
    frames = [0]
    stats.history.quickWindow().afterRendering.connect(lambda: frames.__setitem__(0, frames[0] + 1),
                                                       Qt.ConnectionType.DirectConnection)
    rows = []
    for case, setup in (("History", lambda: None), ("Numbers", lambda: stats.show_view("numbers"))):
        setup()
        pump(3.0)
        frames[0] = 0
        c0, t0 = cpu_seconds(), time.perf_counter()
        pump(ARGS.seconds)
        wall = time.perf_counter() - t0
        rows.append([case, f"{(cpu_seconds() - c0) / wall * 100:.1f}", frames[0]])
    print(f"\nhistory-idle: Stats open and still, {ARGS.seconds:.0f} s each, {ARGS.shows} of your shows, {W}×{H}\n")
    table(rows, ["case", "CPU %", "History frames"])
    ctx.shutdown()


if __name__ == "__main__":
    {"switch": run_switch, "scroll": run_scroll, "idle": run_idle, "download-idle": run_download_idle,
     "history": run_history, "history-idle": run_history_idle}[ARGS.mode]()
