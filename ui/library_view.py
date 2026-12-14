"""AniGUI 3.0's Library in Qt Quick (design/3.0/screens/Library), behind `new_look`.

Three layers, as on Home and Search (ui/home_view.py, ui/search_view.py):

- Pure, no Qt and no store: LibraryState (your shows, your lists, AniList's details on disk, the
  chip, the sort and the filters) in, library_view() out: the chips, the cards, the count and what
  to say when there's nothing to show. Filters, sort_shows() and progress_line() are its parts.
- LibraryChipsModel, HomeCardsModel and LibraryModel: what ui/qml/Library.qml binds to. The sort
  and filter menus and a card's right-click menu are native menus (as today's Search filters).
- QuickLibraryPage: the QQuickWidget. It's made the first time Library opens, and the window
  refreshes it each time it comes into view.

Chips are All, Saved, then your lists in their order. Opening a chip goes through the window
(MainWindow.open_library), so a locked list asks for Touch ID exactly as today's Library does.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Mapping, Sequence

from PySide6.QtCore import QPoint, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QCursor
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QMenu

from core.anilist import Media
from core.store import SAVED, OwnedShow, Show, ShowList

from . import theme
from .cards import format_label
from .holiday_package import HolidayPackage, theme_tokens
from .home_view import MAX_COVER_LOOKUPS, CardView, HomeCardsModel
from .library import list_label
from .listmodel import KeyedListModel
from .mature import hiding
from .quick_player import QML_DIR, ViewState, _prop, load_inter, use_opengl
from .show_view import ShowPictures

ALL = "all"
EMPTY_ALL = "Save a show, add one to a list, or rate one, and it shows up here."       # today's wording
EMPTY_SAVED = "Nothing saved yet. Open any show and press “+ Save”."
EMPTY_LIST = "Nothing here yet. On any show page, use “Lists” to add it."
EMPTY_FILTERED = "No shows here match these filters."

SortKey = Literal["watched", "added", "rating", "title"]
SORTS: dict[str, str] = {"watched": "Recently watched", "added": "Recently added", "rating": "Rating",
                         "title": "Title"}
Facet = Literal["genre", "year", "format", "status"]
FACETS: dict[str, str] = {"genre": "Genre", "year": "Year", "format": "Format", "status": "Status"}
STATUS_LABELS = {"RELEASING": "Airing", "FINISHED": "Finished", "NOT_YET_RELEASED": "Not yet aired",
                 "HIATUS": "On hiatus", "CANCELLED": "Cancelled"}


# -- the view, pure --------------------------------------------------------------------------------

def chip_key(list_id: int | None) -> str:
    return ALL if list_id is None else f"list:{list_id}"


def facts(media: Media | None) -> dict[str, frozenset]:
    """What a filter can check a show against: its kept AniList details (nothing without them)."""
    if media is None:
        return {}
    return {"genre": frozenset(media.genres), "year": frozenset({media.year} if media.year else ()),
            "format": frozenset({media.format} if media.format else ()),
            "status": frozenset({media.status} if media.status else ())}


@dataclass(frozen=True)
class Filters:
    """Shows that match: within a facet any value you ticked, across facets all of them. A show
    without the detail a facet needs isn't hidden by that facet (it can't be checked)."""
    on: Mapping[str, frozenset] = field(default_factory=dict)      # facet -> the values ticked

    @property
    def count(self) -> int:
        return sum(len(v) for v in self.on.values())

    def toggled(self, facet: str, value) -> "Filters":
        values = set(self.on.get(facet, ()))
        values.symmetric_difference_update({value})
        on = {k: v for k, v in self.on.items() if k != facet}
        if values:
            on[facet] = frozenset(values)
        return Filters(on)

    def check(self, media: Media | None) -> Literal["match", "unchecked", "no"]:
        """"unchecked": shown, though some ticked facet couldn't be checked for want of details."""
        known = facts(media)
        unchecked = False
        for facet, wanted in self.on.items():
            values = known.get(facet)
            if not values:
                unchecked = True
            elif not values & wanted:
                return "no"
        return "unchecked" if unchecked else "match"


