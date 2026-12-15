"""AniGUI 3.0's Browse in Qt Quick (design/3.0/screens/Browse), behind `new_look`: the page a Home
row's "See all" opens (Trending, This season), to browse AniList by genre, season, year, format and
sort.

Three layers, as on Search (ui/search_view.py):

- Pure, no Qt: BrowseQuery (the choices on show), origin() (each See all: the page's title and its
  first choices), the Remote state of AniList's answer (Loading, Shown, Failed) with answered(), and
  browse_view() for what the page shows.
- BrowseModel and a HomeCardsModel: what ui/qml/Browse.qml binds to. A choice asks AniList the way
  today's Search filters do (AniListClient.browse, the same arguments). Placeholders come at once;
  the request waits CHOICE_WAIT_MS for more choices, so quick clicks send one (ctx.runner is shared
  with Play's stream lookup). Each request has a ticket, and only the answer to the request being
  waited for counts. Year, Format and Sort are native menus, as Library's.
- QuickBrowsePage: the QQuickWidget, made the first time a See all opens it.
"""

from __future__ import annotations

import datetime as dt
import itertools
from dataclasses import dataclass, replace

from PySide6.QtCore import Property, QPoint, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QMenu
from shiboken6 import isValid

from core.anilist import GENRES, AniListBusy, AniListError, Media, current_season

from . import theme
from .holiday_package import HolidayPackage, theme_tokens
from .home_view import CardView, HomeCardsModel
from .mature import hiding
from .quick_player import QML_DIR, ViewState, _prop, load_inter, use_opengl
from .search_page import FIRST_YEAR, FORMATS, SEASONS, SORTS
from .search_view import found_card, hidden_note
from .show_view import ShowPictures

# Browse.html's genre chips, in its order: ten of AniList's GENRES (core/anilist.py)
GENRE_CHIPS = ("Action", "Adventure", "Comedy", "Drama", "Fantasy", "Mystery", "Romance", "Sci-Fi", "Slice of Life",
               "Sports")
MORE_GENRES = tuple(g for g in GENRES if g not in GENRE_CHIPS)
ADULT_GENRES = frozenset({"Ecchi"})
BROWSE_SORTS = [(label, value) for label, value in SORTS if value]     # no "Best match": nothing is typed
PLACEHOLDERS = 16          # two rows of 8 hold the grid's shape while AniList answers
CHOICE_WAIT_MS = 300       # a choice asks AniList once no other came this long after it
NOTHING = "No shows match these choices. Try fewer of them."
ALL_HIDDEN = "Every show here is 18+, and your setting hides those."
UNREACHABLE = "Couldn't load shows from AniList. Check your connection, then try again."
BUSY = "AniList is busy right now. Try again in a minute."


# -- the choices, pure ------------------------------------------------------------------------------------

@dataclass(frozen=True)
class BrowseQuery:
    """What Browse asks AniList for: one field per picker, None for "Any"."""
    genres: frozenset[str] = frozenset()
    season: str | None = None          # AniList's MediaSeason: "WINTER"
    year: int | None = None
    format: str | None = None          # AniList's MediaFormat: "TV"
    sort: str = "TRENDING_DESC"        # AniList's MediaSort

    def request(self) -> dict:
        """AniListClient.browse's arguments, as today's Search filters send them (SearchPage._browse)."""
        return {"genres": sorted(self.genres) or None, "year": self.year, "season": self.season,
                "formats": [self.format] if self.format else None, "sort": self.sort}


@dataclass(frozen=True)
class BrowseOrigin:
    """Where Browse was opened from: its title, and the choices it starts with."""
    title: str
    query: BrowseQuery


def origin(see_all: str, today: dt.date | None = None) -> BrowseOrigin | None:
    """The Home row whose See all this is (home_view.SEE_ALL), if it's one of AniList's; None for
    your own rows (Library, Saved, your lists) and the holiday's (the Holidays page)."""
    season, year = current_season(today)
    return {"trending": BrowseOrigin("Trending", BrowseQuery(sort="TRENDING_DESC")),
            "season": BrowseOrigin("This season", BrowseQuery(season=season, year=year, sort="POPULARITY_DESC")),
            }.get(see_all)


