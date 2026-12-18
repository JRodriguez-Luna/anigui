"""Time the 3.0 show page (ui/show_view.QuickShowPage) against the 2.x one (ui/detail_page.DetailPage).

    .venv/bin/python tools/bench_show.py open [--runs 5]            # click → title painted, → grid filled
    .venv/bin/python tools/bench_show.py scroll [--fake 1100]       # frame intervals scrolling a long show
    .venv/bin/python tools/bench_show.py idle [--seconds 10]        # CPU with the page open and still

Each mode prints a table. By default it uses the test fixtures (tests/ui_fakes.py: invented shows,
no network). --live uses the real sites (AniList, hianime, Miruro) with a new, temporary data folder
(never ~/Library/Application Support/AniGUI). The window is real and visible at 1280×800 unless
--offscreen; measure on a quiet machine with the window in front (macOS slows windows it hides).

What is measured:
- open: from the open call to the first frame Qt drew with the show's title in it, and to the
  moment the page's episode list holds the episodes (the 2.x grid can sit below the fold, where
  it never paints, so both pages are timed at their model). Each page opens once untimed, then
  the pages take turns; each run opens another show first, so every run is a switch like a
  click. The 2.x page asks hianime for the episodes every time; the 3.0 page shows the ones on
  disk and asks in the background.
- scroll: the 3.0 grid scrolled top to bottom at a steady speed (--speed px/s), moved once per
  screen refresh as a trackpad does (Qt's animation timer ticks every 16 ms, which would cap a
  120 Hz screen at 60 moves a second); the interval between frames Qt Quick rendered, and each
  frame's own work (sync + render on the UI thread). "slow" counts intervals over 1.5× the
  screen's refresh interval.
- idle: process CPU time / wall time while nothing moves, and how many frames were drawn.

Play and link warming are switched off for both pages, so only the page's own work is timed.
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


def parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("mode", choices=("open", "scroll", "idle"))
    p.add_argument("--runs", type=int, default=5, help="open: how many times each page opens the show")
    p.add_argument("--fake", type=int, default=1100, help="scroll: episodes in the invented long show")
    p.add_argument("--speed", type=float, default=3000.0, help="scroll: pixels a second")
    p.add_argument("--seconds", type=float, default=10.0, help="idle: how long to watch")
    p.add_argument("--show", default="", help="--live: the show to open (default: Frieren; scroll: One Piece)")
    p.add_argument("--live", action="store_true", help="real sites, temporary data folder")
    p.add_argument("--offscreen", action="store_true", help="no window (numbers mean less)")
    return p.parse_args()


ARGS = parse()
TMP = Path(tempfile.mkdtemp(prefix="anigui-bench-"))
os.environ["ANIGUI_HOME"] = str(TMP)          # nothing reads or writes your own AniGUI data
if ARGS.offscreen:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import (QCoreApplication, QEvent, QEventLoop, QObject,  # noqa: E402
                            QSettings, Qt, QTimer)
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication(sys.argv[:1])

import ui_fakes  # noqa: E402
from core.anilist import Media  # noqa: E402
from ui import theme  # noqa: E402
from ui.context import AppContext  # noqa: E402
from ui.detail_page import DetailPage  # noqa: E402
from ui.playback import PlaybackController  # noqa: E402
from ui.show_view import QuickShowPage  # noqa: E402

W, H = 1280, 800


def pump(cond=lambda: False, timeout: float = 30.0) -> bool:
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.001)
    return cond()


def wait(seconds: float) -> None:
    """Let the app run with nothing polling it (pump() sleeps 1 ms in a loop, which costs CPU)."""
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def show_front(page) -> None:
    if not ARGS.offscreen:
        page.raise_()
        page.activateWindow()


def context() -> AppContext:
    if not ARGS.live:
        return ui_fakes.fake_context(TMP)
    from core.catalog import Catalog
    from core.cli_bridge import CliBridge
    from core.covers import CoverCache
    from core.fillers import FillerGuide
    from core.player import Player
    from core.stills import EpisodeStills
    from core.store import Store
    from core.tasks import TaskRunner
    from ui.images import ImageLoader

    store = Store(TMP / "anigui.db")
    catalog = Catalog(store)
    return AppContext(store=store, catalog=catalog, runner=TaskRunner(), images=ImageLoader(CoverCache(TMP / "covers")),
                      bridge=CliBridge(), player=Player(),
                      settings=QSettings(str(TMP / "settings.ini"), QSettings.Format.IniFormat),
                      stills=EpisodeStills(catalog.anilist, store), fillers=FillerGuide(store))


def quiet_playback(ctx) -> PlaybackController:
    pb = PlaybackController(ctx)
    pb.warm = lambda *_a, **_k: None
    pb.play = lambda *_a, **_k: None
    return pb


def find_media(ctx, title: str) -> Media:
    found = [m for m in ctx.catalog.search(title) if isinstance(m, Media)]
    if not found:
        sys.exit(f"AniList found nothing for {title!r}")
    return found[0]


def target(ctx, long_show: bool = False):
    """(how to open it, its title): a fixture show, or a real one found on AniList."""
    if not ARGS.live:
        title = "Starfall Academy"
        aid = ui_fakes.slug(title, 0)
        if long_show:
            ctx.catalog.hianime.counts[aid] = ARGS.fake
        ctx.store.upsert_show(aid, title)
        return (lambda page, **kw: page.open_show(aid, title, **kw)), title
    media = find_media(ctx, ARGS.show or ("One Piece" if long_show else "Frieren"))
    return (lambda page, **kw: page.open_media(media, **kw)), media.display_title


def other(ctx):
    """Another show to open between runs, so each run is a switch."""
    if not ARGS.live:
        aid, title = ui_fakes.slug("Tidecaller", 9), "Tidecaller"
        return lambda page: page.open_show(aid, title)
    media = find_media(ctx, "Mushishi")
    return lambda page: page.open_media(media)


def table(rows: list[list], head: list[str]) -> None:
    cells = [head] + [[str(c) for c in r] for r in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(head))]
    for k, r in enumerate(cells):
        print("  ".join(c.rjust(w) if i else c.ljust(w) for i, (c, w) in enumerate(zip(r, widths))))
        if k == 0:
            print("  ".join("-" * w for w in widths))


def summary(values: list[float]) -> str:
    values = [v for v in values if v is not None]
    if not values:
        return "–"
    return f"{statistics.median(values):.0f} (min {min(values):.0f}, max {max(values):.0f})"


# -- open ------------------------------------------------------------------------------------------

class PaintWatch(QObject):
    """When a widget paints (2.x: the title label, the grid's viewport)."""

    def __init__(self, widget, on_paint) -> None:
        super().__init__(widget)
        self.on_paint = on_paint
        widget.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.Type.Paint:
            self.on_paint()
        return False


def time_old(page: DetailPage, open_it, title: str) -> tuple[float | None, float | None]:
    seen: dict[str, float] = {}
    t0 = time.perf_counter()

    def title_painted():
        if "title" not in seen and page.title.text() == title:
            seen["title"] = time.perf_counter()

    def listed():
        if "grid" not in seen and page.grid.model_.items:
            seen["grid"] = time.perf_counter()

    watches = [PaintWatch(page.title, title_painted)]
    page.grid.model_.modelReset.connect(listed)
    open_it(page)
    pump(lambda: "title" in seen and "grid" in seen)
    page.grid.model_.modelReset.disconnect(listed)
    for w in watches:
        w.parent().removeEventFilter(w)
        w.deleteLater()
    return tuple((seen[k] - t0) * 1000 if k in seen else None for k in ("title", "grid"))


def tiles_on_screen(page: QuickShowPage) -> bool:
    todo = [page.rootObject()]
    while todo:
        item = todo.pop()
        if item.objectName().startswith("tile-") and item.isVisible():
            return True
        todo.extend(item.childItems())
    return False


def time_new(page: QuickShowPage, open_it, title: str) -> tuple[float | None, float | None]:
    seen: dict[str, float] = {}
    t0 = time.perf_counter()

    def frame():
        now = time.perf_counter()
        if "title" not in seen and page.show_model.get("title") == title:
            seen["title"] = now
        if "grid" not in seen and page.episodes_model.items:
            seen["grid"] = now

    page.quickWindow().afterRendering.connect(frame)
    open_it(page)
    page.quickWindow().update()
    pump(lambda: "title" in seen and "grid" in seen)
    page.quickWindow().afterRendering.disconnect(frame)
    return tuple((seen[k] - t0) * 1000 if k in seen else None for k in ("title", "grid"))


def run_open() -> None:
    ctx = context()
    pb = quiet_playback(ctx)
    open_it, title = target(ctx)
    switch = other(ctx)
    pages = (("2.x DetailPage", DetailPage(ctx, pb), time_old), ("3.0 QuickShowPage", QuickShowPage(ctx, pb), time_new))
    results: dict[str, list] = {name: [] for name, _p, _t in pages}
    # one untimed open each first (both then find AniList's answers cached, as on any second visit),
    # then the pages take turns, so neither gets the other's warm caches or a quieter moment
    for run in range(ARGS.runs + 1):
        for name, page, timer in pages:
            page.resize(W, H)
            page.show()
            show_front(page)
            switch(page)
            pump(timeout=1.5 if ARGS.live else 0.4)
            result = timer(page, open_it, title)
            if run:
                results[name].append(result)
            pump(timeout=0.3)
            page.hide()
    print(f"\nopen: {title!r}, {ARGS.runs} runs each, {'live sites' if ARGS.live else 'fixtures'} (ms)\n")
    rows = []
    for name, runs in results.items():
        rows.append([name, summary([r[0] for r in runs]), summary([r[1] for r in runs]),
                     " ".join(f"{r[1]:.0f}" if r[1] is not None else "–" for r in runs)])
    table(rows, ["page", "title painted", "episodes listed", "episodes listed, each run"])
    ctx.shutdown()


# -- scroll ----------------------------------------------------------------------------------------

def run_scroll() -> None:
    ctx = context()
    pb = quiet_playback(ctx)
    open_it, title = target(ctx, long_show=True)
    page = QuickShowPage(ctx, pb)
    page.resize(W, H)
    page.show()
    show_front(page)
    open_it(page)
    if not pump(lambda: len(page.episodes_model.items) > 100 and page.show_model.media, 90):
        sys.exit("the long show didn't load")
    pump(timeout=2.0)                                         # let the first pictures land
    grid = next(i for i in _items(page) if i.objectName() == "grid")
    start = grid.property("originY")
    end = start + grid.property("contentHeight") - grid.property("height")
    distance = end - start
    frames: list[float] = []
    work: list[float] = []                 # each frame's own cost: polish (new tiles), sync, render
    began: list[float] = []

    def sync():
        began.append(time.perf_counter())

    def frame():
        now = time.perf_counter()
        frames.append(now)
        if began:
            work.append((now - began.pop()) * 1000)

    window = page.quickWindow()
    rate = page.screen().refreshRate() or 60.0
    budget = 1000 / rate
    # A trackpad moves the page once per screen refresh; Qt's animation timer ticks every 16 ms,
    # which would cap a 120 Hz screen at 60 moves a second, so step it like the trackpad does.
    step = ARGS.speed / rate
    pos = [start]
    driver = QTimer(interval=max(1, round(budget)), timerType=Qt.TimerType.PreciseTimer)

    moves: list[float] = []                # moving the grid: new rows' tiles are made right here

    def move():
        pos[0] = min(end, pos[0] + step)
        m0 = time.perf_counter()
        grid.setProperty("contentY", pos[0])
        moves.append((time.perf_counter() - m0) * 1000)
        if pos[0] >= end:
            driver.stop()

    ready: list[str] = []                 # pictures made while scrolling (did the picture path run?)
    page.pictures.ready.connect(ready.append)
    driver.timeout.connect(move)
    window.afterAnimating.connect(sync, Qt.ConnectionType.DirectConnection)
    window.afterRendering.connect(frame, Qt.ConnectionType.DirectConnection)
    t0 = time.perf_counter()
    driver.start()
    pump(lambda: not driver.isActive(), distance / ARGS.speed + 30)
    wall = time.perf_counter() - t0
    window.afterAnimating.disconnect(sync)
    window.afterRendering.disconnect(frame)

    gaps = [(b - a) * 1000 for a, b in zip(frames, frames[1:])]

    def p99(values):
        v = sorted(values) or [0.0]
        return v[min(len(v) - 1, int(0.99 * len(v)))]

    print(f"\nscroll: {title!r}, {len(page.episodes_model.items):,} episodes, {distance:,.0f} px at "
          f"{ARGS.speed:,.0f} px/s in {rate:.0f} steps a second, screen {rate:.0f} Hz ({budget:.1f} ms a frame), "
          f"{len(ready)} pictures made while scrolling\n")
    table([[f"{len(frames)}", f"{wall:.1f}", f"{len(frames) / wall:.0f}" if wall else "–",
            f"{statistics.median(gaps):.1f}" if gaps else "–", f"{p99(gaps):.1f}", f"{max(gaps, default=0):.1f}",
            f"{sum(1 for g in gaps if g > 1.5 * budget)}",
            f"{statistics.median(work):.1f} / {p99(work):.1f} / {max(work, default=0):.1f}" if work else "–",
            f"{statistics.median(moves):.1f} / {p99(moves):.1f} / {max(moves, default=0):.1f}" if moves else "–"]],
          ["frames", "seconds", "fps", "median ms", "p99 ms", "max ms", f"slow (> {1.5 * budget:.1f} ms)",
           "frame work ms (median / p99 / max)", "move ms (median / p99 / max)"])
    ctx.shutdown()


def _items(page: QuickShowPage):
    todo = [page.rootObject()]
    while todo:
        item = todo.pop()
        yield item
        todo.extend(item.childItems())


# -- idle ------------------------------------------------------------------------------------------

def cpu_seconds() -> float:
    t = os.times()
    return t.user + t.system


def watch_idle(page, frames_signal=None) -> tuple[float, int]:
    frames = [0]

    def frame():
        frames[0] += 1

    if frames_signal is not None:
        frames_signal.connect(frame)
    c0, t0 = cpu_seconds(), time.perf_counter()
    wait(ARGS.seconds)
    cpu = (cpu_seconds() - c0) / (time.perf_counter() - t0) * 100
    if frames_signal is not None:
        frames_signal.disconnect(frame)
    return cpu, frames[0]


def run_idle() -> None:
    ctx = context()
    pb = quiet_playback(ctx)
    open_it, title = target(ctx)
    rows = []
    for name, page in (("2.x DetailPage", DetailPage(ctx, pb)), ("3.0 QuickShowPage", QuickShowPage(ctx, pb))):
        page.resize(W, H)
        page.show()
        show_front(page)
        open_it(page)
        pump(timeout=15 if ARGS.live else 4)                 # everything loaded and faded in
        signal = page.quickWindow().afterRendering if isinstance(page, QuickShowPage) else None
        cpu, frames = watch_idle(page, signal)
        rows.append([name, f"{cpu:.1f}", str(frames) if signal is not None else "(not counted)"])
        page.hide()
    print(f"\nidle: {title!r} open and still for {ARGS.seconds:.0f} s, "
          f"{'live sites' if ARGS.live else 'fixtures'}\n")
    table(rows, ["page", "CPU %", "frames drawn"])
    ctx.shutdown()


def main() -> None:
    theme.apply_theme(APP)
    print(f"data folder: {TMP} (temporary)")
    {"open": run_open, "scroll": run_scroll, "idle": run_idle}[ARGS.mode]()


if __name__ == "__main__":
    main()
