"""AniGUI 3.0's Search in Qt Quick (ui/search_view.py, design/3.0/screens/Search), behind New look:
your shows as you type, from the store and never the network; AniList's after a pause, with
placeholders meanwhile; the arrow keys over both; and the window's every way to Search."""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QObject, Qt  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.anilist import Media  # noqa: E402
from core.hianime import UNREACHABLE_MESSAGE, Episode, SearchResult  # noqa: E402
from core.store import Progress, Show, YourShow  # noqa: E402
import ui_fakes  # noqa: E402
from test_miruro_search import FakeMiruro, hianime_down  # noqa: E402
from test_new_look import front, new_look  # noqa: E402
from test_step4 import pump, win  # noqa: E402,F401
from ui import search_view  # noqa: E402
from ui.search_view import (Failed, Found, Idle, QuickSearchPage, Waiting, answered, match,  # noqa: E402
                            mine_index, search_view as view_of, state_line, step, typed)

SHOWS = ui_fakes.SHOWS
TEA = ui_fakes.slug(SHOWS[4][0], 4)            # episode 7 watched, saved
TIDE = ui_fakes.slug(SHOWS[9][0], 9)           # episode 12 watched


def your(title: str, anilist_id: int | None = None, last: tuple[str, bool] | None = None, rewatch: str | None = None,
         first_list: str | None = None, saved: bool = False, mature: bool = False) -> YourShow:
    show = Show(title.lower().replace(" ", "-"), title, None, anilist_id, None, False, saved, None)
    progress = Progress(show.anime_id, last[0], 600, 1400, last[1], "gui", 0) if last else None
    return YourShow(show, progress, rewatch, first_list, mature, False, 0.0, None, 0, None, ())


def media(anilist_id: int, english: str | None, romaji: str | None = None, native: str | None = None,
          episodes: int | None = None) -> Media:
    return Media(anilist_id, None, romaji, english, native, (), None, "#334455", None, "", episodes, None, "TV", (),
                 None, None, 2023)


# -- pure: where you are, matching, AniList's answer, the arrow keys -------------------------------------

@pytest.mark.parametrize("show, episodes, line", [
    (your("A", last=("6", False)), 12, "Watching · Episode 6"),
    (your("A", last=("6", True), rewatch="7"), 12, "Rewatching · Episode 7"),
    (your("A", last=("12", True)), 12, "Completed"),
    (your("A", last=("6", True)), 12, "Watching · Episode 6"),              # more to come
    (your("A", last=("12", True)), None, "Watching · Episode 12"),          # how many there are isn't known
    (your("A", first_list="Plan to watch", saved=True), None, "Plan to watch"),
    (your("A", saved=True), None, "Saved"),
    (your("A"), None, "In your library"),                                  # rated, tagged or queued
])
def test_each_card_says_where_you_are_with_the_show(show, episodes, line):
    assert state_line(show, episodes) == line


def episodes(*numbers: str) -> list[Episode]:
    return [Episode(n, f"ep-{n}", None) for n in numbers]


TWENTY_FIVE = episodes(*map(str, range(1, 26)))


@pytest.mark.parametrize("show, count, saved, line", [
    (your("A", last=("12", True)), 25, TWENTY_FIVE, "Up next · Episode 13"),
    (your("A", last=("12", True)), None, TWENTY_FIVE, "Up next · Episode 13"),        # AniList's count not kept
    (your("A", last=("12", True)), None, episodes("12", "12.5", "13"), "Up next · Episode 12.5"),   # a special
    (your("A", last=("12", False)), 25, TWENTY_FIVE, "Watching · Episode 12"),       # unfinished: still on it
    (your("A", last=("12", True)), None, TWENTY_FIVE[:12], "Watching · Episode 12"), # none after it yet
    (your("A", last=("25", True)), 25, TWENTY_FIVE, "Completed"),
    (your("A", last=("12", True), rewatch="3"), 25, TWENTY_FIVE, "Rewatching · Episode 3"),
])
def test_a_finished_episode_with_more_after_it_names_the_next_one(show, count, saved, line):
    assert state_line(show, count, saved) == line


def test_up_next_picks_the_episode_continue_watching_would():
    from core.catalog import Catalog
    from core.store import ContinueItem
    for show in (your("A", last=("12", True)), your("A", last=("99", True))):    # 99: not in the list
        nxt = Catalog.next_episode(ContinueItem(show.show, show.last), TWENTY_FIVE)
        assert state_line(show, None, TWENTY_FIVE) == f"Up next · Episode {nxt.number}"


