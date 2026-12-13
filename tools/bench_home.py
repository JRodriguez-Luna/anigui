"""Time the 3.0 Home (ui/home_view.QuickHomePage) beside the 2.x one (ui/home_page.HomePage).

    .venv/bin/python tools/bench_home.py launch [--runs 5]       # spawn → Home painted, both looks, taking turns
    .venv/bin/python tools/bench_home.py idle [--seconds 10]     # CPU with Home open and still: holiday off, snow on
    .venv/bin/python tools/bench_home.py scroll [--speed 1500]   # frame intervals scrolling Home down and back up

Everything runs on the test fixtures (tests/ui_fakes.py: invented shows, generated pictures, no
network) in a new temporary folder; your own AniGUI data and settings are never read. The window is
real and visible at 1280×800: measure on a quiet Mac with the window in front (macOS slows windows it
hides).

What is measured:
- launch: AniGUI started as a new process (main.main(), as the app starts) with a Home snapshot and
  every picture already on disk, the way an everyday launch finds them. Each look launches once
  untimed first (it prepares its pictures), then the looks take turns. "first frame": from the
  spawn to Home's first paint into the window (2.x: its hero painting; 3.0: the Qt Quick view putting
  a rendered frame with Home's rows on the window). "pictures in": to the first frame in which every
  picture on screen is drawn finished (3.0: each Picture's image loaded and faded in, and on the
  window; 2.x: the last poster on screen drawn at full opacity).
- idle: process CPU time / wall time while nothing moves, and frames Qt Quick drew.
- scroll: Home moved down to its end and back at a steady speed, once per screen refresh as a
  trackpad moves it; the interval between frames Qt Quick rendered.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
W, H = 1280, 800


def parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("mode", choices=("launch", "idle", "scroll", "_child"))
    p.add_argument("--runs", type=int, default=5, help="launch: timed launches of each look")
    p.add_argument("--seconds", type=float, default=10.0, help="idle: how long to watch each case")
    p.add_argument("--speed", type=float, default=1500.0, help="scroll: pixels a second")
    p.add_argument("--look", choices=("2x", "3.0"), help=argparse.SUPPRESS)
    p.add_argument("--home", help=argparse.SUPPRESS)
    p.add_argument("--out", help=argparse.SUPPRESS)
    return p.parse_args()


ARGS = parse()


def table(rows: list[list], head: list[str]) -> None:
    cells = [head] + [[str(c) for c in r] for r in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(head))]
    for k, r in enumerate(cells):
        print("  ".join(c.rjust(w) if i else c.ljust(w) for i, (c, w) in enumerate(zip(r, widths))))
        if k == 0:
            print("  ".join("-" * w for w in widths))


def summary(values: list) -> str:
    values = [v for v in values if v is not None]
    if not values:
        return "–"
    return f"{statistics.median(values):.0f} (min {min(values):.0f}, max {max(values):.0f})"


def p99(values: list[float]) -> float:
    v = sorted(values) or [0.0]
    return v[min(len(v) - 1, int(0.99 * len(v)))]


# -- launch: the parent ------------------------------------------------------------------------------

def prepare(home: Path) -> None:
    """A data folder like an everyday one: your shows (the fixture's), and the Home snapshot."""
    env = {**os.environ, "ANIGUI_HOME": str(home), "QT_QPA_PLATFORM": "offscreen"}
    code = (
        "import sys; sys.path[:0] = [sys.argv[1], sys.argv[1] + '/tests']\n"
        "from PySide6.QtWidgets import QApplication; app = QApplication([])\n"
        "import ui_fakes; from core import paths, home_snapshot, recommend\n"
        "ctx = ui_fakes.fake_context(paths.data_dir())\n"
        "for aid, i in ((ui_fakes.slug(ui_fakes.SHOWS[0][0], 0), 0), (ui_fakes.slug(ui_fakes.SHOWS[4][0], 4), 4),\n"
        "                (ui_fakes.slug(ui_fakes.SHOWS[9][0], 9), 9)):\n"
        "    ctx.store.set_anilist_match(aid, 500 + i, 1.0)\n"
        "a = ctx.catalog.anilist\n"
        "home_snapshot.save(paths.data_dir(), a.trending(per_page=24), a.season(per_page=24),\n"
        "                   recommend.because_rows(ctx.store, a.related))\n"
        "ctx.shutdown()\n")
    subprocess.run([sys.executable, "-c", code, str(ROOT)], env=env, check=True)
    cli = home / "data" / "bin" / "ani-cli"                  # Setup only asks its version (as verify-anigui does)
    cli.parent.mkdir(parents=True, exist_ok=True)
    cli.write_text('#!/bin/sh\nif [ "$1" = "-V" ]; then echo "5.1.8"; else exit 1; fi\n')
    cli.chmod(0o755)


def launch_once(home: Path, look: str, out: Path) -> dict:
    out.unlink(missing_ok=True)
    env = {**os.environ, "ANIGUI_HOME": str(home), "HB_SPAWN": repr(time.time())}
    subprocess.run([sys.executable, str(Path(__file__).resolve()), "_child", "--look", look, "--home", str(home),
                    "--out", str(out)], env=env, timeout=120, capture_output=True, text=True)
    if not out.exists():
        raise SystemExit(f"the {look} launch wrote no result")
    return json.loads(out.read_text())


def run_launch() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="anigui-bench-home-"))
    home = tmp / "home"
    prepare(home)
    print(f"data folder: {tmp} (temporary); load average {os.getloadavg()[0]:.1f} on {os.cpu_count()} cores")
    results: dict[str, list[dict]] = {"2x": [], "3.0": []}
    for run in range(ARGS.runs + 1):              # run 0: untimed, each look prepares its pictures
        for look in ("2x", "3.0"):
            r = launch_once(home, look, tmp / "result.json")
            if r.get("windows") != ["MainWindow"]:
                print(f"  {look} #{run}: something else opened too: {r.get('windows')}", flush=True)
            if run:
                results[look].append(r)
                print(f"  {look} #{run}: first frame {r.get('first_frame') or -1:.0f} ms, "
                      f"pictures in {r.get('pictures_in') or -1:.0f} ms ({r.get('pictures', 0)} on screen)", flush=True)
            time.sleep(1.5)
    print(f"\nlaunch: spawn → Home, {ARGS.runs} runs each, taking turns, fixtures, snapshot and pictures on disk (ms)\n")
    rows = []
    for look, runs in results.items():
        rows.append([f"{look} Home", summary([r.get("first_frame") for r in runs]),
                     summary([r.get("pictures_in") for r in runs]),
                     summary([r.get("window_made") for r in runs]),
                     " ".join(f"{r['pictures_in']:.0f}" if r.get("pictures_in") else "–" for r in runs)])
    table(rows, ["look", "first frame", "pictures in", "window made", "pictures in, each run"])


