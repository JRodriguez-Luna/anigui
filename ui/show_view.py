"""AniGUI 3.0's Show screen in Qt Quick (design/3.0/screens/Show), behind the `new_look` setting.

Three layers, top to bottom:

- episode_view(): pure state. A ShowState (episodes, your progress, the page's switches) in;
  the grid's items and what Play does out. No Qt and no store, so a test runs it beside the
  2.x page (ui/detail_page.py) on the same data.
- EpisodeListModel and ShowModel: what ui/qml/Show.qml binds to. New items arrive as a diff
  (rows appear, go, change), never a reset, so the grid keeps its scroll position.
- QuickShowPage: the QQuickWidget, with DetailPage's public surface so the window can use
  either.

Opening a show paints from disk first (its row, its kept AniList details, its saved episodes,
your progress), then refreshes in the background through ctx.runner and updates in place.
Pictures come through ShowPictures as finished files (AniGUI's image cache); QML never fetches a
URL itself.
"""

from __future__ import annotations

import contextlib
import hashlib
import math
import os
import tempfile
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Mapping

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPainterPath
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QMenu

from core import holiday
from core.anilist import Media
from core.catalog import anilist_id_of, resume_target
from core.fillers import FillerInfo
from core.hianime import Episode
from core.store import Progress, episode_key

from . import theme
from .cards import format_label, media_card
from .downloads import downloading_note
from .content_notes import note_card
from .detail_page import QUALITIES
from .episodes import (EpisodeItem, PER_PAGE, add_download_actions, coming_soon, find_episode, has_title,
                       page_ranges)
from .hero import airing_note
from .images import ImageLoader, load_cropped, load_cropped_file, soften
from .holiday_package import HolidayPackage, theme_tokens
from .library import ListsMenu, lists_text
from .listmodel import KeyedListModel
from .mature import confirm_open, decorate_all, hiding, visible
from .playback import resume_point
from .quick_player import QML_DIR, ViewState, _prop, load_inter, use_opengl
from .seasons import UPCOMING, SeasonState, _extra_label, season_line, season_sub
from .showprefs import SUB_SIZES, show_pref

REST_MS = 300            # the pointer rests on an episode this long: warm its link (3.0)
NOTE_SAVE_MS = 600       # your note saves this long after you stop typing


# -- pure state --------------------------------------------------------------------------------------

UP_NEXT_KINDS = ("next", "resume", "rewatching", "rewatching_resume")
PLAY_LABELS = {"play": "Play episode {}", "next": "Play episode {}", "resume": "Resume episode {}",
               "rewatch": "Watch again", "rewatching": "Rewatch episode {}",
               "rewatching_resume": "Resume episode {}", "none": "Play"}


@dataclass(frozen=True)
class PlayAction:
    """What the big Play button does."""
    kind: str                      # play | next | resume | rewatch | rewatching | rewatching_resume | none
    number: str | None             # the episode it plays (None: nothing to play yet)
    label: str                     # "Resume episode 6 · 10:10"
    resume_at: float | None = None

    @property
    def short(self) -> str:
        """For the compact bar: "Resume 6"."""
        return self.label.split(" · ")[0].replace("episode ", "")

    @property
    def rewatching(self) -> bool:
        return self.kind in ("rewatching", "rewatching_resume")


@dataclass(frozen=True)
class ShowState:
    """Everything the episode grid and the Play button depend on."""
    episodes: tuple[Episode, ...] = ()
    progress: Mapping[str, Progress] = field(default_factory=dict)
    rewatch: tuple[str, int] | None = None          # Rewatch mode: (next episode, round)
    fillers: FillerInfo | None = None
    hide_fillers: bool = False
    skip_fillers: bool = False
    spoiler_shield: bool = False
    playing: str | None = None                      # this show's episode in the player now
    busy: tuple[str, str] | None = None             # (episode, "Starting…") while Play looks for it
    stills: Mapping[str, str] = field(default_factory=dict)
    saved: Callable[[str], str | None] = lambda _n: None    # Downloads: "saved" | "waiting" | "42%"
    jumped_to: str | None = None
    new: frozenset[str] = frozenset()               # out since you last opened the show
    christmas: frozenset[str] = frozenset()
    coming: tuple[int, int] | None = None           # (next episode, when it airs): Coming soon
    now: float | None = None


def episode_view(s: ShowState) -> tuple[list[EpisodeItem], PlayAction]:
    """The grid's items (every episode, in order; Coming soon last) and what Play does. The rules
    are 2.x's (DetailPage._refresh_episode_states), on one list instead of pages."""
    episodes = list(s.episodes)
    numbers = [e.number for e in episodes]
    skippable = s.fillers.skippable(numbers) if s.fillers else set()
    target, kind = resume_target(dict(s.progress), episodes, skip=skippable if s.skip_fillers else set())
    if s.rewatch:                                   # Rewatch mode: your place this time round
        target = next((e for e in episodes if e.number == s.rewatch[0]), target)
        p = s.progress.get(target.number) if target else None
        kind = "rewatching_resume" if (p and not p.completed and p.position > 30) else "rewatching"
    if target is None:
        kind = "none"
    resume_at = resume_point(s.progress.get(target.number)) if (
        target and kind in ("resume", "rewatching_resume")) else None
    label = PLAY_LABELS[kind].format(target.number if target else "")
    if resume_at:
        mins, secs = divmod(int(resume_at), 60)
        label += f" · {mins}:{secs:02d}"
    play = PlayAction(kind, target.number if target else None, label, resume_at)

    up_next = target.number if target and kind in UP_NEXT_KINDS else None
    hide = bool(skippable) and s.hide_fillers
    items = []
    for ep in episodes:
        p = s.progress.get(ep.number)
        shield = _shielded(s, ep.number, p, target.number if target else None)
        item = EpisodeItem(
            number=ep.number, title=None if shield else ep.title,
            state="watched" if p and p.completed else ("progress" if p else "new"),
            fraction=p.fraction if p else 0.0,
            busy=s.busy[1] if s.busy and s.busy[0] == ep.number else None,
            up_next=ep.number == up_next,
            playing=ep.number == s.playing,
            still=s.stills.get(ep.number),
            hit=ep.number == s.jumped_to,
            kind=s.fillers.kind(ep.number) if s.fillers else None,
            christmas=ep.number in s.christmas,
            shield=shield,
            saved=s.saved(ep.number),
            new=ep.number in s.new,
            left=minutes_left(p),
        )
        if hide and item.kind and not (item.up_next or item.playing or item.hit):
            continue                    # Hide fillers (never the episode you're on or jumped to)
        items.append(item)
    soon = _coming_soon(s, numbers)
    if soon is not None:
        items.append(soon)
    return items, play


def _shielded(s: ShowState, number: str, p: Progress | None, target: str | None) -> bool:
    """Spoiler shield: episodes past where you are keep their picture blurred and their title
    hidden (the one you're on, anything started and anything watched show normally)."""
    if not s.spoiler_shield or p is not None or number == s.playing:
        return False
    return number != target


def _coming_soon(s: ShowState, numbers: list[str]) -> EpisodeItem | None:
    """The next episode of an airing show, when it's the one right after the last listed."""
    if not s.coming or str(s.coming[0]) in numbers:
        return None
    try:
        last = max(int(float(n)) for n in numbers)
    except ValueError:
        return None
    if s.coming[0] != last + 1:
        return None
    return coming_soon(s.coming[0], s.coming[1], s.now)