def test_your_shows_match_any_of_their_titles_whatever_the_case_and_accents():
    index = mine_index([your("Pokémon Horizons", 1), your("Frieren: Beyond Journey's End", 2)],
                       {2: media(2, "Frieren: Beyond Journey's End", "Sousou no Frieren", "葬送のフリーレン")}, False)
    titles = lambda query: [m.show.title for m in match(index, query)]       # noqa: E731
    assert titles("POKEMON") == titles("pokémon") == ["Pokémon Horizons"]
    assert titles("sousou") == titles("journeys end") == titles("journey’s") == titles("フリーレン") \
        == ["Frieren: Beyond Journey's End"]
    assert titles("frieren pokemon") == []                                   # every word, in one show
    assert titles("") == titles("  ") == []


def test_a_title_that_starts_with_it_comes_first_then_words_that_start_with_it():
    index = mine_index([your("The Rose Garden"), your("Primrose Path"), your("Rose of Versailles"),
                        your("Roseanne Days"), your("Ambrose")], {}, False)
    assert [m.show.title for m in match(index, "rose")] == ["Rose of Versailles", "Roseanne Days", "The Rose Garden",
                                                            "Primrose Path", "Ambrose"]
    many = mine_index([your(f"Show {n}") for n in range(10)], {}, False)
    assert [m.show.title for m in match(many, "show")] == [f"Show {n}" for n in range(6)]   # newest first, six


def test_your_18_plus_shows_stay_with_their_pictures_blurred_while_hiding():
    shows = [your("Night Club", mature=True), your("Day Club")]
    assert [(m.mature, m.blur) for m in mine_index(shows, {}, True)] == [(True, True), (False, False)]
    assert [(m.mature, m.blur) for m in mine_index(shows, {}, False)] == [(True, False), (False, False)]


def found_titles(query: str, shows: list[YourShow], results: list[Media | SearchResult]) -> list[str]:
    """AniList's section for `results`, beside your `shows` that match `query`."""
    index = mine_index(shows, {}, False)
    view = view_of(query, match(index, query), Found(query, tuple(results)), False, lambda _r: False)
    return [c.title for c in view.found]


FRIEREN = media(2, "Frieren: Beyond Journey's End", "Sousou no Frieren", "葬送のフリーレン")
SEQUEL = media(3, "Frieren: Beyond Journey's End Season 2", "Sousou no Frieren 2nd Season", "葬送のフリーレン 第2期")


def test_a_show_not_linked_to_anilist_isnt_listed_twice_when_a_whole_title_matches():
    shows = [your("FRIEREN - Beyond Journey’s End")]                      # case and punctuation aside
    assert found_titles("frieren", shows, [FRIEREN]) == []


def test_a_sequels_longer_title_never_folds_into_its_first_season():
    shows = [your("Frieren: Beyond Journey's End")]
    assert found_titles("frieren", shows, [FRIEREN, SEQUEL]) == [SEQUEL.display_title]
    shows = [your("Sousou no Frieren 2nd Season")]                         # nor the other way round
    assert found_titles("frieren", shows, [FRIEREN, SEQUEL]) == [FRIEREN.display_title]


@pytest.mark.parametrize("title", ["Sousou no Frieren", "葬送のフリーレン", "Frieren: Beyond Journey's End"])
def test_any_of_anilists_titles_japanese_or_english_counts(title):
    assert found_titles(title.split()[-1] if " " in title else title, [your(title)], [FRIEREN]) == []


def test_titles_only_count_for_a_show_not_linked_yet():
    remake = media(100, "Hunter x Hunter")
    assert found_titles("hunter", [your("Hunter x Hunter", anilist_id=99)], [remake]) == ["Hunter x Hunter"]
    assert found_titles("hunter", [your("Hunter x Hunter")], [remake]) == []


def test_hianime_and_miruro_results_match_a_whole_title_too():
    shows = [your("Sousou no Frieren")]
    results = [SearchResult(1, "anilist:2", "Sousou no Frieren", None),
               SearchResult(2, "frieren-2nd-season-1", "Sousou no Frieren 2nd Season", None)]
    assert found_titles("frieren", shows, results) == ["Sousou no Frieren 2nd Season"]


