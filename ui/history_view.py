"""AniGUI 3.0's Stats › History in Qt Quick (design/3.0/screens/Stats-History), behind `new_look`:
today's Timeline and Moments side by side.

Three layers, as on Library (ui/library_view.py):

- Pure, no Qt and no store: HistoryState (what you did, the frames you kept, what to keep out) in,
  history_view() out: the timeline's rows (today's words, by day) and the moments' cards.
- TimelineModel, MomentsModel and HistoryModel: what ui/qml/History.qml binds to. A moment's
  right-click menu is today's (ui/library_page.moment_menu).
- QuickHistoryView: the QQuickWidget. It's made the first time History is shown, under the Stats
  header (ui/stats_view.py), and refreshed each time it comes into view.

What stays private: a show that's only in locked lists you haven't opened isn't in the timeline or
Moments (today's rule), and a locked list's name never appears. The timeline keeps a list's name as
it was when the show was added, so "Added to <list>" is a row only while that name is an open list's
now: a list since locked, renamed or deleted isn't named.

The timeline also shows the frames you kept ("Kept a moment", at the time you kept the frame) and
the shows you finished ("Finished the show", at the time the last episode finished), mixed in with
the rest, newest first by time within each day.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QCursor
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QMenu

from core.store import Moment, Moment_

from . import theme
from .holiday_package import HolidayPackage, theme_tokens
from .library_page import day_label, moment_menu, moment_text
from .listmodel import KeyedListModel
from .quick_player import QML_DIR, ViewState, _prop, load_inter, use_opengl
from .show_view import ShowPictures

PRIVATE = "Everything here stays on this Mac"
EMPTY_TIMELINE = "Your timeline fills in as you watch, save, list and rate shows."          # today's words
TIMELINE_DAYS = 90
KEPT_A_MOMENT = "Kept a moment"
KEEP_HINT = "Press B (or ⌘S) while an episode plays to keep that frame."
EMPTY_MOMENTS = KEEP_HINT + " Your moments show up here; click one to watch from that second."   # today's
WATCH_HERE = "click to watch from here"


# -- the view, pure --------------------------------------------------------------------------------

@dataclass(frozen=True)
class TimelineRow:
    key: str
    day: str                   # "Today", "Yesterday", "Monday", "December 2"
    what: str                  # "Watched episode 8", "Saved it", "Rated it ★★★★", "Kept a moment"…
    title: str
    poster: str | None
    time: str                  # "9:41 PM"
    anime_id: str


@dataclass(frozen=True)
class MomentCard:
    key: str
    title: str                 # "Starfall Academy · Ep 4"
    line: str                  # "14:32 · click to watch from here", or "14:32 · <your note>"
    frame: str                 # the picture on this Mac ("" if there's none)
    moment: Moment_


@dataclass(frozen=True)
class HistoryState:
    events: tuple[Moment, ...]                   # Store.timeline(): newest first
    moments: tuple[Moment_, ...]                 # Store.moments(): newest first
    today: dt.date
    hidden: frozenset[str] = frozenset()         # shows only in locked lists you haven't opened
    lists: frozenset[str] = frozenset()          # your open lists' names now, case folded
    finished: tuple[Moment, ...] = ()            # shows whose episodes are all watched, kind "finished"


@dataclass(frozen=True)
class HistoryView:
    rows: tuple[TimelineRow, ...]
    moments: tuple[MomentCard, ...]
    kept: str                  # "4 kept"
    timeline_empty: str        # nothing in the timeline: what to say ("" when there is)
    moments_empty: str


def clock(seconds: float) -> str:
    """Where in the episode: "03:10", "1:02:03"."""
    h, rest = divmod(max(0, int(seconds)), 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _private(m: Moment, s: HistoryState) -> bool:
    return m.anime_id in s.hidden or (m.kind == "listed" and m.detail.casefold() not in s.lists)


def _time(at: float) -> str:
    return dt.datetime.fromtimestamp(at).strftime("%-I:%M %p")


def history_view(s: HistoryState) -> HistoryView:
    entries: list[tuple[float, TimelineRow]] = []
    for m in (*s.events, *s.finished):
        if not _private(m, s):
            entries.append((m.at, TimelineRow(f"{m.kind}:{m.anime_id}:{m.at}", day_label(m.day, s.today),
                                              moment_text(m), m.title, m.poster, _time(m.at), m.anime_id)))
    for m in s.moments:
        if m.anime_id not in s.hidden:
            entries.append((m.at, TimelineRow(f"kept:{m.moment_id}",
                                              day_label(dt.date.fromtimestamp(m.at).isoformat(), s.today),
                                              KEPT_A_MOMENT, m.title, m.poster, _time(m.at), m.anime_id)))
    entries.sort(key=lambda entry: entry[0], reverse=True)
    rows = tuple(row for _at, row in entries)
    moments = tuple(MomentCard(f"moment:{m.moment_id}", f"{m.title} · Ep {m.episode}",
                               f"{clock(m.position)} · {m.note or WATCH_HERE}", m.image, m)
                    for m in s.moments if m.anime_id not in s.hidden)
    return HistoryView(rows, moments, f"{len(moments)} kept" if moments else "",
                       "" if rows else EMPTY_TIMELINE, "" if moments else EMPTY_MOMENTS)


def finished_shows(store, catalog=None, today: dt.date | None = None) -> tuple[Moment, ...]:
    """Shows you finished in the timeline's window: one Moment per show (kind "finished"), at the
    time its last episode finished. A show's episode list on disk says what's left; without one,
    AniList's finished count does (an airing show is only caught up, not finished)."""
    today = today or dt.date.today()
    since = dt.datetime.combine(today - dt.timedelta(days=TIMELINE_DAYS), dt.time.min).timestamp()
    by_show: dict[str, list] = {}
    for p in store.all_progress():
        if p.completed:
            by_show.setdefault(p.anime_id, []).append(p)
    if not by_show:
        return ()
    saved = store.saved_episodes_many(by_show)
    shows = {aid: show for aid in by_show if (show := store.get_show(aid)) is not None}
    kept = catalog.kept_media_many(s.anilist_id for s in shows.values()) if catalog is not None else {}
    out: list[Moment] = []
    for aid, done in by_show.items():
        show = shows.get(aid)
        if show is None:
            continue
        media = kept.get(show.anilist_id or -1)
        if media is not None and (media.status or "") == "RELEASING":
            continue
        episodes = saved.get(aid)
        if episodes:
            numbers = {str(n) for n, _i, _t in episodes}
            watched = {p.episode for p in done}
            if not numbers or not numbers <= watched:
                continue
            at = max(p.updated_at for p in done if p.episode in numbers)
        else:
            if media is None or media.status != "FINISHED" or not media.episodes or len(done) < media.episodes:
                continue
            at = max(p.updated_at for p in done)
        if at < since:
            continue
        out.append(Moment(at, dt.date.fromtimestamp(at).isoformat(), "finished", aid, "", show.title, show.poster))
    return tuple(sorted(out, key=lambda m: m.at, reverse=True))


