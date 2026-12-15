"""Time the 3.0 Browse (ui/browse_view.QuickBrowsePage), the page Home's See all opens.

    .venv/bin/python tools/bench_browse.py switch [--results 50] [--runs 10]
    .venv/bin/python tools/bench_browse.py idle [--results 50] [--seconds 10]

Everything runs on the test fixtures (tests/ui_fakes.py: generated pictures, no network) in a new
temporary folder; your own AniGUI data and settings are never read. AniList's browse is replaced by
one that answers with --results shows (50: what AniListClient.browse asks for), one in ten 18+, and
answers only when the bench says, so a choice and its answer are timed apart. The window is real and
visible at 1280×800, New look on: measure on a quiet Mac with the window in front (macOS slows
windows it hides).

What is measured:
- switch: from an action until Browse's next frame is painted into the window ("handled": until the
  page has dealt with it; "rendered": until Qt Quick has drawn that frame, before it's on the window).
  "choice → placeholders": a genre chip, a season, a year, a format or a sort chosen while AniList
  hasn't answered; each frame is checked to draw the 16 placeholders and no card.
  "answer → grid": from AniList's answer reaching the page (its callback on the UI thread) until the
  frame that draws the cards; each frame is checked to draw the cards the answer should. It doesn't
  include the wait for more choices (browse_view.CHOICE_WAIT_MS) before AniList is asked.
  "choice → AniList asked": from the choice until AniList's browse is called on a worker thread, the
  wait for more choices included. "choice → shows": from the choice until the frame that draws the
  answer's cards, with AniList answering at once (a choice whose request went out while the bench
  still held AniList isn't counted).
  "open Browse (first time)": Home's See all on Trending, which makes the page; "open Browse": See all
  again from Home, Trending and This season in turn. To the first frame painted (placeholders or
  cards), the page's fade-in from Home (motion.crossfade, 320 ms) still going.
- idle: process CPU time / wall time, and frames drawn by Browse, with Browse open and still: its
  cards drawn and their pictures in.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
W, H = 1280, 800
ADJECTIVES = ("Crimson", "Silent", "Starlit", "Hollow", "Golden", "Velvet", "Iron", "Paper", "Neon", "Frozen")
NOUNS = ("Lantern", "Academy", "Garden", "Blade", "Courier", "Requiem", "Orchard", "Detective", "Kingdom", "Tide")
FORMATS = ("TV", "TV", "TV", "MOVIE", "ONA", "OVA")
CHOICES = ("genre", "season", "year", "format", "sort")


def parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("mode", choices=("switch", "idle"))
    p.add_argument("--results", type=int, default=50, help="shows in each AniList answer")
    p.add_argument("--runs", type=int, default=10, help="switch: times round every choice, the first untimed")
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


def pump(seconds: float) -> None:
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def cpu_seconds() -> float:
    t = os.times()
    return t.user + t.system


def answer(count: int) -> list:
    """AniList's answer: `count` shows, each with a cover and its colour; one in ten 18+."""
    from core.anilist import Media
    return [Media(90_000 + i, None, None, f"{ADJECTIVES[i % 10]} {NOUNS[i // 10 % 10]}", None, (),
                  f"fake://cover/{i % 12}", f"#{(i * 2654435761) % 0xFFFFFF:06x}", None, "", 12, "FINISHED",
                  FORMATS[i % len(FORMATS)], ("Action",), None, None, 2000 + i % 27, is_adult=i % 10 == 9)
            for i in range(count)]


class AniList:
    """AniListClient.browse that answers only when released (hold on), else at once."""

    def __init__(self, ctx) -> None:
        self.hold = False
        self.waiting: list[threading.Event] = []
        self.asked = 0
        self.asked_at = 0.0                    # perf_counter when last asked
        ctx.catalog.anilist.browse = self.browse

    def browse(self, **_kwargs):          # a worker thread
        self.asked += 1
        self.asked_at = time.perf_counter()
        if self.hold:
            gate = threading.Event()
            self.waiting.append(gate)
            gate.wait(10)
        return answer(ARGS.results)

    def release(self) -> None:
        while self.waiting:
            self.waiting.pop(0).set()


def window():
    """The whole window on its own data, New look on, Home open."""
    os.environ["ANIGUI_HOME"] = tempfile.mkdtemp(prefix="anigui-bench-browse-")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    import ui_fakes
    from ui import theme
    from ui.main_window import MainWindow
    theme.apply_theme(app)
    ctx = ui_fakes.fake_context(Path(os.environ["ANIGUI_HOME"]))
    anilist = AniList(ctx)
    print(f"data folder: {os.environ['ANIGUI_HOME']} (temporary); load average {os.getloadavg()[0]:.1f} on "
          f"{os.cpu_count()} cores")
    ctx.set_pref("new_look", True)
    win = MainWindow(ctx)
    win.resize(W, H)
    win.show()
    win.raise_()
    win.activateWindow()
    pump(1.5)
    return ctx, win, anilist


