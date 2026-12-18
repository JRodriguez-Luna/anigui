"""AniGUI 3.0's Library in Qt Quick (ui/library_view.py, design/3.0/screens/Library and Library-More),
behind New look: chips for All, Saved, your lists and "+", the count, each sort and filter (your tags
and downloads too), the episode Play starts on the cards, the menus, today's words when there's
nothing to show, and the window's every way to Library."""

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
from core.hianime import Episode  # noqa: E402
from core.store import SAVED, Progress, Show, ShowList, YourShow  # noqa: E402
import ui_fakes  # noqa: E402
from test_new_look import new_look  # noqa: E402
from test_step4 import pump, win  # noqa: E402,F401
from ui.context import DEFAULTS  # noqa: E402
from ui.library_page import LibraryPage  # noqa: E402
from ui.library_view import (EMPTY_ALL, EMPTY_FILTERED, EMPTY_LIST, EMPTY_SAVED, NO_TAGS, Filters,  # noqa: E402
                             LibraryState, QuickLibraryPage, card_line, filter_options, library_view)

SHOWS = ui_fakes.SHOWS
STARFALL = ui_fakes.slug(SHOWS[0][0], 0)       # episode 4 started
TEA = ui_fakes.slug(SHOWS[4][0], 4)            # episode 7 watched, saved
TIDE = ui_fakes.slug(SHOWS[9][0], 9)           # episode 12 watched
CRANE = ui_fakes.slug(SHOWS[10][0], 10)        # saved


# -- pure ----------------------------------------------------------------------------------------------

def owned(title: str, anilist_id: int | None = None, added: float = 0.0, watched_at: float | None = None,
          watched: int = 0, rating: int | None = None, mature: bool = False, allowed: bool = False,
          last: tuple[str, bool] | None = None, rewatch: str | None = None, tags: tuple[str, ...] = ()) -> YourShow:
    """One of your shows; `last`: the episode you touched last, and whether you finished it."""
    show = Show(title.lower().replace(" ", "-"), title, None, anilist_id, None, False, False, None)
    if last is None and watched:
        last = (str(watched), True)
    at = watched_at or 0.0
    progress = Progress(show.anime_id, last[0], 600, 1400, last[1], "gui", at) if last else None
    return YourShow(show, progress, rewatch, None, mature, allowed, added, watched_at, watched, rating, tags)


def episodes(n: int) -> tuple[Episode, ...]:
    return tuple(Episode(str(i), f"ep-{i}", None) for i in range(1, n + 1))


def media(anilist_id: int, genres=(), year: int | None = None, fmt: str | None = None, status: str | None = None,
          episodes: int | None = None, next_episode: int | None = None) -> Media:
    return Media(anilist_id, None, None, f"Show {anilist_id}", None, (), f"https://img/{anilist_id}.jpg", "#334455",
                 None, "", episodes, status, fmt, tuple(genres), None, None, year, next_episode)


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


def test_chips_are_all_saved_your_lists_in_their_order_a_locked_one_marked_then_plus():
    view = library_view(state())
    assert [(c.key, c.label, c.kind, c.locked) for c in view.chips] == [
        ("all", "All", "all", False), ("list:0", "Saved", "list", False), ("list:7", "▶️  Watching", "list", False),
        ("list:8", "Secret", "list", True), ("list:9", "Plan to watch", "list", False),
        ("new", "New list", "new", False)]
    assert view.chip == "all"
    assert library_view(state(list_id=7)).chip == "list:7"
    assert library_view(state(lists=LISTS[:1])).chips[-1].kind == "new"         # with no lists of yours too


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
def test_each_detail_filter_and_a_show_without_details_isnt_hidden_by_it(facet, value, shown):
    view = library_view(state(filters=Filters().toggled(facet, value), sort="title"))
    assert titles(view) == shown
    assert view.count == f"{len(shown)} shows · 1 filter on"
    assert view.panel.note == "1 show has no details to filter by. It stays in."


def test_filters_match_any_value_in_a_facet_and_every_facet():
    either = Filters().toggled("genre", "Comedy").toggled("genre", "Drama")
    assert titles(library_view(state(filters=either, sort="title"))) == ["Alpha", "Bravo", "delta"]
    both = either.toggled("format", "TV")
    assert titles(library_view(state(filters=both, sort="title"))) == ["Alpha", "delta"]
    assert library_view(state(filters=both)).count == "2 shows · 3 filters on"
    assert both.count == 3 and both.toggled("genre", "Drama").toggled("genre", "Comedy").count == 1