def filter_options(medias: Sequence[Media]) -> dict[str, tuple]:
    """Each facet's values among your shows' kept details: genres A–Z, years newest first,
    formats and statuses in a fixed order."""
    genres, years, formats, statuses = set(), set(), set(), set()
    for m in medias:
        genres.update(m.genres)
        years.update({m.year} if m.year else ())
        formats.update({m.format} if m.format else ())
        statuses.update({m.status} if m.status else ())
    return {"genre": tuple(sorted(genres, key=str.casefold)), "year": tuple(sorted(years, reverse=True)),
            "format": tuple(sorted(formats, key=lambda f: format_label(f) or f)),
            "status": tuple(s for s in STATUS_LABELS if s in statuses) + tuple(sorted(statuses - set(STATUS_LABELS)))}


def option_label(facet: str, value) -> str:
    if facet == "format":
        return format_label(value) or str(value)
    if facet == "status":
        return STATUS_LABELS.get(value, str(value).replace("_", " ").title())
    return str(value)


def progress_line(watched: int, total: int | None, started: bool) -> tuple[str, float | None]:
    """Under a card, how far you are, in the show page's words ("7 of 12 watched"), and the bar's
    fill (None: no bar, the total isn't known)."""
    if total:
        return f"{watched} of {total} watched", min(1.0, watched / total)
    if watched:
        return f"{watched} episode{'s' if watched != 1 else ''} watched", None
    return ("Started" if started else "Not started"), None


def sort_shows(shows: Sequence[OwnedShow], sort: str, added: Mapping[str, float]) -> list[OwnedShow]:
    """`added`: when each show joined what's on show (the list's own date in a list)."""
    def when(s: OwnedShow) -> float:
        return added.get(s.show.anime_id, s.added) or 0.0
    by_added = sorted(shows, key=lambda s: -when(s))
    if sort == "watched":
        return sorted(by_added, key=lambda s: -(s.watched_at or 0.0))
    if sort == "rating":
        return sorted(by_added, key=lambda s: (s.rating is None, -(s.rating or 0)))
    if sort == "title":
        return sorted(by_added, key=lambda s: s.show.title.casefold())
    return by_added


@dataclass(frozen=True)
class Chip:
    key: str                           # "all", "list:0" (Saved), "list:7"
    label: str
    locked: bool = False


@dataclass(frozen=True)
class LibraryState:
    shows: tuple[OwnedShow, ...]                     # every show of yours, newest first
    lists: tuple[ShowList, ...]                      # Saved first, then yours in their order
    members: Mapping[int, Mapping[str, float]]       # list id -> its shows, with when each was added
    kept: Mapping[int, Media]                        # AniList's details on disk, by AniList id
    aired: Mapping[str, int] = field(default_factory=dict)   # episode lists on disk, by show id: their length
    hidden: frozenset[str] = frozenset()             # only in locked lists you haven't opened: not in All
    hide_mature: bool = True
    list_id: int | None = None                       # the chip: None for All
    sort: str = "watched"
    filters: Filters = Filters()


@dataclass(frozen=True)
class LibraryView:
    chips: tuple[Chip, ...]
    chip: str
    cards: tuple[CardView, ...]
    count: str                         # "24 shows"
    empty: str                         # nothing to show: what to say
    clear: bool                        # the empty state offers "Clear filters"
    options: dict[str, tuple]          # the filter menu's values


