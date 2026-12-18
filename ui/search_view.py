"""AniGUI 3.0's Search in Qt Quick (design/3.0/screens/Search), behind `new_look`.

Three layers, as on Home (ui/home_view.py):

- Pure, no Qt and no store: Mine (one of your shows as Search matches it), state_line(), fold()
  and match() for your shows, the Remote state of the AniList search (Idle, Waiting, Found,
  Failed), search_view() for what the page shows, and step() for the arrow keys.
- SearchModel and two HomeCardsModels (your shows, AniList's): what ui/qml/Search.qml binds to.
  Your shows are read from the store once (when Search is made and when they change), so each
  keystroke only filters them in memory. AniList is asked after a pause in typing, from 2 letters.
- QuickSearchPage: the QQuickWidget. The search field is the top bar's (ui/topbar.py).
"""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from typing import Callable, Iterable, Literal, Mapping, Sequence

from PySide6.QtCore import QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtQuickWidgets import QQuickWidget

from core.anilist import Media
from core.catalog import Catalog, anilist_id_of
from core.hianime import Episode, SearchResult
from core.store import ContinueItem, Show, YourShow, episode_key

from . import theme
from .cards import format_label
from .holiday_package import HolidayPackage, theme_tokens
from .home_view import CardView, HomeCardsModel
from .mature import hiding
from .quick_player import QML_DIR, ViewState, _prop, load_inter, use_opengl
from .search_page import DEBOUNCE_MS
from .show_view import ShowPictures

MINE_LIMIT = 6              # your shows listed: two rows of three
MIN_REMOTE = 2              # letters before AniList is asked
SKELETONS = 8               # placeholders while AniList answers: one row
MINE_COLUMNS, FOUND_COLUMNS = 3, 8
HINT = "Find any show: English and Japanese titles both work."
ANILIST = "From AniList"


# -- your shows, pure ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Mine:
    """One of your shows as Search matches it."""
    show: Show
    state: str                     # "Watching · Episode 6"
    haystack: str                  # its titles folded, each after a newline
    titles: frozenset[str]         # the same titles, whole
    color: str | None              # AniList's cover colour
    cover: str | None
    mature: bool
    blur: bool                     # 18+ and Hide 18+ shows is on


def state_line(s: YourShow, episodes: int | None, saved: Sequence[Episode] = ()) -> str:
    """Where you are with a show (`episodes`: how many it has, when AniList's details are kept;
    `saved`: its episode list as last fetched). A finished episode with more after it names the
    next one, as Continue Watching picks it (Catalog.next_episode)."""
    last = s.last
    if s.rewatch:
        return f"Rewatching · Episode {s.rewatch}"
    if last is not None and last.completed and episodes and episode_key(last.episode) >= episodes:
        return "Completed"
    if last is not None and last.completed and saved:
        nxt = Catalog.next_episode(ContinueItem(s.show, last), list(saved))
        if nxt is not None:
            return f"Up next · Episode {nxt.number}"
    if last is not None:
        return f"Watching · Episode {last.episode}"
    if s.first_list:
        return s.first_list
    return "Saved" if s.show.in_library else "In your library"


def fold(text: str) -> str:
    """For matching: lower case, accents and apostrophes off ("journeys" finds "Journey's"),
    anything else but letters and digits a space."""
    text = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text
                            if not unicodedata.combining(ch) and ch not in "'’").split())


def up_next_ids(shows: Iterable[YourShow]) -> list[str]:
    """The shows whose line may name the next episode: the last one you touched is finished."""
    return [s.show.anime_id for s in shows if s.last is not None and s.last.completed and not s.rewatch]


def mine_index(shows: Iterable[YourShow], kept: Mapping[int, Media], hide_mature: bool,
               saved: Mapping[str, Sequence[Episode]] | None = None) -> tuple[Mine, ...]:
    """Your shows ready to match, in the store's order (newest first). `kept`: AniList's details
    on disk, by AniList id; their titles match too. `saved`: episode lists on disk, by show id
    (for "Up next")."""
    saved = saved or {}
    index = []
    for s in shows:
        media = kept.get(s.show.anilist_id or -1)
        titles = tuple(dict.fromkeys(t for t in map(fold, (s.show.title,) + (media_titles(media) if media else ())) if t))
        index.append(Mine(s.show, state_line(s, media.episodes if media else None, saved.get(s.show.anime_id, ())),
                          "".join(f"\n{t}" for t in titles), frozenset(titles),
                          media.cover_color if media else None, s.show.poster or (media.cover if media else None),
                          s.mature, s.mature and hide_mature and not s.allowed))
    return tuple(index)