def test_a_detail_missing_from_kept_details_isnt_a_reason_to_hide_it_either():
    kept = {**KEPT, 3: media(3, ("Action",), None, "TV", "RELEASING")}          # no year on AniList yet
    view = library_view(state(kept=kept, filters=Filters().toggled("year", 2024), sort="title"))
    assert titles(view) == ["Alpha", "Charlie", "delta"]
    assert view.panel.note == "2 shows have no details to filter by. They stay in."


def test_the_note_says_nothing_without_a_detail_filter_or_when_all_could_be_checked():
    assert library_view(state()).count == "4 shows" and library_view(state()).panel.note == ""
    in_list = library_view(state(list_id=7, filters=Filters().toggled("genre", "Action")))
    assert in_list.count == "2 shows · 1 filter on" and in_list.panel.note == ""
    tagged = library_view(state(shows=(owned("Tagged", tags=("cozy",)), DELTA), filters=Filters().toggled_tag("cozy")))
    assert tagged.panel.note == ""                                              # a tag is known for every show


def test_your_tags_apply_to_every_show_whatever_the_case_any_tag_ticked():
    shows = (owned("Alpha", 1, tags=("Cozy", "rewatch")), owned("Bravo", 2, tags=("with friends",)),
             owned("delta", tags=("cozy",)), owned("Echo", None))
    cozy = Filters().toggled_tag("cozy")
    assert titles(library_view(state(shows=shows, filters=cozy, sort="title"))) == ["Alpha", "delta"]
    either = cozy.toggled_tag("With Friends")
    assert titles(library_view(state(shows=shows, filters=either, sort="title"))) == ["Alpha", "Bravo", "delta"]
    assert either.count == 2 and either.toggled_tag("COZY").count == 1
    nothing = library_view(state(shows=shows, filters=Filters().toggled_tag("horror")))
    assert titles(nothing) == [] and nothing.empty == EMPTY_FILTERED and nothing.clear    # Echo has no details: still out


def test_downloaded_on_this_mac_keeps_only_shows_with_an_episode_saved():
    view = library_view(state(downloaded=frozenset({"bravo", "delta"}), filters=Filters(downloaded=True), sort="title"))
    assert titles(view) == ["Bravo", "delta"] and view.count == "2 shows · 1 filter on" and view.panel.downloaded
    both = Filters(downloaded=True).toggled("genre", "Action")
    assert titles(library_view(state(downloaded=frozenset({"bravo", "delta"}), filters=both))) == ["delta"]


def test_filter_options_are_what_your_shows_details_and_tags_say():
    assert filter_options(list(KEPT.values()), [("cozy", "Rewatch"), ("Cozy",), ("with friends",), ()]) == {
        "genre": ("Action", "Comedy", "Drama"), "year": (2026, 2024, 2020), "format": ("MOVIE", "TV"),
        "status": ("RELEASING", "FINISHED"), "tag": ("cozy", "Rewatch", "with friends")}      # most used first


def test_the_panel_ticks_what_is_on_and_leaves_out_tags_only_on_hidden_shows():
    shows = (owned("Alpha", 1, tags=("cozy",)), owned("delta", tags=("late night",)))
    panel = library_view(state(shows=shows, hidden=frozenset({"delta"}),
                               filters=Filters().toggled("genre", "Drama").toggled_tag("Cozy"))).panel
    assert [(o.label, o.on) for o in panel.options["genre"]] == [("Action", False), ("Drama", True)]
    assert [(o.label, o.on) for o in panel.options["tag"]] == [("cozy", True)]
    assert [o.label for o in panel.options["format"]] == ["TV"] and not panel.downloaded


def test_a_genre_chip_reads_as_the_design_writes_it_and_still_filters_by_anilists_genre():
    kept = {**KEPT, 2: media(2, ("Comedy", "Slice of Life"), 2020, "MOVIE", "FINISHED", 1)}
    panel = library_view(state(kept=kept)).panel
    assert [(o.value, o.label) for o in panel.options["genre"]] == [
        ("Action", "Action"), ("Comedy", "Comedy"), ("Drama", "Drama"), ("Slice of Life", "Slice of life")]
    assert sorted(titles(library_view(state(kept=kept, filters=Filters().toggled("genre", "Slice of Life"))))) == [
        "Bravo", "delta"]                                                            # (delta has no details: stays in)


