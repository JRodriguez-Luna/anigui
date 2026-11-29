"""The 3.0 player in Qt Quick (design/3.0/screens/Player), behind "New player (preview)".

QuickPlayer is one QQuickWidget that takes both of the 2.x player's parts: the video
(VideoView) and the controls over it (PlayerControls). PlayerHost keeps deciding everything,
the way it always has (modes, the episode list, the menu, keys, the sleep timer, Moments), and
ui/playback.Session still drives mpv through its control socket, so progress, Skip intro and
Up next work as before. QuickPlayer only shows the state it's given (ui/qml/Player.qml) and
hands the clicks back as the same actions PlayerControls sent.

mpv draws into a Qt Quick framebuffer (MpvItem, from spikes/v3_player, measured in its
RESULTS.md). A QQuickWidget renders on the UI thread, so mpv's callbacks never reach Qt Quick
from another thread (the spike's threaded-render-loop freeze can't happen here).
"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QPointF, QRectF, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickFramebufferObject, QQuickOpenGLUtils, QQuickWindow, QSGRendererInterface
from PySide6.QtQuickWidgets import QQuickWidget

from core import libmpv

from . import theme

QML_DIR = Path(__file__).resolve().parent / "qml"
QML_IMPORT_NAME = "AniGUI.Video"
QML_IMPORT_MAJOR_VERSION = 1


def use_opengl() -> None:
    """mpv draws with OpenGL, so Qt Quick must too. Call before the first Qt Quick view."""
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)


# -- the video -----------------------------------------------------------------------------------

class _Renderer(QQuickFramebufferObject.Renderer):
    """Runs where Qt Quick renders (the UI thread, in a QQuickWidget), OpenGL context current."""

    def __init__(self, item: "MpvItem") -> None:
        super().__init__()
        self.item = item
        self.gl: libmpv.GlRenderer | None = None
        self._size = (0, 0)
        item._renderer = self

    def release(self) -> None:
        if self.gl is not None:
            if self.item.mpv is not None and self.item.mpv.handle:
                self.item._vid = self.item.mpv.get("vid")     # mpv turns the picture off without a renderer
            self.gl.close()
            self.gl = None

    def render(self) -> None:
        item = self.item
        if item.mpv is None or not item.mpv.handle:
            return
        if self.gl is None:
            self.gl = libmpv.GlRenderer(item.mpv, libmpv.gl_proc_address())
            self.gl.on_update(item.frameReady.emit)
            item.renderReady.emit()
        fbo = self.framebufferObject()
        size = (fbo.width(), fbo.height())
        # Draw only when mpv has a new picture or the size changed: the framebuffer keeps the
        # last one, so redrawing the controls costs no video work (spike RESULTS.md).
        if self.gl.update_flags() & libmpv.RENDER_UPDATE_FRAME or size != self._size:
            self._size = size
            self.gl.render(fbo.handle(), fbo.width(), fbo.height(), flip_y=False, update=False)
            QQuickOpenGLUtils.resetOpenGLState()
            item.frames += 1
            if item.first_frame_at is None and item.loaded_at is not None:
                item.first_frame_at = time.monotonic()
                item.firstFrame.emit(item.first_frame_at - item.loaded_at)


@QmlElement
class MpvItem(QQuickFramebufferObject):
    frameReady = Signal()        # from an mpv thread: a new picture
    renderReady = Signal()       # a renderer exists: the file can load
    wakeup = Signal()            # from an mpv thread: events waiting
    shutdown = Signal()
    firstFrame = Signal(float)   # seconds from loadfile to the first picture drawn

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.mpv: libmpv.Mpv | None = None
        self.url = ""
        self.tracks: list = []
        self._vid: str | None = None
        self._renderer: _Renderer | None = None
        self.frames = 0
        self.loaded_at: float | None = None
        self.first_frame_at: float | None = None
        self.frameReady.connect(self.update, Qt.ConnectionType.QueuedConnection)
        self.wakeup.connect(self._drain, Qt.ConnectionType.QueuedConnection)
        self.renderReady.connect(self._load, Qt.ConnectionType.QueuedConnection)

    def createRenderer(self):
        return _Renderer(self)

    def open(self, options: dict, url: str, tracks: list) -> None:
        """Start mpv now (its control socket opens at once); the file loads once there's a
        place to draw, the way VideoView did."""
        self.mpv = libmpv.Mpv(options)
        self.mpv.on_wakeup(self.wakeup.emit)
        self.url, self.tracks = url, list(tracks)
        self.update()

    def _load(self) -> None:
        if self.mpv is None or not self.mpv.handle:
            return
        if self.url:
            self.loaded_at = time.monotonic()
            self.mpv.command("loadfile", self.url)
            self.url = ""
        elif self._vid not in (None, "", "no"):           # a new renderer (another window): picture back on
            try:
                self.mpv.set("vid", self._vid)
            except libmpv.LibMpvError:
                self.mpv.set("vid", "auto")
            self._vid = None

    def _drain(self) -> None:
        if self.mpv is None or not self.mpv.handle:
            return
        for kind, _data in self.mpv.events():
            if kind == "loaded":
                QTimer.singleShot(3000, self._log_decoding)
                for cmd, url, flag in self.tracks:
                    self.mpv.command(cmd, url, flag)
                self.tracks = []
            elif kind == "shutdown":
                self.shutdown.emit()

    def _log_decoding(self) -> None:
        if self.mpv is not None and self.mpv.handle:
            print(f"video (3.0 player): decoding={self.mpv.get('hwdec-current')} "
                  f"size={self.mpv.get('video-params/w')}x{self.mpv.get('video-params/h')}", flush=True)

    def release_gl(self) -> None:
        if self._renderer is not None:
            self._renderer.release()

    def close(self) -> None:
        if self.mpv is not None:
            mpv, self.mpv = self.mpv, None
            mpv.close()


# -- the player ------------------------------------------------------------------------------------

def _prop(name: str, kind, default):
    """A property QML binds to (read-only there; PlayerState.set changes it)."""
    signal = Signal()

    def get(self):
        return self._values.get(name, default)
    return Property(kind, get, notify=signal), signal


class PlayerState(QObject):
    """What Player.qml sees as `player`: the state to show, and slots for what you did."""

    poked = Signal()                 # show the controls, start the 2.5 s again
    acted = Signal(str)
    seeked = Signal(float)
    skipped = Signal()
    answered = Signal(bool)          # Up next: play now / cancel
    dragged = Signal(float, float)
    moveWindow = Signal()
    wantFocus = Signal()

    showTitle, showTitleChanged = _prop("showTitle", str, "")
    episodeTitle, episodeTitleChanged = _prop("episodeTitle", str, "")
    title, titleChanged = _prop("title", str, "")
    position, positionChanged = _prop("position", float, -1.0)
    duration, durationChanged = _prop("duration", float, 0.0)
    buffered, bufferedChanged = _prop("buffered", float, 0.0)
    paused, pausedChanged = _prop("paused", bool, False)
    muted, mutedChanged = _prop("muted", bool, False)
    segments, segmentsChanged = _prop("segments", "QVariantList", [])
    skipLabel, skipLabelChanged = _prop("skipLabel", str, "")
    countdownSecs, countdownSecsChanged = _prop("countdownSecs", int, -1)
    countdownLabel, countdownLabelChanged = _prop("countdownLabel", str, "")
    nextTitle, nextTitleChanged = _prop("nextTitle", str, "")
    message, messageChanged = _prop("message", str, "")
    mode, modeChanged = _prop("mode", str, "theater")
    sleepText, sleepTextChanged = _prop("sleepText", str, "")
    menuOpen, menuOpenChanged = _prop("menuOpen", bool, False)
    accent, accentChanged = _prop("accent", str, "#FF7A3D")

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._values: dict = {}
        self.menu_rect: QRectF | None = None

    def get(self, name: str, default=None):
        return self._values.get(name, default)

    def set(self, name: str, value) -> None:
        if self._values.get(name, _MISSING) != value:
            self._values[name] = value
            getattr(self, name + "Changed").emit()

    @Slot(str)
    def act(self, name: str) -> None:
        self.acted.emit(name)

    @Slot(float)
    def seek(self, seconds: float) -> None:
        self.set("position", float(seconds))
        self.seeked.emit(float(seconds))

    @Slot()
    def skip(self) -> None:
        self.skipped.emit()

    @Slot(bool)
    def upNext(self, play: bool) -> None:
        self.answered.emit(play)

    @Slot(float, float)
    def drag(self, dx: float, dy: float) -> None:
        self.dragged.emit(dx, dy)

    @Slot()
    def systemMove(self) -> None:
        self.moveWindow.emit()

    @Slot()
    def focusHost(self) -> None:
        self.wantFocus.emit()

    @Slot(float, float, float, float)
    def menuAt(self, x: float, y: float, w: float, h: float) -> None:
        self.menu_rect = QRectF(x, y, w, h)


_MISSING = object()


class QuickPlayer(QQuickWidget):
    """The 3.0 player: video and controls in one Qt Quick view (see the module notes). It has
    VideoView's part (shutdown, close_engine) and PlayerControls' part (the attributes and
    signals PlayerHost uses), so PlayerHost can use it for both."""

    action = Signal(str)
    dragBy = Signal(QPointF)
    seekTo = Signal(float)
    skip = Signal()
    upNext = Signal(bool)
    shutdown = Signal()

    def __init__(self, options: dict | None, url: str, tracks: list, parent=None) -> None:
        if options is not None:
            use_opengl()
        super().__init__(parent)
        self.state = PlayerState(self)
        self.state.set("accent", theme.ACCENT)
        s = self.state
        s.acted.connect(self.action)
        s.seeked.connect(self.seekTo)
        s.skipped.connect(self.skip)
        s.answered.connect(self.upNext)
        s.dragged.connect(lambda dx, dy: self.dragBy.emit(QPointF(dx, dy)))
        s.moveWindow.connect(self._system_move)
        s.wantFocus.connect(lambda: self.parentWidget() is not None and self.parentWidget().setFocus())
        self.chip = ""                                   # (SUB/DUB: the 3.0 design leaves it out)
        self.alpha = 1.0                                 # (PlayerControls' fade; QML fades itself)
        self._segments: list = []
        self._countdown = None
        self._msg_timer = QTimer(self, singleShot=True)
        self._msg_timer.timeout.connect(lambda: s.set("message", ""))
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # keys go to PlayerHost, as before
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setClearColor(Qt.GlobalColor.black)
        self.engine().addImportPath(str(QML_DIR))
        self.rootContext().setContextProperty("player", s)
        self.setSource(QUrl.fromLocalFile(str(QML_DIR / "Player.qml")))
        for err in self.errors():
            print(f"player (3.0): {err.toString()}", flush=True)
        root = self.rootObject()
        self.item: MpvItem | None = root.findChild(MpvItem, "video") if root is not None else None
        if self.item is not None:
            self.item.shutdown.connect(self.shutdown)
            self.quickWindow().sceneGraphInvalidated.connect(self.item.release_gl, Qt.ConnectionType.DirectConnection)
            if options is not None:
                self.item.open(options, url, tracks)

    def _system_move(self) -> None:
        handle = self.window().windowHandle()
        if handle is not None:
            handle.startSystemMove()

    # -- VideoView's part ---------------------------------------------------------------------------

    @property
    def mpv(self):
        return self.item.mpv if self.item is not None else None

    def close_engine(self) -> None:
        if self.item is not None:
            self.item.close()

    # -- PlayerControls' part ---------------------------------------------------------------------------

    @property
    def title(self) -> str:
        return self.state.get("title", "")

    @title.setter
    def title(self, text: str) -> None:
        show, sep, episode = text.rpartition(" · ")
        self.state.set("title", text)
        self.state.set("showTitle", show if sep else text)
        self.state.set("episodeTitle", episode if sep else "")

    @property
    def position(self) -> float | None:
        p = self.state.get("position", -1.0)
        return None if p < 0 else p

    @position.setter
    def position(self, value: float | None) -> None:
        self.state.set("position", -1.0 if value is None else float(value))

    @property
    def duration(self) -> float | None:
        return self.state.get("duration", 0.0) or None

    @duration.setter
    def duration(self, value: float | None) -> None:
        self.state.set("duration", float(value or 0.0))

    @property
    def segments(self) -> list:
        return self._segments

    @segments.setter
    def segments(self, segs: list) -> None:
        self._segments = list(segs)
        self.state.set("segments", [[float(x.start), float(x.end)] for x in segs])

    @property
    def skip_label(self) -> str | None:
        return self.state.get("skipLabel") or None

    @skip_label.setter
    def skip_label(self, value: str | None) -> None:
        self.state.set("skipLabel", value or "")

    @property
    def countdown(self):
        return self._countdown

    @countdown.setter
    def countdown(self, value) -> None:
        self._countdown = value
        self.state.set("countdownLabel", value[0] if value else "")
        self.state.set("countdownSecs", int(value[1]) if value else -1)

    @property
    def next_title(self) -> str:
        return self.state.get("nextTitle", "")

    @next_title.setter
    def next_title(self, value: str) -> None:
        self.state.set("nextTitle", value or "")

    @property
    def mode(self) -> str:
        return self.state.get("mode", "theater")

    @mode.setter
    def mode(self, value: str) -> None:
        self.state.set("mode", value)

    @property
    def paused(self) -> bool:
        return self.state.get("paused", False)

    @property
    def muted(self) -> bool:
        return self.state.get("muted", False)

    @muted.setter
    def muted(self, value: bool) -> None:
        self.state.set("muted", bool(value))

    @property
    def sleep_text(self) -> str:
        return self.state.get("sleepText", "")

    @sleep_text.setter
    def sleep_text(self, value: str) -> None:
        self.state.set("sleepText", value or "")

    @property
    def menu_open(self) -> bool:
        return self.state.get("menuOpen", False)

    @menu_open.setter
    def menu_open(self, value: bool) -> None:
        self.state.set("menuOpen", bool(value))

    @property
    def _hits(self) -> dict:
        """Where the menu button is, so PlayerHost opens the menu next to it."""
        return {"btn:menu": self.state.menu_rect} if self.state.menu_rect is not None else {}

    def set_paused(self, paused: bool) -> None:
        self.state.set("paused", bool(paused))

    def set_buffered(self, seconds: float) -> None:
        self.state.set("buffered", float(seconds))

    def set_countdown(self, label: str, seconds: int) -> None:
        self.countdown = (label, seconds) if seconds >= 0 else None
        if self.countdown:
            self.poke()

    def show_message(self, text: str, ms: int) -> None:
        self.state.set("message", text)
        self._msg_timer.start(max(500, ms))

    def poke(self) -> None:
        self.state.poked.emit()

    def set_accent(self, hexcolor: str) -> None:
        self.state.set("accent", hexcolor)

    def update(self, *_args) -> None:
        """PlayerControls repainted itself on update(); QML redraws what its state changes."""
