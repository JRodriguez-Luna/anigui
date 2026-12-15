"""AniGUI 3.0's Library in Qt Quick (design/3.0/screens/Library and Library-More), behind `new_look`.

Three layers, as on Home and Search (ui/home_view.py, ui/search_view.py):

- Pure, no Qt and no store: LibraryState (your shows, your lists, AniList's details on disk, the
  chip, the sort and the filters) in, library_view() out: the chips, the cards, the count, the
  filter panel and what to say when there's nothing to show. Filters, sort_shows() and
  card_line() are its parts.
- LibraryChipsModel, HomeCardsModel and LibraryModel: what ui/qml/Library.qml binds to. The sort
  menu, the filter panel's Year, Format and Status pickers and a card's right-click menu are
  native menus (as today's Search filters).
- QuickLibraryPage: the QQuickWidget. It's made the first time Library opens, and the window
  refreshes it each time it comes into view.

Your shows are 3.0 Search's (Store.your_shows), so Library and Search agree on what's yours. Chips
are All, Saved, your lists in their order, then "+" for a new one. Opening a chip goes through the
window (MainWindow.open_library), so a locked list asks for Touch ID exactly as today's Library does.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Literal, Mapping, Sequence

from PySide6.QtCore import QPoint, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QCursor
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QMenu

from core.anilist import Media
from core.catalog import Catalog
from core.hianime import Episode
from core.store import SAVED, ContinueItem, Show, ShowList, YourShow, episode_key

from . import theme
from .cards import format_label, genre_label
from .holiday_package import HolidayPackage, theme_tokens
from .home_view import MAX_COVER_LOOKUPS, CardView, HomeCardsModel
from .library import list_label
from .listmodel import KeyedListModel
from .mature import hiding
from .quick_player import QML_DIR, ViewState, _prop, load_inter, use_opengl
from .search_view import up_next_ids
from .show_view import ShowPictures

ALL = "all"
NEW = "new"                    # the "+" chip: a new list
EMPTY_ALL = "Save a show, add one to a list, or rate one, and it shows up here."       # today's wording
EMPTY_SAVED = "Nothing saved yet. Open any show and press “+ Save”."
EMPTY_LIST = "Nothing here yet. On any show page, use “Lists” to add it."
EMPTY_FILTERED = "No shows here match these filters."
NO_TAGS = "Tag shows on their page, under Yours."

SortKey = Literal["watched", "added", "rating", "title"]
SORTS: dict[str, str] = {"watched": "Recently watched", "added": "Recently added", "rating": "Rating",
                         "title": "Title"}
# What a filter can check. Detail facets come from AniList's details kept on disk: a show without
# them can't be checked, so it stays in. Your tags and "Downloaded on this Mac" are known for every
# show, so they always apply (Filters.tags, Filters.downloaded).
Facet = Literal["genre", "year", "format", "status"]
DETAIL_FACETS: dict[str, str] = {"genre": "Genre", "year": "Year", "format": "Format", "status": "Status"}
ANY = {"year": "Any year", "format": "Any", "status": "Any"}          # a picker with nothing ticked
STATUS_LABELS = {"RELEASING": "Airing", "FINISHED": "Finished", "NOT_YET_RELEASED": "Not yet aired",
                 "HIATUS": "On hiatus", "CANCELLED": "Cancelled"}


# -- the view, pure --------------------------------------------------------------------------------

def chip_key(list_id: int | None) -> str:
    return ALL if list_id is None else f"list:{list_id}"


def facts(media: Media | None) -> dict[str, frozenset]:
    """What a detail facet can check a show against: its kept AniList details (nothing without them)."""
    if media is None:
        return {}
    return {"genre": frozenset(media.genres), "year": frozenset({media.year} if media.year else ()),
            "format": frozenset({media.format} if media.format else ()),
            "status": frozenset({media.status} if media.status else ())}


@dataclass(frozen=True)
class Filters:
    """Shows that match: within a facet any value you ticked, across facets all of them. A show
    without the detail a detail facet needs isn't hidden by that facet (it can't be checked)."""
    on: Mapping[str, frozenset] = field(default_factory=dict)      # detail facet -> the values ticked
    tags: frozenset[str] = frozenset()                             # your tags ticked, case folded
    downloaded: bool = False                                       # only shows with an episode on this Mac

    @property
    def count(self) -> int:
        return sum(len(v) for v in self.on.values()) + len(self.tags) + self.downloaded

    def toggled(self, facet: str, value) -> "Filters":
        values = set(self.on.get(facet, ()))
        values.symmetric_difference_update({value})
        on = {k: v for k, v in self.on.items() if k != facet}
        if values:
            on[facet] = frozenset(values)
        return replace(self, on=on)

    def toggled_tag(self, tag: str) -> "Filters":
        return replace(self, tags=self.tags.symmetric_difference({tag.casefold()}))

    def check(self, media: Media | None, tags: Sequence[str] = (), downloaded: bool = False
              ) -> Literal["match", "unchecked", "no"]:
        """"unchecked": shown, though some ticked detail facet couldn't be checked for want of
        details. `tags` and `downloaded`: the show's own (your tags on it, an episode on this Mac)."""
        if self.downloaded and not downloaded:
            return "no"
        if self.tags and not self.tags & {t.casefold() for t in tags}:
            return "no"
        known = facts(media)
        unchecked = False
        for facet, wanted in self.on.items():
            values = known.get(facet)
            if not values:
                unchecked = True
            elif not values & wanted:
                return "no"
        return "unchecked" if unchecked else "match"