def test_some_results_hidden_by_the_18_plus_setting_are_counted():
    night, day = media(7, "Night Club"), media(8, "Day Club")
    def view(results, hide):
        return view_of("club", (), Found("club", tuple(results)), hide, lambda r: r is night)
    assert (view([night, day], True).hidden, view([night, day], True).message) == (1, "")
    assert view([night, day], False).hidden == 0
    every = view([night], True)
    assert every.hidden == 1 and every.message == "Every result for “club” is 18+, and your setting hides those."
    assert search_view.hidden_note(1) == "1 result hidden by your 18+ setting"
    assert search_view.hidden_note(3) == "3 results hidden by your 18+ setting"
    assert search_view.hidden_note(0) == ""


def test_anilist_is_asked_from_two_letters_after_a_pause_or_at_once_on_return():
    assert typed(Idle(), "f", False) == (Idle(), "no")
    assert typed(Idle(), "fr", False) == (Waiting("fr"), "later")
    assert typed(Waiting("fr"), "fr ", False) == (Waiting("fr"), "no")      # a space isn't a new search
    assert typed(Waiting("fr"), "fri", True) == (Waiting("fri"), "now")
    found = Found("fri", ())
    assert typed(found, "fri", True) == (found, "no")                       # Return on what's shown: nothing new
    assert typed(Failed("fri", "down"), "fri", True) == (Waiting("fri"), "now")   # Return tries again
    assert typed(found, "f", False) == (Idle(), "no")


def test_only_the_reply_to_the_search_waited_for_counts():
    late = Found("fri", (media(1, "Fri"),))
    assert answered(Waiting("frieren"), late) == Waiting("frieren")
    assert answered(Idle(), late) == Idle()
    assert answered(Waiting("fri"), late) == late
    assert answered(Waiting("fri"), Failed("fri", "down")) == Failed("fri", "down")


@pytest.mark.parametrize("at, key, mine, found, to", [
    (None, "down", 4, 10, 0),         # Down from the box: the first result
    (None, "up", 4, 10, None),
    (None, "down", 0, 0, None),
    (0, "right", 4, 10, 1), (3, "right", 4, 10, 4), (13, "right", 4, 10, 13), (0, "left", 4, 10, 0),
    (1, "down", 4, 10, 3),            # library row 2 has one card: there
    (3, "down", 4, 10, 4),            # the library's last row: down into AniList's, same place
    (2, "down", 3, 10, 3 + 6),        # third library column sits over AniList's seventh
    (1, "down", 3, 10, 3 + 3),
    (2, "down", 3, 2, 3 + 1),
    (4, "down", 4, 10, 12),           # AniList's next row
    (12, "down", 4, 10, 12),          # the last row: stays
    (5, "down", 4, 10, 13),           # (a short last row: its last card)
    (13, "up", 4, 10, 5),
    (4 + 6, "up", 4, 10, 3),          # up into the library's last row (one card)
    (3 + 4, "up", 3, 10, 1),
    (3 + 6, "up", 3, 10, 2),
    (3, "up", 4, 10, 0),
    (2, "up", 4, 10, None),           # the top row: back to typing
    (0, "up", 0, 10, None),
    (2, "down", 3, 0, 2),             # no AniList results: stays
])
def test_the_arrow_keys_go_through_both_sections(at, key, mine, found, to):
    assert step(at, key, mine, found) == to


# -- the page ------------------------------------------------------------------------------------------

@pytest.fixture
def ctx(tmp_path):
    c = ui_fakes.fake_context(tmp_path)
    c.catalog.miruro = FakeMiruro()
    for i in (0, 4, 9, 10):                            # linked to AniList, with its details on disk
        c.store.set_anilist_match(ui_fakes.slug(SHOWS[i][0], i), 500 + i, 1.0)
        c.catalog.keep_media(c.catalog.anilist.media(500 + i))
    yield c
    c.runner.wait(2000)
    c.shutdown()


@pytest.fixture
def page(ctx):
    p = QuickSearchPage(ctx)
    p.resize(1280, 744)
    p.show()
    yield p
    p.close()
    p.deleteLater()


def asked(ctx) -> list[str]:
    """What AniList and hianime were asked to search for, from now on."""
    queries: list[str] = []
    transport = ctx.catalog.anilist.transport

    def anilist(payload):
        body = json.loads(payload)
        if "search" in body["variables"]:
            queries.append(body["variables"]["search"])
        return transport(payload)
    hianime = ctx.catalog.hianime.search
    ctx.catalog.anilist.transport = anilist
    ctx.catalog.hianime.search = lambda q: (queries.append(q), hianime(q))[1]
    return queries


