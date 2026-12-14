"""Async image loading for covers and banners.

Views ask for `pixmap(url, w, h)` while painting. A miss returns None and starts a
background load (download via CoverCache, decode and crop to exactly w x h at the
screen's pixel density). When it lands, `loaded` fires and views repaint.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage, QPixmap

from core.covers import CoverCache
from core.tasks import TaskRunner

Key = tuple[str, int, int]


def load_cropped(covers: CoverCache, url: str, w: int, h: int, dpr: float) -> QImage:
    """Worker-thread safe: QImage (unlike QPixmap) can be used off the UI thread."""
    return _crop(covers.get(url), url, w, h, dpr)


def load_cropped_file(path: str | Path, w: int, h: int, dpr: float) -> QImage:
    """load_cropped for a picture AniGUI keeps on this Mac (a moment's frame): never fetched."""
    return _crop(path, str(path), w, h, dpr)


def _from_disk(covers: CoverCache, url: str, w: int, h: int, dpr: float) -> QImage | None:
    """Like load_cropped, for a picture already on disk; None (no download) otherwise."""
    path = covers.cached_path(url)
    if path is None:
        return None
    try:
        return _crop(path, url, w, h, dpr)
    except ValueError:
        return None


def _crop(path, url: str, w: int, h: int, dpr: float) -> QImage:
    img = QImage(str(path))
    if img.isNull():
        raise ValueError(f"Unreadable image: {url}")
    tw, th = max(1, round(w * dpr)), max(1, round(h * dpr))
    scaled = img.scaled(tw, th, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation)
    x = (scaled.width() - tw) // 2
    y = (scaled.height() - th) // 3  # bias toward the top; faces and titles live there
    return scaled.copy(QRect(x, max(0, y), tw, th))


def soften(img: QImage) -> QImage:
    """The same picture, heavily blurred (18+ posters, Spoiler shield). Shrinking to a few pixels
    and scaling back up with smoothing is a cheap, strong blur. Safe off the UI thread."""
    tiny = img.scaled(max(1, img.width() // 18), max(1, img.height() // 18),
                      Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return tiny.scaled(img.width(), img.height(), Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)


class ImageLoader(QObject):
    loaded = Signal(str)  # url

    MAX_BYTES = 192 * 1024 * 1024

    def __init__(self, covers: CoverCache, parent: QObject | None = None, max_items: int = 500,
                 max_bytes: int | None = None) -> None:
        super().__init__(parent)
        self.covers = covers
        self.runner = TaskRunner(self, max_threads=6)  # own pool so images never starve data calls
        self.max_items = max_items
        # Pictures are kept by how much memory they take, not how many: a banner on a 4K screen
        # is 15 MB, a poster under 1 MB. 500 of anything grew AniGUI past 2 GB (2.0.1).
        self.max_bytes = max_bytes or self.MAX_BYTES
        self.bytes = 0
        self._cache: OrderedDict[Key, QPixmap] = OrderedDict()
        self._pending: set[Key] = set()
        self._failed: set[str] = set()
        self._born: dict[str, float] = {}          # url -> when it arrived (for the fade-in)
        self._fade_timer = QTimer(self, interval=16)
        self._fade_timer.timeout.connect(self._fade_tick)

    def pixmap(self, url: str | None, w: int, h: int) -> QPixmap | None:
        if not url or w <= 0 or h <= 0:
            return None
        key = (url, int(w), int(h))
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
            return hit
        if key in self._pending or url in self._failed:
            return None
        self._pending.add(key)
        dpr = QGuiApplication.instance().devicePixelRatio() if QGuiApplication.instance() else 1.0
        self.runner.submit(
            load_cropped, self.covers, url, key[1], key[2], dpr,
            on_done=lambda img, k=key, d=dpr: self._done(k, img, d),
            on_error=lambda _msg, k=key: self._fail(k),
        )
        return None

    def blurred(self, url: str | None, w: int, h: int) -> QPixmap | None:
        """The same image, heavily blurred (for 18+ posters). Shrinking to a few pixels and
        scaling back up with smoothing is a cheap, strong blur."""
        pm = self.pixmap(url, w, h)
        if pm is None:
            return None
        key = (f"blur:{url}", int(w), int(h))
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        out = QPixmap.fromImage(soften(pm.toImage()))
        out.setDevicePixelRatio(pm.devicePixelRatio())
        self._put(key, out)
        return out

    @staticmethod
    def _size(pm: QPixmap) -> int:
        return pm.width() * pm.height() * 4

    def _put(self, key: Key, pm: QPixmap) -> None:
        old = self._cache.pop(key, None)
        if old is not None:
            self.bytes -= self._size(old)
        self._cache[key] = pm
        self.bytes += self._size(pm)
        while len(self._cache) > 1 and (len(self._cache) > self.max_items or self.bytes > self.max_bytes):
            _k, gone = self._cache.popitem(last=False)
            self.bytes -= self._size(gone)

    def prefetch(self, url: str | None, w: int, h: int) -> None:
        self.pixmap(url, w, h)

    def preload(self, wanted: list[tuple[str, int, int]]) -> int:
        """Decode pictures that are already on disk now, a few at a time, so the window's first
        paint shows them finished instead of fading them in (3.0: Home at once). Anything not
        on disk loads the usual way when it's painted. Returns how many are ready."""
        dpr = QGuiApplication.instance().devicePixelRatio() if QGuiApplication.instance() else 1.0
        todo = list(dict.fromkeys((u, int(w), int(h)) for u, w, h in wanted
                                  if u and w > 0 and h > 0 and (u, int(w), int(h)) not in self._cache))
        with ThreadPoolExecutor(max_workers=6) as pool:
            images = list(pool.map(lambda k: _from_disk(self.covers, k[0], k[1], k[2], dpr), todo))
        ready = 0
        for key, img in zip(todo, images):
            if img is not None:
                pm = QPixmap.fromImage(img)
                pm.setDevicePixelRatio(dpr)
                self._put(key, pm)
                ready += 1
        return ready

    def _done(self, key: Key, img: QImage, dpr: float) -> None:
        self._pending.discard(key)
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(dpr)
        self._put(key, pm)
        # A short fade-in (fine with Reduce motion too: nothing moves)
        self._born.setdefault(key[0], time.monotonic())
        if not self._fade_timer.isActive():
            self._fade_timer.start()
        self.loaded.emit(key[0])

    FADE_S = 0.24

    def alpha(self, url: str | None) -> float:
        """How far a just-arrived picture has faded in (1.0 for anything older). Painters
        draw their placeholder, then the picture at this opacity."""
        born = self._born.get(url or "")
        if born is None:
            return 1.0
        t = (time.monotonic() - born) / self.FADE_S
        if t >= 1:
            return 1.0
        return 1 - (1 - t) ** 3

    def _fade_tick(self) -> None:
        now = time.monotonic()
        for url, born in list(self._born.items()):
            if now - born > self.FADE_S + 0.05:
                del self._born[url]
            self.loaded.emit(url)          # painters showing it repaint
        if not self._born:
            self._fade_timer.stop()

    def _fail(self, key: Key) -> None:
        self._pending.discard(key)
        self._failed.add(key[0])  # don't hammer a broken URL every repaint