# The Browse tab: opened plain, with no Home row behind it and no "← Home" link.
PLAIN = BrowseOrigin("Browse", BrowseQuery(sort="POPULARITY_DESC"))


def genre_label(genre: str) -> str:
    """AniList's "Slice of Life" as Browse.html writes it: "Slice of life"."""
    return genre.capitalize() if " " in genre else genre


def year_options(today: dt.date | None = None) -> list[tuple[str, int | None]]:
    """Today's Search filter's years: next year (its Winter starts in December) back to 1970."""
    last = (today or dt.date.today()).year + 1
    return [("Any year", None)] + [(str(y), y) for y in range(last, FIRST_YEAR - 1, -1)]


def picker_labels(q: BrowseQuery) -> tuple[str, str, str]:
    """Year, Format and Sort as their buttons say them: "Year: Any", "Format: TV", "Sort: Trending"."""
    fmt = next((label for label, value in FORMATS if value and value == q.format), "Any")
    sort = next((label for label, value in BROWSE_SORTS if value == q.sort), q.sort)
    return f"Year: {q.year or 'Any'}", f"Format: {fmt}", f"Sort: {sort}"


def more_genres(hide_mature: bool) -> tuple[str, ...]:
    """The eight genres outside the chips, minus Ecchi while Hide 18+ shows is on."""
    return tuple(g for g in MORE_GENRES if not (hide_mature and g in ADULT_GENRES))


# -- AniList's answer, pure -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Loading:
    ticket: int                        # this request's: the same choices asked again get a new one
    query: BrowseQuery


@dataclass(frozen=True)
class Shown:
    ticket: int
    query: BrowseQuery
    results: tuple[Media, ...]


@dataclass(frozen=True)
class Failed:
    ticket: int
    query: BrowseQuery
    message: str                       # AniList's own words: kept, never shown
    busy: bool = False                 # AniList's rate limit, not a connection problem


Remote = Loading | Shown | Failed


def answered(remote: Remote, reply: Shown | Failed) -> Remote:
    """A reply counts only while its request is the one being waited for; any other is stale, even
    one for the same choices asked earlier."""
    return reply if isinstance(remote, Loading) and remote.ticket == reply.ticket else remote


def fetch(anilist, ticket: int, query: BrowseQuery) -> Shown | Failed:
    """AniList's answer to request `ticket` (a worker thread). Its errors come back as a Failed;
    anything else reaches the runner's on_error."""
    try:
        return Shown(ticket, query, tuple(anilist.browse(**query.request())))
    except AniListError as exc:
        return Failed(ticket, query, str(exc), busy=isinstance(exc, AniListBusy))


# -- the page, pure ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class BrowseView:
    cards: tuple[CardView, ...]
    placeholders: int
    message: str                       # nothing to show: why
    retry: bool                        # the message offers "Try again"
    hidden: int                        # 18+ shows hidden by your setting


def browse_view(remote: Remote, hide_mature: bool) -> BrowseView:
    match remote:
        case Loading():
            return BrowseView((), PLACEHOLDERS, "", False, 0)
        case Failed(busy=busy):
            return BrowseView((), 0, BUSY if busy else UNREACHABLE, True, 0)
        case Shown(results=results):
            rated = [(m, m.maturity.mature) for m in results]
            cards = tuple(found_card(m, mature) for m, mature in rated if not (hide_mature and mature))
            hidden = len(rated) - len(cards)
            return BrowseView(cards, 0, "" if cards else ALL_HIDDEN if hidden else NOTHING, False, hidden)


# -- what QML reads ----------------------------------------------------------------------------------------