def mine(page) -> list[tuple[str, str]]:
    return [(c.title, c.subtitle) for c in page.mine.items]


def found(page) -> list[str]:
    return [c.title for c in page.found.items]


def arrived(page) -> bool:
    """AniList answered (or failed): its placeholders are gone."""
    return page.model.get("pending") == 0


def anilist_down(ctx) -> None:
    def down(_payload):
        raise OSError("AniList is down")
    ctx.catalog.anilist.transport = down


def test_your_shows_show_as_you_type_and_nobody_is_asked_before_the_pause(ctx, page):
    queries = asked(ctx)
    page.set_query("T")
    assert mine(page) == [("Tea House on Cloud Street", "Watching · Episode 7"), ("Tidecaller", "Watching · Episode 12"),
                          ("Starfall Academy", "Watching · Episode 4")]
    page.set_query("Ti")
    assert mine(page) == [("Tidecaller", "Watching · Episode 12")]
    assert page.model.get("pending") == search_view.SKELETONS           # AniList's places, held
    pump(timeout=search_view.DEBOUNCE_MS / 1000 / 2)
    assert queries == []                                                 # one letter, then before the pause
    assert pump(lambda: arrived(page))
    assert queries == ["Ti"]


def test_a_slow_reply_for_an_earlier_search_never_shows(ctx, page, monkeypatch):
    slow = threading.Event()
    calls = []

    def search(query):
        calls.append(query)
        if query == "fri":
            slow.wait(5)
            return [ctx.catalog.anilist.media(503)]          # (Neon Courier)
        return [ctx.catalog.anilist.media(501)]
    monkeypatch.setattr(ctx.catalog, "search", search)
    page.set_query("fri")
    assert pump(lambda: calls == ["fri"])                    # asked after the pause, and slow to answer
    page.set_query("frieren")
    assert pump(lambda: found(page) == ["The Lantern Keeper"])
    slow.set()
    pump(timeout=0.3)
    assert found(page) == ["The Lantern Keeper"] and calls == ["fri", "frieren"]


def test_a_show_already_in_your_library_isnt_listed_again(ctx, page):
    page.set_query("starfall", now=True)
    assert pump(lambda: arrived(page))
    assert mine(page) == [("Starfall Academy", "Watching · Episode 4")]
    assert found(page) == [] and page.model.get("message") == ""          # AniList's only answer: yours
    anilist_down(ctx)
    page.set_query("starfall ac", now=True)                              # hianime's, by its show id: yours too
    assert pump(lambda: arrived(page))
    assert page.model.get("foundTitle") == "From hianime" and found(page) == []
    hianime_down(ctx)
    page.set_query("starfall academy", now=True)                         # Miruro's "anilist:500": yours too
    assert pump(lambda: arrived(page))
    assert page.model.get("foundTitle") == "From Miruro" and found(page) == []


def test_with_anilist_down_hianimes_results_then_miruros(ctx, page):
    anilist_down(ctx)
    page.set_query("lantern", now=True)
    assert pump(lambda: arrived(page))
    assert found(page) == ["The Lantern Keeper"] and page.model.get("foundTitle") == "From hianime"
    hianime_down(ctx)
    page.set_query("neon", now=True)
    assert pump(lambda: arrived(page))
    assert found(page) == ["Neon Courier"] and page.model.get("foundTitle") == "From Miruro"


def test_nothing_reachable_says_so_and_offers_to_check_the_connection(ctx, page, monkeypatch):
    anilist_down(ctx)
    hianime_down(ctx)
    ctx.catalog.miruro.down = True
    opened = []
    page.setupRequested.connect(lambda: opened.append(True))
    page.set_query("lantern", now=True)
    assert pump(lambda: page.model.get("message"))
    assert page.model.get("message") == UNREACHABLE_MESSAGE and page.model.get("fix")
    assert found(page) == [] and page.model.get("pending") == 0
    page.model.fixConnection()
    assert opened == [True]

    def nonsense(_query):
        raise RuntimeError("AniList returned nonsense")
    monkeypatch.setattr(ctx.catalog, "search", nonsense)                 # a failure with no VPN advice
    page.set_query("lantern keeper", now=True)
    assert pump(lambda: arrived(page))
    assert page.model.get("message") == "Search failed: AniList returned nonsense" and not page.model.get("fix")