def library_view(s: LibraryState) -> LibraryView:
    chips = (Chip(ALL, "All"),) + tuple(Chip(chip_key(sl.list_id), list_label(sl), sl.locked) for sl in s.lists)
    if s.list_id is None:
        added: Mapping[str, float] = {}
        mine = [o for o in s.shows if o.show.anime_id not in s.hidden]
        empty = EMPTY_ALL
    else:
        added = s.members.get(s.list_id, {})
        mine = [o for o in s.shows if o.show.anime_id in added]
        empty = EMPTY_SAVED if s.list_id == SAVED else EMPTY_LIST
    unchecked, shown = 0, []
    for o in mine:
        verdict = s.filters.check(s.kept.get(o.show.anilist_id or -1))
        if verdict != "no":
            shown.append(o)
            unchecked += verdict == "unchecked"
    cards = tuple(_card(s, o) for o in sort_shows(shown, s.sort, added))
    count = f"{len(cards)} show{'s' if len(cards) != 1 else ''}"
    if s.filters.count and unchecked:
        count += f" · {unchecked} without details to filter by"
    filtered_out = bool(mine) and not cards
    return LibraryView(chips, chip_key(s.list_id), cards, count, EMPTY_FILTERED if filtered_out else empty,
                       filtered_out, filter_options([s.kept[o.show.anilist_id] for o in s.shows
                                                     if o.show.anilist_id in s.kept]))


def _card(s: LibraryState, o: OwnedShow) -> CardView:
    media = s.kept.get(o.show.anilist_id or -1)
    total = (media.episodes if media else None) or s.aired.get(o.show.anime_id)
    line, progress = progress_line(o.watched, total, o.watched_at is not None)
    return CardView(f"show:{o.show.anime_id}", o.show.title, line, o.show.poster or (media.cover if media else None),
                    media.cover_color if media else None, progress, o.mature,
                    o.mature and s.hide_mature and not o.allowed, o.show)


# -- what QML reads ----------------------------------------------------------------------------------

class LibraryChipsModel(KeyedListModel):
    ROLES = ("key", "label", "locked")

    def __init__(self, parent=None) -> None:
        super().__init__(lambda chip: chip.key, parent)


class LibraryCardsModel(HomeCardsModel):
    def replace_all(self, cards: list[CardView]) -> None:
        """Another chip, sort or filter: a new grid from the top, no diff to work out."""
        self.beginResetModel()
        self.items = list(cards)
        self.endResetModel()


