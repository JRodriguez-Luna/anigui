"""The built-in player on a real Mac: first frame after Play, CPU while playing, and (3.0 player)
how the controls fade. Plays a local clip through AniGUI's real Play path (Session, control
socket, PlayerHost), so the stream lookup is skipped and the player's own work is what's timed.

    .venv/bin/python tools/qt_player_bench.py run --player new --clip clip1080.mp4 --out new.json
    .venv/bin/python tools/qt_player_bench.py run --player old --clip clip1080.mp4 --out old.json
    .venv/bin/python tools/qt_player_bench.py iina --clip clip1080.mp4 --out iina.json
    .venv/bin/python tools/qt_player_bench.py run --player new --clip clip1080.mp4 --modes shots/ --out modes.json

`run` starts AniGUI from this checkout on a copy of your data (ANIGUI_HOME, an INI copy of your
settings: your real ones are only read), window 1280×800 and in front. It records:
  - Play → mpv's loadfile → first frame (mpv's "playback restart", the same for both players)
  - the controls fading after the mouse stops (3.0 player: when they start to fade, when gone)
  - CPU of the whole app (mpv included) over --seconds of playing, decoding, dropped frames
`iina` opens the clip in IINA and samples IINA's CPU the same way (then quits IINA).
`--modes DIR` (3.0 player) instead goes through the player's places once it plays: the floating
window and back, full screen and back, the mini-player (Home); for each it checks new video
frames keep arriving and saves a screenshot in DIR.
Run it with the window visible: macOS doesn't draw windows it can't see, so a covered one reads
about 3 points low (a run like that ends with an error). "Sharper picture" is off unless you add
--sharper, whatever your own setting: its shaders cost several points, and IINA doesn't run them.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WARM_S = 8          # after the first frame, before CPU is counted


def cpu_seconds_of(pid: int) -> float:
    out = subprocess.run(["ps", "-o", "time=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    parts = [float(x) for x in out.replace("-", ":").split(":")] if out else [0.0]
    total = 0.0
    for part in parts:
        total = total * 60 + part
    return total


def iina(clip: Path, seconds: float, out: Path) -> int:
    cli = "/Applications/IINA.app/Contents/MacOS/iina-cli"      # muted and looped, like the AniGUI runs
    # --no-stdin: without it iina-cli, run from a script, makes IINA wait for a video on stdin
    launcher = subprocess.Popen([cli, "--no-stdin", "--mpv-mute=yes", "--mpv-loop-file=inf",
                                 "--mpv-resume-playback=no", str(clip)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pid = None
    for _ in range(50):
        found = subprocess.run(["pgrep", "-x", "IINA"], capture_output=True, text=True).stdout.split()
        if found:
            pid = int(found[0])
            break
        time.sleep(0.2)
    if pid is None:
        raise SystemExit("IINA didn't start")
    time.sleep(WARM_S)
    c0, t0 = cpu_seconds_of(pid), time.monotonic()
    time.sleep(seconds)
    c1, t1 = cpu_seconds_of(pid), time.monotonic()
    subprocess.run(["pkill", "-x", "IINA"])
    launcher.terminate()
    result = {"player": "iina", "cpu_percent": round(100 * (c1 - c0) / (t1 - t0), 1), "seconds": round(t1 - t0, 1)}
    if result["cpu_percent"] < 2:                  # IINA isn't playing: don't report it as a number
        result["error"] = "IINA wasn't playing (under 2 % CPU)"
    out.write_text(json.dumps(result, indent=1))
    print(result)
    return 0


def run(player: str, clip: Path, seconds: float, out: Path, modes: Path | None = None, sharper: bool = False) -> int:
    """Prepare a copy of your data and settings, then run AniGUI in a child process (this file, --child)."""
    py = ROOT / ".venv" / "bin" / "python"
    if not py.exists():
        py = Path.home() / "Development" / "anigui" / ".venv" / "bin" / "python"
    work = Path(tempfile.mkdtemp(prefix="anigui-player-bench-"))
    sys.path.insert(0, str(ROOT / "tools"))
    import run_home_timing as homes
    homes.prepare(work / "home", cold=False)
    ini = work / "settings.ini"
    homes.export_settings(py, ini, plain=False)
    code = ("import sys;from PySide6.QtCore import QSettings;s=QSettings(sys.argv[1],QSettings.Format.IniFormat);"
            "s.setValue('player','anigui');s.setValue('new_player',sys.argv[2]=='new');s.setValue('autoplay',False);"
            "s.setValue('media_keys',False);s.setValue('sharper',sys.argv[3]=='1');s.sync()")     # (your ⏯ key stays yours)
    subprocess.run([py, "-c", code, str(ini), player, "1" if sharper else "0"], check=True)
    env = {**os.environ, "ANIGUI_HOME": str(work / "home"), "QB_SETTINGS": str(ini), "QB_PLAYER": player,
           "QB_MODES": str(modes.resolve()) if modes else "",
           "QB_CLIP": str(clip.resolve()), "QB_SECONDS": str(seconds), "QB_OUT": str(out.resolve())}
    p = subprocess.run([py, str(Path(__file__).resolve()), "child"], env=env, cwd=str(ROOT), timeout=seconds + 120)
    shutil.rmtree(work, ignore_errors=True)
    if not out.exists():
        raise SystemExit(f"the run didn't finish ({p.returncode})")
    print(json.loads(out.read_text()))
    return 0


def child() -> int:
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    import main as app_main
    from PySide6.QtCore import QEvent, QPointF, QSettings, QTimer, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    import ui.context as uictx
    from core import libmpv
    from core.ani_cli import StreamInfo
    from ui import playback
    from ui.main_window import MainWindow

    ini = os.environ["QB_SETTINGS"]
    uictx.QSettings = lambda *_a, **_k: QSettings(ini, QSettings.Format.IniFormat)
    clip, seconds, out = os.environ["QB_CLIP"], float(os.environ["QB_SECONDS"]), Path(os.environ["QB_OUT"])
    t: dict[str, float] = {}
    result: dict = {"player": os.environ["QB_PLAYER"], "clip": Path(clip).name}

    def now() -> float:
        return time.monotonic()

    # the clip instead of a stream lookup, through the rest of Play as it is
    def locate(self, job):
        job.found_by = "a clip on this Mac (bench)"
        QTimer.singleShot(0, lambda: job.cancelled or self._deliver(job, StreamInfo(clip, None, "Bench clip")))
    playback.StreamResolver._locate = locate

    import core.player as cplayer
    orig_options = cplayer.embedded_options

    def embedded_options(*a, **k):                # muted (still decoded): no sound on your Mac
        opts, url = orig_options(*a, **k)
        return {**opts, "mute": "yes", "loop-file": "inf"}, url       # (and looped: the clip is short)
    cplayer.embedded_options = embedded_options

    orig_command = libmpv.Mpv.command

    def command(self, *args):
        if args and args[0] == "loadfile" and "loadfile" not in t:
            t["loadfile"] = now()
        return orig_command(self, *args)
    libmpv.Mpv.command = command
    orig_events = libmpv.Mpv.events

    def events(self):
        for kind, data in orig_events(self):
            if kind == "restart" and "loadfile" in t and "first_frame" not in t:
                t["first_frame"] = now()
            yield kind, data
    libmpv.Mpv.events = events

    def finish(error: str = "") -> None:
        result["error"] = error
        if "play" in t:
            for k in ("loadfile", "first_frame"):
                if k in t:
                    result[f"play_to_{k}_s"] = round(t[k] - t["play"], 3)
            if "loadfile" in t and "first_frame" in t:
                result["loadfile_to_first_frame_s"] = round(t["first_frame"] - t["loadfile"], 3)
        out.write_text(json.dumps(result, indent=1))
        os._exit(0)

    def mpv_of(host):
        return getattr(host.video, "mpv", None)

    def start_playing(win) -> None:
        win.resize(1280, 800)
        win.raise_()
        win.activateWindow()
        show = (win.ctx.store.continue_watching(limit=1) or [None])[0]
        if show is None:
            return finish("no show in Continue Watching to play")
        win.open_item(show.show)
        t["play"] = now()
        win.playback.play(show.show.anime_id, show.show.title, show.last.episode, start=0.01)   # not your resume point
        wait_first_frame(win)

    def wait_first_frame(win, tries=[0]) -> None:
        tries[0] += 1
        if "first_frame" in t:
            result["window"] = [win.width(), win.height()]
            result["player_size"] = [win.player_host.width(), win.player_host.height()]
            result["mode"] = win.player_host.mode
            if os.environ.get("QB_MODES"):
                return QTimer.singleShot(3000, lambda: go_through_modes(win))
            return QTimer.singleShot(int(WARM_S * 1000), lambda: fade_then_cpu(win))
        if tries[0] > 300:
            return finish("no first frame in 30 s")
        QTimer.singleShot(100, lambda: wait_first_frame(win))

    def fade_then_cpu(win) -> None:
        host = win.player_host
        root = host.video.rootObject() if hasattr(host.video, "rootObject") else None
        chrome = root.findChild(QObject, "chrome") if root is not None else None
        target = host.video if chrome is not None else host.controls
        for dx in (0, 7):                     # a mouse move, sent to the player (your pointer stays put)
            pos = QPointF(target.width() / 2 + dx, target.height() / 2)
            QApplication.sendEvent(target, QMouseEvent(QEvent.Type.MouseMove, pos, target.mapToGlobal(pos),
                                                       Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                                       Qt.KeyboardModifier.NoModifier))
        moved = now()
        fade: dict[str, float] = {}

        def watch() -> None:
            op = chrome.property("opacity") if chrome is not None else getattr(host.controls, "alpha", None)
            if op is not None and op >= 0.99:
                fade["shown"] = True                       # back on screen after the move
            if op is not None and fade.get("shown"):
                if op < 0.99 and "start" not in fade:
                    fade["start"] = now() - moved
                if op <= 0.001 and "end" not in fade:
                    fade["end"] = now() - moved
            if "end" in fade or now() - moved > 6:
                result["controls_fade_start_s"] = round(fade["start"], 3) if "start" in fade else None
                result["controls_fade_end_s"] = round(fade["end"], 3) if "end" in fade else None
                return measure_cpu(win)
            QTimer.singleShot(10, watch)
        watch()

    def measure_cpu(win) -> None:
        renders = [0]
        qw = getattr(win.player_host.video, "quickWindow", None)
        if qw is not None:                        # 3.0 player: how often Qt Quick draws
            qw().afterRendering.connect(lambda: renders.__setitem__(0, renders[0] + 1))
        item = getattr(win.player_host.video, "item", None)
        frames0 = item.frames if item is not None else 0
        asks = [0]
        if item is not None:                      # how often mpv asks to be redrawn
            item.frameReady.connect(lambda: asks.__setitem__(0, asks[0] + 1))
        seen: list[bool] = []
        look = QTimer(win, interval=250)
        look.timeout.connect(lambda: seen.append(bool(win.windowHandle() and win.windowHandle().isExposed())))
        look.start()
        ru0, t0 = resource.getrusage(resource.RUSAGE_SELF), now()
        m = mpv_of(win.player_host)
        drops0 = int((m.get_double("frame-drop-count") or 0) + (m.get_double("decoder-frame-drop-count") or 0)) if m else 0

        def done() -> None:
            ru1, t1 = resource.getrusage(resource.RUSAGE_SELF), now()
            cpu = (ru1.ru_utime + ru1.ru_stime) - (ru0.ru_utime + ru0.ru_stime)
            result["cpu_percent"] = round(100 * cpu / (t1 - t0), 1)
            if qw is not None:
                result["quick_renders_per_s"] = round(renders[0] / (t1 - t0), 1)
                result["video_frames_per_s"] = round((item.frames - frames0) / (t1 - t0), 1)
                result["mpv_redraw_asks_per_s"] = round(asks[0] / (t1 - t0), 1)
            result["seconds"] = round(t1 - t0, 1)
            result["sharper"] = bool(win.ctx.pref("sharper"))
            result["window_visible_percent"] = round(100 * sum(seen) / max(1, len(seen)))
            m2 = mpv_of(win.player_host)
            if m2 is None or not m2.handle or m2.get("pause") == "yes":
                return finish("the player wasn't playing when the measurement ended")
            if m2 is not None:
                result["decoding"] = m2.get("hwdec-current")
                result["dropped"] = int((m2.get_double("frame-drop-count") or 0)
                                        + (m2.get_double("decoder-frame-drop-count") or 0)) - drops0
                result["video"] = f"{m2.get('video-params/w')}x{m2.get('video-params/h')}"
            finish("" if result["window_visible_percent"] >= 95 else "the window was covered: run it again")
        QTimer.singleShot(int(seconds * 1000), done)

    def go_through_modes(win) -> None:
        """The floating window and back, full screen and back, the mini-player: does the picture
        keep coming, and what does each look like."""
        host = win.player_host
        shots = Path(os.environ["QB_MODES"])
        shots.mkdir(parents=True, exist_ok=True)
        steps = [("theater", lambda: None), ("pop", lambda: host._action("popout")),
                 ("back-in", lambda: host._action("popin")), ("full", lambda: host._action("full")),
                 ("full-off", lambda: host._action("full")), ("mini", lambda: win.go(win.home)),
                 ("stop", host.close_player)]
        report: list = []

        def step(i: int = 0) -> None:
            if i == len(steps):
                result["modes"] = report
                return finish()
            name, do = steps[i]
            do()
            if name == "stop":                          # mpv and its renderer close without a crash
                def stopped() -> None:
                    report.append({"step": "stop", "active": host.active})
                    step(i + 1)
                return QTimer.singleShot(2000, stopped)
            item = host.video.item
            before = item.frames

            def check() -> None:
                m = item.mpv
                host.video.poke()
                shot = host.video.grabFramebuffer()
                shot.save(str(shots / f"{i}-{name}.png"))
                report.append({"step": name, "mode": host.mode, "size": [host.video.width(), host.video.height()],
                               "new_frames_in_2s": item.frames - before, "vid": m.get("vid") if m else None})
                step(i + 1)
            QTimer.singleShot(2000, check)
        step()

    from PySide6.QtCore import QObject
    orig_start = MainWindow.start

    def start(self):
        orig_start(self)
        QTimer.singleShot(2500, lambda: start_playing(self))
    MainWindow.start = start
    sys.argv = [sys.argv[0]]
    return app_main.main()


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "child":
        return child()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["run", "iina"])
    ap.add_argument("--player", choices=["new", "old"], default="new")
    ap.add_argument("--clip", type=Path, required=True)
    ap.add_argument("--seconds", type=float, default=40)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--sharper", action="store_true", help="with Sharper picture on")
    ap.add_argument("--modes", type=Path, help="3.0 player: go through its places, screenshots here")
    a = ap.parse_args()
    if a.what == "iina":
        return iina(a.clip.resolve(), a.seconds, a.out)
    return run(a.player, a.clip, a.seconds, a.out, a.modes, a.sharper)


if __name__ == "__main__":
    sys.exit(main())