# -- launch: the child (one AniGUI) ------------------------------------------------------------------

def child() -> None:
    t0 = float(os.environ["HB_SPAWN"])
    ms = lambda: round((time.time() - t0) * 1000, 1)      # noqa: E731
    out: dict = {"look": ARGS.look}
    os.chdir(ROOT)
    sys.argv = ["AniGUI"]
    import main as app_main
    from PySide6.QtCore import QEvent, QObject, QSettings, Qt, QTimer
    from PySide6.QtWidgets import QApplication

    import ui.context as uictx
    from core import http, paths
    from core.hianime import FetchResult, HianimeClient
    from ui import main_window
    from ui.images import ImageLoader

    ini = Path(ARGS.home) / f"settings-{ARGS.look}.ini"
    ini.write_text("[General]\n" + "".join(f"{k}={v}\n" for k, v in {
        "setup_done": "true", "welcomed": "true", "player": "anigui", "player_offer_seen": "true", "alerts": "false",
        "notify": "false", "check_updates": "false", "import_history": "false", "media_keys": "false",
        "holiday_theme": "off", "last_version": __import__("core").__version__,
        "new_look": "true" if ARGS.look == "3.0" else "false"}.items()))
    uictx.QSettings = lambda *_a, **_k: QSettings(str(ini), QSettings.Format.IniFormat)
    app_main.refresh_signer_agent = lambda: None             # never touch the signer's LaunchAgent

    def offline(*_a, **_k):
        raise OSError("Network is off (bench fixture).")
    http.request = http.open_stream = offline
    HianimeClient.fetch = lambda self, url, referer=None: FetchResult(6, None, "")

    def create(_cls):
        import ui_fakes
        ctx = ui_fakes.fake_context(paths.data_dir(), with_history=False)
        ctx.settings = QSettings(str(ini), QSettings.Format.IniFormat)
        return ctx
    uictx.AppContext.create = classmethod(create)

    shown: dict[str, float] = {}                             # 2.x: picture -> drawn at full opacity
    real_pixmap = ImageLoader.pixmap

    def pixmap(self, url, w, h):
        pm = real_pixmap(self, url, w, h)
        if pm is not None and url and url not in shown and self.alpha(url) >= 1:
            shown[url] = ms()
        return pm
    ImageLoader.pixmap = pixmap

    state = {"win": None}
    real_init = main_window.MainWindow.__init__

    def init(self, ctx):
        real_init(self, ctx)
        out["window_made"] = ms()
        state["win"] = self
        watch()                                              # (Qt Quick draws its first frame inside show())
    main_window.MainWindow.__init__ = init

    def finish() -> None:
        if ARGS.look == "2x" and shown:
            settled = [t for t in shown.values() if t <= out.get("first_frame", 0) + 3000]
            out["pictures_in"] = max(settled) if settled else None
            out["pictures"] = len(settled)
        out["windows"] = sorted(type(w).__name__ for w in QApplication.topLevelWidgets()
                                if w.isVisible() and w.width() > 1 and w.windowType() != Qt.WindowType.ToolTip)
        Path(ARGS.out).write_text(json.dumps(out))
        os._exit(0)                                          # (a dialog left open would hold app.exec)

    class FirstPaint(QObject):
        """The widget's first paint into the window: 2.x's hero; the 3.0 view putting its rendered
        frame on the window (once a frame with Home's rows has been rendered)."""
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Paint and "first_frame" not in out and (ARGS.look == "2x" or "rendered" in out):
                out["first_frame"] = ms()
                if "ready" in out:
                    out["pictures_in"] = out["first_frame"]
                    QTimer.singleShot(300, finish)
            return False

    def pending_pictures(page) -> int:
        todo, waiting, seen = [page.rootObject()], 0, 0
        view = page.rect()
        while todo:
            item = todo.pop()
            if not item.isVisible():
                continue
            todo.extend(item.childItems())
            if item.metaObject().className().startswith("Picture") and item.property("source"):
                rect = item.mapRectToScene(item.boundingRect()).toRect().intersected(view)
                up = item.parentItem()
                while up is not None and not rect.isEmpty():       # (a row's list clips the cards past its edge)
                    if up.clip():
                        rect = rect.intersected(up.mapRectToScene(up.boundingRect()).toRect())
                    up = up.parentItem()
                if rect.isEmpty():
                    continue
                seen += 1
                image = item.childItems()[0]
                if image.property("progress") < 1 or image.property("opacity") < 1:     # (status has no converter)
                    waiting += 1
        out["pictures"] = seen
        return waiting

    def watch() -> None:
        win = state["win"]
        if ARGS.look == "2x":
            win.home.hero.installEventFilter(keep.setdefault("paint", FirstPaint()))     # (always paints, at the top)
            QTimer.singleShot(5000, finish)
            return
        page = win.quick_home
        window = page.quickWindow()
        page.installEventFilter(keep.setdefault("paint", FirstPaint()))

        def frame():
            if not page.rows.items:
                return
            out.setdefault("rendered", ms())
            if "ready" not in out and pending_pictures(page) == 0:
                out["ready"] = ms()                          # a frame with every picture on screen finished
                if "first_frame" in out:
                    out["pictures_in"] = out["ready"]
                    QTimer.singleShot(300, finish)
        window.afterRendering.connect(frame)
        QTimer.singleShot(8000, finish)

    keep: dict = {}
    real_show = main_window.MainWindow.show

    def show(self):
        self.resize(W, H)
        real_show(self)
    main_window.MainWindow.show = show
    app_main.main()


