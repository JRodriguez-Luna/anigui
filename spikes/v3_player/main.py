"""AniGUI 3.0 player spike: mpv inside Qt Quick, with the glass controls and a live readout.

    python spikes/v3_player/main.py                 # your most recent Continue Watching episode
    python spikes/v3_player/main.py <file or URL>   # anything mpv can play

The readout's numbers are written to spikes/v3_player/results.txt when you close the window.
Nothing here touches AniGUI's data except reading Continue Watching (and the usual lookup cache).
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from PySide6.QtCore import Property, QObject, QTimer, Qt, QUrl, Signal  # noqa: E402
from PySide6.QtGui import QGuiApplication, QSurfaceFormat  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface  # noqa: E402

from core.cpu import own_cpu_seconds  # noqa: E402

import mpv_item  # noqa: E402,F401  pyflakes: ignore (registers MpvItem with QML)


class Spike(QObject):
    """The readout's text, for QML."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._v = {"title": "Starting…", "lookup": "–", "firstFrame": "–", "cpu": "–", "uiFps": "–", "status": ""}
        self.samples: dict[str, list[float]] = {"cpu": [], "uiFps": []}

    def set(self, **kw) -> None:
        self._v.update(kw)
        self.changed.emit()

    def _get(name, changed=changed):  # noqa: N805
        return Property(str, lambda self: self._v[name], notify=changed)

    title = _get("title")
    lookup = _get("lookup")
    firstFrame = _get("firstFrame")
    cpu = _get("cpu")
    uiFps = _get("uiFps")
    status = _get("status")


def use_opengl() -> None:
    """Qt Quick on OpenGL (mpv draws with OpenGL); 4.1 core on a Mac so VideoToolbox frames
    go straight to the picture, as in 2.0.1."""
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)
    if sys.platform == "darwin":
        fmt = QSurfaceFormat()
        fmt.setVersion(4, 1)
        fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        QSurfaceFormat.setDefaultFormat(fmt)


def latest_episode():
    """(StreamInfo, title, start) for the newest Continue Watching entry, the 2.x way (ani-cli)."""
    from core.ani_cli import resolve_stream
    from core.catalog import Catalog
    from core.store import Store
    store = Store()
    items = store.continue_watching(1)
    if not items:
        raise RuntimeError("Continue Watching is empty: pass a file or URL instead.")
    item = items[0]
    show, last = item.show, item.last
    req = Catalog(store).play_request(show.anime_id, last.episode, title=show.title)
    info = resolve_stream(req)
    start = 0.0 if last.completed else max(0.0, (last.position or 0) - 3)
    return info, f"{show.title} · Episode {last.episode}", start


