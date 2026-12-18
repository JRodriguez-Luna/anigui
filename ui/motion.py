"""Small, quick animations: fades, short slides, hover lifts, loading shimmer.

Everything is either a snapshot of a widget faded over the live one (cheap: one pixmap)
or a painter reading an eased 0..1 value. Nothing animates for long, nothing blocks.

macOS's Reduce motion (System Settings > Accessibility > Display) is respected: slides,
lifts and shimmer are skipped, and only short fades remain (what Apple asks of apps).
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import subprocess
import sys
import time

from PySide6.QtCore import (
    QEasingCurve, QObject, QParallelAnimationGroup, QPoint, QPropertyAnimation, Qt, QTimer, QVariantAnimation,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QWidget

PAGE_MS = 220
FADE_MS = 240
SLIDE_PX = 10
EASE = QEasingCurve.Type.OutCubic

_reduce: bool | None = None


def reduce_motion() -> bool:
    """macOS's Reduce motion setting (read once). ANIGUI_REDUCE_MOTION=1/0 overrides it."""
    global _reduce
    if _reduce is None:
        env = os.environ.get("ANIGUI_REDUCE_MOTION")
        if env is not None:
            _reduce = env == "1"
        elif sys.platform == "darwin":
            try:
                out = subprocess.run(["defaults", "read", "com.apple.universalaccess", "reduceMotion"],
                                     capture_output=True, text=True, timeout=2)
                _reduce = out.stdout.strip() == "1"
            except (OSError, subprocess.SubprocessError):
                _reduce = False
        else:
            _reduce = False
    return _reduce


def set_reduce_motion(value: bool | None) -> None:
    """Tests: force it (None: read the setting again)."""
    global _reduce
    _reduce = value


# -- Low Power Mode (macOS 12+) ------------------------------------------------------------------

_low_power: bool | None = None
_low_power_listeners: list = []
_low_power_observer: object = None


def _system_low_power_mode() -> bool:
    """NSProcessInfo.isLowPowerModeEnabled, through Foundation and ctypes (no pmset parsing)."""
    if sys.platform != "darwin":
        return False
    try:
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc")
                                       or "/usr/lib/libobjc.A.dylib")
        ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Foundation.framework/Foundation")
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(
            ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value)
        send_bool = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(
            ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value)
        info_cls = objc.objc_getClass(b"NSProcessInfo")
        info = send(info_cls, objc.sel_registerName(b"processInfo"))
        return bool(send_bool(info, objc.sel_registerName(b"isLowPowerModeEnabled"))) if info else False
    except (OSError, AttributeError):
        return False


def low_power_mode() -> bool:
    """macOS's Low Power Mode (read once). ANIGUI_LOW_POWER_MODE=1/0 overrides it."""
    global _low_power
    if _low_power is None:
        env = os.environ.get("ANIGUI_LOW_POWER_MODE")
        if env is not None:
            _low_power = env == "1"
        else:
            _low_power = _system_low_power_mode()
    return _low_power


def set_low_power_mode(value: bool | None) -> None:
    """Tests: force it (None: read the setting again)."""
    global _low_power
    _low_power = value


def refresh_low_power_mode() -> bool:
    """Read Low Power Mode again (the system says it changed) and tell listeners if it did."""
    global _low_power
    was = low_power_mode()
    env = os.environ.get("ANIGUI_LOW_POWER_MODE")
    now = env == "1" if env is not None else _system_low_power_mode()
    _low_power = now
    if now != was:
        for listener in list(_low_power_listeners):
            listener()
    return now


def on_low_power_changed(listener) -> None:
    """Call `listener()` whenever macOS Low Power Mode turns on or off."""
    _low_power_listeners.append(listener)
    watch_low_power_mode()


def off_low_power_changed(listener) -> None:
    if listener in _low_power_listeners:
        _low_power_listeners.remove(listener)


def watch_low_power_mode() -> None:
    """Ask Foundation to tell us when Low Power Mode changes, once per process."""
    global _low_power_observer
    if _low_power_observer is not None or sys.platform != "darwin" \
            or os.environ.get("ANIGUI_LOW_POWER_MODE") is not None:
        return
    _low_power_observer = False
    try:
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc")
                                       or "/usr/lib/libobjc.A.dylib")
        foundation = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Foundation.framework/Foundation")
        system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        addr = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
        send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(addr)
        send_4 = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.c_void_p)(addr)

        class _Descriptor(ctypes.Structure):
            _fields_ = [("reserved", ctypes.c_ulong), ("size", ctypes.c_ulong)]

        class _Block(ctypes.Structure):
            _fields_ = [("isa", ctypes.c_void_p), ("flags", ctypes.c_int), ("reserved", ctypes.c_int),
                        ("invoke", ctypes.c_void_p), ("descriptor", ctypes.POINTER(_Descriptor))]

        handler = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)(
            lambda _block, _note: refresh_low_power_mode())
        desc = _Descriptor(0, ctypes.sizeof(_Block))
        global_block = ctypes.addressof(ctypes.c_void_p.in_dll(system, "_NSConcreteGlobalBlock"))
        block = _Block(global_block, 1 << 28, 0, ctypes.cast(handler, ctypes.c_void_p).value,
                       ctypes.pointer(desc))
        name = ctypes.c_void_p.in_dll(foundation, "NSProcessInfoPowerStateDidChangeNotification").value
        center = send(objc.objc_getClass(b"NSNotificationCenter"),
                      objc.sel_registerName(b"defaultCenter"))
        queue = send(objc.objc_getClass(b"NSOperationQueue"),
                     objc.sel_registerName(b"mainQueue"))
        observer = send_4(center, objc.sel_registerName(b"addObserverForName:object:queue:usingBlock:"),
                          name, None, queue, ctypes.addressof(block))
        if observer:
            _low_power_observer = (observer, handler, desc, block)     # (keep the block alive)
    except (OSError, AttributeError, ValueError):
        pass