def test_hide_18_plus_hides_results_and_says_so_until_its_turned_off(ctx, page):
    page.set_query("pocket", now=True)
    assert pump(lambda: arrived(page))
    assert found(page) == []
    assert page.model.get("message") == "Every result for “pocket” is 18+, and your setting hides those."
    ctx.set_pref("hide_mature", False)
    page.apply_content_filter()
    assert found(page) == ["Pocket Dungeon Diaries"] and page.found.items[0].mature
    assert page.model.get("message") == ""


def hidden_line(page):
    return page.rootObject().findChild(QObject, "hiddenNote")


def test_some_results_hidden_by_18_plus_say_so_under_anilists_title_and_show_them_turns_it_off(ctx, page):
    page.set_query("et", now=True)                       # Moonlit Detective Club, and Pocket Dungeon Diaries (18+)
    assert pump(lambda: arrived(page))
    assert found(page) == ["Moonlit Detective Club"] and page.model.get("message") == ""
    assert page.model.get("hiddenNote") == "1 result hidden by your 18+ setting"
    assert hidden_line(page).property("visible")
    page.model.showHidden()
    assert ctx.pref("hide_mature") is False
    page.apply_content_filter()                          # (the window calls it when the setting changes)
    assert found(page) == ["Moonlit Detective Club", "Pocket Dungeon Diaries"]
    assert page.model.get("hiddenNote") == "" and not hidden_line(page).property("visible")


def test_a_finished_episode_with_more_saved_says_up_next(ctx, page):
    ctx.store.save_episodes(TIDE, [(str(n), f"tide-{n}", None) for n in range(1, 26)])
    page.refresh_local()
    page.set_query("tide")
    assert mine(page) == [("Tidecaller", "Up next · Episode 13")]


def test_a_show_of_yours_not_on_anilist_yet_isnt_listed_twice_by_its_title(ctx, page):
    lantern = ui_fakes.slug(SHOWS[1][0], 1)                  # saved, not linked to AniList
    ctx.store.upsert_show(lantern, SHOWS[1][0])
    ctx.store.set_in_library(lantern, True)
    page.refresh_local()
    page.set_query("lantern", now=True)
    assert pump(lambda: arrived(page))
    assert mine(page) == [("The Lantern Keeper", "Saved")] and found(page) == []


def test_your_18_plus_show_has_the_18_plus_badge_on_its_card(ctx, page):
    ctx.store.set_maturity(500, True, ("Nudity",))
    page.refresh_local()
    page.set_query("starfall")
    assert pump(lambda: badges(page) == ["18+"])
    ctx.store.set_maturity(500, False, ())
    page.refresh_local()
    assert pump(lambda: badges(page) == [])


def badges(page) -> list[str]:
    """The 18+ badges showing on the library cards (a Repeater's cards are items, not QObject children)."""
    def items(item):
        for child in item.childItems():
            yield child
            yield from items(child)
    section = page.rootObject().findChild(QQuickItem, "mine")
    return [i.property("text") for i in items(section)
            if i.metaObject().className().startswith("Pill") and i.property("text") == "18+" and i.isVisible()]


def test_your_own_18_plus_show_stays_listed_with_its_picture_blurred(ctx, page):
    ctx.store.set_maturity(500, True, ("Nudity",))
    page.refresh_local()
    page.set_query("starfall")
    card = page.mine.items[0]
    assert card.title == "Starfall Academy" and card.mature and card.blur
    assert page.mine.role(card, "picture").endswith("-blur")


def test_nothing_found_says_what_to_try(ctx, page):
    page.set_query("zzqx", now=True)
    assert pump(lambda: arrived(page))
    assert page.model.get("message") == "No results for “zzqx”. Try the Japanese title or fewer words."


def test_an_empty_box_shows_a_hint_and_no_sections(ctx, page):
    page.set_query("tide")
    page.set_query("")
    assert mine(page) == [] and found(page) == [] and page.model.get("pending") == 0
    assert page.model.get("hint") == search_view.HINT


def test_cards_open_what_they_show(ctx, page):
    opened = []
    page.openItem.connect(opened.append)
    page.set_query("tide", now=True)
    page.model.open(f"show:{TIDE}")
    assert isinstance(opened[0], Show) and opened[0].anime_id == TIDE
    page.set_query("lantern", now=True)
    assert pump(lambda: found(page))
    page.model.open("anilist:501")
    assert isinstance(opened[1], Media) and opened[1].anilist_id == 501