def filter_options(medias: Sequence[Media], tags: Sequence[Sequence[str]] = ()) -> dict[str, tuple]:
    """Each facet's values among your shows: genres A–Z, years newest first, formats and statuses in
    a fixed order (from their kept details), your tags the most used first (`tags`: each show's)."""
    genres, years, formats, statuses = set(), set(), set(), set()
    for m in medias:
        genres.update(m.genres)
        years.update({m.year} if m.year else ())
        formats.update({m.format} if m.format else ())
        statuses.update({m.status} if m.status else ())
    used: dict[str, int] = {}
    names: dict[str, str] = {}
    for show_tags in tags:
        for t in show_tags:
            used[t.casefold()] = used.get(t.casefold(), 0) + 1
            names.setdefault(t.casefold(), t)
    return {"genre": tuple(sorted(genres, key=str.casefold)), "year": tuple(sorted(years, reverse=True)),
            "format": tuple(sorted(formats, key=lambda f: format_label(f) or f)),
            "status": tuple(s for s in STATUS_LABELS if s in statuses) + tuple(sorted(statuses - set(STATUS_LABELS))),
            "tag": tuple(names[k] for k in sorted(used, key=lambda k: (-used[k], k)))}


def option_label(facet: str, value) -> str:
    if facet == "format":
        return format_label(value) or str(value)
    if facet == "status":
        return STATUS_LABELS.get(value, str(value).replace("_", " ").title())
    if facet == "genre":
        return genre_label(value)
    return str(value)


@dataclass(frozen=True)
class Option:
    """A value in the filter panel: a genre or tag chip, or a picker's menu item."""
    value: object
    label: str
    on: bool


def picker_label(facet: str, options: Sequence[Option]) -> str:
    """Year, Format or Status in the filter panel: "Any year", the one ticked, or "TV +1"."""
    ticked = [o.label for o in options if o.on]
    if not ticked:
        return ANY[facet]
    return ticked[0] + (f" +{len(ticked) - 1}" if len(ticked) > 1 else "")


def card_line(s: YourShow, media: Media | None, saved: Sequence[Episode] = ()) -> str:
    """Under a card: the episode Play starts ("Episode 4 next": Catalog.next_episode over the
    episode list on disk, as Search's "Up next"), "Completed" with nothing left ("Caught up" while
    AniList says it's still airing), "Not started" with nothing watched. `saved`: the show's
    episode list on disk. With no list on disk (or one that's older), AniList says how far it goes:
    its episode count, and for an airing show only what has aired."""
    if s.rewatch:
        return f"Episode {s.rewatch} next"
    last = s.last
    if last is None:
        return "Not started"
    nxt = Catalog.next_episode(ContinueItem(s.show, last), list(saved)) if saved else None
    if nxt is not None:
        return f"Episode {nxt.number} next"
    if not last.completed:
        return f"Episode {last.episode} next"                     # Play resumes it
    total = media.episodes if media else None
    aired = media.next_episode - 1 if media and media.next_episode else None      # airing: the next isn't out
    out = min(total, aired) if total and aired is not None else (total or aired)  # what you can watch
    n = episode_key(last.episode)                                  # -1: not a number ("SP")
    if out is not None and 0 <= n and math.floor(n) < out:        # after 12.5 (a recap) comes 13
        return f"Episode {math.floor(n) + 1} next"
    if not saved and out is None:
        return f"Episode {last.episode} watched"                  # what comes after isn't known here
    return "Caught up" if media is not None and media.status == "RELEASING" else "Completed"