def media_titles(media: Media) -> tuple[str, ...]:
    return tuple(t for t in (media.title_english, media.title_romaji, media.title_native) if t)


def match(index: Sequence[Mine], query: str, limit: int = MINE_LIMIT) -> tuple[Mine, ...]:
    """Your shows with every word of `query` in a title: a title starting with it first, then
    titles with each word starting a word, then the rest; the newest first within each."""
    q = fold(query)
    if not q:
        return ()
    words = q.split()
    ranked = []
    for i, m in enumerate(index):
        hay = m.haystack
        if all(w in hay for w in words):
            rank = 0 if f"\n{q}" in hay else 1 if all(f" {w}" in hay or f"\n{w}" in hay for w in words) else 2
            ranked.append((rank, i))
    return tuple(index[i] for _rank, i in sorted(ranked)[:limit])


# -- AniList's answer, pure -------------------------------------------------------------------------

@dataclass(frozen=True)
class Idle:
    """Nothing asked: fewer than 2 letters."""


@dataclass(frozen=True)
class Waiting:
    query: str


@dataclass(frozen=True)
class Found:
    query: str
    results: tuple[Media | SearchResult, ...]


@dataclass(frozen=True)
class Failed:
    query: str
    message: str


Remote = Idle | Waiting | Found | Failed
Ask = Literal["now", "later", "no"]


def typed(remote: Remote, text: str, now: bool) -> tuple[Remote, Ask]:
    """The box says `text` now (`now`: Return was pressed): what AniList's side becomes, and when
    to ask it."""
    q = text.strip()
    if len(q) < MIN_REMOTE:
        return Idle(), "no"
    match remote:
        case Found(query=asked) if asked == q:
            return remote, "no"
        case Waiting(query=asked) | Failed(query=asked) if asked == q and not now:
            return remote, "no"
    return Waiting(q), "now" if now else "later"


def answered(remote: Remote, reply: Found | Failed) -> Remote:
    """A reply counts only while its query is the one being waited for; any other is stale."""
    return reply if remote == Waiting(reply.query) else remote


# -- the page, pure ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class SearchView:
    mine: tuple[CardView, ...]
    found: tuple[CardView, ...]
    pending: int                   # placeholders while AniList answers
    found_title: str
    message: str
    fix: bool                      # the message offers "Check the connection" (Setup)
    hint: str                      # nothing typed yet
    hidden: int = 0                # AniList's results 18+ and hidden by your setting


def search_view(query: str, mine: Sequence[Mine], remote: Remote, hide_mature: bool,
                is_mature: Callable[[object], bool]) -> SearchView:
    if not query.strip():
        return SearchView((), (), 0, ANILIST, "", False, HINT)
    cards = tuple(CardView(f"show:{m.show.anime_id}", m.show.title, m.state, m.cover, m.color, None, m.mature,
                           m.blur, m.show) for m in mine)
    match remote:
        case Waiting():
            return SearchView(cards, (), SKELETONS, ANILIST, "", False, "")
        case Failed(message=message):
            vpn = "VPN" in message
            return SearchView(cards, (), 0, ANILIST, message if vpn else f"Search failed: {message}", vpn, "")
        case Found(query=q, results=results):
            fresh = [(r, is_mature(r)) for r in results if not _listed(r, mine)]
            shown = [found_card(r, mature) for r, mature in fresh if not (hide_mature and mature)]
            message = ("" if shown or (results and not fresh) else
                       f"Every result for “{q}” is 18+, and your setting hides those." if fresh else
                       f"No results for “{q}”. Try the Japanese title or fewer words.")
            return SearchView(cards, tuple(shown), 0, _source(results), message, False, "", len(fresh) - len(shown))
    return SearchView(cards, (), 0, ANILIST, "", False, "")


def _listed(result: Media | SearchResult, mine: Sequence[Mine]) -> bool:
    """Already in the library section: a Media by its AniList id, a show by its id (Miruro's
    are "anilist:<id>"), or a show of yours not linked to AniList yet by a whole title. Only whole
    titles: "Frieren Season 2" is a show of its own, not more of "Frieren"."""
    if isinstance(result, Media):
        anilist_id, titles = result.anilist_id, media_titles(result)
        if any(m.show.anilist_id == anilist_id for m in mine):
            return True
    else:
        anilist_id, titles = anilist_id_of(result.anime_id), (result.title,)
        if any(m.show.anime_id == result.anime_id or (anilist_id and m.show.anilist_id == anilist_id) for m in mine):
            return True
    unlinked = [m for m in mine if m.show.anilist_id is None]
    return bool(unlinked) and any(fold(t) in m.titles for t in titles for m in unlinked)