# -- what QML reads ----------------------------------------------------------------------------------

def open_lists(store) -> frozenset[str]:
    """HistoryState.lists: your open lists' names now (from the store)."""
    return frozenset(sl.name.casefold() for sl in store.lists() if not sl.locked)


class TimelineModel(KeyedListModel):
    ROLES = ("key", "day", "what", "title", "picture", "time")

    def __init__(self, source: Callable[[str | None], str], parent=None) -> None:
        super().__init__(lambda row: row.key, parent)
        self._source = source

    def role(self, row: TimelineRow, name: str):
        return self._source(row.poster) if name == "picture" else getattr(row, name)


class MomentsModel(KeyedListModel):
    ROLES = ("key", "title", "line", "picture")

    def __init__(self, source: Callable[[str | None], str], parent=None) -> None:
        super().__init__(lambda card: card.key, parent)
        self._source = source

    def role(self, card: MomentCard, name: str):
        return self._source(card.frame) if name == "picture" else getattr(card, name)


class HistoryModel(ViewState):
    """What History.qml sees as `history`; its rows are in `timeline` and `moments`."""

    openItem = Signal(object)          # Show: a timeline row's show page
    playMoment = Signal(object)        # Moment_: play from that second

    kept, keptChanged = _prop("kept", str, "")
    timelineEmpty, timelineEmptyChanged = _prop("timelineEmpty", str, "")
    momentsEmpty, momentsEmptyChanged = _prop("momentsEmpty", str, "")
    tokens, tokensChanged = _prop("tokens", "QVariantMap", theme_tokens(None, "#FF7A3D"))
    privateNote, privateNoteChanged = _prop("privateNote", str, PRIVATE)
    firstDay, firstDayChanged = _prop("firstDay", str, "")             # the first day heading (no gap above it)
    hint, hintChanged = _prop("hint", str, KEEP_HINT)

    def __init__(self, ctx, timeline: TimelineModel, moments: MomentsModel, host) -> None:
        super().__init__(host)
        self.ctx, self.timeline, self.moments, self.host = ctx, timeline, moments, host
        self.hidden = lambda: set()                    # the window's: shows only in locked lists
        self.package: HolidayPackage | None = None
        self.today = dt.date.today                     # (tests pin the day)
        self.menu_test = False                         # tests: build menus without showing them
        self.last_menu: QMenu | None = None
        ctx.events.changed.connect(self._pref_changed)
        self._restyle()

    def refresh(self) -> None:
        """From the store again (History came into view, or a moment was kept, changed or deleted)."""
        store = self.ctx.store
        view = history_view(HistoryState(
            tuple(store.timeline()), tuple(store.moments()), self.today(), frozenset(self.hidden()),
            open_lists(store), finished_shows(store, self.ctx.catalog, self.today())))
        self.timeline.set_items(list(view.rows))
        self.moments.set_items(list(view.moments))
        for name, value in (("kept", view.kept), ("timelineEmpty", view.timeline_empty),
                            ("firstDay", view.rows[0].day if view.rows else ""),
                            ("momentsEmpty", view.moments_empty)):
            self.set(name, value)

    # -- what you did ------------------------------------------------------------------------------

    @Slot(str)
    def openRow(self, key: str) -> None:
        row = self.timeline.row_of(key)
        show = self.ctx.store.get_show(self.timeline.items[row].anime_id) if row is not None else None
        if show is not None:
            self.openItem.emit(show)

    @Slot(str)
    def play(self, key: str) -> None:
        row = self.moments.row_of(key)
        if row is not None:
            self.playMoment.emit(self.moments.items[row].moment)

    @Slot(str)
    def momentMenu(self, key: str) -> None:
        """Today's moment menu: a note, or delete it."""
        row = self.moments.row_of(key)
        if row is None:
            return
        self.last_menu = menu = moment_menu(self.host, self.ctx, self.moments.items[row].moment, self.refresh)
        if not self.menu_test:
            menu.exec(QCursor.pos())

    # -- the look ----------------------------------------------------------------------------------

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.package = package
        self._restyle()

    def _restyle(self) -> None:
        self.set("tokens", theme_tokens(self.package, theme.user_accent()))

    def _pref_changed(self, key: str, _value) -> None:
        if key == "accent":
            QTimer.singleShot(0, self._restyle)       # after the window set your accent