class Frames:
    """When Browse's next frame after a mark is painted into the window: Qt Quick renders it, then the
    page paints it."""

    def __init__(self, page) -> None:
        from PySide6.QtCore import QEvent, QEventLoop, QObject, Qt, QTimer
        self.t0 = 0.0
        self.rendered: float | None = None
        self.painted: float | None = None
        self.last_rendered = 0.0                 # ms from the mark to Qt Quick's render, last wait()
        self.loop = QEventLoop()
        self.guard = QTimer(singleShot=True, interval=2000)
        self.guard.timeout.connect(self.loop.quit)
        outer = self

        class Paints(QObject):
            def eventFilter(self, _obj, event):
                if event.type() == QEvent.Type.Paint and outer.t0 and outer.rendered is not None \
                        and outer.painted is None:
                    outer.painted = time.perf_counter()
                    outer.loop.quit()
                return False
        self.filter = Paints()
        page.installEventFilter(self.filter)
        page.quickWindow().afterRendering.connect(self._rendered, Qt.ConnectionType.DirectConnection)

    def _rendered(self) -> None:
        if self.t0 and self.rendered is None:
            self.rendered = time.perf_counter()

    def mark(self, t0: float | None = None) -> None:
        self.t0, self.rendered, self.painted = t0 or time.perf_counter(), None, None

    def wait(self) -> float | None:
        """ms from the mark to the frame painted; None if none came within 2 s."""
        if self.painted is None:
            self.guard.start()
            self.loop.exec()
            self.guard.stop()
        t0, self.t0 = self.t0, 0.0
        if self.painted is None:
            return None
        self.last_rendered = (self.rendered - t0) * 1000
        return (self.painted - t0) * 1000


def drawn(page) -> tuple[int, int]:
    """(cards, placeholders) QML draws."""
    from PySide6.QtQuick import QQuickItem
    root = page.rootObject()

    def walk(item):
        for child in item.childItems():
            yield child
            yield from walk(child)
    grid = root.findChild(QQuickItem, "grid")
    cards = sum(1 for i in walk(grid) if i.metaObject().className().startswith("PosterCard") and i.isVisible())
    footer = root.findChild(QQuickItem, "placeholders")
    held = sum(1 for i in footer.childItems() if i.metaObject().className().startswith("QQuickColumn")
               and i.isVisible()) if footer is not None else 0
    return cards, held


# -- switch -------------------------------------------------------------------------------------------------

