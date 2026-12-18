"""AniGUI 3.0's Home in Qt Quick (design/3.0/screens/Main and Main-Christmas), behind `new_look`.

Three layers, as on the show page (ui/show_view.py):

- home_view(): pure. A HomeState (your shows from the store, AniList's rows, the holiday package
  that's on, 18+ filtering already done) in; the hero and the rows out. No Qt and no store, so a
  test runs it beside the 2.x Home (ui/home_page.py) on the same data. effects_mode() says when
  the holiday decorations move.
- HomeRowsModel, HomeCardsModel and HomeModel: what ui/qml/Home.qml binds to. Rows and cards
  arrive as a diff (ui/listmodel.py), never a reset, so rows keep their place and their scroll
  position when AniList answers.
- QuickHomePage: the QQuickWidget, with the 2.x HomePage's surface that the window uses.

Home paints from disk first (the snapshot core/home_snapshot.py saved on quit, and the store),
then asks AniList in the background and updates the rows in place. Pictures come through
ShowPictures as finished files; the AniList cover colour shows until they're there.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from typing import Literal, Mapping

from PySide6.QtCore import QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QCursor
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QMenu

from core import home_snapshot, recommend
from core.anilist import Media, current_season
from core.catalog import Catalog
from core.recommend import BecauseRow
from core.store import ContinueItem, NewEpisodes, Show

from . import holiday_package, motion, theme
from .alerts import describe
from .cards import format_label
from .holiday_package import HolidayPackage
from .listmodel import KeyedListModel
from .mature import flags_for, hiding, visible
from .quick_player import QML_DIR, ViewState, _prop, load_inter, use_opengl
from .show_view import REST_MS, ShowPictures, _find_streamable, minutes_left

FEATURED = "Featured this season"
MAX_CONTINUE = 20
MAX_COVER_LOOKUPS = 12
HOLIDAY_MS = 33             # snow and twinkle advance about 30 times a second, not at screen rate
HOLIDAY_FREE_S = 0.45       # after any other Home change or input, draw at the screen's rate this long


# -- the view, pure ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Watching:
    """A Continue Watching show: its last episode, and whether you're rewatching it."""
    item: ContinueItem
    rewatching: bool = False


@dataclass(frozen=True)
class ListRow:
    """One of your lists you asked to see on Home (Settings › Home rows)."""
    list_id: int
    title: str
    shows: tuple[Show, ...]


@dataclass(frozen=True)
class HomeState:
    watching: tuple[Watching, ...] = ()
    queue: tuple[tuple[Show, str], ...] = ()          # (show, the episode up next)
    new: tuple[NewEpisodes, ...] = ()                 # empty while New-episode alerts are off
    library: tuple[Show, ...] = ()                    # Saved
    trending: tuple[Media, ...] = ()                  # AniList's rows: 18+ and Not interested left out
    season: tuple[Media, ...] = ()
    season_title: str = ""                            # "Winter 2026"
    because: tuple[BecauseRow, ...] = ()              # their picks filtered the same way
    picks: tuple[Media, ...] = ()                     # the holiday's shows (the Christmas row), filtered
    lists: tuple[ListRow, ...] = ()
    order: tuple[tuple[str, bool], ...] = ()          # Settings › Home rows: (row, on), yours.parse_rows
    package: HolidayPackage | None = None             # the holiday that's on
    kept: Mapping[int, Media] = field(default_factory=dict)    # AniList details on disk, by AniList id
    mature: frozenset[str] = frozenset()              # your shows (anime ids) that are 18+
    blurred: frozenset[str] = frozenset()             # of those, the ones whose pictures blur


@dataclass(frozen=True)
class CardView:
    key: str
    title: str
    subtitle: str = ""
    picture: str | None = None
    color: str | None = None           # AniList's cover colour: the placeholder until the picture is in
    progress: float | None = None      # 0..1 along the bottom of a wide card
    mature: bool = False               # the 18+ mark
    blur: bool = False                 # 18+ and Hide 18+ shows is on (your own shows only)
    item: object = None                # what opening it opens: a Show or a Media


@dataclass(frozen=True)
class RowView:
    key: str                           # "continue", "because:4224", "list:3"
    title: str
    kind: Literal["wide", "poster"]
    cards: tuple[CardView, ...]
    see_all: str = ""                  # where "See all" goes ("" : no See all)