def hidden_note(count: int) -> str:
    """Over AniList's results when some are 18+ and hidden (today's Search says the same)."""
    return f"{count} result{'s' if count != 1 else ''} hidden by your 18+ setting" if count else ""


def found_card(result: Media | SearchResult, mature: bool) -> CardView:
    """An AniList result's poster card, "Format · Year" under it (also Browse's)."""
    if isinstance(result, Media):
        sub = " · ".join(b for b in (format_label(result.format), str(result.year) if result.year else None) if b)
        return CardView(f"anilist:{result.anilist_id}", result.display_title, sub, result.cover, result.cover_color,
                        None, mature, False, result)
    return CardView(f"show:{result.anime_id}", result.title, "", result.poster, None, None, mature, False, result)


def _source(results: Sequence[Media | SearchResult]) -> str:
    """Where the results came from: AniList, or (while it's down) hianime or Miruro."""
    first = results[0] if results else None
    if isinstance(first, SearchResult):
        return "From Miruro" if anilist_id_of(first.anime_id) else "From hianime"
    return ANILIST


Direction = Literal["up", "down", "left", "right"]


def step(at: int | None, direction: Direction, mine: int, found: int) -> int | None:
    """The arrow keys over the results, numbered across your shows (3 a row) then AniList's (8 a
    row). Down from nothing: the first. Up from the top row: nothing (back to typing)."""
    total = mine + found
    if not total or at is None:
        return 0 if total and direction == "down" else None
    if direction in ("left", "right"):
        return max(0, min(total - 1, at + (1 if direction == "right" else -1)))
    if at < mine:
        if direction == "up":
            return at - MINE_COLUMNS if at >= MINE_COLUMNS else None
        if at // MINE_COLUMNS < (mine - 1) // MINE_COLUMNS:
            return min(at + MINE_COLUMNS, mine - 1)
        if not found:
            return at
        return mine + min(math.ceil(at % MINE_COLUMNS * FOUND_COLUMNS / MINE_COLUMNS), found - 1)
    k = at - mine
    if direction == "up":
        if k >= FOUND_COLUMNS:
            return at - FOUND_COLUMNS
        if not mine:
            return None
        last_row = (mine - 1) // MINE_COLUMNS * MINE_COLUMNS
        return min(last_row + k * MINE_COLUMNS // FOUND_COLUMNS, mine - 1)
    if k // FOUND_COLUMNS < (found - 1) // FOUND_COLUMNS:
        return mine + min(k + FOUND_COLUMNS, found - 1)
    return at


# -- what QML reads ------------------------------------------------------------------------------------

class SearchModel(ViewState):
    """What Search.qml sees as `search`; its cards are in `mine` and `found`."""

    openItem = Signal(object)          # Show | Media | SearchResult: its show page
    setupRequested = Signal()

    query, queryChanged = _prop("query", str, "")
    selected, selectedChanged = _prop("selected", str, "")        # a card's key, "" for none
    hint, hintChanged = _prop("hint", str, HINT)
    message, messageChanged = _prop("message", str, "")
    fix, fixChanged = _prop("fix", bool, False)
    pending, pendingChanged = _prop("pending", int, 0)
    foundTitle, foundTitleChanged = _prop("foundTitle", str, ANILIST)
    hiddenNote, hiddenNoteChanged = _prop("hiddenNote", str, "")   # "2 results hidden by your 18+ setting"
    tokens, tokensChanged = _prop("tokens", "QVariantMap", theme_tokens(None, "#FF7A3D"))

    def __init__(self, ctx, mine: HomeCardsModel, found: HomeCardsModel, parent=None) -> None:
        super().__init__(parent)
        self.ctx, self.mine, self.found = ctx, mine, found
        self.index: tuple[Mine, ...] = ()
        self.remote: Remote = Idle()
        self.package: HolidayPackage | None = None
        self._debounce = QTimer(self, singleShot=True, interval=DEBOUNCE_MS)
        self._debounce.timeout.connect(self._ask)
        ctx.events.changed.connect(self._pref_changed)
        self._restyle()
        self.refresh_local()

    def refresh_local(self) -> None:
        """Your shows from the store again (they changed, or 18+ hiding did)."""
        shows = self.ctx.store.your_shows()
        kept = self.ctx.catalog.kept_media_many(s.show.anilist_id for s in shows)
        saved = self.ctx.catalog.saved_episodes_many(up_next_ids(shows))
        self.index = mine_index(shows, kept, hiding(self.ctx), saved)
        self._render()

    def set_query(self, text: str, now: bool = False) -> None:
        """The box says `text` (`now`: Return). Return with a card selected opens it."""
        if now and self.open_selected():
            return
        self.set("query", text)
        self.set("selected", "")
        self.remote, ask = typed(self.remote, text, now)
        if ask == "now":
            self._ask()
        elif ask == "later":
            self._debounce.start()
        else:
            self._debounce.stop()
        self._render()

    def _ask(self) -> None:
        self._debounce.stop()
        if isinstance(self.remote, Waiting):
            q = self.remote.query
            self.ctx.runner.submit(self.ctx.catalog.search, q, group="search3",
                                   on_done=lambda results: self._answered(Found(q, tuple(results))),
                                   on_error=lambda message: self._answered(Failed(q, message)))

    def _answered(self, reply: Found | Failed) -> None:
        remote = answered(self.remote, reply)
        if remote != self.remote:
            self.remote = remote
            self._render()

    def _render(self) -> None:
        query = self.get("query", "")
        view = search_view(query, match(self.index, query), self.remote, hiding(self.ctx), self.ctx.catalog.is_mature)
        self.mine.set_items(list(view.mine))
        self.found.set_items(list(view.found))
        for name, value in (("pending", view.pending), ("foundTitle", view.found_title), ("message", view.message),
                            ("fix", view.fix), ("hint", view.hint), ("hiddenNote", hidden_note(view.hidden))):
            self.set(name, value)
        if self.get("selected", "") and self.get("selected") not in self._keys():
            self.set("selected", "")

    def _keys(self) -> list[str]:
        return [c.key for c in self.mine.items] + [c.key for c in self.found.items]

    def move(self, direction: Direction) -> None:
        keys, selected = self._keys(), self.get("selected", "")
        to = step(keys.index(selected) if selected in keys else None, direction, len(self.mine.items),
                  len(self.found.items))
        self.set("selected", keys[to] if to is not None else "")

    def open_selected(self) -> bool:
        key = self.get("selected", "")
        if key:
            self.open(key)
        return bool(key)

    @Slot(str)
    def open(self, key: str) -> None:
        card = next((c for c in self.mine.items + self.found.items if c.key == key), None)
        if card is not None:
            self.openItem.emit(card.item)

    @Slot()
    def fixConnection(self) -> None:
        self.setupRequested.emit()

    @Slot()
    def showHidden(self) -> None:
        """The 18+ note's "Show them": Hide 18+ shows off, as on today's Search."""
        self.ctx.set_pref("hide_mature", False)

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.package = package
        self._restyle()

    def _restyle(self) -> None:
        self.set("tokens", theme_tokens(self.package, theme.user_accent()))

    def _pref_changed(self, key: str, _value) -> None:
        if key == "accent":
            QTimer.singleShot(0, self._restyle)       # after the window set your accent


# -- the page ------------------------------------------------------------------------------------------

class QuickSearchPage(QQuickWidget):
    """The 3.0 Search. The window types into it from the top bar (set_query, move_selection) and opens
    what it asks for (openItem, setupRequested)."""

    openItem = Signal(object)
    setupRequested = Signal()
    selectionChanged = Signal()

    def __init__(self, ctx, parent=None) -> None:
        use_opengl()
        load_inter()
        super().__init__(parent)
        self.pictures = ShowPictures(ctx.images, self)
        self.mine = HomeCardsModel(self.pictures.source, self)
        self.found = HomeCardsModel(self.pictures.source, self)
        self.model = SearchModel(ctx, self.mine, self.found, self)
        self.model.openItem.connect(self.openItem)
        self.model.setupRequested.connect(self.setupRequested)
        self.model.selectedChanged.connect(self.selectionChanged)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setClearColor(QColor("#0E0F13"))                  # Theme.bg
        self.engine().addImportPath(str(QML_DIR))
        for name, value in (("pictures", self.pictures), ("search", self.model), ("mine", self.mine),
                            ("found", self.found)):
            self.rootContext().setContextProperty(name, value)
        self.setSource(QUrl.fromLocalFile(str(QML_DIR / "Search.qml")))
        for err in self.errors():
            print(f"search (3.0): {err.toString()}", flush=True)

    def set_query(self, text: str, now: bool = False) -> None:
        self.model.set_query(text, now)

    def query(self) -> str:
        return self.model.get("query", "")

    def move_selection(self, direction: Direction) -> None:
        self.model.move(direction)

    def selecting(self) -> bool:
        return bool(self.model.get("selected"))

    def refresh_local(self) -> None:
        self.model.refresh_local()

    def apply_content_filter(self) -> None:
        self.model.refresh_local()

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.model.set_holiday(package)