def test_return_opens_the_card_the_arrows_are_on_and_typing_lets_go_of_it(ctx, page):
    opened = []
    page.openItem.connect(opened.append)
    page.set_query("a", now=True)                       # four of yours: Tea, Starfall, Paper Crane, Tidecaller
    page.move_selection("down")
    page.move_selection("right")
    assert page.model.get("selected") == page.mine.items[1].key and page.selecting()
    page.set_query("a", now=True)
    assert opened == [page.mine.items[1].item]
    page.set_query("ab")
    assert page.model.get("selected") == "" and not page.selecting()


def test_your_shows_are_read_once_not_on_every_key(ctx, page, monkeypatch):
    reads = []
    real = ctx.store.your_shows
    monkeypatch.setattr(ctx.store, "your_shows", lambda: (reads.append(1), real())[1])
    for text in ("t", "ti", "tid", "tide"):
        page.set_query(text)
    assert reads == []
    ctx.store.upsert_show(ui_fakes.slug(SHOWS[1][0], 1), SHOWS[1][0])
    ctx.store.set_in_library(ui_fakes.slug(SHOWS[1][0], 1), True)
    page.set_query("lantern")
    assert mine(page) == []
    page.refresh_local()                                # (the window calls it when your shows change)
    assert reads == [1] and mine(page) == [("The Lantern Keeper", "Saved")]


def test_nothing_draws_while_nothing_changes(ctx, page):
    page.set_query("an", now=True)
    assert pump(lambda: arrived(page))
    assert mine(page) == [("Paper Crane Requiem", "Saved"), ("Tidecaller", "Watching · Episode 12")]   # (Shiomaneki)
    assert found(page) == ["The Lantern Keeper"]
    frames = []
    page.quickWindow().afterRendering.connect(lambda: frames.append(1))
    pump(timeout=1.0)                                                   # pictures land, fades end
    frames.clear()
    pump(timeout=1.0)
    assert frames == []
    page.move_selection("down")                                                   # a change draws
    assert pump(lambda: frames)


def test_a_key_that_changes_nothing_on_screen_draws_nothing(ctx, monkeypatch):
    monkeypatch.setattr(search_view, "DEBOUNCE_MS", 60_000)            # (AniList isn't asked meanwhile)
    page = QuickSearchPage(ctx)
    page.resize(1280, 744)
    page.show()
    page.set_query("ti")
    pump(timeout=1.0)                                                   # its cards and pictures in
    frames = []
    page.quickWindow().afterRendering.connect(lambda: frames.append(1))
    page.set_query("tid")                                               # the same card, still waiting
    pump(timeout=0.3)
    assert frames == []
    page.set_query("t")                                                 # more cards: a frame
    assert pump(lambda: frames)
    page.close()
    page.deleteLater()


# -- in the window ----------------------------------------------------------------------------------------

def keys(win, *names) -> None:
    for name in names:
        QTest.keyClick(win.topbar, getattr(Qt.Key, f"Key_{name}"))


def selected(win) -> str:
    return win.quick_search.model.get("selected", "")