def main() -> int:
    # The threaded render loop froze with mpv's Python callbacks (see mpv_item.py);
    # --threaded tries it anyway.
    if "--threaded" not in sys.argv:
        os.environ["QSG_RENDER_LOOP"] = "basic"
    use_opengl()
    app = QGuiApplication(sys.argv)
    spike = Spike()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("spike", spike)
    # SPIKE_BARE=1: only the video and the readout, no controls (measuring what the controls cost)
    engine.load(QUrl.fromLocalFile(str(HERE / ("Bare.qml" if os.environ.get("SPIKE_BARE") else "Player.qml"))))
    if not engine.rootObjects():
        return 1
    win: QQuickWindow = engine.rootObjects()[0]
    video = win.findChild(QObject, "video")
    win.sceneGraphInvalidated.connect(video.release_gl, Qt.ConnectionType.DirectConnection)

    # -- what to play ----------------------------------------------------------------------
    arg = next((a for a in sys.argv[1:] if not a.startswith("-")), None)

    def start_playing(info_url: str, referrer: str, title: str, start: float, opts=None, tracks=None) -> None:
        spike.set(title=title, status="")
        video.open(info_url, referrer, start, opts, tracks)

    if arg:
        start_playing(arg if "://" in arg else str(Path(arg).resolve()), "", Path(arg).name if "://" not in arg else arg[:60], 0.0)
        spike.set(lookup="(none: a link was given)")
    else:
        spike.set(title="Finding your episode…", status="Looking up the stream the 2.x way (ani-cli)…")
        done: dict = {}

        def work() -> None:
            t0 = time.monotonic()
            try:
                done["result"] = latest_episode()
            except Exception as exc:  # noqa: BLE001 (shown in the window)
                done["error"] = str(exc)
            done["seconds"] = time.monotonic() - t0

        threading.Thread(target=work, daemon=True).start()

        def check() -> None:
            if "seconds" not in done:
                QTimer.singleShot(100, check)
                return
            spike.set(lookup=f"{done['seconds']:.2f} s  (ani-cli, the 2.x way)")
            if "error" in done:
                spike.set(title="Couldn't get the episode", status=done["error"])
                return
            from core.player import embedded_options, embedded_tracks
            info, title, start = done["result"]
            opts, url = embedded_options(info, title)
            opts.pop("idle", None)
            start_playing(url, info.referrer or "", title, start, opts, embedded_tracks(info))

        QTimer.singleShot(100, check)

    video.firstFrame.connect(lambda s: spike.set(firstFrame=f"{s:.2f} s  (load → first frame)"))

    # -- live numbers ------------------------------------------------------------------------
    frames = {"n": 0}
    win.frameSwapped.connect(lambda: frames.__setitem__("n", frames["n"] + 1), Qt.ConnectionType.DirectConnection)
    last = {"cpu": own_cpu_seconds(), "t": time.monotonic()}

    def tick() -> None:
        now, cpu = time.monotonic(), own_cpu_seconds()
        dt = max(1e-6, now - last["t"])
        pct = (cpu - last["cpu"]) / dt * 100
        fps = frames["n"] / dt
        frames["n"] = 0
        last.update(cpu=cpu, t=now)
        spike.samples["cpu"].append(pct)
        spike.samples["uiFps"].append(fps)
        st = video.property("stats") or {}
        if "rendersPerSec" in st:
            spike.samples.setdefault("renders", []).append(float(st["rendersPerSec"]))
            spike.samples.setdefault("video", []).append(float(st["videoPerSec"]))
        spike.set(cpu=f"{pct:5.1f} %", uiFps=f"{fps:5.1f}")

    meter = QTimer(interval=1000)
    meter.timeout.connect(tick)
    meter.start()

    def write_results() -> None:
        def avg(xs):
            xs = xs[5:] or xs          # skip the first seconds (loading)
            return sum(xs) / len(xs) if xs else 0.0
        stats = video.property("stats") or {}
        lines = [
            f"AniGUI 3.0 player spike · {time.strftime('%Y-%m-%d %H:%M')} · {sys.platform}",
            f"title        {spike.title}",
            f"lookup       {spike.lookup}",
            f"first frame  {spike.firstFrame}",
            f"CPU avg      {avg(spike.samples['cpu']):.1f} % over {len(spike.samples['cpu'])} s",
            f"UI fps avg   {avg(spike.samples['uiFps']):.1f}",
            f"video        {stats.get('size', '?')} {stats.get('codec', '')} @ {stats.get('fps', '?')} fps",
            f"decoding     {stats.get('hwdec', '?')}",
            f"render loop  {os.environ.get('QSG_RENDER_LOOP', 'threaded')}",
            f"dropped      {stats.get('drops', '?')}",
            f"renders/s    {avg(spike.samples.get('renders', [])):.1f} (new video frames/s {avg(spike.samples.get('video', [])):.1f})",
            f"variant      {os.environ.get('SPIKE_VARIANT', 'default')}"
            + ("  (time-pos observed every frame, 2.x style)" if os.environ.get("SPIKE_OBSERVE") else ""),
        ]
        text = "\n".join(lines)
        name = os.environ.get("SPIKE_VARIANT")
        (HERE / (f"results-{name}.txt" if name else "results.txt")).write_text(text + "\n")
        print(text, flush=True)

    app.aboutToQuit.connect(write_results)
    seconds = next((float(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--quit-after=")), None)
    if seconds:
        QTimer.singleShot(int(seconds * 1000), app.quit)
    shot = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--screenshot=")), None)
    if shot:
        at = next((float(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--shot-at=")), 4.0)
        QTimer.singleShot(int(at * 1000), lambda: win.grabWindow().save(shot))
    rc = app.exec()
    # mpv's renderer must go before mpv itself: closing the window frees it (render thread),
    # then mpv is shut down.
    player = video.mpv
    video._poll.stop()
    del engine
    app.processEvents()
    if player is not None:
        player.close()
    return rc


if __name__ == "__main__":
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    sys.exit(main())
