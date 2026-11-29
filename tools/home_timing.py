"""Time one launch of AniGUI until Home's visible posters have faded in. Writes a JSON report.

Started by tools/run_home_timing.py. It runs main.main() with timing wrappers added in this
process only. Settings come from an INI copy and ANIGUI_HOME points at a copy of the data,
so a real profile is only read.

env: HT_SPAWN  time.time() when the runner started this process
     HT_REPO   the checkout to launch
     HT_OUT    where to write the JSON report
     HT_SETTINGS  the INI file to use as AniGUI's settings
     HT_PROFILE=1  also write a cProfile of the UI thread to HT_OUT.prof (don't report its times)
     HT_SAMPLE=1   record the UI thread's Python stack whenever it is busy for more than 30 ms
"""
import os
import sys
import time

T0 = float(os.environ.get("HT_SPAWN") or time.time())
EV: list[dict] = []


def ms() -> float:
    return round((time.time() - T0) * 1000, 1)


def mark(ev: str, **kw) -> None:
    EV.append({"t": ms(), "ev": ev, **kw})


mark("python_started")
REPO = os.environ["HT_REPO"]
sys.path.insert(0, REPO)
os.chdir(REPO)

import json
import resource
import threading
import traceback

PROF = None
if os.environ.get("HT_PROFILE"):
    import cProfile
    PROF = cProfile.Profile()
    PROF.enable()

import main as app_main
from PySide6.QtCore import QEvent, QObject, QSettings, QTimer
from PySide6.QtWidgets import QApplication

import ui.context as uictx
from core.anilist import AniListClient
from core.store import Store
from core.tasks import TaskRunner
from ui import cards as ucards
from ui import images as uimages
from ui import theme
from ui.home_page import HomePage
from ui.main_window import MainWindow
mark("imported")

INI = os.environ["HT_SETTINGS"]
uictx.QSettings = lambda *_a, **_k: QSettings(INI, QSettings.Format.IniFormat)


def timed(owner, name, label=None):
    orig = getattr(owner, name)

    def f(*a, **k):
        s = ms()
        try:
            return orig(*a, **k)
        finally:
            mark("step", name=label or name, start=s, dur=round(ms() - s, 1))
    setattr(owner, name, f)


# -- startup steps and stylesheet passes -------------------------------------------------------
_orig_apply = theme.apply_theme


def apply_theme(app):
    before = app.styleSheet()
    s = ms()
    _orig_apply(app)
    mark("apply_theme", start=s, dur=round(ms() - s, 1), restyled=app.styleSheet() != before)


theme.apply_theme = apply_theme
timed(uictx.AppContext, "create", "AppContext.create")
timed(MainWindow, "__init__", "MainWindow()")
timed(MainWindow, "start", "window.start")

# -- libmpv: which thread loads it, and how long it takes ---------------------------------------
from core import libmpv
_orig_libmpv_load = libmpv.load
_UI_THREAD = threading.get_ident()


def libmpv_load(*a, **k):
    loaded = libmpv._lib is not None
    s = ms()
    try:
        return _orig_libmpv_load(*a, **k)
    finally:
        if not loaded:
            mark("libmpv_load", start=s, dur=round(ms() - s, 1), ui_thread=threading.get_ident() == _UI_THREAD,
                 caller=sys._getframe(1).f_code.co_qualname)


libmpv.load = libmpv_load

# -- AniList calls -----------------------------------------------------------------------------
_tl = threading.local()
_orig_cache_get = Store.cache_get_json


def cache_get_json(self, key):
    v = _orig_cache_get(self, key)
    _tl.hit = v is not None
    return v


Store.cache_get_json = cache_get_json
_orig_query = AniListClient._query


def _query(self, query, variables, ttl, *a, **k):
    _tl.hit = False
    s = ms()
    try:
        return _orig_query(self, query, variables, ttl, *a, **k)
    finally:
        mark("anilist", start=s, dur=round(ms() - s, 1), cached=getattr(_tl, "hit", False), ttl=ttl)