def ease(t: float) -> float:
    """Out-cubic, 0..1 -> 0..1."""
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def crossfade(widget: QWidget, slide_in: QWidget | None = None, ms: int = PAGE_MS) -> QLabel | None:
    """Fade a snapshot of `widget` (as it looks now) out over whatever it shows next.
    Call it right before changing the widget. `slide_in`: also slide this child up a few
    pixels into place (the page being shown). Returns the overlay (tests)."""
    if not widget.isVisible() or widget.width() <= 0 or widget.height() <= 0:
        return None
    shot = widget.grab()
    overlay = QLabel(widget)
    overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    overlay.setPixmap(shot)
    overlay.setGeometry(widget.rect())
    overlay.show()
    overlay.raise_()
    effect = QGraphicsOpacityEffect(overlay)
    effect.setOpacity(1.0)
    overlay.setGraphicsEffect(effect)
    group = QParallelAnimationGroup(overlay)
    fade = QPropertyAnimation(effect, b"opacity", group)
    fade.setDuration(ms if not reduce_motion() else min(ms, 160))
    fade.setStartValue(1.0)
    fade.setEndValue(0.0)
    fade.setEasingCurve(EASE)
    group.addAnimation(fade)
    if slide_in is not None and not reduce_motion():
        end = slide_in.pos()
        slide = QPropertyAnimation(slide_in, b"pos", group)
        slide.setDuration(ms)
        slide.setStartValue(end + QPoint(0, SLIDE_PX))
        slide.setEndValue(end)
        slide.setEasingCurve(EASE)
        group.addAnimation(slide)
    group.finished.connect(overlay.deleteLater)
    group.start()
    overlay.animation = group
    return overlay