class BrowseModel(ViewState):
    """What Browse.qml sees as `browse`; its cards are in `cards`."""

    openItem = Signal(object)          # Media: its show page
    backRequested = Signal()
    opened = Signal()                  # a See all opened it: back to the top

    title, titleChanged = _prop("title", str, "")
    backVisible, backVisibleChanged = _prop("backVisible", bool, False)   # "← Home": only from a See all
    genres, genresChanged = _prop("genres", "QVariantList", [])          # the genres chosen
    season, seasonChanged = _prop("season", str, "")                     # "" for any season
    yearLabel, yearLabelChanged = _prop("yearLabel", str, "Year: Any")
    formatLabel, formatLabelChanged = _prop("formatLabel", str, "Format: Any")
    sortLabel, sortLabelChanged = _prop("sortLabel", str, "Sort: Trending")
    placeholders, placeholdersChanged = _prop("placeholders", int, 0)
    message, messageChanged = _prop("message", str, "")
    retry, retryChanged = _prop("retry", bool, False)
    hiddenNote, hiddenNoteChanged = _prop("hiddenNote", str, "")   # "2 results hidden by your 18+ setting"
    moreLabel, moreLabelChanged = _prop("moreLabel", str, "More")
    moreOn, moreOnChanged = _prop("moreOn", bool, False)
    tokens, tokensChanged = _prop("tokens", "QVariantMap", theme_tokens(None, "#FF7A3D"))

    def _genre_chips(self) -> list:
        return [{"label": genre_label(g), "value": g} for g in GENRE_CHIPS]

    def _seasons(self) -> list:
        return [{"label": label, "value": value or ""} for label, value in SEASONS]

    genreChips = Property("QVariantList", _genre_chips, constant=True)
    seasons = Property("QVariantList", _seasons, constant=True)

    def __init__(self, ctx, cards: HomeCardsModel, host) -> None:
        super().__init__(host)
        self.ctx, self.cards, self.host = ctx, cards, host
        self.remote: Remote | None = None
        self._tickets = itertools.count(1)
        self._ask_later = QTimer(self, singleShot=True, interval=CHOICE_WAIT_MS)
        self._ask_later.timeout.connect(self._ask)
        self.package: HolidayPackage | None = None
        self.menu_test = False                         # tests: build menus without showing them
        self.last_menu: QMenu | None = None
        ctx.events.changed.connect(self._pref_changed)
        self._restyle()

    @property
    def query(self) -> BrowseQuery:
        return self.remote.query if self.remote is not None else BrowseQuery()

    def open_plain(self) -> None:
        """The Browse tab: the plain page (no choices, Most popular), no "← Home" link, at the top."""
        self.set("title", PLAIN.title)
        self.set("backVisible", False)
        self.opened.emit()
        self.choose(PLAIN.query, now=True)

    def open_origin(self, where: BrowseOrigin) -> None:
        """A See all: its title, and its choices from the start."""
        self.set("title", where.title)
        self.set("backVisible", True)
        self.opened.emit()
        self.choose(where.query, now=True)

    def choose(self, query: BrowseQuery, now: bool = False) -> None:
        """Show these choices: placeholders at once, AniList's answer when it comes. AniList is
        asked once no other choice came for CHOICE_WAIT_MS (`now`: at once). The same choices again
        ask nothing, unless they failed (Try again)."""
        if isinstance(self.remote, (Loading, Shown)) and self.remote.query == query:
            return
        self.remote = Loading(next(self._tickets), query)
        self._render()
        if now:
            self._ask()
        else:
            self._ask_later.start()

    def _ask(self) -> None:
        self._ask_later.stop()
        if isinstance(self.remote, Loading):
            ticket, query = self.remote.ticket, self.remote.query
            self.ctx.runner.submit(fetch, self.ctx.catalog.anilist, ticket, query, on_done=self._answered,
                                   on_error=lambda message: self._answered(Failed(ticket, query, message)))

    def _answered(self, reply: Shown | Failed) -> None:
        if not isValid(self):                      # the page was closed (AniGUI quit) before AniList answered
            return
        remote = answered(self.remote, reply)
        if remote != self.remote:
            self.remote = remote
            self._render()

    def _render(self) -> None:
        q = self.query
        view = browse_view(self.remote, hiding(self.ctx))
        self.cards.set_items(list(view.cards))
        year, fmt, sort = picker_labels(q)
        more = sum(1 for g in q.genres if g in MORE_GENRES)
        for name, value in (("genres", sorted(q.genres)), ("season", q.season or ""), ("yearLabel", year),
                            ("formatLabel", fmt), ("sortLabel", sort), ("placeholders", view.placeholders),
                            ("message", view.message), ("retry", view.retry),
                            ("hiddenNote", hidden_note(view.hidden)),
                            ("moreLabel", f"More · {more}" if more else "More"), ("moreOn", bool(more))):
            self.set(name, value)

    # -- what you did ------------------------------------------------------------------------------

    @Slot(str)
    def toggleGenre(self, genre: str) -> None:
        self.choose(replace(self.query, genres=self.query.genres ^ {genre}))

    @Slot()
    def anyGenre(self) -> None:
        self.choose(replace(self.query, genres=frozenset()))

    @Slot(str)
    def chooseSeason(self, season: str) -> None:
        self.choose(replace(self.query, season=season or None))

    @Slot(float, float)
    def yearMenu(self, x: float, y: float) -> None:
        self._menu(year_options(), self.query.year, "year", x, y)

    @Slot(float, float)
    def formatMenu(self, x: float, y: float) -> None:
        self._menu(FORMATS, self.query.format, "format", x, y)

    @Slot(float, float)
    def sortMenu(self, x: float, y: float) -> None:
        self._menu(BROWSE_SORTS, self.query.sort, "sort", x, y)

    @Slot(float, float)
    def moreMenu(self, x: float, y: float) -> None:
        menu = QMenu(self.host)
        for genre in more_genres(hiding(self.ctx)):
            action = menu.addAction(genre_label(genre))
            action.setCheckable(True)
            action.setChecked(genre in self.query.genres)
            action.triggered.connect(lambda _c=False, g=genre: self.toggleGenre(g))
        self._show(menu, x, y)

    def _menu(self, options, current, field: str, x: float, y: float) -> None:
        menu = QMenu(self.host)
        for label, value in options:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(value == current)
            action.triggered.connect(lambda _c=False, v=value: self.choose(replace(self.query, **{field: v})))
        self._show(menu, x, y)

    def _show(self, menu: QMenu, x: float, y: float) -> None:
        self.last_menu = menu
        if not self.menu_test:
            menu.exec(self.host.mapToGlobal(QPoint(round(x), round(y))))

    @Slot()
    def tryAgain(self) -> None:
        self.choose(self.query, now=True)

    @Slot(str)
    def open(self, key: str) -> None:
        row = self.cards.row_of(key)
        if row is not None:
            self.openItem.emit(self.cards.items[row].item)

    @Slot()
    def back(self) -> None:
        self.backRequested.emit()

    @Slot()
    def showHidden(self) -> None:
        """The 18+ note's "Show them": Hide 18+ shows off, as on Search."""
        self.ctx.set_pref("hide_mature", False)

    # -- the look ----------------------------------------------------------------------------------

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.package = package
        self._restyle()

    def _restyle(self) -> None:
        self.set("tokens", theme_tokens(self.package, theme.user_accent()))

    def _pref_changed(self, key: str, _value) -> None:
        if key == "accent":
            QTimer.singleShot(0, self._restyle)       # after the window set your accent
        elif key == "hide_mature" and self.remote is not None:
            self._render()