def minutes_left(p: Progress | None) -> int | None:
    if not p or p.completed or not p.duration:
        return None
    return max(1, math.ceil((p.duration - p.position) / 60))


def tile_label(item: EpisodeItem) -> str:
    """The line over an episode's title: "Episode 6 · 9 min left", "Episode 1 · Watched"."""
    head = f"Episode {item.number}"
    if item.upcoming:
        return f"{head} · {item.upcoming}"
    if item.playing:
        return f"{head} · Playing"
    if item.state == "watched":
        return f"{head} · Watched"
    if item.state == "progress":
        return f"{head} · {item.left} min left" if item.left else f"{head} · Started"
    return head


def watched_line(episodes: list[Episode], progress: Mapping[str, Progress]) -> str:
    if not episodes:
        return ""
    done = sum(1 for e in episodes if (p := progress.get(e.number)) and p.completed)
    return f"{done:,} of {len(episodes):,} watched"


def header_meta(media: Media) -> str:
    """Show.html: "[Year] · TV · [Episodes] episodes · Airing, next episode in [time]"."""
    bits = [str(media.year) if media.year else None, format_label(media.format),
            f"{media.episodes} episodes" if media.episodes and media.format != "MOVIE" else None,
            airing_note(media)]
    return " · ".join(b for b in bits if b)


def facts_line(media: Media) -> str:
    status = (media.status or "").replace("_", " ").capitalize()
    bits = [f"★ {media.score}%" if media.score else None,
            f"{(media.season or '').title()} {media.year}".strip() if media.year else None, status or None]
    return " · ".join(b for b in bits if b)


def tint(cover_color: str | None) -> dict[str, str]:
    """The header's wash and the text on it, from the cover's colour. Show.html's #231B17 wash
    (and #2E2420 raised, #C9BDB5 / #B8A99F text) is the cover's hue at a fixed lightness, so a
    bright cover and a dark one both give a calm header. No colour: the same greys."""
    c = QColor(cover_color) if cover_color and QColor(cover_color).isValid() else None
    hue = c.hslHueF() if c is not None and c.hslHueF() >= 0 else 0.0
    sat = c.hslSaturationF() if c is not None else 0.0

    def at(light: float, most: float) -> str:
        return QColor.fromHslF(hue, min(most, sat), light).name()
    return {"wash": at(0.114, 0.21), "raised": at(0.153, 0.18), "text": at(0.75, 0.16), "muted": at(0.67, 0.15)}


def saved_badge(saved: str | None) -> str:
    if not saved:
        return ""
    return "⬇ Saved" if saved == "saved" else ("⬇ Waiting" if saved == "waiting" else f"⬇ {saved}")


# -- pictures ----------------------------------------------------------------------------------------

KEEP_PICTURES_S = 30 * 24 * 3600    # prepared pictures are deleted after 30 days (DESIGN.md: covers)
LOCAL_RETRY_MS = 500                # a picture on this Mac that isn't there yet: ask again after this,
LOCAL_TRIES = 5                     # up to this many tries in all


class ShowPictures(QObject):
    """Pictures for Show.qml as finished files that Qt Quick reads itself. source() registers a URL
    the page shows and returns its key; only those are served, so nothing in QML can make AniGUI
    fetch an address of its own. QML asks file(key, w, h, radius) for that picture at w × h pixels
    with its corners rounded (radius in thousandths of the width, so nothing masks or clips while
    drawing): a file:// URL once it's on disk, "" until then. The first ask starts one job on the
    picture threads (download through the cover cache, crop, soften if the key says blur, round,
    write); ready(key) says when to ask again. A URL that fails keeps its placeholder colour. A
    picture on this Mac that fails is asked for again a few times: a moment is kept before mpv has
    written its frame (screenshot-to-file doesn't wait), and History may ask for it at once.

    No Python may run on Qt Quick's image thread: an image provider written in Python froze the
    page for good (that thread waited for Python while holding the lock the UI thread, running
    Python, needed to load the next picture)."""

    ready = Signal(str)                      # key: a picture of it is on disk now (or may be: ask again)

    def __init__(self, images: ImageLoader, parent=None) -> None:
        super().__init__(parent)
        self.covers = images.covers
        self.runner = images.runner          # the picture threads (AppContext.shutdown stops them)
        self.dir = picture_dir(images)
        self._sources: dict[str, tuple[str, bool]] = {}    # key -> (url, blur)
        self._local: set[str] = set()                        # keys of pictures on this Mac (source_file)
        self._pending: set[Path] = set()
        self._failed: set[str] = set()                       # URLs (never a picture on this Mac)
        self._tries: dict[str, int] = {}                     # local keys: reads that failed so far
        self.runner.submit(_sweep, self.dir, time.time() - KEEP_PICTURES_S)

    def source(self, url: str | None, blur: bool = False) -> str:
        if not url:
            return ""
        key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:20] + ("-blur" if blur else "")
        self._sources[key] = (url, blur)
        return key

    def source_file(self, path: str | None) -> str:
        """source() for a picture AniGUI keeps on this Mac (a moment's frame): read, never fetched."""
        if not path:
            return ""
        key = _file_key(path)
        self._sources[key] = (path, False)
        self._local.add(key)
        return key

    @Slot(str, int, int, int, result=str)
    def file(self, key: str, w: int, h: int, radius: int) -> str:
        url, blur = self._sources.get(key, (None, False))
        if url is None or url in self._failed or w <= 0 or h <= 0:
            return ""
        path = self.dir / f"{key}-{w}x{h}-r{radius}.webp"
        if path.is_file():
            return path.as_uri()
        if path not in self._pending:
            self._pending.add(path)
            self.runner.submit(_prepare, self.covers, url, path, w, h, blur, radius, key in self._local,
                               on_done=lambda _none: self._finished(key, path),
                               on_error=lambda _msg: self._finished(key, path, failed=url))
        return ""

    def _finished(self, key: str, path: Path, failed: str | None = None) -> None:
        self._pending.discard(path)
        if not failed:
            self.ready.emit(key)
        elif key not in self._local:
            self._failed.add(failed)
        elif (tries := self._tries.get(key, 0) + 1) < LOCAL_TRIES:
            self._tries[key] = tries
            QTimer.singleShot(LOCAL_RETRY_MS, self, lambda: self.ready.emit(key))


def picture_dir(images: ImageLoader) -> Path:
    """Where ShowPictures writes the pictures it prepares."""
    return images.covers.dir / "show"


def _file_key(path: str) -> str:
    return hashlib.sha1(path.encode("utf-8")).hexdigest()[:20] + "-file"


def forget_file(images: ImageLoader, path: str) -> None:
    """A picture on this Mac was deleted (a moment's frame): the copies ShowPictures made of it, at
    each size, go now rather than in 30 days."""
    for copy in picture_dir(images).glob(_file_key(path) + "-*"):
        with contextlib.suppress(OSError):
            copy.unlink()


def _prepare(covers, url: str, path: Path, w: int, h: int, blur: bool, radius: int, local: bool = False) -> None:
    """The file ShowPictures.file serves (a picture thread). Written under another name and
    renamed into place, so Qt never reads half a file. `local`: `url` is a file on this Mac."""
    img = load_cropped_file(url, w, h, 1.0) if local else load_cropped(covers, url, w, h, 1.0)
    if blur:
        img = soften(img)
    if radius:
        img = _rounded(img, w * radius / 1000)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".part")
    os.close(fd)
    try:
        if not img.save(tmp, "WEBP", 90):       # 22 KB for a 512 × 288 still; PNG took 195 KB
            raise OSError(f"Couldn't write {path.name}")
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _sweep(folder: Path, before: float) -> None:
    """Delete prepared pictures, and leftovers of interrupted writes, last written before `before`
    (a picture thread)."""
    with contextlib.suppress(FileNotFoundError):
        for path in folder.iterdir():
            with contextlib.suppress(OSError):
                if path.stat().st_mtime < before:
                    path.unlink()