@dataclass(frozen=True)
class HeroView:
    kicker: str
    title: str
    meta: str
    art: str | None
    color: str | None
    play: str                          # "Play episode 1"
    saved: bool
    media: Media


@dataclass(frozen=True)
class HomeView:
    hero: HeroView | None
    rows: tuple[RowView, ...]


FIRST = ("continue", "trending")       # under the hero, as in Main.png; then the rest in your order
SEE_ALL = {"continue": "library", "saved": "saved", "trending": "trending", "season": "season", "xmas": "holidays"}


def home_view(s: HomeState) -> HomeView:
    built: dict[str, list[RowView]] = {
        "queue": [_row("queue", "Your queue", "poster", [
            replace(_show_card(s, show, f"Up next: episode {ep}"), key=f"queue:{show.anime_id}")
            for show, ep in s.queue])],
        "new": [_row("new", "New Episodes", "poster", [_show_card(s, n.show, describe(n)) for n in s.new])],
        "continue": [_row("continue", "Continue watching", "wide", [_watching_card(s, w) for w in s.watching])],
        "xmas": [_row("xmas", s.package.shelf, "poster", [_media_card(m) for m in s.picks])] if s.package else [],
        "trending": [_row("trending", "Trending", "poster", [_media_card(m) for m in s.trending])],
        "season": [_row("season", s.season_title, "poster", [_media_card(m) for m in s.season])],
        "because": [_row(f"because:{b.anilist_id}", f"Because you watched {b.title}", "poster",
                         [_media_card(m) for m in b.picks])
                    for b in s.because if len(b.picks) >= recommend.MIN_CARDS][:recommend.MAX_ROWS],
        "saved": [_row("saved", "Saved", "poster", [_show_card(s, show, _new_line(s, show)) for show in s.library])],
    }
    for sl in s.lists:
        built[f"list:{sl.list_id}"] = [_row(f"list:{sl.list_id}", sl.title, "poster",
                                            [_show_card(s, show) for show in sl.shows])]
    on = dict(s.order)
    rest = [key for key, _on in s.order if key not in FIRST] + [k for k in built if k not in on and k not in FIRST]
    rows = tuple(row for key in (*FIRST, *rest) if on.get(key, True)
                 for row in built.get(key, []) if row.cards)
    return HomeView(_hero(s), rows)


def _row(key: str, title: str, kind: str, cards: list[CardView]) -> RowView:
    see_all = SEE_ALL.get(key) or (key if key.startswith("list:") else "")
    return RowView(key, title, kind, tuple(cards), see_all)          # type: ignore[arg-type]


def watching_line(w: Watching) -> str:
    """Under a Continue watching card: "Ep 6 · 9 min left" (Main.html)."""
    last = w.item.last
    left = minutes_left(last)
    line = f"Ep {last.episode} · " + ("Watched" if last.completed else f"{left} min left" if left else "Started")
    return "Rewatching · " + line if w.rewatching else line


def _watching_card(s: HomeState, w: Watching) -> CardView:
    show, last = w.item.show, w.item.last
    media = s.kept.get(show.anilist_id or -1)
    progress = None if last.completed else (last.fraction if last.duration else 0.04)
    return CardView(f"show:{show.anime_id}", show.title, watching_line(w),
                    (media.banner if media else None) or show.poster, media.cover_color if media else None,
                    progress, show.anime_id in s.mature, show.anime_id in s.blurred, show)


def _show_card(s: HomeState, show: Show, subtitle: str = "") -> CardView:
    media = s.kept.get(show.anilist_id or -1)
    return CardView(f"show:{show.anime_id}", show.title, subtitle, show.poster or (media.cover if media else None),
                    media.cover_color if media else None, None, show.anime_id in s.mature,
                    show.anime_id in s.blurred, show)


def _media_card(m: Media) -> CardView:
    return CardView(f"anilist:{m.anilist_id}", m.display_title, "", m.cover, m.cover_color, None,
                    m.maturity.mature, False, m)


def _new_line(s: HomeState, show: Show) -> str:
    new = next((n for n in s.new if n.show.anime_id == show.anime_id), None)
    if new is None:
        return ""
    return "New episode" if new.count == 1 else f"{new.count} new episodes"