AniListClient._query = _query

# -- Home's handlers, and background results handled on the UI thread ----------------------------
for name in ("load_remote", "refresh_local", "_on_trending", "_on_season", "_on_because"):
    orig = getattr(HomePage, name)

    def wrap(orig=orig, name=name):
        def f(self, *a, **k):
            s = ms()
            try:
                return orig(self, *a, **k)
            finally:
                mark("home", fn=name, start=s, dur=round(ms() - s, 1))
        return f
    setattr(HomePage, name, wrap())

CALLBACKS: list[dict] = []
_orig_on_done = TaskRunner._on_done


def _on_done(self, task_id, result):
    cb = self._callbacks.get(task_id)
    s = ms()
    try:
        return _orig_on_done(self, task_id, result)
    finally:
        d = ms() - s
        if d > 5 and cb and cb[0]:
            CALLBACKS.append({"t": s, "dur": round(d, 1), "fn": getattr(cb[0], "__qualname__", repr(cb[0]))})


TaskRunner._on_done = _on_done

# -- images: when each was asked for, read or downloaded, decoded, and shown --------------------
REQ: dict[tuple, dict] = {}
_orig_pixmap = uimages.ImageLoader.pixmap
_orig_load = uimages.load_cropped


def pixmap(self, url, w, h):
    if url and w > 0 and h > 0:
        key = (url, int(w), int(h))
        if key not in self._cache and key not in self._pending and url not in self._failed and key not in REQ:
            caller = sys._getframe(1).f_code.co_qualname
            if caller in ("ImageLoader.prefetch", "ImageLoader.blurred"):
                caller = ("prefetch:" if caller.endswith("prefetch") else "") + sys._getframe(2).f_code.co_qualname
            REQ[key] = {"url": url, "w": int(w), "h": int(h), "req": ms(), "caller": caller}
    return _orig_pixmap(self, url, w, h)


class _CoverProbe:
    def __init__(self, covers, rec):
        self.covers, self.rec = covers, rec

    def get(self, url):
        if not getattr(self.covers, "_ht_wrapped", False):
            orig_fetch = self.covers.fetcher

            def fetcher(u, orig_fetch=orig_fetch):
                s = ms()
                try:
                    return orig_fetch(u)
                finally:
                    _tl.rec["fetch_ms"] = round(ms() - s, 1)
            self.covers.fetcher = fetcher
            self.covers._ht_wrapped = True
        _tl.rec = self.rec
        s = ms()
        path = self.covers.get(url)
        self.rec["get_ms"] = round(ms() - s, 1)
        self.rec["disk_hit"] = "fetch_ms" not in self.rec
        return path


def load_cropped(covers, url, w, h, dpr):
    rec = REQ.get((url, int(w), int(h)), {})
    rec["work_start"] = ms()
    try:
        return _orig_load(_CoverProbe(covers, rec), url, w, h, dpr)
    finally:
        rec["work_end"] = ms()


uimages.load_cropped = load_cropped
uimages.ImageLoader.pixmap = pixmap
_orig_done = uimages.ImageLoader._done
_orig_fail = uimages.ImageLoader._fail


def _done(self, key, img, dpr):
    s = ms()
    try:
        return _orig_done(self, key, img, dpr)
    finally:
        if key in REQ:
            REQ[key]["done"] = s


def _fail(self, key):
    if key in REQ:
        REQ[key]["failed"] = ms()
    return _orig_fail(self, key)


uimages.ImageLoader._done = _done
uimages.ImageLoader._fail = _fail

# A card draws "final" once its poster has fully faded in; the last non-final draw is the
# last frame before every visible poster is fully shown.
DRAWS = {"final": 0, "not_final": 0, "last_not_final": 0.0}
FINAL_AT: dict[str, float] = {}     # card -> when it was first drawn finished (poster in, faded in)
_orig_draw = ucards.CardDelegate._draw