# -- idle and scroll: in this process ------------------------------------------------------------------

def page_and_data(lists: int = 0):
    """The 3.0 Home on the fixtures, with `lists` of your lists as rows of their own (a long Home)."""
    os.environ["ANIGUI_HOME"] = tempfile.mkdtemp(prefix="anigui-bench-home-")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    import ui_fakes
    from core import holiday
    from ui import theme
    from ui.home_view import QuickHomePage
    from ui.playback import PlaybackController
    theme.apply_theme(app)
    holiday.CHRISTMAS_IDS = (501, 500, 502, 503)
    ctx = ui_fakes.fake_context(Path(os.environ["ANIGUI_HOME"]))
    for aid, i in ((ui_fakes.slug(ui_fakes.SHOWS[0][0], 0), 0), (ui_fakes.slug(ui_fakes.SHOWS[4][0], 4), 4),
                   (ui_fakes.slug(ui_fakes.SHOWS[9][0], 9), 9)):
        ctx.store.set_anilist_match(aid, 500 + i, 1.0)
    rows = []
    for n in range(lists):
        lid = ctx.store.create_list(f"List {n + 1}")
        for i in range(len(ui_fakes.SHOWS)):
            aid = ui_fakes.slug(ui_fakes.SHOWS[(i + n) % len(ui_fakes.SHOWS)][0], (i + n) % len(ui_fakes.SHOWS))
            ctx.store.upsert_show(aid, ui_fakes.SHOWS[(i + n) % len(ui_fakes.SHOWS)][0], f"fake://cover/{(i + n) % 12}")
            ctx.store.add_to_list(lid, aid)
        rows.append(f"list:{lid}:1")
    if rows:
        ctx.set_pref("home_rows", ",".join(rows))
    pb = PlaybackController(ctx)
    pb.warm = lambda *_a, **_k: None
    page = QuickHomePage(ctx, pb)
    page.resize(W, H)
    page.show()
    page.raise_()
    page.activateWindow()
    page.load_remote()
    page.refresh_local()
    return ctx, page