def progress(watched: int, total: int | None) -> float | None:
    """The bar along a card's poster: None (no bar) when the total isn't known."""
    return min(1.0, watched / total) if total else None


def sort_shows(shows: Sequence[YourShow], sort: str, added: Mapping[str, float]) -> list[YourShow]:
    """`added`: when each show joined what's on show (the list's own date in a list)."""
    def when(s: YourShow) -> float:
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
    key: str                           # "all", "list:0" (Saved), "list:7", "new"
    label: str
    kind: Literal["all", "list", "new"]
    locked: bool = False


@dataclass(frozen=True)
class LibraryState:
    shows: tuple[YourShow, ...]                      # every show of yours (locked lists' too), newest first
    lists: tuple[ShowList, ...]                      # Saved first, then yours in their order
    members: Mapping[int, Mapping[str, float]]       # list id -> its shows, with when each was added
    kept: Mapping[int, Media]                        # AniList's details on disk, by AniList id
    aired: Mapping[str, int] = field(default_factory=dict)   # episode lists on disk, by show id: their length
    saved: Mapping[str, Sequence[Episode]] = field(default_factory=dict)   # the lists themselves, where a card needs one
    downloaded: frozenset[str] = frozenset()         # shows with an episode on this Mac
    hidden: frozenset[str] = frozenset()             # only in locked lists you haven't opened: not in All
    hide_mature: bool = True
    list_id: int | None = None                       # the chip: None for All
    sort: str = "watched"
    filters: Filters = Filters()


@dataclass(frozen=True)
class FilterPanel:
    """The Filter panel (Library-More.html)."""
    options: Mapping[str, tuple[Option, ...]]        # "genre", "year", "format", "status", "tag": what you can tick
    downloaded: bool
    note: str                                        # "3 shows have no details to filter by. They stay in."


@dataclass(frozen=True)
class LibraryView:
    chips: tuple[Chip, ...]
    chip: str
    cards: tuple[CardView, ...]
    count: str                         # "24 shows · 2 filters on"
    empty: str                         # nothing to show: what to say
    clear: bool                        # the empty state offers "Clear filters"
    panel: FilterPanel


def library_view(s: LibraryState) -> LibraryView:
    chips = ((Chip(ALL, "All", "all"),)
             + tuple(Chip(chip_key(sl.list_id), list_label(sl), "list", sl.locked) for sl in s.lists)
             + (Chip(NEW, "New list", "new"),))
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
        verdict = s.filters.check(s.kept.get(o.show.anilist_id or -1), o.tags, o.show.anime_id in s.downloaded)
        if verdict != "no":
            shown.append(o)
            unchecked += verdict == "unchecked"
    cards = tuple(_card(s, o) for o in sort_shows(shown, s.sort, added))
    n = s.filters.count
    count = f"{len(cards)} show{'s' if len(cards) != 1 else ''}" + (f" · {n} filter{'s' if n != 1 else ''} on" if n else "")
    filtered_out = bool(mine) and not cards
    return LibraryView(chips, chip_key(s.list_id), cards, count, EMPTY_FILTERED if filtered_out else empty,
                       filtered_out, _panel(s, unchecked))


def _panel(s: LibraryState, unchecked: int) -> FilterPanel:
    yours = [o for o in s.shows if o.show.anime_id not in s.hidden]
    values = filter_options([s.kept[o.show.anilist_id] for o in yours if o.show.anilist_id in s.kept],
                            [o.tags for o in yours])
    options = {facet: tuple(Option(v, option_label(facet, v), v in s.filters.on.get(facet, ())) for v in values[facet])
               for facet in DETAIL_FACETS}
    options["tag"] = tuple(Option(t, t, t.casefold() in s.filters.tags) for t in values["tag"])
    note = (f"{unchecked} shows have no details to filter by. They stay in." if unchecked > 1 else
            "1 show has no details to filter by. It stays in." if unchecked else "")
    return FilterPanel(options, s.filters.downloaded, note)