def _rounded(img: QImage, radius: float) -> QImage:
    out = QImage(img.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, img.width(), img.height(), radius, radius)
    p.setClipPath(path)
    p.drawImage(0, 0, img)
    p.end()
    return out


# -- the episode grid's model -------------------------------------------------------------------------

class EpisodeListModel(KeyedListModel):
    """Every episode as a row for Show.qml's grid: EpisodeItem's fields as roles, plus `label`
    and `isNew`. set_items() applies the difference from what's shown, never a reset."""

    ROLES = ("number", "title", "watch", "fraction", "busy", "upNext", "playing", "still", "hit", "kind",
             "upcoming", "christmas", "shield", "saved", "label", "isNew")       # watch: EpisodeItem.state

    def __init__(self, source: Callable[[str | None, bool], str], parent=None) -> None:
        super().__init__(lambda item: item.number, parent)
        self._source = source

    def role(self, item: EpisodeItem, name: str):
        if name == "title":
            return item.title if has_title(item) else ""
        if name == "still":
            return self._source(item.still, item.shield)
        if name == "label":
            return tile_label(item)
        if name == "isNew":
            return item.new
        if name == "watch":
            return item.state
        if name == "upNext":
            return item.up_next
        if name == "saved":
            return saved_badge(item.saved)
        if name in ("busy", "kind", "upcoming"):
            return getattr(item, name) or ""
        return getattr(item, name)

    def item(self, number: str) -> EpisodeItem | None:
        row = self.row_of(number)
        return self.items[row] if row is not None else None

    def patch(self, number: str, **changes) -> None:
        row = self.row_of(number)
        if row is not None:
            self.replace_row(row, replace(self.items[row], **changes))

    def set_busy(self, number: str | None, text: str | None = None) -> None:
        for item in self.items:
            busy = text if item.number == number else None
            if item.busy != busy:
                self.patch(item.number, busy=busy)


# -- the page's view model ------------------------------------------------------------------------------