@pytest.mark.parametrize("show, kept, saved, line", [
    (owned("A"), None, (), "Not started"),
    (owned("A", last=("4", False)), None, (), "Episode 4 next"),                     # Play resumes it
    (owned("A", last=("4", False)), None, episodes(12), "Episode 4 next"),
    (owned("A", last=("3", True)), None, episodes(12), "Episode 4 next"),            # the one after
    (owned("A", last=("12", True)), None, episodes(12), "Completed"),                # nothing left
    (owned("A", last=("12", True)), media(1, status="FINISHED", episodes=12), (), "Completed"),
    (owned("A", last=("8", True)), media(1, status="RELEASING"), episodes(8), "Caught up"),   # more to come
    (owned("A", last=("8", True)), media(1, status="FINISHED", episodes=12), episodes(8), "Episode 9 next"),
    (owned("A", last=("3", True)), media(1, episodes=12), (), "Episode 4 next"),     # no list on disk: AniList's count
    (owned("A", last=("3", True)), None, (), "Episode 3 watched"),                  # nothing to say what's after
    (owned("A", last=("9", True)), media(1, status="RELEASING", episodes=12, next_episode=10), (), "Caught up"),
    (owned("A", last=("7", True)), media(1, status="RELEASING", episodes=12, next_episode=10), (), "Episode 8 next"),
    (owned("A", last=("9", True)), media(1, status="RELEASING", next_episode=10), (), "Caught up"),   # 9 out so far
    (owned("A", last=("7", True)), media(1, status="RELEASING", next_episode=10), (), "Episode 8 next"),
    (owned("A", last=("12.5", True)), media(1, status="FINISHED", episodes=24), (), "Episode 13 next"),   # a recap
    (owned("A", last=("23.5", True)), media(1, status="FINISHED", episodes=24), (), "Episode 24 next"),
    (owned("A", last=("24.5", True)), media(1, status="FINISHED", episodes=24), (), "Completed"),
    (owned("A", last=("9.5", True)), media(1, status="RELEASING", episodes=12, next_episode=10), (), "Caught up"),
    (owned("A", last=("SP", True)), media(1, status="FINISHED", episodes=12), (), "Completed"),    # not a number
    (owned("A", last=("3", True), rewatch="2"), None, episodes(12), "Episode 2 next"),   # rewatching
])
def test_a_card_names_the_episode_play_starts(show, kept, saved, line):
    assert card_line(show, kept, saved) == line


def test_cards_show_the_next_episode_and_progress_against_anilists_total_else_the_saved_list():
    view = library_view(state(aired={"charlie": 20}, saved={"alpha": episodes(12), "charlie": episodes(20)}))
    cards = {c.title: c for c in view.cards}
    assert (cards["Alpha"].subtitle, cards["Alpha"].progress) == ("Episode 4 next", 0.25)
    assert (cards["Charlie"].subtitle, cards["Charlie"].progress) == ("Episode 2 next", 0.05)
    assert (cards["Bravo"].subtitle, cards["Bravo"].progress) == ("Not started", 0.0)
    assert (cards["delta"].subtitle, cards["delta"].progress) == ("Not started", None)       # no total known: no bar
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
    ctx.store.set_rating(STARFALL, 6)
    yield ctx
    ctx.runner.wait(2000)
    ctx.images.runner.wait(2000)
    ctx.shutdown()


def test_library_and_search_agree_on_whats_yours_with_what_library_sorts_and_filters_by(ctx):
    store = ctx.store
    store.set_rating(CRANE, 8)
    store.set_tags(TEA, ["Cozy", "rewatch"])
    lid = store.create_list("Plan to watch")
    store.add_to_list(lid, STARFALL)
    lantern = ui_fakes.slug(SHOWS[1][0], 1)
    store.upsert_show(lantern, SHOWS[1][0])
    secret = store.create_list("Secret")
    store.add_to_list(secret, lantern)
    store.set_list_locked(secret, True)
    for ep in ("1", "2", "3"):
        store.mark_watched(TEA, ep)
    searched = {s.show.anime_id for s in store.your_shows()}
    assert searched == {STARFALL, TEA, TIDE, CRANE}                   # Tidecaller: watched, nothing else
    yours = {o.show.anime_id: o for o in store.your_shows(locked=True)}
    assert set(yours) == searched | {lantern}                         # only in a locked list: Library's own
    assert (yours[TEA].watched, yours[TIDE].watched, yours[STARFALL].watched, yours[CRANE].watched) == (4, 1, 0, 0)
    assert yours[CRANE].rating == 8 and yours[STARFALL].rating == 6 and yours[TEA].rating is None
    assert yours[TEA].tags == ("Cozy", "rewatch") and yours[CRANE].tags == ()
    assert yours[STARFALL].watched_at is not None and yours[CRANE].watched_at is None
    assert yours[CRANE].added >= store.get_show(CRANE).library_added_at        # saved, then rated: the latest
    first_watch = store.get_progress(TIDE, "12").updated_at
    assert yours[TIDE].added == yours[TIDE].watched_at == first_watch      # only watched: since you watched it
    members = store.list_members()
    assert set(members[SAVED]) == {TEA, CRANE} and list(members[lid]) == [STARFALL]