def fade_in(widget: QWidget, ms: int = FADE_MS, rise: int = 0) -> None:
    """Show `widget` by fading it in (and rising `rise` px, unless Reduce motion)."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    widget.show()
    group = QParallelAnimationGroup(widget)
    fade = QPropertyAnimation(effect, b"opacity", group)
    fade.setDuration(ms)
    fade.setStartValue(0.0)
    fade.setEndValue(1.0)
    fade.setEasingCurve(EASE)
    group.addAnimation(fade)
    if rise and not reduce_motion():
        end = widget.pos()
        move = QPropertyAnimation(widget, b"pos", group)
        move.setDuration(ms)
        move.setStartValue(end + QPoint(0, rise))
        move.setEndValue(end)
        move.setEasingCurve(EASE)
        group.addAnimation(move)
    # Drop the effect afterwards: a widget with an opacity effect paints through an
    # offscreen buffer, which is slower and can blur text.
    group.finished.connect(lambda: widget.setGraphicsEffect(None))
    group.start()
    widget._motion = group


def fade_out(widget: QWidget, ms: int = 200, drop: int = 0) -> None:
    """Fade `widget` out (sinking `drop` px), then hide it."""
    if not widget.isVisible():
        return
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(1.0)
    widget.setGraphicsEffect(effect)
    group = QParallelAnimationGroup(widget)
    fade = QPropertyAnimation(effect, b"opacity", group)
    fade.setDuration(ms)
    fade.setStartValue(1.0)
    fade.setEndValue(0.0)
    group.addAnimation(fade)
    start = widget.pos()
    if drop and not reduce_motion():
        move = QPropertyAnimation(widget, b"pos", group)
        move.setDuration(ms)
        move.setStartValue(start)
        move.setEndValue(start + QPoint(0, drop))
        group.addAnimation(move)

    def done() -> None:
        widget.hide()
        widget.setGraphicsEffect(None)
        widget.move(start)

    group.finished.connect(done)
    group.start()
    widget._motion = group


def grow_height(widget: QWidget, height: int, ms: int = 200) -> None:
    """Open a panel by growing its height from 0 (instantly with Reduce motion)."""
    if reduce_motion():
        widget.setMaximumHeight(16777215)
        return
    anim = QPropertyAnimation(widget, b"maximumHeight", widget)
    anim.setDuration(ms)
    anim.setStartValue(0)
    anim.setEndValue(max(1, height))
    anim.setEasingCurve(EASE)
    anim.finished.connect(lambda: widget.setMaximumHeight(16777215))
    anim.start()
    widget._motion = anim


class Tween(QObject):
    """Values per key that ease toward a target (hover lifts). `value(key)` is 0..1; the
    callback runs on every frame while anything is moving."""

    def __init__(self, on_frame, ms: int = 140, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.on_frame, self.ms = on_frame, ms
        self._from: dict = {}
        self._to: dict = {}
        self._start: dict = {}
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._tick)

    def value(self, key) -> float:
        if key not in self._to:
            return 0.0
        t = (time.monotonic() - self._start[key]) * 1000 / self.ms
        a, b = self._from[key], self._to[key]
        return b if t >= 1 else a + (b - a) * ease(t)

    def set(self, key, target: float) -> None:
        if reduce_motion():
            target = 0.0                  # no lifts: the outline still shows hover
        if self._to.get(key) == target:
            return
        self._from[key] = self.value(key)
        self._to[key] = target
        self._start[key] = time.monotonic()
        if not self._timer.isActive():
            self._timer.start()

    def _tick(self) -> None:
        now = time.monotonic()
        moving = False
        for key in list(self._to):
            if (now - self._start[key]) * 1000 < self.ms:
                moving = True
            elif self._to[key] == 0.0:
                for d in (self._from, self._to, self._start):
                    d.pop(key, None)
        self.on_frame()
        if not moving:
            self._timer.stop()


_last_scroll = 0.0
SCROLL_QUIET_S = 0.25


def note_scroll() -> None:
    """A page is scrolling (decorations hold still until it stops, so scrolling gets the Mac's
    full attention: 2.0)."""
    global _last_scroll
    _last_scroll = time.monotonic()


def scrolling() -> bool:
    return time.monotonic() - _last_scroll < SCROLL_QUIET_S


# Why decorations hold still right now (2.0.1): "video" while an episode plays, "away" while
# AniGUI isn't the window you're using. A repaint anywhere in the window while the video is
# drawing makes Qt repaint (and send to the graphics chip) everything under the video too, on
# every frame, so falling snow or twinkling lights behind a playing episode cost far more than
# they look.
_quiet: set[str] = set()
_parked: list = []        # (timer, widget) stopped while quiet, started again after
_listeners: list = []     # called with no arguments when the reasons change (3.0 Home's decorations)


def set_quiet(reason: str, on: bool) -> None:
    was = set(_quiet)
    if on:
        _quiet.add(reason)
    else:
        _quiet.discard(reason)
    if _quiet != was:
        for listener in list(_listeners):
            listener()
    if not _quiet:
        parked, _parked[:] = list(_parked), []
        for timer, widget in parked:
            try:
                if widget.isVisible() and not timer.isActive():
                    timer.start()
            except RuntimeError:          # (deleted meanwhile)
                pass


def reset_quiet() -> None:
    _quiet.clear()
    _parked.clear()


def park(timer, widget) -> bool:
    """In a decoration's frame: while it's quiet, stop the timer (no wake-ups at all) and start
    it again when it's over. True when parked (skip this frame)."""
    if not _quiet:
        return False
    timer.stop()
    if not any(t is timer for t, _w in _parked):
        _parked.append((timer, widget))
    return True


def quiet() -> bool:
    return bool(_quiet)


def quiet_reasons() -> frozenset[str]:
    return frozenset(_quiet)


def on_quiet_changed(listener) -> None:
    """Call `listener()` whenever the reasons to hold still change."""
    _listeners.append(listener)


def off_quiet_changed(listener) -> None:
    if listener in _listeners:
        _listeners.remove(listener)


def holding_still() -> bool:
    """Decorations skip their next frame: a page is scrolling, an episode is playing, or
    you're in another app."""
    return bool(_quiet) or scrolling()


def shimmer_phase() -> float:
    """0..1, looping every 1.2 s: where the loading highlight is."""
    return (time.monotonic() % 1.2) / 1.2


class Ticker(QObject):
    """Calls `on_frame` about 30 times a second while `running()` is true (shimmer)."""

    def __init__(self, on_frame, running, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.on_frame, self.running = on_frame, running
        self._timer = QTimer(self, interval=33)
        self._timer.timeout.connect(self._tick)

    def poke(self) -> None:
        if not reduce_motion() and self.running() and not self._timer.isActive():
            self._timer.start()

    def _tick(self) -> None:
        if not self.running():
            self._timer.stop()
        self.on_frame()


class Fader(QVariantAnimation):
    """A 0..1 value over `ms`, calling `on_frame(v)` each step (crossfades in painters)."""

    def __init__(self, on_frame, ms: int = FADE_MS, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.setDuration(ms)
        self.setStartValue(0.0)
        self.setEndValue(1.0)
        self.setEasingCurve(EASE)
        self.valueChanged.connect(lambda v: on_frame(float(v)))