def _hero(s: HomeState) -> HeroView | None:
    """The holiday's pick while one is on, else the season's most popular show with key art."""
    if s.package is not None and s.picks:
        pool, kicker = s.picks, s.package.kicker
    else:
        pool, kicker = s.season or s.trending, FEATURED
    if not pool:
        return None
    media = next((m for m in pool if m.banner), pool[0])
    watching = next((w for w in s.watching if w.item.show.anilist_id == media.anilist_id), None)
    if watching is None:
        play = "Play episode 1"
    elif watching.item.last.completed:
        play = "Play next episode"
    else:
        play = f"Resume episode {watching.item.last.episode}"
    return HeroView(kicker, media.display_title, hero_meta(media), media.banner or media.cover, media.cover_color,
                    play, any(show.anilist_id == media.anilist_id for show in s.library), media)


def hero_meta(media: Media) -> str:
    """Main.html: "[Season] · [Episodes] · Sub and Dub" (Sub and Dub isn't known before the show
    page finds where it streams)."""
    season = f"{(media.season or '').title()} {media.year}".strip() if media.year else None
    count = f"{media.episodes} episodes" if media.episodes and media.format != "MOVIE" else format_label(media.format)
    return " · ".join(b for b in (season, count or None) if b)


Effects = Literal["running", "paused", "still"]


def effects_mode(window_active: bool, minimized: bool, covered_by_video: bool, home_visible: bool,
                 reduce_motion: bool, low_power: bool = False) -> Effects:
    """How the holiday decorations behave: "still" with Reduce motion (they show and never move),
    "paused" while nobody can see them move or in Low Power Mode (frozen where they are), else
    "running"."""
    if reduce_motion:
        return "still"
    if low_power or minimized or not window_active or covered_by_video or not home_visible:
        return "paused"
    return "running"


# -- the models QML reads ---------------------------------------------------------------------------

class HomeCardsModel(KeyedListModel):
    """One row's cards."""

    ROLES = ("key", "title", "subtitle", "picture", "color", "progress", "mature")

    def __init__(self, source, parent=None) -> None:
        super().__init__(lambda card: card.key, parent)
        self._source = source

    def role(self, card: CardView, name: str):
        if name == "picture":
            return self._source(card.picture, card.blur)
        if name == "color":
            return card.color or ""
        if name == "progress":
            return -1.0 if card.progress is None else card.progress
        return getattr(card, name)


class HomeRowsModel(KeyedListModel):
    """Home's rows under the hero, each with its own HomeCardsModel (kept while the row stays)."""

    ROLES = ("key", "title", "kind", "seeAll", "subtitled", "cards")

    def __init__(self, source, parent=None) -> None:
        super().__init__(lambda row: row.key, parent)
        self._source = source
        self.cards: dict[str, HomeCardsModel] = {}

    def role(self, row: RowView, name: str):
        if name == "seeAll":
            return row.see_all
        if name == "subtitled":
            return any(card.subtitle for card in row.cards)
        if name == "cards":
            return self.cards[row.key]
        return getattr(row, name)

    def set_rows(self, rows: tuple[RowView, ...]) -> None:
        for row in rows:
            model = self.cards.get(row.key)
            if model is None:
                model = self.cards[row.key] = HomeCardsModel(self._source, self)
            model.set_items(list(row.cards))
        self.set_items(list(rows))
        for key in set(self.cards) - {row.key for row in rows}:
            self.cards.pop(key).deleteLater()

    def card(self, row_key: str, card_key: str) -> CardView | None:
        model = self.cards.get(row_key)
        row = model.row_of(card_key) if model is not None else None
        return model.items[row] if row is not None else None