def test_a_shows_first_list_is_the_first_open_one_in_your_order_never_a_locked_one(ctx):
    store = ctx.store
    secret, watching, later = (store.create_list(n) for n in ("Late night", "Watching", "Plan to watch"))
    for lid in (later, watching, secret):
        store.add_to_list(lid, TEA)
    store.add_to_list(secret, CRANE)
    store.set_list_locked(secret, True)
    first = {s.show.anime_id: s.first_list for s in store.your_shows(locked=True)}
    assert first[TEA] == "Watching" and first[CRANE] is None and first[TIDE] is None
    store.move_list(later, 0)
    assert {s.show.anime_id: s.first_list for s in store.your_shows()}[TEA] == "Plan to watch"
    store.set_list_locked(secret, False)
    store.move_list(secret, 0)
    assert {s.show.anime_id: s.first_list for s in store.your_shows()}[CRANE] == "Late night"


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
    """What QML draws: the chips' labels ("+" for the new list chip), or the cards' titles, lines and
    progress."""
    root = page.rootObject()
    if kind == "chips":
        flow = root.findChild(QQuickItem, "chips")
        return ["+" if c.property("kind") == "new" else
                next(i.property("text") for i in items(c) if i.metaObject().className() == "QQuickText")
                for c in flow.childItems() if c.property("key")]
    grid = root.findChild(QQuickItem, "grid")
    return sorted((i.property("title"), i.property("subtitle"), round(i.property("progress"), 3)) for i in items(grid)
                  if i.metaObject().className().startswith("PosterCard") and i.isVisible())


def panel_texts(page, name: str) -> list[tuple[str, bool]]:
    """A row of the Filter panel as drawn: each chip's text and whether it's ticked."""
    row = page.rootObject().findChild(QQuickItem, name)
    return [(c.property("text"), c.property("on")) for c in row.childItems() if c.property("text") is not None]


def test_the_page_draws_the_chips_cards_and_count(ctx, page):
    lid = ctx.store.create_list("Plan to watch")
    ctx.store.add_to_list(lid, STARFALL)
    ctx.catalog.keep_media(media(509, episodes=12))
    ctx.store.set_anilist_match(TIDE, 509, 1.0)
    page.refresh()
    assert page.errors() == []
    assert pump(lambda: on_screen(page, "chips") == ["All", "Saved", "Plan to watch", "+"])
    assert page.model.get("count") == "4 shows"
    assert pump(lambda: on_screen(page, "cards") == [
        ("Paper Crane Requiem", "Not started", -1), ("Starfall Academy", "Episode 4 next", -1),
        ("Tea House on Cloud Street", "Episode 7 watched", -1), ("Tidecaller", "Completed", 0.083)])
    assert page.rootObject().findChild(QObject, "count").property("text") == "4 shows"


def test_all_lists_shows_youve_only_watched_as_3_0_search_does(ctx, page):
    search = {s.show.anime_id for s in ctx.store.your_shows()}
    assert {c.item.anime_id for c in page.cards.items} == search
    assert "Tidecaller" in shown(page)                     # watched, nothing else


def test_a_card_names_the_episode_play_starts_from_the_saved_episode_list(ctx, page):
    ctx.store.save_episodes(TEA, [(str(n), f"tea-{n}", None) for n in range(1, 13)])
    page.refresh()
    line = {c.title: c.subtitle for c in page.cards.items}
    assert line["Tea House on Cloud Street"] == "Episode 8 next"


def test_choosing_a_chip_asks_the_window_and_the_window_opens_it(ctx, page):
    asked = []
    page.openList.connect(asked.append)
    page.model.choose("list:0")
    page.model.choose("all")                              # (already on show: nothing to ask)
    assert asked == [SAVED]
    page.show_list(SAVED)
    assert page.model.get("chip") == "list:0" and shown(page) == ["Tea House on Cloud Street", "Paper Crane Requiem"]
    page.show_overview()
    assert page.model.get("chip") == "all" and len(shown(page)) == 4