def _card(s: LibraryState, o: YourShow) -> CardView:
    media = s.kept.get(o.show.anilist_id or -1)
    total = (media.episodes if media else None) or s.aired.get(o.show.anime_id)
    return CardView(f"show:{o.show.anime_id}", o.show.title, card_line(o, media, s.saved.get(o.show.anime_id, ())),
                    o.show.poster or (media.cover if media else None), media.cover_color if media else None,
                    progress(o.watched, total), o.mature, o.mature and s.hide_mature and not o.allowed, o.show)


# -- what QML reads ----------------------------------------------------------------------------------

class LibraryChipsModel(KeyedListModel):
    ROLES = ("key", "label", "kind", "locked")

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
    newList = Signal()                 # the "+" chip: today's New list window

    chip, chipChanged = _prop("chip", str, ALL)
    count, countChanged = _prop("count", str, "")
    sortLabel, sortLabelChanged = _prop("sortLabel", str, SORTS["watched"])
    filterLabel, filterLabelChanged = _prop("filterLabel", str, "Filter")
    filtering, filteringChanged = _prop("filtering", bool, False)
    empty, emptyChanged = _prop("empty", str, "")
    clearable, clearableChanged = _prop("clearable", bool, False)
    tokens, tokensChanged = _prop("tokens", "QVariantMap", theme_tokens(None, "#FF7A3D"))
    # the Filter panel
    panelOpen, panelOpenChanged = _prop("panelOpen", bool, False)
    genres, genresChanged = _prop("genres", "QVariantList", [])          # [{label, on}]
    pickers, pickersChanged = _prop("pickers", "QVariantList", [])        # [{facet, title, label, enabled}]
    tags, tagsChanged = _prop("tags", "QVariantList", [])                # [{label, on}]
    noTags, noTagsChanged = _prop("noTags", str, NO_TAGS)
    downloaded, downloadedChanged = _prop("downloaded", bool, False)
    note, noteChanged = _prop("note", str, "")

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
        self._data: tuple | None = None                # (shows, lists, members, kept, aired, saved, downloaded) as last read
        ctx.events.changed.connect(self._pref_changed)
        self._restyle()

    @property
    def sort(self) -> str:
        sort = str(self.ctx.pref("library_sort"))
        return sort if sort in SORTS else "watched"

    # -- what Library shows ------------------------------------------------------------------------

    def refresh(self) -> None:
        """From the store again (Library came into view, or your shows, lists or downloads changed)."""
        store, catalog = self.ctx.store, self.ctx.catalog
        shows = store.your_shows(locked=True)
        lists = store.lists()
        if self.list_id is not None and all(sl.list_id != self.list_id for sl in lists):
            self.list_id = None                          # (deleted)
        kept = catalog.kept_media_many(o.show.anilist_id for o in shows)
        aired = store.saved_episode_counts(o.show.anime_id for o in shows
                                           if not getattr(kept.get(o.show.anilist_id or -1), "episodes", None))
        saved = catalog.saved_episodes_many(up_next_ids(shows))
        self._data = (tuple(shows), tuple(lists), store.list_members(), kept, aired, saved, self._downloaded())
        self._render(fresh=False)
        self._check_maturity([o.show for o in shows])
        self._lookup_missing_covers([o.show for o in shows])

    def _downloaded(self) -> frozenset[str]:
        return frozenset(d.anime_id for d in self.ctx.store.downloads() if d.present)

    def downloads_changed(self) -> None:
        """A download moved on, finished or went. Progress (four times a second) changes nothing
        here: only a different set of shows on this Mac does."""
        if self._data is None or self._downloaded() != self._data[-1]:
            self.refresh()

    def _render(self, fresh: bool) -> None:
        """fresh: another chip, sort or filter (the grid starts again from the top)."""
        if self._data is None:
            self.refresh()
            return
        shows, lists, members, kept, aired, saved, downloaded = self._data
        view = self.view = library_view(LibraryState(
            shows, lists, members, kept, aired, saved, downloaded, frozenset(self.hidden()), hiding(self.ctx),
            self.list_id, self.sort, self.filters))
        self.chips.set_items(list(view.chips))
        if fresh:
            self.cards.replace_all(list(view.cards))
        else:
            self.cards.set_items(list(view.cards))
        n = self.filters.count
        panel = view.panel
        for name, value in (("chip", view.chip), ("count", view.count), ("sortLabel", SORTS[self.sort]),
                            ("filterLabel", f"Filter · {n}" if n else "Filter"), ("filtering", bool(n)),
                            ("empty", "" if view.cards else view.empty), ("clearable", view.clear),
                            ("genres", [{"label": o.label, "on": o.on} for o in panel.options["genre"]]),
                            ("pickers", [{"facet": f, "title": DETAIL_FACETS[f], "enabled": bool(panel.options[f]),
                                          "label": picker_label(f, panel.options[f])} for f in ANY]),
                            ("tags", [{"label": o.label, "on": o.on} for o in panel.options["tag"]]),
                            ("downloaded", panel.downloaded), ("note", panel.note)):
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
        if key == NEW:
            self.newList.emit()
        elif key != self.get("chip", ALL):
            self.openList.emit(None if key == ALL else int(key[5:]))

    @Slot(str)
    def open(self, key: str) -> None:
        row = self.cards.row_of(key)
        if row is not None:
            self.openItem.emit(self.cards.items[row].item)

    @Slot(str)
    def chipMenu(self, key: str) -> None:
        if key.startswith("list:"):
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

    # -- the Filter panel ------------------------------------------------------------------------

    @Slot()
    def toggleFilter(self) -> None:
        self.set("panelOpen", not self.get("panelOpen", False))

    @Slot()
    def closeFilter(self) -> None:
        self.set("panelOpen", False)

    @Slot(str, int)
    def toggleOption(self, facet: str, index: int) -> None:
        """A genre or tag chip in the panel."""
        options = self.view.panel.options[facet] if self.view is not None else ()
        if 0 <= index < len(options):
            value = options[index].value
            self.set_filters(self.filters.toggled_tag(value) if facet == "tag" else self.filters.toggled(facet, value))

    @Slot(str, float, float)
    def pickerMenu(self, facet: str, x: float, y: float) -> None:
        """Year, Format or Status: each value your shows' kept details have, any number ticked."""
        menu = QMenu(self.host)
        for option in self.view.panel.options.get(facet, ()) if self.view is not None else ():
            action = menu.addAction(option.label)
            action.setCheckable(True)
            action.setChecked(option.on)
            action.triggered.connect(lambda _c=False, v=option.value: self.set_filters(self.filters.toggled(facet, v)))
        self._exec(menu, self._global(x, y))

    @Slot(bool)
    def setDownloaded(self, on: bool) -> None:
        self.set_filters(replace(self.filters, downloaded=on))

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
    listMenu, newList)."""

    openItem = Signal(object)
    openList = Signal(object)
    listMenu = Signal(int, QPoint)
    listsChanged = Signal()
    newList = Signal()

    def __init__(self, ctx, parent=None) -> None:
        use_opengl()
        load_inter()
        super().__init__(parent)
        self.pictures = ShowPictures(ctx.images, self)
        self.chips = LibraryChipsModel(self)
        self.cards = LibraryCardsModel(self.pictures.source, self)
        self.model = LibraryModel(ctx, self.chips, self.cards, self)
        for name in ("openItem", "openList", "listMenu", "listsChanged", "newList"):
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

    @property
    def downloaded_only(self) -> bool:
        """"Downloaded on this Mac" is ticked: what's downloaded changing changes what's on show."""
        return self.model.filters.downloaded

    def refresh(self) -> None:
        self.model.refresh()

    def downloads_changed(self) -> None:
        self.model.downloads_changed()

    def show_overview(self) -> None:
        self.model.show_overview()

    def show_list(self, list_id: int) -> None:
        self.model.show_list(list_id)

    def close_filter(self) -> bool:
        """Esc: the Filter panel closes if it's open (True)."""
        was = bool(self.model.get("panelOpen", False))
        self.model.closeFilter()
        return was

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.model.set_holiday(package)