class LibraryModel(ViewState):
    """What Library.qml sees as `library`; its chips and cards are in `chips` and `cards`."""

    openItem = Signal(object)          # Show: its show page
    openList = Signal(object)          # a chip: its list id, None for All (the window checks the lock)
    listMenu = Signal(int, QPoint)     # a list chip's right-click: today's list menu
    listsChanged = Signal()            # a show left a list

    chip, chipChanged = _prop("chip", str, ALL)
    count, countChanged = _prop("count", str, "")
    sortLabel, sortLabelChanged = _prop("sortLabel", str, SORTS["watched"])
    filterLabel, filterLabelChanged = _prop("filterLabel", str, "Filter")
    filtering, filteringChanged = _prop("filtering", bool, False)
    empty, emptyChanged = _prop("empty", str, "")
    clearable, clearableChanged = _prop("clearable", bool, False)
    tokens, tokensChanged = _prop("tokens", "QVariantMap", theme_tokens(None, "#FF7A3D"))

    def __init__(self, ctx, chips: LibraryChipsModel, cards: LibraryCardsModel, host) -> None:
        super().__init__(host)
        self.ctx, self.chips, self.cards, self.host = ctx, chips, cards, host
        self.list_id: int | None = None
        self.filters = Filters()
        self.hidden = lambda: set()                    # the window's: shows only in locked lists
        self.view: LibraryView | None = None
        self.package: HolidayPackage | None = None
        self.menu_test = False                         # tests: build menus without showing them
        self.last_menu: QMenu | None = None
        self._cover_lookups: set[str] = set()
        self._data: tuple | None = None                # (shows, lists, members, kept, aired) as last read
        ctx.events.changed.connect(self._pref_changed)
        self._restyle()

    @property
    def sort(self) -> str:
        sort = str(self.ctx.pref("library_sort"))
        return sort if sort in SORTS else "watched"

    # -- what Library shows ------------------------------------------------------------------------

    def refresh(self) -> None:
        """From the store again (Library came into view, or your shows or lists changed)."""
        store = self.ctx.store
        shows = store.owned_shows()
        lists = store.lists()
        if self.list_id is not None and all(sl.list_id != self.list_id for sl in lists):
            self.list_id = None                          # (deleted)
        kept = self.ctx.catalog.kept_media_many(o.show.anilist_id for o in shows)
        aired = store.saved_episode_counts(o.show.anime_id for o in shows
                                           if not getattr(kept.get(o.show.anilist_id or -1), "episodes", None))
        self._data = (tuple(shows), tuple(lists), store.list_members(), kept, aired)
        self._render(fresh=False)
        self._check_maturity([o.show for o in shows])
        self._lookup_missing_covers([o.show for o in shows])

    def _render(self, fresh: bool) -> None:
        """fresh: another chip, sort or filter (the grid starts again from the top)."""
        if self._data is None:
            self.refresh()
            return
        shows, lists, members, kept, aired = self._data
        view = self.view = library_view(LibraryState(
            shows, lists, members, kept, aired, frozenset(self.hidden()), hiding(self.ctx), self.list_id, self.sort,
            self.filters))
        self.chips.set_items(list(view.chips))
        if fresh:
            self.cards.replace_all(list(view.cards))
        else:
            self.cards.set_items(list(view.cards))
        n = self.filters.count
        for name, value in (("chip", view.chip), ("count", view.count), ("sortLabel", SORTS[self.sort]),
                            ("filterLabel", f"Filter · {n}" if n else "Filter"), ("filtering", bool(n)),
                            ("empty", "" if view.cards else view.empty), ("clearable", view.clear)):
            self.set(name, value)

    def show_overview(self) -> None:
        self._show(None)

    def show_list(self, list_id: int) -> None:
        self._show(list_id)

    def _show(self, list_id: int | None) -> None:
        changed = list_id != self.list_id
        self.list_id = list_id
        if changed and self._data is not None:
            self._render(fresh=True)
        else:
            self.refresh()

    def set_sort(self, sort: str) -> None:
        self.ctx.set_pref("library_sort", sort)
        self._render(fresh=True)

    def set_filters(self, filters: Filters) -> None:
        self.filters = filters
        self._render(fresh=True)

    def _check_maturity(self, shows: list[Show]) -> None:
        """Shows from before 18+ existed get checked now (today's Library does the same)."""
        todo = self.ctx.catalog.claim_maturity(shows)
        if todo:
            self.ctx.runner.submit(self.ctx.catalog.backfill_maturity, todo, group="library3-maturity",
                                   on_done=lambda found: found and self.ctx.events.changed.emit("maturity_found", found))

    def _lookup_missing_covers(self, shows: list[Show]) -> None:
        todo = [s for s in shows if not s.poster and s.anime_id not in self._cover_lookups]
        for show in todo[:MAX_COVER_LOOKUPS]:
            self._cover_lookups.add(show.anime_id)
            self.ctx.runner.submit(self.ctx.catalog.cover_for, show.anime_id, show.title,
                                   on_done=lambda url: url and self.refresh())

    # -- what you did ------------------------------------------------------------------------------

    @Slot(str)
    def choose(self, key: str) -> None:
        if key != self.get("chip", ALL):
            self.openList.emit(None if key == ALL else int(key[5:]))

    @Slot(str)
    def open(self, key: str) -> None:
        row = self.cards.row_of(key)
        if row is not None:
            self.openItem.emit(self.cards.items[row].item)

    @Slot(str)
    def chipMenu(self, key: str) -> None:
        if key != ALL:
            self.listMenu.emit(int(key[5:]), QCursor.pos())

    @Slot(str)
    def cardMenu(self, key: str) -> None:
        """Today's card menu: in a list, take the show out of it (All has none)."""
        row = self.cards.row_of(key)
        sl = self.ctx.store.get_list(self.list_id) if self.list_id is not None else None
        if row is None or sl is None:
            return
        show = self.cards.items[row].item
        menu = QMenu(self.host)
        menu.addAction(f"Remove from {sl.name}").triggered.connect(lambda: self.remove(show))
        self._exec(menu, None)

    def remove(self, show: Show) -> None:
        if self.list_id is not None:
            self.ctx.store.remove_from_list(self.list_id, show.anime_id)
            self.refresh()
            self.listsChanged.emit()

    @Slot(float, float)
    def sortMenu(self, x: float, y: float) -> None:
        menu = QMenu(self.host)
        for key, label in SORTS.items():
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(key == self.sort)
            action.triggered.connect(lambda _c=False, k=key: self.set_sort(k))
        self._exec(menu, self._global(x, y))

    @Slot(float, float)
    def filterMenu(self, x: float, y: float) -> None:
        """Genre, Year, Format and Status, each from what your shows' kept details say."""
        menu = QMenu(self.host)
        options = self.view.options if self.view is not None else {}
        for facet, title in FACETS.items():
            values = options.get(facet, ())
            sub = menu.addMenu(title)
            sub.setEnabled(bool(values))
            for value in values:
                action = sub.addAction(option_label(facet, value))
                action.setCheckable(True)
                action.setChecked(value in self.filters.on.get(facet, ()))
                action.triggered.connect(lambda _c=False, f=facet, v=value: self.set_filters(self.filters.toggled(f, v)))
        menu.addSeparator()
        clear = menu.addAction("Clear filters")
        clear.setEnabled(bool(self.filters.count))
        clear.triggered.connect(self.clearFilters)
        self._exec(menu, self._global(x, y))

    @Slot()
    def clearFilters(self) -> None:
        self.set_filters(Filters())

    def _global(self, x: float, y: float) -> QPoint:
        return self.host.mapToGlobal(QPoint(round(x), round(y)))

    def _exec(self, menu: QMenu, at: QPoint | None) -> None:
        """At `at`, or where the pointer is."""
        self.last_menu = menu
        if not self.menu_test:
            menu.exec(at if at is not None else QCursor.pos())

    # -- the look ----------------------------------------------------------------------------------

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.package = package
        self._restyle()

    def _restyle(self) -> None:
        self.set("tokens", theme_tokens(self.package, theme.user_accent()))

    def _pref_changed(self, key: str, _value) -> None:
        if key == "accent":
            QTimer.singleShot(0, self._restyle)       # after the window set your accent