class HomeModel(ViewState):
    """What Home.qml sees as `home`: the hero, the holiday look, and a slot for what you can do."""

    openItem = Signal(object)          # Show | Media: its show page
    playItem = Signal(object)          # Show | Media: its show page, playing
    seeAllRequested = Signal(str)      # a row's See all: "library", "saved", "list:3", "trending"…
    historyChanged = Signal()
    libraryChanged = Signal()
    toast = Signal(str, bool)

    hasHero, hasHeroChanged = _prop("hasHero", bool, False)
    heroKicker, heroKickerChanged = _prop("heroKicker", str, "")
    heroTitle, heroTitleChanged = _prop("heroTitle", str, "")
    heroMeta, heroMetaChanged = _prop("heroMeta", str, "")
    heroArt, heroArtChanged = _prop("heroArt", str, "")
    heroColor, heroColorChanged = _prop("heroColor", str, "")
    heroPlay, heroPlayChanged = _prop("heroPlay", str, "")
    heroSaved, heroSavedChanged = _prop("heroSaved", bool, False)
    tokens, tokensChanged = _prop("tokens", "QVariantMap", holiday_package.theme_tokens(None, "#FF7A3D"))
    holiday, holidayChanged = _prop("holiday", "QVariantMap", {})       # holiday_package.for_qml
    effects, effectsChanged = _prop("effects", str, "running")
    drawn, drawnChanged = _prop("drawn", bool, False)      # the first frame is out: pictures fade in after it
    touched = Signal()                  # a value changed: Home may be animating something besides the holiday

    def __init__(self, ctx, playback, rows: HomeRowsModel, pictures: ShowPictures, host) -> None:
        super().__init__(host)
        self.ctx, self.playback, self.rows, self.pictures, self.host = ctx, playback, rows, pictures, host
        self.trending: list[Media] | None = None          # None until known (snapshot or AniList)
        self.season: list[Media] | None = None
        self.because: list[BecauseRow] = []
        self.picks: list[Media] | None = None
        self.package: HolidayPackage | None = None
        self.hero: HeroView | None = None
        self._because_key = None
        self._picks_for: str | None = None
        self._cover_lookups: set[str] = set()
        self.menu_test = False               # tests: build menus without showing them
        self.last_menu: QMenu | None = None
        self._rest_on: tuple[str, str] | None = None
        self._rest = QTimer(self, singleShot=True, interval=REST_MS)
        self._rest.timeout.connect(self._rested)
        self._restyle()
        ctx.events.changed.connect(self._pref_changed)

    def set(self, name: str, value) -> None:
        changed = name not in self._values or self._values.get(name) != value
        super().set(name, value)
        if changed:
            self.touched.emit()

    # -- what Home shows -------------------------------------------------------------------------

    def state(self) -> HomeState:
        from .yours import parse_rows

        ctx, store = self.ctx, self.ctx.store
        new = store.new_episodes() if ctx.pref("alerts") else []
        items = store.continue_watching(limit=MAX_CONTINUE)
        queue = store.queue()
        library = store.library()
        order = parse_rows(ctx.pref("home_rows"))
        lists = {sl.list_id: sl for sl in store.lists()}
        rows = []
        for key, on in order:
            sl = lists.get(int(key[5:])) if key.startswith("list:") and key[5:].isdigit() and on else None
            if sl is not None and not sl.locked:                # (locked lists never show on Home)
                rows.append(ListRow(sl.list_id, f"{sl.emoji}  {sl.name}" if sl.emoji else sl.name,
                                    tuple(store.list_shows(sl.list_id))))
        shows = {s.anime_id: s for s in [i.show for i in items] + [s for s, _ep in queue] + [n.show for n in new]
                 + list(library) + [s for r in rows for s in r.shows]}
        kept = {s.anilist_id: m for s in shows.values() if s.anilist_id
                and (m := ctx.catalog.kept_media(s.anilist_id)) is not None}
        mature, blurred = set(), set()
        for show in shows.values():
            is_mature, _notes, allowed, _id = flags_for(ctx, show)
            if is_mature:
                mature.add(show.anime_id)
                if hiding(ctx) and not allowed:
                    blurred.add(show.anime_id)
        season, year = current_season()
        return HomeState(
            watching=tuple(Watching(i, bool(store.rewatch(i.show.anime_id))) for i in items),
            queue=tuple(queue), new=tuple(new), library=tuple(library),
            trending=tuple(visible(ctx, self.trending or [])[0]), season=tuple(visible(ctx, self.season or [])[0]),
            season_title=f"{season.title()} {year}",
            because=tuple(BecauseRow(b.anilist_id, b.title, visible(ctx, b.picks)[0]) for b in self.because),
            picks=tuple(visible(ctx, self.picks or [])[0]) if self.package else (),
            lists=tuple(rows), order=tuple(order), package=self.package, kept=kept,
            mature=frozenset(mature), blurred=frozenset(blurred))

    def refresh(self) -> HomeView:
        view = home_view(self.state())
        self.rows.set_rows(view.rows)
        self.hero = view.hero
        hero = view.hero
        self.set("hasHero", hero is not None)
        if hero is not None:
            self.set("heroKicker", hero.kicker)
            self.set("heroTitle", hero.title)
            self.set("heroMeta", hero.meta)
            self.set("heroArt", self.pictures.source(hero.art))
            self.set("heroColor", hero.color or "")
            self.set("heroPlay", hero.play)
            self.set("heroSaved", hero.saved)
        return view

    # -- loading: disk first, then AniList ---------------------------------------------------------

    def load_snapshot(self) -> None:
        """What Home showed last time (core/home_snapshot.py), for its first frame. Disk only."""
        snap = home_snapshot.load(self.ctx.store.path.parent)
        if snap is not None:
            self.trending = self.trending or snap.trending or None
            self.season = self.season or snap.season or None
            self.because = self.because or list(snap.because)
        self.refresh()

    def load_remote(self) -> None:
        """AniList's rows, in place of the snapshot's as they arrive."""
        if self.trending is None and self.season is None:
            self.load_snapshot()
        anilist = self.ctx.catalog.anilist
        self.ctx.runner.submit(anilist.trending, per_page=24, on_done=lambda items: self._got("trending", items),
                               on_error=lambda msg: self._failed("Trending", msg), group="home3-trending")
        self.ctx.runner.submit(anilist.season, per_page=24, on_done=lambda items: self._got("season", items),
                               on_error=lambda msg: self._failed("This season", msg), group="home3-season")

    def _got(self, which: str, items) -> None:
        if list(items) != getattr(self, which):
            setattr(self, which, list(items))
            self.refresh()

    def _failed(self, what: str, message: str) -> None:
        if getattr(self, "trending" if what == "Trending" else "season") is None:
            self.toast.emit(f"Couldn't load {what}: {message}", True)

    def refresh_local(self) -> None:
        """Your shows changed (or Home opened): the rows again from the store, and what they need."""
        view = self.refresh()
        self._check_maturity([c.item for row in view.rows for c in row.cards if isinstance(c.item, Show)])
        self._lookup_missing_covers([c.item for row in view.rows if row.key == "continue" for c in row.cards])
        self._load_because()

    def _load_because(self) -> None:
        """Only when what you've watched or saved changed (not on every progress save)."""
        store = self.ctx.store
        key = (tuple(sorted((i.show.anime_id, i.show.anilist_id or 0) for i in store.continue_watching(limit=MAX_CONTINUE))),
               tuple(sorted((s.anime_id, s.anilist_id or 0) for s in store.library())))
        if key == self._because_key:
            return
        self._because_key = key
        self.ctx.runner.submit(recommend.because_rows, store, self.ctx.catalog.anilist.related,
                               on_done=self._got_because, on_error=lambda _m: None, group="home3-because")

    def _got_because(self, rows) -> None:
        if list(rows or []) != self.because:
            self.because = list(rows or [])
            self.refresh()

    def _check_maturity(self, shows) -> None:
        """Saved shows from before 18+ existed get checked now, not when first opened."""
        todo = self.ctx.catalog.claim_maturity(shows)
        if todo:
            self.ctx.runner.submit(self.ctx.catalog.backfill_maturity, todo, group="home3-maturity",
                                   on_done=lambda found: found and self.ctx.events.changed.emit("maturity_found", found))

    def _lookup_missing_covers(self, shows: list[Show]) -> None:
        todo = [s for s in shows if not s.poster and s.anime_id not in self._cover_lookups]
        for show in todo[:MAX_COVER_LOOKUPS]:
            self._cover_lookups.add(show.anime_id)
            self.ctx.runner.submit(self.ctx.catalog.cover_for, show.anime_id, show.title,
                                   on_done=lambda url: url and self.refresh())

    def save_snapshot(self) -> None:
        """For the next launch's Home (on quit)."""
        if not (self.trending or self.season or self.because):
            return
        try:
            home_snapshot.save(self.ctx.store.path.parent, list(self.trending or []), list(self.season or []),
                               self.because)
        except OSError as exc:
            print(f"home (3.0): couldn't save the snapshot ({exc})", flush=True)

    # -- the holiday ---------------------------------------------------------------------------------

    def set_holiday(self, package: HolidayPackage | None) -> None:
        """The holiday package that's on (None: nothing holiday is loaded). Its shows come from
        AniList once per holiday."""
        self.package = package
        self.set("holiday", holiday_package.for_qml(package))
        self._restyle()
        if package is not None and self._picks_for != package.name:
            self._picks_for = package.name
            from core import holiday
            rule = next(r for r in holiday.RULES if r.name == package.name)
            ids = list(rule.picks())

            def fetch(anilist=self.ctx.catalog.anilist):
                found = anilist.airing(ids)
                return [found[i] for i in ids if i in found]          # in the hand-picked order

            self.ctx.runner.submit(fetch, on_done=self._got_picks, on_error=lambda _m: None, group="home3-picks")
        self.refresh()

    def _got_picks(self, items) -> None:
        self.picks = list(items)
        self.refresh()

    def _restyle(self) -> None:
        self.set("tokens", holiday_package.theme_tokens(self.package, theme.user_accent()))

    def _pref_changed(self, key: str, _value) -> None:
        if key == "accent":
            QTimer.singleShot(0, self._restyle)       # after the window set your accent

    # -- what you do -------------------------------------------------------------------------------

    @Slot(str, str)
    def openCard(self, row_key: str, card_key: str) -> None:
        """Continue watching plays where you are (its link is warm); other cards open the show."""
        card = self.rows.card(row_key, card_key)
        if card is not None:
            (self.playItem if row_key == "continue" else self.openItem).emit(card.item)

    @Slot(str, str, bool)
    def hoverCard(self, row_key: str, card_key: str, inside: bool) -> None:
        """Resting on a Continue watching card for 300 ms warms its next episode's link."""
        if row_key != "continue":
            return
        if inside and self._rest_on != (row_key, card_key):
            self._rest_on = (row_key, card_key)
            self._rest.start()
        elif not inside and self._rest_on == (row_key, card_key):
            self._rest_on = None
            self._rest.stop()

    def _rested(self) -> None:
        card = self.rows.card(*self._rest_on) if self._rest_on else None
        show = card.item if card is not None else None
        if not isinstance(show, Show):
            return
        item = next((i for i in self.ctx.store.continue_watching(limit=MAX_CONTINUE) if i.show.anime_id == show.anime_id), None)
        if item is None:
            return
        episodes = self.ctx.catalog.saved_episodes(show.anime_id)
        nxt = Catalog.next_episode(item, episodes) if episodes else None
        episode = nxt.number if nxt is not None else (None if item.last.completed else item.last.episode)
        if episode is not None:
            self.playback.warm(show.anime_id, show.title, episode)

    @Slot(str)
    def seeAll(self, row_key: str) -> None:
        row = next((r for r in self.rows.items if r.key == row_key), None)
        if row is not None and row.see_all:
            self.seeAllRequested.emit(row.see_all)

    @Slot()
    def playHero(self) -> None:
        if self.hero is not None:
            self.playItem.emit(self.hero.media)

    @Slot()
    def heroDetails(self) -> None:
        if self.hero is not None:
            self.openItem.emit(self.hero.media)

    @Slot()
    def heroSave(self) -> None:
        """+ : the featured show into Saved (out again when it's there)."""
        if self.hero is None:
            return
        media = self.hero.media
        known = self.ctx.store.find_by_anilist(media.anilist_id)
        if known is not None:
            self._saved(known.anime_id, known.title, known.poster or media.cover, not known.in_library)
            return
        self.ctx.runner.submit(_find_streamable, self.ctx.catalog, media, group="home3-save",
                               on_done=lambda found: self._found_to_save(media, found),
                               on_error=lambda msg: self.toast.emit(f"Couldn't save {media.display_title}: {msg}", True))

    def _found_to_save(self, media: Media, found) -> None:
        if found is None:
            self.toast.emit(f"Neither hianime nor Miruro has {media.display_title} yet, so it can't be saved.", True)
            return
        self._saved(found.anime_id, found.title, found.poster or media.cover, True)

    def _saved(self, anime_id: str, title: str, poster: str | None, adding: bool) -> None:
        self.ctx.store.upsert_show(anime_id, title, poster)
        self.ctx.store.set_in_library(anime_id, adding)
        self.refresh()
        self.libraryChanged.emit()
        self.toast.emit(f"Saved {title}" if adding else f"Removed {title} from Saved", False)

    @Slot(str, str)
    def cardMenu(self, row_key: str, card_key: str) -> None:
        """Right-click: the same menus as the 2.x Home."""
        card = self.rows.card(row_key, card_key)
        if card is None:
            return
        menu = QMenu(self.host)
        store = self.ctx.store
        item = card.item
        if row_key == "continue" and isinstance(item, Show):
            menu.addAction("Remove from Continue Watching", lambda: self.remove_from_history(item))
            menu.addAction("Clear All Watch History…", lambda: QTimer.singleShot(0, self.confirm_clear_history))
        elif row_key == "queue" and isinstance(item, Show):
            menu.addAction("Watch this first", lambda: (store.move_in_queue(item.anime_id, 0), self.refresh()))
            menu.addAction("Remove from your queue", lambda: (store.dequeue(item.anime_id), self.refresh()))
        elif isinstance(item, Media) and not row_key.startswith("list:"):
            menu.addAction("Not interested", lambda: self.not_interested(item))
        else:
            return
        self._popup(menu)

    def _popup(self, menu: QMenu) -> None:
        self.last_menu = menu
        if self.menu_test:
            menu.aboutToShow.emit()
        else:
            menu.exec(QCursor.pos())

    def remove_from_history(self, show: Show) -> None:
        self.ctx.store.forget_show_progress(show.anime_id)
        self.refresh_local()
        self.historyChanged.emit()
        self.toast.emit(f"Removed {show.title} from Continue Watching", False)

    def confirm_clear_history(self) -> None:
        from .home_page import ask_clear_history

        if ask_clear_history(self.host):
            self.ctx.store.clear_history()
            self.refresh_local()
            self.historyChanged.emit()
            self.toast.emit("Watch history cleared", False)

    def not_interested(self, media: Media) -> None:
        self.ctx.store.set_not_interested(media.anilist_id, media.display_title, True)
        self.refresh()
        self.toast.emit(f"You won't see {media.display_title} in suggestions. (Settings → Content brings it back.)",
                        False)