# -- the page ------------------------------------------------------------------------------------------

class QuickBrowsePage(QQuickWidget):
    """The 3.0 Browse. The window opens a See all on it (open_origin) and answers what it asks for
    (openItem, backRequested)."""

    openItem = Signal(object)
    backRequested = Signal()

    def __init__(self, ctx, parent=None) -> None:
        use_opengl()
        load_inter()
        super().__init__(parent)
        self.pictures = ShowPictures(ctx.images, self)
        self.cards = HomeCardsModel(self.pictures.source, self)
        self.model = BrowseModel(ctx, self.cards, self)
        self.model.openItem.connect(self.openItem)
        self.model.backRequested.connect(self.backRequested)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setClearColor(QColor("#0E0F13"))                  # Theme.bg
        self.engine().addImportPath(str(QML_DIR))
        for name, value in (("pictures", self.pictures), ("browse", self.model), ("cards", self.cards)):
            self.rootContext().setContextProperty(name, value)
        self.setSource(QUrl.fromLocalFile(str(QML_DIR / "Browse.qml")))
        for err in self.errors():
            print(f"browse (3.0): {err.toString()}", flush=True)

    def open_plain(self) -> None:
        self.model.open_plain()

    def open_origin(self, where: BrowseOrigin) -> None:
        self.model.open_origin(where)

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.model.set_holiday(package)