# -- the page ------------------------------------------------------------------------------------------

class QuickLibraryPage(QQuickWidget):
    """The 3.0 Library. The window opens a chip on it (show_overview, show_list) once any lock is
    open, refreshes it as it comes into view, and answers what it asks for (openItem, openList,
    listMenu)."""

    openItem = Signal(object)
    openList = Signal(object)
    listMenu = Signal(int, QPoint)
    listsChanged = Signal()

    def __init__(self, ctx, parent=None) -> None:
        use_opengl()
        load_inter()
        super().__init__(parent)
        self.pictures = ShowPictures(ctx.images, self)
        self.chips = LibraryChipsModel(self)
        self.cards = LibraryCardsModel(self.pictures.source, self)
        self.model = LibraryModel(ctx, self.chips, self.cards, self)
        for name in ("openItem", "openList", "listMenu", "listsChanged"):
            getattr(self.model, name).connect(getattr(self, name))
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setClearColor(QColor("#0E0F13"))                  # Theme.bg
        self.engine().addImportPath(str(QML_DIR))
        for name, value in (("pictures", self.pictures), ("library", self.model), ("chips", self.chips),
                            ("cards", self.cards)):
            self.rootContext().setContextProperty(name, value)
        self.setSource(QUrl.fromLocalFile(str(QML_DIR / "Library.qml")))
        for err in self.errors():
            print(f"library (3.0): {err.toString()}", flush=True)

    @property
    def list_id(self) -> int | None:
        return self.model.list_id

    @property
    def hidden(self):
        return self.model.hidden

    @hidden.setter
    def hidden(self, fn) -> None:
        self.model.hidden = fn

    def refresh(self) -> None:
        self.model.refresh()

    def show_overview(self) -> None:
        self.model.show_overview()

    def show_list(self, list_id: int) -> None:
        self.model.show_list(list_id)

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.model.set_holiday(package)
