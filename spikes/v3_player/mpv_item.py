"""mpv inside Qt Quick (3.0 spike): a QQuickFramebufferObject that mpv draws into.

Qt Quick's scene graph draws everything on the graphics chip. The spike runs Qt Quick's
single-thread ("basic") render loop: with the threaded loop, mpv's threads calling back into
Python froze playback after about a second (seen on Linux, 2026-11-27). Rendering on its own
thread needs those callbacks in native code: a small C++ helper, measured later in 3.0.
"""

from __future__ import annotations

import os
import time

from PySide6.QtCore import Property, QTimer, Qt, Signal, Slot
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickFramebufferObject, QQuickOpenGLUtils

from core import libmpv

QML_IMPORT_NAME = "AniGUI.Spike"
QML_IMPORT_MAJOR_VERSION = 1


class _Renderer(QQuickFramebufferObject.Renderer):
    """Lives on Qt Quick's render thread; the OpenGL context is current in render()."""

    def __init__(self, item: "MpvItem") -> None:
        super().__init__()
        self.item = item
        self.gl: libmpv.GlRenderer | None = None
        self._size = (0, 0)
        item._renderer = self

    def release(self) -> None:
        """Render thread, OpenGL context current (the window's sceneGraphInvalidated)."""
        if self.gl is not None:
            self.gl.close()
            self.gl = None

    def render(self) -> None:
        item = self.item
        if item.mpv is None or not item.mpv.handle or os.environ.get("SPIKE_VONULL") or item.underlay:
            return
        if self.gl is None:
            self.gl = libmpv.GlRenderer(item.mpv, libmpv.gl_proc_address())
            self.gl.on_update(item.frameReady.emit)
            item.renderReady.emit()
        fbo = self.framebufferObject()
        item._renders += 1
        flags = self.gl.update_flags()
        size = (fbo.width(), fbo.height())
        # Only draw when mpv has a new picture (or the size changed): the framebuffer keeps
        # the last one, so a redraw for the controls costs no video work.
        if flags & libmpv.RENDER_UPDATE_FRAME or size != self._size:
            self._size = size
            self.gl.render(fbo.handle(), fbo.width(), fbo.height(), flip_y=False, update=False)
            QQuickOpenGLUtils.resetOpenGLState()      # mpv leaves its own GL state behind
            item._frames_drawn += 1