# -- the page ---------------------------------------------------------------------------------------------

class QuickHomePage(QQuickWidget):
    """The 3.0 Home: one Qt Quick view with the 2.x HomePage's surface that the window uses
    (openItem, playItem, historyChanged, load_remote, refresh_local, apply_rows,
    apply_content_filter, save_snapshot, confirm_clear_history), plus set_holiday(package)."""

    openItem = Signal(object)
    playItem = Signal(object)
    seeAllRequested = Signal(str)
    historyChanged = Signal()
    libraryChanged = Signal()
    toast = Signal(str, bool)

    def __init__(self, ctx, playback, parent=None) -> None:
        use_opengl()
        load_inter()
        super().__init__(parent)
        self.ctx = ctx
        self.pictures = ShowPictures(ctx.images, self)
        self.rows = HomeRowsModel(self.pictures.source, self)
        self.model = HomeModel(ctx, playback, self.rows, self.pictures, self)
        for name in ("openItem", "playItem", "seeAllRequested", "historyChanged", "libraryChanged", "toast"):
            getattr(self.model, name).connect(getattr(self, name))
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setMouseTracking(True)                            # hover with no button held (cards warm on it)
        self.setClearColor(QColor("#0E0F13"))                  # Theme.bg
        self.engine().addImportPath(str(QML_DIR))
        self.rootContext().setContextProperty("pictures", self.pictures)
        self.rootContext().setContextProperty("home", self.model)
        self.rootContext().setContextProperty("rows", self.rows)
        self.model.load_snapshot()                              # never an empty Home: disk first
        self._holiday_free_until = time.monotonic() + 1.0      # let the first frame and its pictures in
        self._holiday_next = 0.0
        self.setSource(QUrl.fromLocalFile(str(QML_DIR / "Home.qml")))
        for err in self.errors():
            print(f"home (3.0): {err.toString()}", flush=True)
        self.model.touched.connect(self._holiday_activity)
        self.pictures.ready.connect(self._holiday_activity)
        for signal in (self.rows.modelReset, self.rows.rowsInserted, self.rows.rowsRemoved,
                       self.rows.dataChanged, self.rows.layoutChanged):
            signal.connect(self._holiday_activity)
        self.quickWindow().afterRendering.connect(self._drawn)
        motion.on_quiet_changed(self.update_effects)
        motion.on_low_power_changed(self.update_effects)
        self.destroyed.connect(lambda: (motion.off_quiet_changed(self.update_effects),
                                        motion.off_low_power_changed(self.update_effects)))
        self.update_effects()

    def _drawn(self) -> None:
        """Home's first frame with its rows is out (the pictures already on disk in it): from now on
        pictures fade in as they arrive."""
        if not self.rows.items:
            return
        self.quickWindow().afterRendering.disconnect(self._drawn)
        QTimer.singleShot(0, lambda: self.model.set("drawn", True))

    def load_remote(self) -> None:
        self.model.load_remote()

    def refresh_local(self) -> None:
        self.model.refresh_local()

    def apply_rows(self) -> None:
        self.model.refresh()

    def apply_content_filter(self) -> None:
        self.model.refresh()

    def save_snapshot(self) -> None:
        self.model.save_snapshot()

    def confirm_clear_history(self) -> None:
        self.model.confirm_clear_history()

    def set_holiday(self, package: HolidayPackage | None) -> None:
        self.model.set_holiday(package)

    # -- holiday motion is drawn at about 30 frames a second while nothing else is moving -------------

    def _holiday_moving(self) -> bool:
        pkg = self.model.package
        return (self.model.get("effects") == "running" and pkg is not None
                and (pkg.snow is not None
                     or (pkg.lights is not None and pkg.lights.twinkle is not None)))

    def _holiday_activity(self, *_args) -> None:
        """Something besides the holiday changed (input, rows, pictures): draw at the screen's rate
        for a moment, so nothing else on Home is ever held to the holiday's frame rate."""
        self._holiday_free_until = max(self._holiday_free_until, time.monotonic() + HOLIDAY_FREE_S)

    def mouseMoveEvent(self, event) -> None:
        self._holiday_activity()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        self._holiday_activity()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._holiday_activity()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        self._holiday_activity()
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event) -> None:
        self._holiday_activity()
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:
        self._holiday_activity()
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        self._holiday_activity()
        super().keyReleaseEvent(event)

    def hoverMoveEvent(self, event) -> None:
        self._holiday_activity()
        super().hoverMoveEvent(event)

    def enterEvent(self, event) -> None:
        self._holiday_activity()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._holiday_activity()
        super().leaveEvent(event)

    def resizeEvent(self, event) -> None:
        self._holiday_activity()
        super().resizeEvent(event)

    def focusInEvent(self, event) -> None:
        self._holiday_activity()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._holiday_activity()
        super().focusOutEvent(event)

    def contextMenuEvent(self, event) -> None:
        self._holiday_activity()
        super().contextMenuEvent(event)

    def timerEvent(self, event) -> None:
        # A running ParticleSystem asks QQuickWidget to draw again on every sync (the 5 ms timer in
        # QQuickWidget). Swallow those extra draws while only the holiday is moving and let one
        # through every HOLIDAY_MS, so snow and twinkle are drawn ~30 times a second, not at the
        # screen's rate. While anything else on Home is changing (input, rows, pictures), let Qt
        # draw normally.
        if not self._holiday_moving():
            self._holiday_next = 0.0
            return super().timerEvent(event)
        now = time.monotonic()
        if now < self._holiday_free_until:
            self._holiday_next = now + HOLIDAY_MS / 1000.0
            return super().timerEvent(event)
        if now < self._holiday_next:
            return
        period = HOLIDAY_MS / 1000.0
        self._holiday_next = max(self._holiday_next + period, now + period / 2.0)
        super().timerEvent(event)

    def update_effects(self) -> None:
        reasons = motion.quiet_reasons()
        self.model.set("effects", effects_mode(window_active="away" not in reasons, minimized="minimized" in reasons,
                                               covered_by_video="video" in reasons, home_visible=self.isVisible(),
                                               reduce_motion=motion.reduce_motion(),
                                               low_power=motion.low_power_mode()))

    def showEvent(self, event) -> None:
        self._holiday_activity()
        super().showEvent(event)
        self.update_effects()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.update_effects()