def run_switch() -> None:
    from dataclasses import replace
    from ui.browse_view import BROWSE_SORTS, PLACEHOLDERS, browse_view
    from ui.mature import hiding
    ctx, win, anilist = window()
    home = win.quick_home

    t0 = time.perf_counter()
    home.seeAllRequested.emit("trending")
    page = win.browse
    frames = Frames(page)
    frames.mark(t0)
    first_open = frames.wait()
    made = page.model.get("title") == "Trending"
    pump(2.0)                                   # the first pictures made, every fade over
    model = page.model
    answered_at: list[tuple[float, float]] = []      # (reached the page, handled)
    listening = [False]
    real = model._answered

    def timed(reply):                           # AniList's answer reaches the page
        if listening[0]:
            frames.mark()
        real(reply)
        if listening[0]:
            answered_at.append((frames.t0, time.perf_counter()))
    model._answered = timed

    def chosen(kind: str, run: int):
        """Each pass starts from Trending's choices (See all again), and each choice changes them."""
        q = model.query
        if kind == "genre":
            return lambda: model.toggleGenre(("Action", "Drama", "Comedy")[run % 3])
        if kind == "season":
            return lambda: model.chooseSeason(("SPRING", "FALL", "WINTER")[run % 3])
        if kind == "year":
            return lambda: model.choose(replace(q, year=(2024, 2019, 2011)[run % 3]))
        if kind == "format":
            return lambda: model.choose(replace(q, format=("MOVIE", "TV", "ONA")[run % 3]))
        return lambda: model.choose(replace(q, sort=sorts[run % len(sorts)]))

    timed_ms: dict[str, list[float]] = {"choice → placeholders": [], "answer → grid": [], "open Browse": [],
                                        "choice → AniList asked": [], "choice → shows": []}
    held_out = 0
    handled: dict[str, list[float]] = {k: [] for k in timed_ms}
    rendered: dict[str, list[float]] = {k: [] for k in timed_ms}
    wrong = missing = 0
    shown = len(browse_view(model.remote, hiding(ctx)).cards)
    sorts = [value for _label, value in BROWSE_SORTS if value != "TRENDING_DESC"]
    for run in range(ARGS.runs):
        for kind in CHOICES:
            anilist.hold = True
            frames.mark()
            t0 = frames.t0
            chosen(kind, run)()
            h = (time.perf_counter() - t0) * 1000
            ms = frames.wait()
            if drawn(page) != (0, PLACEHOLDERS):
                wrong += 1
            elif ms is None:
                missing += 1
            elif run:
                handled["choice → placeholders"].append(h)
                timed_ms["choice → placeholders"].append(ms)
                rendered["choice → placeholders"].append(frames.last_rendered)
            anilist.hold = False
            let_go = time.perf_counter()
            answered_at.clear()
            listening[0] = True
            anilist.release()
            while not answered_at:
                pump(0.005)
            listening[0] = False
            h = (answered_at[0][1] - answered_at[0][0]) * 1000
            ms = frames.wait()
            if drawn(page)[1] != 0 or not drawn(page)[0] or len(page.cards.items) != shown:
                wrong += 1
            elif ms is None:
                missing += 1
            elif run:
                handled["answer → grid"].append(h)
                timed_ms["answer → grid"].append(ms)
                rendered["answer → grid"].append(frames.last_rendered)
                if anilist.asked_at > let_go:                    # asked after the bench let AniList go
                    timed_ms["choice → AniList asked"].append((anilist.asked_at - t0) * 1000)
                    timed_ms["choice → shows"].append((answered_at[0][0] - t0) * 1000 + ms)
                else:
                    held_out += 1
            pump(0.25)
        for where in ("season", "trending"):                        # Home, then See all again
            win.open_tab("home")
            pump(0.5)
            frames.mark()
            t0 = frames.t0
            home.seeAllRequested.emit(where)
            h = (time.perf_counter() - t0) * 1000
            ms = frames.wait()
            if win.stack.currentWidget() is not page:
                wrong += 1
            elif ms is None:
                missing += 1
            elif run:
                handled["open Browse"].append(h)
                timed_ms["open Browse"].append(ms)
                rendered["open Browse"].append(frames.last_rendered)
            pump(0.5)
    rate = page.screen().refreshRate() or 60.0
    print(f"\nswitch: {ARGS.runs - 1} timed passes (one untimed first), {ARGS.results} shows an answer, "
          f"{shown} of them shown (18+ hidden); {wrong} frames drew the wrong thing, {missing} drew no frame "
          f"within 2 s; AniList asked {anilist.asked} times ({held_out} choices asked while held, not in "
          f"choice → shows); screen {rate:.0f} Hz. "
          f"The first See all made the page: {first_open:.0f} ms to its first frame painted"
          f"{'' if made else ' (WRONG PAGE)'}\n")
    table([[name, *spread(handled[name])[:1], *spread(rendered[name])[:1], *spread(values)]
           for name, values in timed_ms.items()],
          ["action → (ms)", "handled", "rendered", "painted median", "p95", "max", "n"])
    allp = [v for name, values in timed_ms.items() if not name.startswith("choice → ") or name.endswith("placeholders")
            for v in values]
    print(f"  painted within 100 ms: {sum(1 for v in allp if v <= 100)} of {len(allp)}")
    ctx.shutdown()


# -- idle ---------------------------------------------------------------------------------------------------

def run_idle() -> None:
    from PySide6.QtCore import Qt
    ctx, win, _anilist = window()
    rows = []
    frames = [0]
    for case, where in (("Trending", "trending"), ("This season", "season")):
        win.quick_home.seeAllRequested.emit(where)
        page = win.browse
        if case == "Trending":
            page.quickWindow().afterRendering.connect(lambda: frames.__setitem__(0, frames[0] + 1),
                                                      Qt.ConnectionType.DirectConnection)
        pump(4.0)                                     # the answer, the pictures in, every fade over
        frames[0] = 0
        c0, t0 = cpu_seconds(), time.perf_counter()
        pump(ARGS.seconds)
        wall = time.perf_counter() - t0
        rows.append([case, len(page.cards.items), f"{(cpu_seconds() - c0) / wall * 100:.1f}", frames[0]])
        win.open_tab("home")
        pump(1.0)
    print(f"\nidle: Browse open and still, {ARGS.seconds:.0f} s each, {ARGS.results} shows an answer, {W}×{H}\n")
    table(rows, ["case", "cards", "CPU %", "Browse frames"])
    ctx.shutdown()


if __name__ == "__main__":
    {"switch": run_switch, "idle": run_idle}[ARGS.mode]()