@QmlElement
class MpvItem(QQuickFramebufferObject):
    frameReady = Signal()        # from an mpv thread
    renderReady = Signal()       # from the render thread, once
    wakeup = Signal()            # from an mpv thread
    positionChanged = Signal()
    durationChanged = Signal()
    pausedChanged = Signal()
    statsChanged = Signal()
    firstFrame = Signal(float)   # seconds from loadfile to the first frame on screen

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.mpv: libmpv.Mpv | None = None
        self._source = ""
        self._referrer = ""
        self._start = 0.0
        self._position = 0.0
        self._duration = 0.0
        self._paused = False
        self._frames_drawn = 0
        self._renders = 0
        self._last_counts = (0, 0, time.monotonic())
        self._loaded_at: float | None = None
        self._first_frame_s: float | None = None
        self._stats: dict = {}
        self._renderer: _Renderer | None = None
        # SPIKE_UNDERLAY=1: mpv draws straight into the window, under everything Qt Quick draws,
        # instead of into a texture that Qt then shows (one window draw per video frame, not two).
        self.underlay = bool(os.environ.get("SPIKE_UNDERLAY"))
        self._gl_under: libmpv.GlRenderer | None = None
        self.frameReady.connect(self.update, Qt.ConnectionType.QueuedConnection)
        self.wakeup.connect(self._drain, Qt.ConnectionType.QueuedConnection)
        self.renderReady.connect(self._load, Qt.ConnectionType.QueuedConnection)
        self._pos_timer = QTimer(self, interval=250)
        self._pos_timer.timeout.connect(self._read_position)
        self._poll = QTimer(self, interval=1000)
        self._poll.timeout.connect(self._read_stats)

    # -- Qt Quick --------------------------------------------------------------------------

    def createRenderer(self):
        return _Renderer(self)

    # -- what QML sets and reads -----------------------------------------------------------

    def _get_position(self) -> float:
        return self._position

    def _get_duration(self) -> float:
        return self._duration

    def _get_paused(self) -> bool:
        return self._paused

    def _get_stats(self) -> dict:
        return self._stats

    position = Property(float, _get_position, notify=positionChanged)
    duration = Property(float, _get_duration, notify=durationChanged)
    paused = Property(bool, _get_paused, notify=pausedChanged)
    stats = Property("QVariantMap", _get_stats, notify=statsChanged)

    def open(self, source: str, referrer: str = "", start: float = 0.0, options: dict | None = None,
             tracks: list | None = None) -> None:
        """Start mpv now; the file loads once Qt Quick has a place for it to draw."""
        opts = {"vo": "libmpv", "hwdec": "auto-safe", "keep-open": "yes", "osc": "no",
                "input-default-bindings": "no", "terminal": "no", "ytdl": "no"}
        opts.update(options or {})
        for pair in filter(None, os.environ.get("SPIKE_MPV", "").split(",")):   # measuring: extra mpv options
            key, _, value = pair.partition("=")
            opts[key.strip()] = value.strip()
        novideo = bool(os.environ.get("SPIKE_VONULL"))   # measuring: mpv's own cost, no picture
        if novideo:
            opts["vo"] = "null"
        self.mpv = libmpv.Mpv(opts)
        self.mpv.on_wakeup(self.wakeup.emit)
        watched = [("duration", libmpv.FORMAT_DOUBLE), ("pause", libmpv.FORMAT_FLAG)]
        if os.environ.get("SPIKE_OBSERVE"):        # 2.x style: an event for every frame
            watched.append(("time-pos", libmpv.FORMAT_DOUBLE))
        else:                                       # 3.0: read the position 4 times a second
            self._pos_timer.start()
        for i, (name, fmt) in enumerate(watched, start=1):
            self.mpv.observe(i, name, fmt)
        self._source, self._referrer, self._start = source, referrer, start
        self._tracks = list(tracks or [])
        self._poll.start()
        if novideo:
            QTimer.singleShot(0, self._load)
        elif self.underlay:
            win = self.window()
            self.setVisible(False)                 # the texture would cover the picture
            win.beforeRenderPassRecording.connect(self._draw_under, Qt.ConnectionType.DirectConnection)
            self.frameReady.disconnect()
            self.frameReady.connect(win.update, Qt.ConnectionType.QueuedConnection)
            win.update()
        else:
            self.update()

    def _load(self) -> None:
        if not self._source or self.mpv is None:
            return
        if self._referrer:
            self.mpv.set("referrer", self._referrer)
        if self._start:
            self.mpv.set("start", f"{self._start:.1f}")
        self._loaded_at = time.monotonic()
        self.mpv.command("loadfile", self._source)
        self._source = ""

    def _drain(self) -> None:
        if self.mpv is None or not self.mpv.handle:
            return
        for kind, data in self.mpv.events():
            if kind == "property":
                name, value = data
                if name == "time-pos" and value is not None:
                    self._position = value
                    self.positionChanged.emit()
                elif name == "duration" and value is not None:
                    self._duration = value
                    self.durationChanged.emit()
                elif name == "pause" and value is not None:
                    self._paused = bool(value)
                    self.pausedChanged.emit()
            elif kind == "loaded" and getattr(self, "_tracks", None):
                for cmd, url, flag in self._tracks:
                    self.mpv.command(cmd, url, flag)
                self._tracks = []
            elif kind == "restart" and self._loaded_at is not None and self._first_frame_s is None:
                self._first_frame_s = time.monotonic() - self._loaded_at
                self.firstFrame.emit(self._first_frame_s)

    def _read_position(self) -> None:
        if self.mpv is None or not self.mpv.handle:
            return
        pos = self.mpv.get_double("time-pos")
        if pos is not None and abs(pos - self._position) >= 0.05:
            self._position = pos
            self.positionChanged.emit()

    def _read_stats(self) -> None:
        m = self.mpv
        if m is None or not m.handle:
            return
        self._stats = {
            "hwdec": m.get("hwdec-current") or "none",
            "drops": int(m.get_double("frame-drop-count") or 0) + int(m.get_double("decoder-frame-drop-count") or 0),
            "fps": round(m.get_double("estimated-vf-fps") or 0, 1),
            "size": f"{m.get('width') or '?'}×{m.get('height') or '?'}",
            "codec": m.get("video-codec") or "",
            "videoFramesDrawn": self._frames_drawn,
        }
        renders, drawn, t = self._last_counts
        now = time.monotonic()
        dt = max(1e-6, now - t)
        self._stats["rendersPerSec"] = round((self._renders - renders) / dt, 1)
        self._stats["videoPerSec"] = round((self._frames_drawn - drawn) / dt, 1)
        self._last_counts = (self._renders, self._frames_drawn, now)
        self.statsChanged.emit()

    # -- what the controls call ------------------------------------------------------------

    @Slot()
    def togglePause(self) -> None:
        if self.mpv:
            self.mpv.command("cycle", "pause")

    @Slot(float)
    def seekBy(self, seconds: float) -> None:
        if self.mpv:
            self.mpv.command_async("seek", f"{seconds}", "relative")

    @Slot(float)
    def seekTo(self, seconds: float) -> None:
        if self.mpv:
            self.mpv.command_async("seek", f"{max(0.0, seconds)}", "absolute")

    @Slot(float)
    def setVolume(self, volume: float) -> None:
        if self.mpv:
            self.mpv.set("volume", f"{volume:.0f}")

    def _draw_under(self) -> None:
        """Render thread, inside the window's render pass, before Qt Quick draws its items."""
        if self.mpv is None or not self.mpv.handle:
            return
        win = self.window()
        if self._gl_under is None:
            self._gl_under = libmpv.GlRenderer(self.mpv, libmpv.gl_proc_address())
            self._gl_under.on_update(self.frameReady.emit)
            self.renderReady.emit()
        self._renders += 1
        if self._gl_under.update_flags() & libmpv.RENDER_UPDATE_FRAME:
            self._frames_drawn += 1
        win.beginExternalCommands()
        fbo = libmpv.current_framebuffer()
        dpr = win.effectiveDevicePixelRatio()
        libmpv.plain_gl_state(win.width() * dpr, win.height() * dpr)
        self._gl_under.render(fbo, int(win.width() * dpr), int(win.height() * dpr), flip_y=fbo == 0, update=False)
        win.endExternalCommands()

    def release_gl(self) -> None:
        """Connect to the window's sceneGraphInvalidated (direct): mpv's renderer goes first."""
        if self._renderer is not None:
            self._renderer.release()
        if self._gl_under is not None:
            self._gl_under.close()
            self._gl_under = None

    def close(self) -> None:
        self._poll.stop()
        self._pos_timer.stop()
        if self.mpv is not None:
            mpv, self.mpv = self.mpv, None
            mpv.close()
