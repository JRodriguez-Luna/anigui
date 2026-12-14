"""AniGUI 3.0's Library in Qt Quick (ui/library_view.py, design/3.0/screens/Library), behind New look:
chips for All, Saved and your lists, the count, each sort and filter, your progress on the cards,
the menus, today's words when there's nothing to show, and the window's every way to Library."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QObject  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
from PySide6.QtWidgets import QMenu  # noqa: E402

from core.anilist import Media  # noqa: E402
from core.store import SAVED, OwnedShow, Show, ShowList  # noqa: E402
import ui_fakes  # noqa: E402
from test_new_look import new_look  # noqa: E402
from test_step4 import pump, win  # noqa: E402,F401
from ui.context import DEFAULTS  # noqa: E402
from ui.library_page import LibraryPage  # noqa: E402
from ui.library_view import (EMPTY_ALL, EMPTY_FILTERED, EMPTY_LIST, EMPTY_SAVED, Filters,  # noqa: E402
                             LibraryState, QuickLibraryPage, filter_options, library_view, progress_line)

SHOWS = ui_fakes.SHOWS
STARFALL = ui_fakes.slug(SHOWS[0][0], 0)       # episode 4 started
TEA = ui_fakes.slug(SHOWS[4][0], 4)            # episode 7 watched, saved
TIDE = ui_fakes.slug(SHOWS[9][0], 9)           # episode 12 watched
CRANE = ui_fakes.slug(SHOWS[10][0], 10)        # saved


# -- pure ----------------------------------------------------------------------------------------------

def owned(title: str, anilist_id: int | None = None, added: float = 0.0, watched_at: float | None = None,
          watched: int = 0, rating: int | None = None, mature: bool = False, allowed: bool = False) -> OwnedShow:
    show = Show(title.lower().replace(" ", "-"), title, None, anilist_id, None, False, False, None)
    return OwnedShow(show, added, watched_at, watched, rating, mature, allowed)


def media(anilist_id: int, genres=(), year: int | None = None, fmt: str | None = None, status: str | None = None,
          episodes: int | None = None) -> Media:
    return Media(anilist_id, None, None, f"Show {anilist_id}", None, (), f"https://img/{anilist_id}.jpg", "#334455",
                 None, "", episodes, status, fmt, tuple(genres), None, None, year)


ALPHA = owned("Alpha", 1, added=10, watched_at=300, watched=3, rating=6)
BRAVO = owned("Bravo", 2, added=30, watched_at=None, rating=None)
CHARLIE = owned("Charlie", 3, added=20, watched_at=500, watched=1, rating=9)
DELTA = owned("delta", None, added=40)                        # not linked to AniList: no details kept
KEPT = {1: media(1, ("Action", "Drama"), 2024, "TV", "FINISHED", 12),
        2: media(2, ("Comedy",), 2020, "MOVIE", "FINISHED", 1),
        3: media(3, ("Action",), 2026, "TV", "RELEASING", None)}
LISTS = (ShowList(SAVED, "Saved", None, False, 1), ShowList(7, "Watching", "▶️", False, 2),
         ShowList(8, "Secret", None, True, 1), ShowList(9, "Plan to watch", None, False, 0))
MEMBERS = {SAVED: {"bravo": 5.0}, 7: {"alpha": 100.0, "charlie": 200.0}, 8: {"delta": 1.0}}


def state(**changes) -> LibraryState:
    base = dict(shows=(BRAVO, DELTA, CHARLIE, ALPHA), lists=LISTS, members=MEMBERS, kept=KEPT)
    return LibraryState(**{**base, **changes})


def titles(view) -> list[str]:
    return [c.title for c in view.cards]


def test_chips_are_all_saved_then_your_lists_in_their_order_a_locked_one_marked():
    view = library_view(state())
    assert [(c.key, c.label, c.locked) for c in view.chips] == [
        ("all", "All", False), ("list:0", "Saved", False), ("list:7", "▶️  Watching", False),
        ("list:8", "Secret", True), ("list:9", "Plan to watch", False)]
    assert view.chip == "all"
    assert library_view(state(list_id=7)).chip == "list:7"


def test_all_holds_every_show_but_those_only_in_a_locked_list_you_havent_opened():
    assert sorted(titles(library_view(state()))) == ["Alpha", "Bravo", "Charlie", "delta"]
    assert sorted(titles(library_view(state(hidden=frozenset({"delta"}))))) == ["Alpha", "Bravo", "Charlie"]


def test_a_chip_shows_only_its_lists_shows():
    assert sorted(titles(library_view(state(list_id=7)))) == ["Alpha", "Charlie"]
    assert titles(library_view(state(list_id=SAVED))) == ["Bravo"]
    assert titles(library_view(state(list_id=8, hidden=frozenset({"delta"})))) == ["delta"]    # opened: unlocked


@pytest.mark.parametrize("list_id, count", [(None, "4 shows"), (SAVED, "1 show"), (9, "0 shows")])
def test_the_count_is_of_the_shows_on_show(list_id, count):
    assert library_view(state(list_id=list_id)).count == count


@pytest.mark.parametrize("sort, order", [
    ("watched", ["Charlie", "Alpha", "delta", "Bravo"]),        # never watched: last, newest added first
    ("added", ["delta", "Bravo", "Charlie", "Alpha"]),
    ("rating", ["Charlie", "Alpha", "delta", "Bravo"]),         # best first; unrated last, newest added first
    ("title", ["Alpha", "Bravo", "Charlie", "delta"]),          # A–Z whatever the case
])
def test_each_sort(sort, order):
    assert titles(library_view(state(sort=sort))) == order


def test_recently_added_in_a_list_is_when_it_joined_that_list():
    assert titles(library_view(state(list_id=7, sort="added"))) == ["Charlie", "Alpha"]


@pytest.mark.parametrize("facet, value, shown", [
    ("genre", "Action", ["Alpha", "Charlie", "delta"]),
    ("genre", "Comedy", ["Bravo", "delta"]),
    ("year", 2024, ["Alpha", "delta"]),
    ("format", "MOVIE", ["Bravo", "delta"]),
    ("status", "RELEASING", ["Charlie", "delta"]),
])
def test_each_filter_and_a_show_without_details_isnt_hidden_by_it(facet, value, shown):
    view = library_view(state(filters=Filters().toggled(facet, value), sort="title"))
    assert titles(view) == shown
    assert view.count == f"{len(shown)} shows · 1 without details to filter by"


def test_filters_match_any_value_in_a_facet_and_every_facet():
    either = Filters().toggled("genre", "Comedy").toggled("genre", "Drama")
    assert titles(library_view(state(filters=either, sort="title"))) == ["Alpha", "Bravo", "delta"]
    both = either.toggled("format", "TV")
    assert titles(library_view(state(filters=both, sort="title"))) == ["Alpha", "delta"]
    assert both.count == 3 and both.toggled("genre", "Drama").toggled("genre", "Comedy").count == 1


def test_a_detail_missing_from_kept_details_isnt_a_reason_to_hide_it_either():
    kept = {**KEPT, 3: media(3, ("Action",), None, "TV", "RELEASING")}          # no year on AniList yet
    view = library_view(state(kept=kept, filters=Filters().toggled("year", 2024), sort="title"))
    assert titles(view) == ["Alpha", "Charlie", "delta"]
    assert view.count == "3 shows · 2 without details to filter by"


def test_the_count_says_nothing_about_details_without_a_filter_or_when_all_could_be_checked():
    assert library_view(state()).count == "4 shows"
    assert library_view(state(list_id=7, filters=Filters().toggled("genre", "Action"))).count == "2 shows"


def test_filter_menu_offers_what_your_shows_details_say():
    assert filter_options(list(KEPT.values())) == {
        "genre": ("Action", "Comedy", "Drama"), "year": (2026, 2024, 2020), "format": ("MOVIE", "TV"),
        "status": ("RELEASING", "FINISHED")}


@pytest.mark.parametrize("watched, total, started, line, bar", [
    (3, 12, True, "3 of 12 watched", 0.25),
    (0, 12, False, "0 of 12 watched", 0.0),
    (12, 12, True, "12 of 12 watched", 1.0),
    (14, 12, True, "14 of 12 watched", 1.0),                  # (specials past AniList's count)
    (3, None, True, "3 episodes watched", None),              # the total isn't known: no bar
    (1, None, True, "1 episode watched", None),
    (0, None, True, "Started", None),
    (0, None, False, "Not started", None),
])
def test_how_far_you_are(watched, total, started, line, bar):
    assert progress_line(watched, total, started) == (line, bar)


def test_cards_show_progress_against_anilists_total_else_the_saved_episode_list():
    view = library_view(state(aired={"charlie": 20}))
    cards = {c.title: c for c in view.cards}
    assert (cards["Alpha"].subtitle, cards["Alpha"].progress) == ("3 of 12 watched", 0.25)
    assert (cards["Charlie"].subtitle, cards["Charlie"].progress) == ("1 of 20 watched", 0.05)
    assert (cards["Bravo"].subtitle, cards["Bravo"].progress) == ("0 of 1 watched", 0.0)
    assert (cards["delta"].subtitle, cards["delta"].progress) == ("Not started", None)
    assert cards["Alpha"].picture == "https://img/1.jpg" and cards["Alpha"].color == "#334455"
    assert cards["Alpha"].item is ALPHA.show


def test_an_18_plus_show_has_the_badge_and_blurs_while_hide_18_plus_is_on():
    shows = (owned("Rated", 1, mature=True), owned("Allowed", 2, mature=True, allowed=True))
    cards = {c.title: c for c in library_view(state(shows=shows)).cards}
    assert cards["Rated"].mature and cards["Rated"].blur
    assert cards["Allowed"].mature and not cards["Allowed"].blur
    off = {c.title: c for c in library_view(state(shows=shows, hide_mature=False)).cards}
    assert off["Rated"].mature and not off["Rated"].blur


@pytest.mark.parametrize("changes, empty, clear", [
    (dict(shows=()), EMPTY_ALL, False),
    (dict(list_id=SAVED, members={SAVED: {}}), EMPTY_SAVED, False),
    (dict(list_id=9), EMPTY_LIST, False),
    (dict(filters=Filters().toggled("genre", "Horror")), "", False),          # delta has no details: still shown
    (dict(shows=(ALPHA,), filters=Filters().toggled("genre", "Horror")), EMPTY_FILTERED, True),
])
def test_empty_states_use_todays_words(changes, empty, clear):
    view = library_view(state(**changes))
    if empty:
        assert not view.cards and (view.empty, view.clear) == (empty, clear)
    else:
        assert view.cards
    assert EMPTY_ALL == "Save a show, add one to a list, or rate one, and it shows up here."
    assert EMPTY_SAVED == "Nothing saved yet. Open any show and press “+ Save”."
    assert EMPTY_LIST == "Nothing here yet. On any show page, use “Lists” to add it."


# -- the store -------------------------------------------------------------------------------------------

@pytest.fixture
def ctx(tmp_path):
    ctx = ui_fakes.fake_context(tmp_path)
    ctx.store.set_rating(STARFALL, 6)                  # (watched only, it wouldn't be in your Library)
    yield ctx
    ctx.runner.wait(2000)
    ctx.images.runner.wait(2000)
    ctx.shutdown()


def test_owned_shows_are_todays_library_with_what_library_sorts_by(ctx):
    store = ctx.store
    store.set_rating(TIDE, 8)
    lid = store.create_list("Plan to watch")
    store.add_to_list(lid, STARFALL)
    for ep in ("1", "2", "3"):
        store.mark_watched(TEA, ep)
    owned_ = {o.show.anime_id: o for o in store.owned_shows()}
    assert set(owned_) == {s.anime_id for s in store.library_all()} == {STARFALL, TEA, TIDE, CRANE}
    assert [o.show.anime_id for o in store.owned_shows()] == [s.anime_id for s in store.library_all()]
    assert (owned_[TEA].watched, owned_[TIDE].watched, owned_[STARFALL].watched, owned_[CRANE].watched) == (4, 1, 0, 0)
    assert owned_[TIDE].rating == 8 and owned_[STARFALL].rating == 6 and owned_[TEA].rating is None
    assert owned_[STARFALL].watched_at is not None and owned_[CRANE].watched_at is None
    members = store.list_members()
    assert set(members[SAVED]) == {TEA, CRANE} and list(members[lid]) == [STARFALL]


def test_saved_episode_counts_counts_each_saved_list(ctx):
    ctx.store.save_episodes(TIDE, [(str(n), f"tide-{n}", None) for n in range(1, 26)])
    assert ctx.store.saved_episode_counts([TIDE, TEA]) == {TIDE: 25}
    assert ctx.store.saved_episode_counts([]) == {}


# -- the page ---------------------------------------------------------------------------------------------

@pytest.fixture
def page(ctx):
    page = QuickLibraryPage(ctx)
    page.resize(1280, 744)
    page.show()
    page.model.menu_test = True
    page.refresh()
    yield page
    page.close()
    page.deleteLater()


def shown(page) -> list[str]:
    return [c.title for c in page.cards.items]


def items(item):
    for child in item.childItems():
        yield child
        yield from items(child)


def on_screen(page, kind: str) -> list:
    """What QML draws: the chips' labels, or the cards' titles and progress."""
    root = page.rootObject()
    if kind == "chips":
        flow = root.findChild(QQuickItem, "chips")
        return [i.property("text") for i in items(flow) if i.metaObject().className() == "QQuickText"]
    grid = root.findChild(QQuickItem, "grid")
    return sorted((i.property("title"), round(i.property("progress"), 3)) for i in items(grid)
                  if i.metaObject().className().startswith("PosterCard") and i.isVisible())


def test_the_page_draws_the_chips_cards_and_count(ctx, page):
    lid = ctx.store.create_list("Plan to watch")
    ctx.store.add_to_list(lid, STARFALL)
    ctx.store.set_rating(TIDE, 8)
    ctx.catalog.keep_media(media(509, episodes=12))
    ctx.store.set_anilist_match(TIDE, 509, 1.0)
    page.refresh()
    assert page.errors() == []
    assert pump(lambda: on_screen(page, "chips") == ["All", "Saved", "Plan to watch"])
    assert page.model.get("count") == "4 shows"
    assert pump(lambda: on_screen(page, "cards") == [("Paper Crane Requiem", -1), ("Starfall Academy", -1),
                                                     ("Tea House on Cloud Street", -1), ("Tidecaller", 0.083)])
    assert page.rootObject().findChild(QObject, "count").property("text") == "4 shows"


def test_choosing_a_chip_asks_the_window_and_the_window_opens_it(ctx, page):
    asked = []
    page.openList.connect(asked.append)
    page.model.choose("list:0")
    page.model.choose("all")                              # (already on show: nothing to ask)
    assert asked == [SAVED]
    page.show_list(SAVED)
    assert page.model.get("chip") == "list:0" and shown(page) == ["Tea House on Cloud Street", "Paper Crane Requiem"]
    page.show_overview()
    assert page.model.get("chip") == "all" and len(shown(page)) == 3


def test_sort_is_remembered_and_starts_on_recently_watched(ctx, page):
    assert DEFAULTS["library_sort"] == "watched" and page.model.get("sortLabel") == "Recently watched"
    assert shown(page) == ["Tea House on Cloud Street", "Starfall Academy", "Paper Crane Requiem"]
    page.model.sortMenu(0, 0)
    menu = page.model.last_menu
    assert [(a.text(), a.isChecked()) for a in menu.actions()] == [
        ("Recently watched", True), ("Recently added", False), ("Rating", False), ("Title", False)]
    menu.actions()[3].trigger()
    assert ctx.pref("library_sort") == "title" and page.model.get("sortLabel") == "Title"
    assert shown(page) == ["Paper Crane Requiem", "Starfall Academy", "Tea House on Cloud Street"]
    again = QuickLibraryPage(ctx)                         # (a new page, as after a relaunch)
    again.refresh()
    assert again.model.get("sortLabel") == "Title"
    again.deleteLater()


def test_the_filter_menu_ticks_values_and_clears_them(ctx, page):
    ctx.catalog.keep_media(media(500, ("Action",), 2026, "TV", "RELEASING", 24))
    ctx.catalog.keep_media(media(504, ("Slice of Life",), 2025, "TV", "FINISHED", 12))
    ctx.store.set_anilist_match(STARFALL, 500, 1.0)
    ctx.store.set_anilist_match(TEA, 504, 1.0)
    page.refresh()
    page.model.filterMenu(0, 0)
    menu = page.model.last_menu
    subs = {a.text(): a.menu() for a in menu.actions() if a.menu() is not None}
    assert list(subs) == ["Genre", "Year", "Format", "Status"]
    assert [a.text() for a in subs["Genre"].actions()] == ["Action", "Slice of Life"]
    assert [a.text() for a in subs["Status"].actions()] == ["Airing", "Finished"]
    next(a for a in subs["Genre"].actions() if a.text() == "Action").trigger()
    assert page.model.get("filterLabel") == "Filter · 1" and page.model.get("filtering")
    assert sorted(shown(page)) == ["Paper Crane Requiem", "Starfall Academy"]       # Crane: no details
    assert page.model.get("count") == "2 shows · 1 without details to filter by"
    page.model.filterMenu(0, 0)
    clear = page.model.last_menu.actions()[-1]
    assert clear.text() == "Clear filters" and clear.isEnabled()
    clear.trigger()
    assert page.model.get("filterLabel") == "Filter" and len(shown(page)) == 3


def test_filtered_to_nothing_offers_clear_filters(ctx, page):
    ctx.catalog.keep_media(media(504, ("Slice of Life",), 2025, "TV", "FINISHED", 12))
    ctx.store.set_anilist_match(TEA, 504, 1.0)
    page.show_list(SAVED)
    ctx.store.set_in_library(CRANE, False)
    page.refresh()
    page.model.set_filters(Filters().toggled("genre", "Horror"))
    assert shown(page) == [] and page.model.get("empty") == EMPTY_FILTERED and page.model.get("clearable")
    empty = page.rootObject().findChild(QQuickItem, "empty")
    assert pump(lambda: empty.isVisible())
    page.model.clearFilters()
    assert shown(page) == ["Tea House on Cloud Street"] and page.model.get("empty") == ""


def test_a_card_opens_its_show_and_in_a_list_right_click_takes_it_out(ctx, page):
    opened, changed = [], []
    page.openItem.connect(opened.append)
    page.listsChanged.connect(lambda: changed.append(1))
    page.model.open(f"show:{TEA}")
    assert [s.anime_id for s in opened] == [TEA]
    page.model.cardMenu(f"show:{TEA}")
    assert page.model.last_menu is None                  # All: today's card menu has nothing there
    page.show_list(SAVED)
    page.model.cardMenu(f"show:{TEA}")
    actions = page.model.last_menu.actions()
    assert [a.text() for a in actions] == ["Remove from Saved"]
    actions[0].trigger()
    assert shown(page) == ["Paper Crane Requiem"] and changed == [1]
    assert not ctx.store.get_show(TEA).in_library


def test_right_clicking_a_list_chip_asks_for_todays_list_menu(ctx, page):
    lid = ctx.store.create_list("Plan to watch")
    page.refresh()
    asked = []
    page.listMenu.connect(lambda list_id, _pos: asked.append(list_id))
    page.model.chipMenu("all")
    page.model.chipMenu(f"list:{lid}")
    page.model.chipMenu("list:0")
    assert asked == [lid, SAVED]


@pytest.mark.parametrize("list_id, empty", [(None, EMPTY_ALL), (SAVED, EMPTY_SAVED), ("new", EMPTY_LIST)])
def test_empty_library_saved_and_list(tmp_path, list_id, empty):
    ctx = ui_fakes.fake_context(tmp_path, with_history=False)
    page = QuickLibraryPage(ctx)
    if list_id == "new":
        list_id = ctx.store.create_list("Watching")
    page.refresh()
    page.show_overview() if list_id is None else page.show_list(list_id)
    assert shown(page) == [] and page.model.get("empty") == empty and not page.model.get("clearable")
    assert page.model.get("count") == "0 shows"
    page.deleteLater()
    ctx.runner.wait(2000)
    ctx.images.runner.wait(2000)
    ctx.shutdown()


# -- the window -----------------------------------------------------------------------------------------

class FakeTouchID:
    def __init__(self, answer: bool) -> None:
        self.answer, self.asked = answer, []

    def available(self) -> bool:
        return True

    def ask(self, reason: str, done) -> None:
        self.asked.append(reason)
        done(self.answer)


def test_new_look_library_tab_opens_the_3_0_library_made_only_then(win):
    new_look(win)
    assert win.built("quick_library") is None                    # launch doesn't make it
    win.topbar.model.tabOpened.emit("library")
    page = win.built("quick_library")
    assert isinstance(page, QuickLibraryPage) and win.stack.currentWidget() is page
    assert win.topbar.model.get("current") == "library"
    assert win.built("library") is None                          # today's Library isn't made
    assert page.errors() == []


def test_a_locked_list_chip_asks_the_way_todays_library_does(win):
    store = win.ctx.store
    lid = store.create_list("Secret")
    lantern = ui_fakes.slug(SHOWS[1][0], 1)
    store.upsert_show(lantern, SHOWS[1][0])
    store.add_to_list(lid, lantern)
    store.set_list_locked(lid, True)
    new_look(win)
    win.open_tab("library")
    page = win.quick_library
    assert [(c.label, c.locked) for c in page.chips.items][-1] == ("Secret", True)
    win.gate.backend = no = FakeTouchID(False)
    page.model.choose(f"list:{lid}")
    assert pump(lambda: no.asked) and no.asked == ["open your list “Secret”"]
    pump(timeout=0.2)
    assert page.model.get("chip") == "all"                       # not opened
    win.gate.backend = yes = FakeTouchID(True)
    page.model.choose(f"list:{lid}")
    assert pump(lambda: page.model.get("chip") == f"list:{lid}")
    assert yes.asked == ["open your list “Secret”"] and shown(page) == ["The Lantern Keeper"]


def test_a_show_only_in_a_locked_list_stays_out_of_all_until_its_opened(win):
    store = win.ctx.store
    lid = store.create_list("Secret")
    lantern = ui_fakes.slug(SHOWS[1][0], 1)
    store.upsert_show(lantern, SHOWS[1][0])
    store.add_to_list(lid, lantern)
    store.set_list_locked(lid, True)
    new_look(win)
    win.open_tab("library")
    assert "The Lantern Keeper" not in shown(win.quick_library)
    win.gate.unlocked.add(f"list:{lid}")
    win.quick_library.refresh()
    assert "The Lantern Keeper" in shown(win.quick_library)


def test_library_refreshes_each_time_it_comes_into_view(win):
    new_look(win)
    win.open_tab("library")
    page = win.quick_library
    before = len(shown(page))
    win.open_tab("home")
    win.ctx.store.set_rating(TIDE, 8)                           # rated elsewhere: now in your Library
    assert len(shown(page)) == before
    win.open_tab("library")
    assert len(shown(page)) == before + 1 and "Tidecaller" in shown(page)


def test_see_all_and_the_lists_menu_open_their_chip_on_the_3_0_library(win):
    lid = win.ctx.store.create_list("Plan to watch")
    new_look(win)
    win._see_all("saved")
    assert win.stack.currentWidget() is win.quick_library and win.quick_library.model.get("chip") == "list:0"
    win._see_all(f"list:{lid}")
    assert win.quick_library.model.get("chip") == f"list:{lid}"
    win._see_all("library")
    assert win.quick_library.model.get("chip") == "all"


def test_the_chip_menu_is_todays_list_menu(win, monkeypatch):
    lid = win.ctx.store.create_list("Plan to watch")
    new_look(win)
    win.open_tab("library")
    shown_menus = []

    class Recorded(QMenu):
        def exec(self, *_args):
            shown_menus.append([x.text() for x in self.actions()])
    from ui import main_window
    monkeypatch.setattr(main_window, "QMenu", Recorded)
    win.quick_library.model.chipMenu(f"list:{lid}")
    assert shown_menus == [["Open", "Rename…", "Move up", "Move down", "", "Lock with Touch ID", "",
                            "Delete list…"]]


def test_deleting_the_open_list_goes_back_to_all(win, monkeypatch):
    lid = win.ctx.store.create_list("Plan to watch")
    new_look(win)
    win.open_library(lid)
    assert win.quick_library.model.get("chip") == f"list:{lid}"
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "exec", lambda self: None)
    win._delete_list(lid)
    assert win.ctx.store.get_list(lid) is None
    assert win.quick_library.model.get("chip") == "all"
    assert [c.label for c in win.quick_library.chips.items] == ["All", "Saved"]


def test_turning_new_look_on_or_off_keeps_the_list_youre_on(win):
    lid = win.ctx.store.create_list("Plan to watch")
    win.open_library(lid)
    assert isinstance(win.stack.currentWidget(), LibraryPage)
    new_look(win)
    assert win.stack.currentWidget() is win.quick_library and win.quick_library.list_id == lid
    new_look(win, False)
    assert win.stack.currentWidget() is win.library and win.library.list_id == lid


def test_new_look_off_keeps_todays_library_and_never_makes_the_3_0_one(win):
    assert win.ctx.pref("new_look") is False
    win.open_tab("library")
    assert isinstance(win.stack.currentWidget(), LibraryPage)
    win.open_library(SAVED)
    assert win.library.list_id == SAVED and win.stack.currentWidget() is win.library
    assert [k for k, _l in LibraryPage.TABS] == ["all", "timeline", "moments", "ratings", "tags", "downloads"]
    assert win.built("quick_library") is None


def test_a_right_press_on_a_chip_opens_its_menu_as_macos_menus_open(ctx, page):
    from PySide6.QtCore import QPoint, QRectF, Qt
    from PySide6.QtTest import QTest
    lid = ctx.store.create_list("Plan to watch")
    page.refresh()
    asked = []
    page.listMenu.connect(lambda list_id, _pos: asked.append(list_id))
    flow = page.rootObject().findChild(QQuickItem, "chips")
    assert pump(lambda: any(i.property("key") == f"list:{lid}" for i in items(flow)))
    chip = next(i for i in items(flow) if i.property("key") == f"list:{lid}")
    center = chip.mapRectToScene(QRectF(0, 0, chip.width(), chip.height())).center().toPoint()
    QTest.mousePress(page, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(center))
    assert asked == [lid]                                  # on the press, before any release
    QTest.mouseRelease(page, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(center))
    assert asked == [lid] and page.model.get("chip") == "all"