def test_the_plus_chip_asks_for_a_new_list_and_has_no_menu(ctx, page):
    asked, menus, opened = [], [], []
    page.newList.connect(lambda: asked.append(1))
    page.listMenu.connect(lambda list_id, _pos: menus.append(list_id))
    page.openList.connect(opened.append)
    page.model.choose("new")
    page.model.chipMenu("new")
    assert asked == [1] and menus == [] and opened == [] and page.model.get("chip") == "all"


def test_sort_is_remembered_and_starts_on_recently_watched(ctx, page):
    assert DEFAULTS["library_sort"] == "watched" and page.model.get("sortLabel") == "Recently watched"
    assert shown(page) == ["Tidecaller", "Tea House on Cloud Street", "Starfall Academy", "Paper Crane Requiem"]
    page.model.sortMenu(0, 0)
    menu = page.model.last_menu
    assert [(a.text(), a.isChecked()) for a in menu.actions()] == [
        ("Recently watched", True), ("Recently added", False), ("Rating", False), ("Title", False)]
    menu.actions()[3].trigger()
    assert ctx.pref("library_sort") == "title" and page.model.get("sortLabel") == "Title"
    assert shown(page) == ["Paper Crane Requiem", "Starfall Academy", "Tea House on Cloud Street", "Tidecaller"]
    again = QuickLibraryPage(ctx)                         # (a new page, as after a relaunch)
    again.refresh()
    assert again.model.get("sortLabel") == "Title"
    again.deleteLater()


def test_the_filter_panel_ticks_genres_years_tags_and_downloads_and_clears_them(ctx, page):
    ctx.catalog.keep_media(media(500, ("Action",), 2026, "TV", "RELEASING", 24))
    ctx.catalog.keep_media(media(504, ("Slice of Life",), 2025, "TV", "FINISHED", 12))
    ctx.store.set_anilist_match(STARFALL, 500, 1.0)
    ctx.store.set_anilist_match(TEA, 504, 1.0)
    ctx.store.set_tags(TEA, ["cozy"])
    ctx.store.set_tags(CRANE, ["Cozy", "rewatch"])
    page.refresh()
    model = page.model
    assert not model.get("panelOpen")
    model.toggleFilter()
    panel = page.rootObject().findChild(QQuickItem, "filterPanel")
    assert pump(lambda: panel.isVisible())
    assert panel_texts(page, "genres") == [("Action", False), ("Slice of life", False)]          # as the design
    assert panel_texts(page, "tags") == [("Cozy", False), ("rewatch", False)]
    assert [p["label"] for p in model.get("pickers")] == ["Any year", "Any", "Any"]
    model.toggleOption("genre", 0)                                                # Action
    assert pump(lambda: panel_texts(page, "genres")[0] == ("Action", True))
    assert model.get("filterLabel") == "Filter · 1" and model.get("filtering")
    assert sorted(shown(page)) == ["Paper Crane Requiem", "Starfall Academy", "Tidecaller"]   # no details: stay in
    assert model.get("count") == "3 shows · 1 filter on"
    assert model.get("note") == "2 shows have no details to filter by. They stay in."
    assert page.rootObject().findChild(QQuickItem, "note").property("text") == model.get("note")
    model.pickerMenu("status", 0, 0)
    assert [(a.text(), a.isChecked()) for a in model.last_menu.actions()] == [("Airing", False), ("Finished", False)]
    model.last_menu.actions()[1].trigger()                                        # Finished: Starfall is airing
    assert sorted(shown(page)) == ["Paper Crane Requiem", "Tidecaller"] and model.get("pickers")[2]["label"] == "Finished"
    model.clearFilters()
    model.toggleOption("tag", 0)                                                  # your tags: any show of yours
    assert sorted(shown(page)) == ["Paper Crane Requiem", "Tea House on Cloud Street"]
    assert model.get("note") == ""
    model.setDownloaded(True)
    assert shown(page) == [] and model.get("empty") == EMPTY_FILTERED and model.get("filterLabel") == "Filter · 2"
    ctx.store.add_download(TEA, "1", str(Path(__file__)), None, None, 1)          # (a file that's there)
    page.refresh()
    assert shown(page) == ["Tea House on Cloud Street"] and model.get("downloaded")
    model.clearFilters()
    assert model.get("filterLabel") == "Filter" and len(shown(page)) == 4 and model.get("panelOpen")
    model.closeFilter()
    assert pump(lambda: not panel.isVisible())