def _draw(self, p, r, card, hover, lift, view):
    final = _orig_draw(self, p, r, card, hover, lift, view)
    if not card.is_skeleton:
        DRAWS["final" if final else "not_final"] += 1
        if not final:
            DRAWS["last_not_final"] = ms()
        elif card.cover:
            FINAL_AT.setdefault(card.key, ms())
    return final


ucards.CardDelegate._draw = _draw

# -- once the window shows: first paint, UI stalls, and the finish line ----------------------------
STALLS: list[dict] = []
SAMPLES: list[dict] = []
_last = [time.perf_counter()]
_state: dict = {}
QUIET = 3000
DEADLINE = float(os.environ.get("HT_TIMEOUT", "60")) * 1000


class FirstPaint(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Paint and obj.isWidgetType() and obj.window() is _state["window"]:
            mark("first_paint")
            QApplication.instance().removeEventFilter(self)
        return False


def tick():
    t = time.perf_counter()
    gap = (t - _last[0]) * 1000
    if gap > 50:
        STALLS.append({"t": ms(), "gap": round(gap, 1)})
    _last[0] = t


def sampler(ui_id):
    while True:
        time.sleep(0.004)
        if (time.perf_counter() - _last[0]) * 1000 > 30:
            f = sys._current_frames().get(ui_id)
            if f is not None:
                stack = [f"{fs.filename.split('/')[-1]}:{fs.lineno} {fs.name}" for fs in traceback.extract_stack(f)][-8:]
                SAMPLES.append({"t": ms(), "stack": stack})


def check():
    window = _state["window"]
    rows_in = {e["fn"] for e in EV if e["ev"] == "home"} >= {"_on_trending", "_on_season"}
    reqs = [r for r in REQ.values() if r["caller"].startswith("CardDelegate")]
    open_ = [r for r in reqs if "done" not in r and "failed" not in r]
    last = max([r.get("done", r.get("failed", 0)) for r in reqs] + [0])
    timed_out = ms() > DEADLINE
    settled = ms() - max([last, DRAWS["last_not_final"], *FINAL_AT.values()]) > QUIET
    if (rows_in and FINAL_AT and not open_ and settled) or timed_out:
        app = QApplication.instance()
        ru = resource.getrusage(resource.RUSAGE_SELF)
        out = {"events": EV, "images": list(REQ.values()), "stalls": STALLS, "draws": DRAWS, "final_at": FINAL_AT,
               "callbacks": CALLBACKS, "samples": SAMPLES, "timed_out": timed_out, "end": ms(),
               "cpu_s": round(ru.ru_utime + ru.ru_stime, 2), "dpr": app.devicePixelRatio(),
               "window": [window.width(), window.height()],
               "home_visible": window.stack.currentWidget() is window.home,
               "toplevels": [w.metaObject().className() for w in app.topLevelWidgets() if w.isVisible()]}
        with open(os.environ["HT_OUT"], "w") as fh:
            json.dump(out, fh, indent=1)
        if PROF is not None:
            PROF.disable()
            PROF.dump_stats(os.environ["HT_OUT"] + ".prof")
        window.close()                  # as when you quit: what the app saves for next time
        os._exit(0)


_orig_show = MainWindow.show


def show(self):
    s = ms()
    _state["window"] = self
    app = QApplication.instance()
    _state["first_paint"] = FirstPaint()
    app.installEventFilter(_state["first_paint"])
    _orig_show(self)
    self.raise_()
    self.activateWindow()       # measure in front: macOS throttles windows it can't see
    mark("step", name="window.show", start=s, dur=round(ms() - s, 1))
    _last[0] = time.perf_counter()
    for interval, fn in ((5, tick), (50, check)):
        timer = QTimer(self, interval=interval)
        timer.timeout.connect(fn)
        timer.start()
    QTimer.singleShot(0, lambda: mark("event_loop_running"))
    if os.environ.get("HT_SAMPLE"):
        threading.Thread(target=sampler, args=(threading.get_ident(),), daemon=True).start()


MainWindow.show = show
sys.argv = [sys.argv[0]]
app_main.main()