def test_the_bar_types_into_the_3_0_search_and_its_arrows_and_return_open_a_show(win):
    new_look(win)
    front(win)
    QTest.keyClick(win, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(win.topbar, "on")
    page = win.quick_search
    assert pump(lambda: win.stack.currentWidget() is page and arrived(page) and len(page.found.items) >= 2)
    assert mine(page) == [("Tea House on Cloud Street", "Watching · Episode 7")]
    first, second = (c.key for c in page.found.items[:2])
    keys(win, "Right")                                          # nothing selected: the text cursor's
    assert selected(win) == "" and page.query() == "on"
    keys(win, "Down")
    assert selected(win) == f"show:{TEA}" and win.topbar.model.get("selecting")
    keys(win, "Down", "Right")
    assert selected(win) == second
    keys(win, "Left")
    assert selected(win) == first
    keys(win, "Up", "Up")                                       # past the top: back to typing
    assert selected(win) == "" and not win.topbar.model.get("selecting")
    keys(win, "Down", "Down", "Return")
    assert pump(lambda: win.stack.currentWidget() is win.quick and win.quick.anime_id)
    assert win.quick.current_item.anilist_id == int(first.split(":")[1])
    assert QApplication.focusWidget() is not win.topbar         # (Space on the show page can't type a search)
    win.back()
    assert pump(lambda: win.stack.currentWidget() is page and win.topbar.model.get("searchText") == "on")


def test_a_card_opens_its_show_on_the_3_0_show_page(win):
    new_look(win)
    win.open_tab("search")
    win.quick_search.set_query("tide")
    win.quick_search.model.open(f"show:{TIDE}")
    assert pump(lambda: win.stack.currentWidget() is win.quick and win.quick.anime_id == TIDE)


def test_hide_18_plus_reaches_the_3_0_search(win):
    new_look(win)
    win.open_tab("search")
    page = win.quick_search
    page.set_query("pocket", now=True)
    assert pump(lambda: arrived(page))
    assert found(page) == [] and "18+" in page.model.get("message")
    win.ctx.set_pref("hide_mature", False)
    assert found(page) == ["Pocket Dungeon Diaries"]


def test_show_them_on_the_3_0_search_turns_hide_18_plus_off_everywhere(win):
    new_look(win)
    win.open_tab("search")
    page = win.quick_search
    page.set_query("et", now=True)
    assert pump(lambda: arrived(page))
    assert page.model.get("hiddenNote") == "1 result hidden by your 18+ setting"
    page.model.showHidden()
    assert pump(lambda: found(page) == ["Moonlit Detective Club", "Pocket Dungeon Diaries"])
    assert win.ctx.pref("hide_mature") is False and page.model.get("hiddenNote") == ""


def settle(win) -> None:
    """Every lookup started meanwhile finished, and its answer handled."""
    win.ctx.runner.wait(3000)
    pump(timeout=0.3)


def test_back_on_search_after_a_show_page_saved_its_episodes_says_up_next(win):
    new_look(win)
    win.open_tab("search")
    page = win.quick_search
    settle(win)                                                             # (Home's 18+ lookups refresh Search too)
    page.set_query("tide")
    assert mine(page) == [("Tidecaller", "Watching · Episode 12")]          # its episodes aren't saved yet
    page.model.open(f"show:{TIDE}")
    assert pump(lambda: win.stack.currentWidget() is win.quick and win.ctx.store.saved_episodes(TIDE))
    settle(win)
    win.back()
    assert pump(lambda: win.stack.currentWidget() is page)
    assert mine(page) == [("Tidecaller", "Up next · Episode 13")]


def test_your_shows_changing_reach_the_3_0_search(win):
    new_look(win)
    win.open_tab("search")
    lantern = ui_fakes.slug(SHOWS[1][0], 1)
    win.ctx.store.upsert_show(lantern, SHOWS[1][0])
    win.ctx.store.set_in_library(lantern, True)
    win.quick_home.libraryChanged.emit()                        # (a page saved it)
    win.quick_search.set_query("lantern")
    assert mine(win.quick_search) == [("The Lantern Keeper", "Saved")]


def test_switching_look_on_search_keeps_the_search_on_the_other_page(win):
    new_look(win)
    win.open_tab("search")
    win.quick_search.set_query("neon")
    new_look(win, False)
    assert pump(lambda: win.stack.currentWidget() is win.search and win.search.box.text() == "neon")
    new_look(win)
    assert pump(lambda: win.stack.currentWidget() is win.quick_search and win.quick_search.query() == "neon")


def test_new_look_off_keeps_todays_search_and_never_makes_the_3_0_one(win):
    new_look(win, False)
    front(win)
    win.go_actions["Search"].trigger()
    assert win.stack.currentWidget() is win.search and QApplication.focusWidget() is win.search.box
    QTest.keyClicks(win.search.box, "neon")
    assert pump(lambda: win.search.grid.cards.cards() and not win.search.grid.cards.is_loading(), 3)
    assert [c.title for c in win.search.grid.cards.cards()] == ["Neon Courier"]
    win.ctx.set_pref("hide_mature", False)
    win.home.historyChanged.emit()
    assert win.built("quick_search") is None and win.topbar is None


def test_new_look_off_keeps_todays_18_plus_note(win):
    new_look(win, False)
    win.go_actions["Search"].trigger()
    win.search.box.setText("et")
    assert pump(lambda: win.search.hidden_note.isVisible())
    assert win.search.hidden_note.text().startswith("1 result hidden by your 18+ setting · ")
    win.search.hidden_note.linkActivated.emit("#show")
    assert pump(lambda: not win.search.hidden_note.isVisible())
    assert win.built("quick_search") is None