def test_the_panel_says_how_to_tag_when_you_have_no_tags(ctx, page):
    assert page.model.get("tags") == [] and page.model.property("noTags") == NO_TAGS == "Tag shows on their page, under Yours."


def test_a_download_only_in_the_database_with_its_file_gone_isnt_downloaded(ctx, page):
    ctx.store.add_download(TEA, "1", "/nowhere/tea-1.mp4", None, None, 1)
    page.refresh()
    page.model.setDownloaded(True)
    assert shown(page) == []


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
    assert [(c.label, c.locked) for c in page.chips.items][-2:] == [("Secret", True), ("New list", False)]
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
    lantern = ui_fakes.slug(SHOWS[1][0], 1)
    win.ctx.store.upsert_show(lantern, SHOWS[1][0])
    win.ctx.store.set_rating(lantern, 8)                        # rated elsewhere: now in your Library
    assert len(shown(page)) == before
    win.open_tab("library")
    assert len(shown(page)) == before + 1 and "The Lantern Keeper" in shown(page)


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
    assert [c.label for c in win.quick_library.chips.items] == ["All", "Saved", "New list"]


def test_the_plus_chip_opens_todays_new_list_window_then_the_new_list(win, monkeypatch):
    from ui import library
    asked = []

    def get_text(_parent, title, label):
        asked.append((title, label))
        return "🍿 Movie night", True
    monkeypatch.setattr(library.QInputDialog, "getText", get_text)
    new_look(win)
    win.open_tab("library")
    page = win.quick_library
    page.model.choose("new")
    assert asked == [("New list", "Name your list (start with an emoji if you like):")]
    made = next(sl for sl in win.ctx.store.lists() if sl.name == "Movie night")
    assert made.emoji == "🍿" and page.model.get("chip") == f"list:{made.list_id}"
    assert [c.label for c in page.chips.items][-2:] == ["🍿  Movie night", "New list"]


def test_esc_closes_the_filter_panel(win):
    new_look(win)
    win.open_tab("library")
    model = win.quick_library.model
    model.toggleFilter()
    assert model.get("panelOpen")
    win._escape()
    assert not model.get("panelOpen") and win.stack.currentWidget() is win.quick_library


def test_a_download_changing_updates_library_while_downloaded_is_ticked(win, tmp_path):
    new_look(win)
    win.open_tab("library")
    page = win.quick_library
    page.model.setDownloaded(True)
    assert shown(page) == []
    video = tmp_path / "tea-1.mp4"
    video.write_bytes(b"\0")
    win.ctx.store.add_download(TEA, "1", str(video), None, None, 1)
    win.ctx.downloads.changed.emit()
    assert shown(page) == ["Tea House on Cloud Street"]


def test_download_progress_doesnt_redo_library_only_a_finished_or_removed_one_does(win, tmp_path, monkeypatch):
    new_look(win)
    win.open_tab("library")
    page = win.quick_library
    page.model.setDownloaded(True)
    reads = []
    your_shows = win.ctx.store.your_shows
    monkeypatch.setattr(win.ctx.store, "your_shows", lambda *a, **k: reads.append(1) or your_shows(*a, **k))
    for _tick in range(4):                                         # a download making progress
        win.ctx.downloads.changed.emit()
    assert reads == []
    video = tmp_path / "tea-1.mp4"
    video.write_bytes(b"\0")
    win.ctx.store.add_download(TEA, "1", str(video), None, None, 1)
    win.ctx.downloads.changed.emit()                               # it finished
    assert len(reads) == 1 and shown(page) == ["Tea House on Cloud Street"]
    win.ctx.downloads.changed.emit()
    assert len(reads) == 1
    video.unlink()                                                 # its file went
    win.ctx.downloads.changed.emit()
    assert len(reads) == 2 and shown(page) == []


def test_turning_new_look_on_or_off_keeps_the_list_youre_on(win):
    lid = win.ctx.store.create_list("Plan to watch")
    win.open_library(lid)
    assert isinstance(win.stack.currentWidget(), LibraryPage)
    new_look(win)
    assert win.stack.currentWidget() is win.quick_library and win.quick_library.list_id == lid
    new_look(win, False)
    assert win.stack.currentWidget() is win.library and win.library.list_id == lid


def test_new_look_off_keeps_todays_library_and_never_makes_the_3_0_one(win):
    new_look(win, False)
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