def pump(seconds: float) -> None:
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def cpu_seconds() -> float:
    t = os.times()
    return t.user + t.system


def run_idle() -> None:
    from ui import holiday_package, motion
    motion.set_reduce_motion(False)
    ctx, page = page_and_data()
    pump(4)                                                   # everything loaded, pictures in
    frames = [0]
    page.quickWindow().afterRendering.connect(lambda: frames.__setitem__(0, frames[0] + 1))
    rows = []
    for name, package, quiet in (("holiday off", None, None), ("Christmas: snow and lights", "christmas", None),
                                 ("Christmas, a video playing", "christmas", "video"),
                                 ("holiday off again", None, None)):
        page.set_holiday(holiday_package.package(package) if package else None)
        if quiet:
            motion.set_quiet(quiet, True)
        pump(2)
        frames[0] = 0
        c0, t0 = cpu_seconds(), time.perf_counter()
        pump(ARGS.seconds)
        wall = time.perf_counter() - t0
        rows.append([name, f"{(cpu_seconds() - c0) / wall * 100:.1f}", str(frames[0]), f"{frames[0] / wall:.0f}",
                     page.model.get("effects")])
        if quiet:
            motion.set_quiet(quiet, False)
    print(f"\nidle: 3.0 Home open and still, {ARGS.seconds:.0f} s each, fixtures, {W}×{H}\n")
    table(rows, ["case", "CPU %", "frames drawn", "frames/s", "effects"])
    ctx.shutdown()


def run_scroll() -> None:
    from PySide6.QtCore import Qt, QTimer
    ctx, page = page_and_data(lists=12)
    pump(6)
    lv = next(i for i in _items(page) if i.objectName() == "home")
    top = lv.property("originY") - lv.property("topMargin")
    end = lv.property("originY") + lv.property("contentHeight") + lv.property("bottomMargin") - lv.property("height")
    window = page.quickWindow()
    rate = page.screen().refreshRate() or 60.0
    budget = 1000 / rate
    step = ARGS.speed / rate
    frames: list[float] = []
    work: list[float] = []                 # each frame's own cost: polish (new rows), sync, render
    began: list[float] = []
    made: list[str] = []
    page.pictures.ready.connect(made.append)

    def frame():
        now = time.perf_counter()
        frames.append(now)
        if began:
            work.append((now - began.pop()) * 1000)
    window.afterAnimating.connect(lambda: began.append(time.perf_counter()), Qt.ConnectionType.DirectConnection)
    window.afterRendering.connect(frame, Qt.ConnectionType.DirectConnection)
    pos, direction = [top], [1]
    trips = [0]
    moves: list[float] = []                # moving the list: rows coming into view are made right here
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
        lv.setProperty("contentY", pos[0])
        moves.append((time.perf_counter() - m0) * 1000)
    driver.timeout.connect(move)
    t0 = time.perf_counter()
    driver.start()
    while driver.isActive():
        pump(0.2)
    wall = time.perf_counter() - t0
    gaps = [(b - a) * 1000 for a, b in zip(frames, frames[1:])]
    print(f"\nscroll: 3.0 Home, {len(page.rows.items)} rows, {end - top:,.0f} px down and back twice at "
          f"{ARGS.speed:,.0f} px/s, screen {rate:.0f} Hz ({budget:.1f} ms a frame), "
          f"{len(made)} pictures made while scrolling\n")
    table([[f"{len(frames)}", f"{wall:.1f}", f"{len(frames) / wall:.0f}", f"{statistics.median(gaps):.1f}" if gaps else "–",
            f"{p99(gaps):.1f}", f"{max(gaps, default=0):.1f}", f"{sum(1 for g in gaps if g > 1.5 * budget)}",
            f"{statistics.median(work):.1f} / {p99(work):.1f} / {max(work, default=0):.1f}" if work else "–",
            f"{statistics.median(moves):.1f} / {p99(moves):.1f} / {max(moves, default=0):.1f}" if moves else "–"]],
          ["frames", "seconds", "fps", "median ms", "p99 ms", "max ms", f"slow (> {1.5 * budget:.1f} ms)",
           "frame work ms (median / p99 / max)", "move ms (median / p99 / max)"])
    ctx.shutdown()


def _items(page):
    todo = [page.rootObject()]
    while todo:
        item = todo.pop()
        yield item
        todo.extend(item.childItems())


if __name__ == "__main__":
    {"launch": run_launch, "idle": run_idle, "scroll": run_scroll, "_child": child}[ARGS.mode]()