class ShowModel(ViewState):
    """What Show.qml sees as `show`: the header, the tabs, the switches, the related shows,
    and a slot for everything you can do. It has DetailPage's behaviour and signals."""

    backRequested = Signal()
    openItem = Signal(object)        # Media: Related, You might also like, a season
    openNext = Signal(object)        # Media: Up next's "Start Season 3" (opens and plays)
    libraryChanged = Signal()
    toast = Signal(str, bool)        # message, is_error
    bound = Signal(str)              # now showing this hianime id
    scrollTo = Signal(int)           # QML: bring this row into view (-1: the top of the page)
    bowPop = Signal()                # QML: the holiday bow out of In library

    # the header
    title, titleChanged = _prop("title", str, "")
    meta, metaChanged = _prop("meta", str, "")
    genres, genresChanged = _prop("genres", "QVariantList", [])
    mature, matureChanged = _prop("mature", bool, False)
    coverSource, coverSourceChanged = _prop("coverSource", str, "")
    coverColor, coverColorChanged = _prop("coverColor", str, "")
    wash, washChanged = _prop("wash", str, "#1C1E25")
    washRaised, washRaisedChanged = _prop("washRaised", str, "#24262E")
    tintText, tintTextChanged = _prop("tintText", str, "#C9CBD2")
    tintMuted, tintMutedChanged = _prop("tintMuted", str, "#A3A6B0")
    tokens, tokensChanged = _prop("tokens", "QVariantMap", theme_tokens(None, "#FF7A3D"))   # Theme.apply
    holiday, holidayChanged = _prop("holiday", bool, False)
    tileArt, tileArtChanged = _prop("tileArt", str, "")
    tileColor, tileColorChanged = _prop("tileColor", str, "")
    # actions
    playLabel, playLabelChanged = _prop("playLabel", str, "Play")
    playShort, playShortChanged = _prop("playShort", str, "Play")
    playEnabled, playEnabledChanged = _prop("playEnabled", bool, False)
    rewatching, rewatchingChanged = _prop("rewatching", bool, False)
    dub, dubChanged = _prop("dub", bool, False)
    quality, qualityChanged = _prop("quality", str, "best")
    qualities, qualitiesChanged = _prop("qualities", "QVariantList", [])
    canSave, canSaveChanged = _prop("canSave", bool, False)
    inLibrary, inLibraryChanged = _prop("inLibrary", bool, False)
    listsText, listsTextChanged = _prop("listsText", str, "Lists")
    # tabs and the grid's toolbar
    tab, tabChanged = _prop("tab", str, "episodes")
    watchedLine, watchedLineChanged = _prop("watchedLine", str, "")
    status, statusChanged = _prop("status", str, "")
    message, messageChanged = _prop("message", str, "")
    paged, pagedChanged = _prop("paged", bool, False)
    ranges, rangesChanged = _prop("ranges", "QVariantList", [])
    hasFillers, hasFillersChanged = _prop("hasFillers", bool, False)
    hideFillers, hideFillersChanged = _prop("hideFillers", bool, False)
    skipFillers, skipFillersChanged = _prop("skipFillers", bool, False)
    jumpError, jumpErrorChanged = _prop("jumpError", str, "")
    upNextText, upNextTextChanged = _prop("upNextText", str, "")
    # details
    synopsis, synopsisChanged = _prop("synopsis", str, "")
    facts, factsChanged = _prop("facts", str, "")
    contentNotes, contentNotesChanged = _prop("contentNotes", "QVariantList", [])
    fillerNote, fillerNoteChanged = _prop("fillerNote", str, "")
    hasYours, hasYoursChanged = _prop("hasYours", bool, False)
    rating, ratingChanged = _prop("rating", int, 0)
    tags, tagsChanged = _prop("tags", "QVariantList", [])
    note, noteChanged = _prop("note", str, "")
    # related
    seasons, seasonsChanged = _prop("seasons", "QVariantList", [])
    seasonsCount, seasonsCountChanged = _prop("seasonsCount", str, "")
    extras, extrasChanged = _prop("extras", "QVariantList", [])
    related, relatedChanged = _prop("related", "QVariantList", [])
    recs, recsChanged = _prop("recs", "QVariantList", [])
    upNext, upNextChanged = _prop("upNext", "QVariantMap", {})

    KEEP = ("tokens", "holiday", "dub", "quality", "qualities", "hideFillers", "skipFillers")   # survive opening

    def __init__(self, ctx, playback, model: EpisodeListModel, pictures: ShowPictures, host) -> None:
        super().__init__(host)
        self.ctx, self.playback, self.model, self.pictures, self.host = ctx, playback, model, pictures, host
        self.gen = 0
        self.anime_id: str | None = None
        self.show_title = ""                 # hianime's title; what ani-cli searches for
        self.media: Media | None = None
        self.episodes: list[Episode] = []
        self.play_action: PlayAction | None = None
        self.autoplay: bool | str = False    # True: Up next; an episode number: that one
        self.current_item = None             # what was opened (Media or a show), for Back between shows
        self.pending_mature_checked = False  # set by the window: did opening already check 18+?
        self.mature_checked = False
        self.fillers: FillerInfo | None = None
        self._fillers_for = None
        self.jumped_to: str | None = None
        self.stills: dict[str, str] = {}
        self._stills_asked: set[tuple] = set()
        self._ranges_seen: set[int] = {0}
        self.busy: tuple[str, str] | None = None
        self.new_numbers: frozenset[str] = frozenset()
        self._new_since: str | None = None
        self._poster: str | None = None
        self.series = None
        self._seasons_for = None
        self._related: tuple | None = None
        self._related_for = None
        self._media_by_id: dict[int, Media] = {}
        self._up_next_media: Media | None = None
        self.menu_test = False               # tests: build menus without showing them
        self.last_menu: QMenu | None = None
        self.package: HolidayPackage | None = None     # the holiday that's on: its colours (the window sets it)

        self.lists_menu = ListsMenu(ctx.store, host)
        self.lists_menu.episode_for = lambda: self.play_action.number if self.play_action else None
        self.lists_menu.changed.connect(self._lists_changed)
        self._rest_on: str | None = None
        self._rest = QTimer(self, singleShot=True, interval=REST_MS)
        self._rest.timeout.connect(self._rested)
        self._note_text: str | None = None
        self._yours_for: str | None = None
        self._note_timer = QTimer(self, singleShot=True, interval=NOTE_SAVE_MS)
        self._note_timer.timeout.connect(self._save_note)

        self.set("qualities", [{"label": label, "value": value} for label, value in QUALITIES])
        self.set("hideFillers", bool(ctx.pref("hide_fillers")))
        self.set("skipFillers", bool(ctx.pref("skip_fillers")))
        self._restyle()
        self._show_choices()
        ctx.events.changed.connect(self._pref_changed)
        playback.busy.connect(self._on_busy)
        playback.started.connect(self._on_started)
        playback.failed.connect(self._on_failed)
        playback.progressSaved.connect(self._on_progress)
        playback.episodeChanged.connect(lambda aid, _ep: aid == self.anime_id and self._refresh())
        playback.sessionEnded.connect(lambda: self._refresh())

    # -- opening ------------------------------------------------------------------------------

    def open_show(self, anime_id: str, title: str, poster: str | None = None, autoplay: bool | str = False) -> None:
        """From search, history or a list: the hianime id is known. Paints from disk at once."""
        self._reset(autoplay)
        self.current_item = (anime_id, title, poster)
        self.set("title", title)
        self._set_cover(poster, None)
        self._poster = poster
        show = self.ctx.store.get_show(anime_id)
        kept = self.ctx.catalog.kept_media((show.anilist_id if show else None) or anilist_id_of(anime_id))
        if kept is not None:
            self._show_media(kept, keep_poster=bool(poster))
        self.episodes = self.ctx.catalog.saved_episodes(anime_id)
        gen = self.gen
        self._bind_show(anime_id, title, poster)
        self.ctx.runner.submit(
            self.ctx.catalog.show_media, anime_id, title, poster,
            on_done=lambda media: gen == self.gen and media and self._show_media(media, keep_poster=bool(poster)),
            group="show-enrich",
        )

    def open_media(self, media: Media, autoplay: bool | str = False) -> None:
        """From an AniList card or search result: find where it streams (hianime, else Miruro).
        A show already in the database binds at once, from disk."""
        self._reset(autoplay)
        self.current_item = media
        self._show_media(media)
        known = self.ctx.store.find_by_anilist(media.anilist_id)
        if known is not None:
            self.episodes = self.ctx.catalog.saved_episodes(known.anime_id)
            self._bind_show(known.anime_id, known.title, known.poster or media.cover)
            return
        self.set("status", "Checking availability…")
        gen = self.gen
        self.ctx.runner.submit(
            _find_streamable, self.ctx.catalog, media,
            on_done=lambda result: self._on_found(gen, result),
            on_error=lambda msg: self._on_load_error(gen, msg), group="show-find",
        )

    def _reset(self, autoplay: bool | str) -> None:
        self._save_note()
        self.gen += 1
        self.anime_id, self.show_title, self.media, self.episodes, self.play_action = None, "", None, [], None
        self.autoplay = autoplay
        self.mature_checked, self.pending_mature_checked = self.pending_mature_checked, False
        self.fillers, self._fillers_for, self.jumped_to = None, None, None
        self.stills, self._stills_asked, self._ranges_seen = {}, set(), {0}
        self.busy, self.new_numbers, self._new_since, self._poster = None, frozenset(), None, None
        self.series, self._seasons_for, self._related, self._related_for = None, None, None, None
        self._media_by_id, self._up_next_media = {}, None
        self._rest_on = None
        self._rest.stop()
        self.lists_menu.anime_id = None
        self._yours_for = None
        kept = {k: self._values[k] for k in self.KEEP if k in self._values}
        cleared = [k for k in self._values if k not in kept]
        self._values = kept
        for name in cleared:
            getattr(self, name + "Changed").emit()
        self.model.set_items([])
        self._restyle()
        self.scrollTo.emit(-1)

    def _show_media(self, media: Media, keep_poster: bool = False) -> None:
        if media == self.media:
            return
        self.media = media
        self._media_by_id[media.anilist_id] = media
        self.set("title", media.display_title)
        self.set("meta", header_meta(media))
        self.set("genres", list(media.genres[:3]))
        self.set("synopsis", media.description or "")
        self.set("facts", facts_line(media))
        if not keep_poster or not self._poster:
            self._set_cover(media.cover, media.cover_color)
        else:
            self.set("coverColor", media.cover_color or "")
        colors = tint(media.cover_color)
        self.set("wash", colors["wash"])
        self.set("washRaised", colors["raised"])
        self.set("tintText", colors["text"])
        self.set("tintMuted", colors["muted"])
        self.set("tileArt", self.pictures.source(media.banner or media.cover))
        self.set("tileColor", media.cover_color or "")
        m = media.maturity
        self.set("mature", m.mature)
        self.set("contentNotes", [{"title": c.title, "text": c.text, "color": c.color}
                                  for c in (note_card(m, note) for note in m.notes)])
        self.ctx.catalog.remember_maturity(media)
        self._late_mature_check(media)
        if self.episodes:
            self._refresh()             # Coming soon needs the airing info
        kept = self.ctx.catalog.kept_related(media.anilist_id)
        if kept is not None and self._related is None:
            self._show_related(*kept)
        self._load_related(media)
        self._load_seasons(media)
        self._load_wanted_stills()
        self._load_fillers()

    def _set_cover(self, url: str | None, color: str | None) -> None:
        self.set("coverSource", self.pictures.source(url))
        self.set("coverColor", color or "")

    def _late_mature_check(self, media: Media) -> None:
        """A saved show nobody had checked turned out to be 18+ only now that its details
        loaded: ask the same question opening it would have asked."""
        if self.mature_checked:
            return
        self.mature_checked = True
        if not media.maturity.mature:
            return
        ask = getattr(self.host.window(), "mature_ask", None)
        gen = self.gen

        def check() -> None:
            if gen == self.gen and not confirm_open(self.ctx, media, self.host, ask=ask):
                self.backRequested.emit()

        QTimer.singleShot(0, check)   # after this page has painted

    def _on_found(self, gen: int, result) -> None:
        if gen != self.gen:
            return
        if result is None:
            self.set("status", "")
            self.set("message", "Neither hianime nor Miruro has this show yet, so it can't be played. "
                                "Try again after it airs, or search for another title.")
            return
        poster = result.poster or (self.media.cover if self.media else None)
        self._bind_show(result.anime_id, result.title, poster)

    def _bind_show(self, anime_id: str, title: str, poster: str | None) -> None:
        self.anime_id, self.show_title = anime_id, title
        self.ctx.store.upsert_show(anime_id, title, poster)
        new = next((n for n in self.ctx.store.new_episodes() if n.show.anime_id == anime_id), None)
        self._new_since = new.seen if new else None          # (before opening clears the badge)
        self.set("canSave", True)
        self._refresh_library_button()
        self._show_choices()
        self.set("status", "" if self.episodes else "Loading episodes…")
        self.lists_menu.anime_id = anime_id
        self.bound.emit(anime_id)
        if self.episodes:
            self._episodes_changed()                         # from disk: painted now
        gen = self.gen
        self.ctx.runner.submit(
            self.ctx.catalog.episodes_for, anime_id, title,
            on_done=lambda result: self._on_episodes(gen, *result),
            on_error=lambda msg: self._on_load_error(gen, msg), group="show-episodes",
        )

    def _on_episodes(self, gen: int, anime_id: str, title: str, episodes: list[Episode]) -> None:
        if gen != self.gen:
            return
        if anime_id != self.anime_id:  # stale id was repaired; progress moved with it
            self.anime_id, self.show_title = anime_id, title
            self.lists_menu.anime_id = anime_id
            self._refresh_library_button()
            self.libraryChanged.emit()  # Home's Continue Watching should show the new id
        self.episodes = episodes
        self.set("status", "")
        if episodes:  # opening a show clears its "new episodes" badge
            had_new = any(n.show.anime_id == anime_id for n in self.ctx.store.new_episodes())
            newest = max(episodes, key=lambda e: episode_key(e.number)).number
            self.ctx.store.set_latest(anime_id, newest, seen=True)
            self.ctx.store.mark_episodes_seen(anime_id)
            if had_new:
                self.libraryChanged.emit()
        else:
            self.model.set_items([])
            self.set("message", "No episodes listed yet.")
            return
        self.set("message", "")
        self._episodes_changed()
        if isinstance(self.autoplay, str) and any(ep.number == self.autoplay for ep in episodes):
            number, self.autoplay = self.autoplay, False
            self.playEpisode(number)
        elif self.autoplay and self.play_action and self.play_action.number:
            self.autoplay = False
            self.playEpisode(self.play_action.number)

    def _episodes_changed(self) -> None:
        since = self._new_since
        self.new_numbers = frozenset(e.number for e in self.episodes
                                     if since is not None and episode_key(e.number) > episode_key(since))
        self._refresh()
        self._load_wanted_stills()
        self._load_fillers()

    def _on_load_error(self, gen: int, message: str) -> None:
        if gen != self.gen:
            return
        if self.episodes:              # the list from last time stays; it just isn't new
            self.set("status", "Couldn't check for new episodes")
            return
        self.set("status", "")
        self.set("message", f"Couldn't load this show: {message}")

    # -- state --------------------------------------------------------------------------------

    def state(self) -> ShowState:
        aid, m = self.anime_id, self.media
        playing = self.playback.now_playing
        active = self.playback.active
        busy = self.busy or ((active[1], "Starting…") if active and active[0] == aid else None)
        return ShowState(
            episodes=tuple(self.episodes),
            progress=self.ctx.store.show_progress(aid) if aid else {},
            rewatch=self.ctx.store.rewatch(aid) if aid else None,
            fillers=self.fillers,
            hide_fillers=bool(self.ctx.pref("hide_fillers")),
            skip_fillers=bool(self.ctx.pref("skip_fillers")),
            spoiler_shield=bool(self.ctx.pref("spoiler_shield")),
            playing=playing[1] if playing and playing[0] == aid else None,
            busy=busy,
            stills=dict(self.stills),
            saved=self._saved_state(),
            jumped_to=self.jumped_to,
            new=self.new_numbers,
            christmas=frozenset(holiday.christmas_episodes_for(m.anilist_id if m else None)),
            coming=(m.next_episode, m.next_airing_at) if m and m.next_episode and m.next_airing_at else None,
        )

    def _refresh(self, warm: bool = True) -> None:
        if not self.anime_id or not self.episodes:
            return
        s = self.state()
        items, play = episode_view(s)
        self.play_action = play
        self.model.set_items(items)
        self.set("playLabel", play.label)
        self.set("playShort", play.short)
        self.set("playEnabled", play.number is not None)
        self.set("rewatching", play.rewatching)
        self.set("upNextText", f"Up next: {play.number}" if play.number else "")
        self.set("watchedLine", watched_line(self.episodes, s.progress))
        numbers = [e.number for e in self.episodes]
        self.set("hasFillers", bool(self.fillers and self.fillers.skippable(numbers)))
        self.set("ranges", self._ranges(numbers, items, play.number))
        self.set("paged", len(numbers) > PER_PAGE)
        if warm and play.number and play.kind != "rewatch":
            self.playback.warm(self.anime_id, self.show_title, play.number)   # Play starts at once (3.0)
        self._refresh_seasons()

    def _ranges(self, numbers: list[str], items: list[EpisodeItem], target: str | None) -> list[dict]:
        """The range chips (1–100, 101–200…): each with the first row it starts at."""
        at = {n: i for i, n in enumerate(numbers)}
        pages = page_ranges(numbers)
        out, row = [], 0
        for start, end, label in pages:
            while row < len(items) and at.get(items[row].number, len(numbers)) < start:
                row += 1
            out.append({"label": label, "row": row, "here": target is not None and target in numbers[start:end]})
        return out

    def _saved_state(self):
        dl = self.ctx.downloads
        if dl is None or not self.anime_id:
            return lambda _n: None
        return dl.states_for(self.anime_id)

    def _refresh_library_button(self) -> None:
        show = self.ctx.store.get_show(self.anime_id) if self.anime_id else None
        self.set("inLibrary", bool(show and show.in_library))
        self.set("listsText", lists_text(self.ctx.store, self.anime_id))
        if self._yours_for != self.anime_id:      # (not while you type: only when the show changes)
            self._load_yours()

    def _restyle(self) -> None:
        self.set("tokens", theme_tokens(self.package, theme.user_accent()))
        self.set("holiday", theme.HOLIDAY)

    def _show_choices(self) -> None:
        """This show's Sub/Dub and quality (its own, or your usual)."""
        self.set("dub", bool(show_pref(self.ctx, self.anime_id, "dub")))
        self.set("quality", str(show_pref(self.ctx, self.anime_id, "quality") or "best"))

    # -- related, seasons, stills, fillers ---------------------------------------------------------

    def _load_related(self, media: Media) -> None:
        if self._related_for == media.anilist_id:
            return
        self._related_for = media.anilist_id
        gen = self.gen
        self.ctx.runner.submit(self.ctx.catalog.related, media.anilist_id,
                               on_done=lambda result: gen == self.gen and self._show_related(*result),
                               group="show-related")

    def _show_related(self, related, recs) -> None:
        self._related = (related, recs)
        hide = hiding(self.ctx)
        in_seasons: set[int] = set()
        if self.series is not None and self.series.worth_showing:
            in_seasons = ({s.media.anilist_id for s in self.series.seasons}
                          | {m.anilist_id for m in self.series.extras})
        cards = []
        for r in related:
            if (hide and r.media.maturity.mature) or r.media.anilist_id in in_seasons:
                continue
            cards.append(replace(media_card(r.media), badge=r.label.upper()))
        shown, _hidden = visible(self.ctx, recs)
        self.set("related", [self._card(c) for c in decorate_all(self.ctx, cards)])
        self.set("recs", [self._card(c) for c in decorate_all(self.ctx, [media_card(m) for m in shown])])

    def _card(self, card) -> dict:
        media: Media = card.payload
        self._media_by_id[media.anilist_id] = media
        return {"id": media.anilist_id, "title": card.title, "subtitle": card.subtitle, "badge": card.badge or "",
                "cover": self.pictures.source(card.cover, card.blur), "color": card.color or "",
                "mature": card.mature}

    def _load_seasons(self, media: Media) -> None:
        if self._seasons_for == media.anilist_id:
            return
        self._seasons_for = media.anilist_id
        gen = self.gen
        self.ctx.runner.submit(self.ctx.catalog.series, media,
                               on_done=lambda series: gen == self.gen and self._show_series(series),
                               group="show-seasons")

    def _show_series(self, series) -> None:
        self.series = series
        self._refresh_seasons()
        if self._related is not None:
            self._show_related(*self._related)       # its sequels and prequels are in Seasons now

    def _refresh_seasons(self) -> None:
        """Season cards and Up next, from what you've watched (cheap: no network)."""
        series, media = self.series, self.media
        if series is None or media is None:
            return
        hide = hiding(self.ctx)
        states: dict[int, SeasonState] = {}
        for s in series.seasons:
            m = s.media
            show = self.ctx.store.find_by_anilist(m.anilist_id)
            if m.anilist_id == media.anilist_id and self.anime_id:
                show = self.ctx.store.get_show(self.anime_id) or show
            watched = 0
            if show:
                watched = sum(1 for p in self.ctx.store.show_progress(show.anime_id).values() if p.completed)
            states[m.anilist_id] = SeasonState(watched, m.episodes, m.anilist_id == media.anilist_id,
                                               hide and m.maturity.mature)
        if series.worth_showing:
            cards = []
            for s in series.seasons:
                m, st = s.media, states[s.media.anilist_id]
                self._media_by_id[m.anilist_id] = m
                cards.append({"id": m.anilist_id, "label": s.label, "sub": season_sub(m), "line": season_line(s, st),
                              "picture": self.pictures.source(m.banner or m.cover, st.blur),
                              "color": m.cover_color or "", "current": st.current, "fraction": st.fraction,
                              "done": st.done, "upcoming": (m.status or "") in UPCOMING})
            extras = [m for m in series.extras if not (hide and m.maturity.mature)]
            for m in extras:
                self._media_by_id[m.anilist_id] = m
            n, k = len(series.seasons), len(extras)
            self.set("seasons", cards)
            self.set("extras", [{"id": m.anilist_id, "label": _extra_label(m)} for m in extras])
            self.set("seasonsCount", " · ".join([f"{n} season{'s' if n != 1 else ''}"]
                                                + ([f"{k} movie{'s' if k != 1 else ''} and specials"] if k else [])))
        current = series.find(media.anilist_id)
        nxt = series.after(media.anilist_id)
        done = current is not None and states[media.anilist_id].done and (current.media.status or "") == "FINISHED"
        ready = nxt is not None and (nxt.media.status or "") not in UPCOMING
        show_next = nxt if done and ready and not (hide and nxt.media.maturity.mature) else None
        self._up_next_media = show_next.media if show_next else None
        if show_next is None:
            self.set("upNext", {})
            return
        m = show_next.media
        self.set("upNext", {"title": f"Up next: {show_next.label}",
                            "sub": " · ".join(b for b in (m.display_title, season_sub(m)) if b),
                            "button": f"Start {show_next.label}", "cover": self.pictures.source(m.cover),
                            "color": m.cover_color or ""})

    def _load_wanted_stills(self) -> None:
        target = self.play_action.number if self.play_action else None
        numbers = [e.number for e in self.episodes]
        if target in numbers:
            self._ranges_seen.add(numbers.index(target) // PER_PAGE)
        for r in sorted(self._ranges_seen):
            self._load_stills(r)

    def _load_stills(self, r: int) -> None:
        """Ask for one 100-episode range's stills (once per show and range)."""
        stills = getattr(self.ctx, "stills", None)
        if stills is None or not self.media or not self.episodes or not 0 <= r * PER_PAGE < len(self.episodes):
            return
        key = (self.anime_id, self.media.anilist_id, r)
        if key in self._stills_asked:
            return
        self._stills_asked.add(key)
        wanted = [(ep.number, ep.title) for ep in self.episodes[r * PER_PAGE:(r + 1) * PER_PAGE]]
        media, gen = self.media, self.gen
        self.ctx.runner.submit(
            stills.for_episodes, media.anilist_id, media.mal_id, wanted,
            on_done=lambda found: gen == self.gen and self._on_stills(found),
            group=f"show-stills-{r}",
        )

    def _on_stills(self, found: dict[str, str]) -> None:
        self.stills.update(found)
        for number, url in found.items():
            if url:
                self.model.patch(number, still=url)

    def _load_fillers(self) -> None:
        """Which episodes are filler (Anime Filler List), once per show."""
        guide = getattr(self.ctx, "fillers", None)
        if guide is None or not self.media or not self.episodes:
            return
        key = (self.anime_id, self.media.anilist_id)
        if self._fillers_for == key:
            return
        self._fillers_for = key
        gen, titles = self.gen, [*self.media.all_titles, self.show_title]
        self.ctx.runner.submit(guide.for_titles, titles,
                               on_done=lambda info: gen == self.gen and self._on_fillers(info),
                               group="show-fillers")

    def _on_fillers(self, info: FillerInfo) -> None:
        self.fillers = info
        self.set("fillerNote", info.summary([ep.number for ep in self.episodes]) or "")
        self._refresh()

    # -- playback -----------------------------------------------------------------------------

    def _on_busy(self, anime_id: str, episode: str, text: str) -> None:
        if anime_id == self.anime_id:
            self.busy = (episode, text)
            self.model.set_busy(episode, text)
            self.set("status", f"Episode {episode}: {text}")

    def _on_started(self, anime_id: str, episode: str, kind: str) -> None:
        if anime_id == self.anime_id:
            self.busy = None
            self.model.set_busy(None)
            self.set("status", "")
            self._refresh()
        if kind != "anigui":
            self.toast.emit(f"Playing episode {episode} in {'IINA' if kind == 'iina' else 'mpv'}", False)

    def _on_failed(self, anime_id: str, episode: str, message: str) -> None:
        if anime_id == self.anime_id:
            self.busy = None
            self.model.set_busy(None)
            self.set("status", "")
        self.toast.emit(f"Couldn't play episode {episode}: {message}", True)

    def _on_progress(self, anime_id: str, episode: str) -> None:
        """While playing: the episode's bar moves in place (a whole refresh once it's watched)."""
        if anime_id != self.anime_id:
            return
        p = self.ctx.store.get_progress(anime_id, episode)
        if p is None:
            return
        shown = self.model.item(episode)
        if p.completed and shown is not None and shown.state != "watched":
            self._refresh(warm=False)
        else:
            self.model.patch(episode, state="watched" if p.completed else "progress", fraction=p.fraction,
                             playing=True, left=minutes_left(p))
        rw = self.ctx.store.rewatch(anime_id)
        if p.completed and rw and rw[0] == episode:           # on to the next one this time round
            numbers = [e.number for e in self.episodes]
            i = numbers.index(episode) if episode in numbers else -1
            self.ctx.store.advance_rewatch(anime_id, numbers[i + 1] if 0 <= i < len(numbers) - 1 else None)

    def _rested(self) -> None:
        if self._rest_on and self.anime_id:
            self.playback.warm(self.anime_id, self.show_title, self._rest_on)

    def _mark(self, episode: str, action: str) -> None:
        if not self.anime_id:
            return
        dl = self.ctx.downloads
        if action == "download" and dl is not None:
            if dl.start(self.anime_id, self.show_title, episode):
                self.toast.emit(downloading_note(self.ctx, episode), False)
            return
        if action == "cancel_download" and dl is not None:
            dl.cancel(self.anime_id, episode)
            return
        if action == "remove_download" and dl is not None:
            dl.remove(self.anime_id, episode)
            return
        if action == "rewatch":
            self.ctx.store.start_rewatch(self.anime_id, episode)
        elif action == "upto":
            for ep in self.episodes:
                self.ctx.store.mark_watched(self.anime_id, ep.number, True)
                if ep.number == episode:
                    break
        else:
            self.ctx.store.mark_watched(self.anime_id, episode, action == "watched")
        self._refresh()
        self.libraryChanged.emit()

    def _not_interested(self, media: Media) -> None:
        self.ctx.store.set_not_interested(media.anilist_id, media.display_title, True)
        self.apply_content_filter()
        self.libraryChanged.emit()          # (Home drops it too)
        self.toast.emit(f"You won't see {media.display_title} in suggestions.", False)

    def _pref_changed(self, key: str, _value) -> None:
        """Keep the filler switches, Sub/Dub and quality in step with Settings."""
        if key in ("hide_fillers", "skip_fillers"):
            self.set("hideFillers" if key == "hide_fillers" else "skipFillers", bool(self.ctx.pref(key)))
            self._refresh()
        elif key in ("dub", "quality"):
            self._show_choices()            # (this show's own choice wins over your usual)
        elif key == "accent":
            QTimer.singleShot(0, self._restyle)   # after the window switched the colours

    def _popup(self, menu: QMenu) -> None:
        self.last_menu = menu
        if self.menu_test:
            menu.aboutToShow.emit()
        else:
            menu.exec(QCursor.pos())

    # -- yours: rating, tags and a note ---------------------------------------------------------

    def _load_yours(self) -> None:
        self._save_note()
        aid = self._yours_for = self.anime_id
        n = self.ctx.store.notes(aid) if aid else None
        self.set("hasYours", aid is not None)
        self.set("rating", (n.rating or 0) if n else 0)
        self.set("tags", list(n.tags) if n else [])
        self.set("note", n.note if n else "")

    def _save_note(self) -> None:
        self._note_timer.stop()
        text, self._note_text = self._note_text, None
        if self.anime_id and text is not None and text.strip() != self.ctx.store.notes(self.anime_id).note:
            self.ctx.store.set_note(self.anime_id, text)

    def _lists_changed(self) -> None:
        self.set("listsText", lists_text(self.ctx.store, self.anime_id))
        self.libraryChanged.emit()

    # -- what QML calls --------------------------------------------------------------------------

    @Slot()
    def back(self) -> None:
        self.backRequested.emit()

    @Slot()
    def play(self) -> None:
        """The big button (and the compact bar's)."""
        play = self.play_action
        if not play or not play.number or not self.anime_id:
            return
        if play.kind == "rewatch":
            self.ctx.store.start_rewatch(self.anime_id, play.number)     # Watch again: Rewatch mode
            self._refresh(warm=False)
        self.playEpisode(play.number)

    @Slot(str)
    def playEpisode(self, number: str) -> None:
        if self.anime_id:
            self.playback.play(self.anime_id, self.show_title, number)

    @Slot()
    def stopRewatch(self) -> None:
        if self.anime_id:
            self.ctx.store.stop_rewatch(self.anime_id)
            self._refresh()
            self.libraryChanged.emit()

    @Slot()
    def toggleLibrary(self) -> None:
        if not self.anime_id:
            return
        show = self.ctx.store.get_show(self.anime_id)
        adding = not (show and show.in_library)
        self.ctx.store.set_in_library(self.anime_id, adding)
        self._refresh_library_button()
        self.libraryChanged.emit()
        if adding and theme.HOLIDAY:
            self.toast.emit("🎁 Saved", False)
            self.bowPop.emit()

    @Slot()
    def openLists(self) -> None:
        if self.anime_id:
            self.lists_menu.anime_id = self.anime_id
            self._popup(self.lists_menu)

    @Slot()
    def openSettings(self) -> None:
        """This show's own skipping and subtitle size (2.0)."""
        if not self.anime_id:
            return
        store, aid = self.ctx.store, self.anime_id
        own = store.show_settings(aid)
        menu = QMenu(self.host)
        menu.addAction(f"For {self.show_title or 'this show'}").setEnabled(False)
        for key, label in (("skip_intro", "Skip intros"), ("skip_ending", "Skip endings")):
            sub = menu.addMenu(label)
            usual = "on" if self.ctx.pref(key) else "off"
            for text, value in ((f"Usual ({usual})", None), ("Always", True), ("Never", False)):
                act = sub.addAction(text)
                act.setCheckable(True)
                act.setChecked(own.get(key, None) == value if value is not None else key not in own)
                act.triggered.connect(lambda _c=False, k=key, v=value: store.set_show_setting(aid, k, v))
        sub = menu.addMenu("Subtitle size")
        usual = next((n for k, n, _v in SUB_SIZES if k == self.ctx.pref("sub_size")), "Normal")
        for text, value in ((f"Usual ({usual.lower()})", None), *((n, k) for k, n, _v in SUB_SIZES)):
            act = sub.addAction(text)
            act.setCheckable(True)
            act.setChecked(own.get("sub_size") == value if value is not None else "sub_size" not in own)
            act.triggered.connect(lambda _c=False, v=value: store.set_show_setting(aid, "sub_size", v))
        menu.addSeparator()
        menu.addAction("Use my usual settings for everything").triggered.connect(self._reset_show_settings)
        self._popup(menu)

    def _reset_show_settings(self) -> None:
        for key in list(self.ctx.store.show_settings(self.anime_id)):
            self.ctx.store.set_show_setting(self.anime_id, key, None)
        self._show_choices()

    @Slot(bool)
    def setDub(self, on: bool) -> None:
        """Sub/Dub on a show page: remembered for this show, and your usual for new shows."""
        self.ctx.set_pref("dub", bool(on))
        if self.anime_id:
            self.ctx.store.set_show_setting(self.anime_id, "dub", bool(on))
        self._show_choices()

    @Slot(str)
    def setQuality(self, quality: str) -> None:
        self.ctx.set_pref("quality", quality)
        if self.anime_id:
            self.ctx.store.set_show_setting(self.anime_id, "quality", str(quality))
        self._show_choices()

    @Slot(str)
    def setTab(self, name: str) -> None:
        if name in ("episodes", "details", "related"):
            self.set("tab", name)

    @Slot(str)
    def jump(self, text: str) -> None:
        """Jump to episode: scroll to it and ring it."""
        text = text.strip()
        if not text:
            return
        numbers = [ep.number for ep in self.episodes]
        at = find_episode(numbers, text)
        if at is None:
            self.set("jumpError", f"No episode {text}")
            return
        self.set("jumpError", "")
        self.jumped_to = numbers[at]
        self._refresh(warm=False)
        self._ranges_seen.add(at // PER_PAGE)
        self._load_stills(at // PER_PAGE)
        row = self.model.row_of(numbers[at])
        if row is not None:
            self.scrollTo.emit(row)

    @Slot()
    def editJump(self) -> None:
        self.set("jumpError", "")

    @Slot(bool)
    def setHideFillers(self, on: bool) -> None:
        self.ctx.set_pref("hide_fillers", bool(on))

    @Slot(bool)
    def setSkipFillers(self, on: bool) -> None:
        self.ctx.set_pref("skip_fillers", bool(on))

    @Slot(str, bool)
    def hoverEpisode(self, number: str, inside: bool) -> None:
        """The pointer came onto (or left) an episode; resting on one for 300 ms warms its link."""
        if inside and number != self._rest_on:
            self._rest_on = number
            self._rest.start()
        elif not inside and number == self._rest_on:
            self._rest_on = None
            self._rest.stop()

    @Slot(str)
    def episodeMenu(self, number: str) -> None:
        item = self.model.item(number)
        if item is None or item.upcoming or not self.anime_id:
            return
        menu = QMenu(self.host)
        if item.state == "watched":
            menu.addAction("Mark as unwatched", lambda: self._mark(number, "unwatched"))
        else:
            menu.addAction("Mark as watched", lambda: self._mark(number, "watched"))
        menu.addAction(f"Mark episodes up to {number} as watched", lambda: self._mark(number, "upto"))
        menu.addSeparator()
        menu.addAction(f"Rewatch from episode {number}", lambda: self._mark(number, "rewatch"))
        add_download_actions(menu, number, item.saved, self._mark)
        self._popup(menu)

    @Slot(int)
    def rangeInView(self, r: int) -> None:
        """QML: this 100-episode range is on screen (its stills load once)."""
        if r >= 0 and r not in self._ranges_seen:
            self._ranges_seen.add(r)
            self._load_stills(r)

    @Slot(int)
    def openMedia(self, anilist_id: int) -> None:
        """A season, a movie or special, a Related card or a recommendation."""
        media = self._media_by_id.get(anilist_id)
        if media is not None and not (self.media and media.anilist_id == self.media.anilist_id):
            self.openItem.emit(media)

    @Slot(int)
    def suggestionMenu(self, anilist_id: int) -> None:
        media = self._media_by_id.get(anilist_id)
        if media is None:
            return
        menu = QMenu(self.host)
        menu.addAction("Not interested").triggered.connect(lambda: self._not_interested(media))
        self._popup(menu)

    @Slot()
    def startNext(self) -> None:
        if self._up_next_media is not None:
            self.openNext.emit(self._up_next_media)

    @Slot(int)
    def setRating(self, rating: int) -> None:
        """1..10 half stars; 0 clears it."""
        if self.anime_id:
            self.ctx.store.set_rating(self.anime_id, rating or None)
            self.set("rating", rating or 0)

    @Slot(str)
    def addTag(self, text: str) -> None:
        text = text.strip()
        if not text or not self.anime_id:
            return
        self.ctx.store.set_tags(self.anime_id, list(self.ctx.store.notes(self.anime_id).tags) + [text])
        self.set("tags", list(self.ctx.store.notes(self.anime_id).tags))

    @Slot(str)
    def removeTag(self, tag: str) -> None:
        if not self.anime_id:
            return
        self.ctx.store.set_tags(self.anime_id, [t for t in self.ctx.store.notes(self.anime_id).tags if t != tag])
        self.set("tags", list(self.ctx.store.notes(self.anime_id).tags))

    @Slot(str)
    def editNote(self, text: str) -> None:
        """Saves as you type, a moment after you stop."""
        self._note_text = text
        self._note_timer.start()

    # -- the window's part (DetailPage's methods) -----------------------------------------------------

    def refresh_if_showing(self) -> None:
        self._restyle()
        self._refresh()
        self._refresh_library_button()

    def reload_yours(self) -> None:
        """Your data was restored: your rating, tags and note as saved (a note being typed is dropped)."""
        self._note_timer.stop()
        self._note_text = None
        self._load_yours()

    def apply_content_filter(self) -> None:
        """Hide 18+ shows (or Not interested) changed: the related rows follow it."""
        if self._related is not None:
            self._show_related(*self._related)
        self._refresh_seasons()

    def refresh_downloads(self) -> None:
        """Downloads changed: the ⬇ badges on the episode tiles."""
        if self.anime_id and self.episodes:
            state = self._saved_state()
            for item in list(self.model.items):
                if not item.upcoming:
                    self.model.patch(item.number, saved=state(item.number))


def _find_streamable(catalog, media: Media):
    """Where an AniList show streams, keeping its details for next time (worker thread)."""
    catalog.keep_media(media)
    return catalog.find_streamable(media)


# -- the page ----------------------------------------------------------------------------------------------

class QuickShowPage(QQuickWidget):
    """The 3.0 Show screen: one Qt Quick view with DetailPage's public surface (signals,
    open_show / open_media, refresh_if_showing, apply_content_filter, refresh_downloads,
    anime_id, current_item, pending_mature_checked). The built-in player's theater stays on the
    2.x page; Play here calls playback.play exactly as it does there."""

    backRequested = Signal()
    openItem = Signal(object)
    openNext = Signal(object)
    libraryChanged = Signal()
    toast = Signal(str, bool)
    bound = Signal(str)

    def __init__(self, ctx, playback, parent=None) -> None:
        use_opengl()                 # the player draws with OpenGL; every Qt Quick view must too
        load_inter()
        super().__init__(parent)
        self.ctx = ctx
        self.pictures = ShowPictures(ctx.images, self)
        self.episodes_model = EpisodeListModel(self.pictures.source, self)
        self.show_model = ShowModel(ctx, playback, self.episodes_model, self.pictures, self)
        for name in ("backRequested", "openItem", "openNext", "libraryChanged", "toast", "bound"):
            getattr(self.show_model, name).connect(getattr(self, name))
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setMouseTracking(True)                            # hover with no button held (tiles warm on it)
        self.setClearColor(QColor("#0E0F13"))                  # Theme.bg
        engine = self.engine()
        engine.addImportPath(str(QML_DIR))
        self.rootContext().setContextProperty("pictures", self.pictures)
        self.rootContext().setContextProperty("show", self.show_model)
        self.rootContext().setContextProperty("episodes", self.episodes_model)
        self.setSource(QUrl.fromLocalFile(str(QML_DIR / "Show.qml")))
        for err in self.errors():
            print(f"show page (3.0): {err.toString()}", flush=True)

    def open_show(self, anime_id: str, title: str, poster: str | None = None, autoplay: bool | str = False) -> None:
        self.show_model.open_show(anime_id, title, poster, autoplay)

    def open_media(self, media: Media, autoplay: bool | str = False) -> None:
        self.show_model.open_media(media, autoplay)

    def refresh_if_showing(self) -> None:
        self.show_model.refresh_if_showing()

    def set_holiday(self, package: HolidayPackage | None) -> None:
        """The holiday package that's on (its colours), or None."""
        self.show_model.package = package
        self.show_model._restyle()
        self.show_model.refresh_if_showing()

    def apply_content_filter(self) -> None:
        self.show_model.apply_content_filter()

    def refresh_downloads(self) -> None:
        self.show_model.refresh_downloads()

    def reload_yours(self) -> None:
        self.show_model.reload_yours()

    @property
    def anime_id(self) -> str | None:
        return self.show_model.anime_id

    @property
    def current_item(self):
        return self.show_model.current_item

    @property
    def pending_mature_checked(self) -> bool:
        return self.show_model.pending_mature_checked

    @pending_mature_checked.setter
    def pending_mature_checked(self, value: bool) -> None:
        self.show_model.pending_mature_checked = value

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.show_model._restyle()            # (the colours may have changed while it was hidden)