# -- the view ----------------------------------------------------------------------------------------

class QuickHistoryView(QQuickWidget):
    """Stats › History. The Stats page (ui/stats_view.py) holds it under its header."""

    openItem = Signal(object)
    playMoment = Signal(object)

    def __init__(self, ctx, parent=None) -> None:
        use_opengl()
        load_inter()
        super().__init__(parent)
        self.pictures = ShowPictures(ctx.images, self)
        self.timeline = TimelineModel(self.pictures.source, self)
        self.moments = MomentsModel(self.pictures.source_file, self)
        self.model = HistoryModel(ctx, self.timeline, self.moments, self)
        self.model.openItem.connect(self.openItem)
        self.model.playMoment.connect(self.playMoment)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setClearColor(QColor("#0E0F13"))                  # Theme.bg, as the Stats header's
        self.engine().addImportPath(str(QML_DIR))
        for name, value in (("pictures", self.pictures), ("history", self.model), ("timeline", self.timeline),
                            ("moments", self.moments)):
            self.rootContext().setContextProperty(name, value)
        self.setSource(QUrl.fromLocalFile(str(QML_DIR / "History.qml")))
        for err in self.errors():
            print(f"history (3.0): {err.toString()}", flush=True)

    @property
    def hidden(self):
        return self.model.hidden

    @hidden.setter
    def hidden(self, fn) -> None:
        self.model.hidden = fn

    def refresh(self) -> None:
        self.model.refresh()

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.model.set_holiday(package)
