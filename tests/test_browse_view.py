"""AniGUI 3.0's Browse in Qt Quick (ui/browse_view.py, design/3.0/screens/Browse), behind New look:
where each See all starts, what each picker asks AniList (the same request as today's Search
filters), placeholders while it answers, a late answer to older choices never shown, 18+ hidden
with its note, plain words when AniList can't be reached, and the window's ways in and back out."""

from __future__ import annotations

import datetime as dt
import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QCoreApplication, QEvent, Qt  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from core.anilist import GENRES, AniListError, Media, current_season  # noqa: E402
from core.http import Response  # noqa: E402
import ui_fakes  # noqa: E402
from test_new_look import click, front, new_look, open_tab  # noqa: E402
from test_step4 import pump, win as step4_win  # noqa: E402,F401
from ui.browse_view import (ALL_HIDDEN, BUSY, GENRE_CHIPS, MORE_GENRES, NOTHING, PLAIN, PLACEHOLDERS,  # noqa: E402
                            UNREACHABLE, BrowseOrigin, BrowseQuery, Failed, Loading, QuickBrowsePage, Shown,
                            answered, browse_view, genre_label, origin, picker_labels)
from ui.home_view import SEE_ALL  # noqa: E402
from ui.search_page import SearchPage  # noqa: E402

SHOWS = ui_fakes.SHOWS
DEC14 = dt.date(2026, 12, 14)


def media(anilist_id: int, fmt: str | None = "TV", year: int | None = 2026, adult: bool = False) -> Media:
    return Media(anilist_id, None, None, f"Show {anilist_id}", None, (), f"https://img/{anilist_id}.jpg", "#334455",
                 None, "", 12, None, fmt, (), None, None, year, is_adult=adult)


# -- pure ----------------------------------------------------------------------------------------------

def test_trending_and_this_season_open_browse_and_your_own_rows_dont():
    trending, season = origin("trending", DEC14), origin("season", DEC14)
    assert trending == BrowseOrigin(BrowseQuery(sort="TRENDING_DESC"))
    assert season == BrowseOrigin(BrowseQuery(season="WINTER", year=2027, sort="POPULARITY_DESC"))
    assert origin("season", dt.date(2026, 7, 1)).query.season == "SUMMER"
    assert {where for where in SEE_ALL.values() if origin(where)} == {"trending", "season"}
    for where in ("library", "saved", "list:3", "holidays"):            # Library and the Holidays page
        assert origin(where) is None


def test_the_browse_tab_opens_plain_with_most_popular():
    assert PLAIN == BrowseOrigin(BrowseQuery(sort="POPULARITY_DESC"))
    assert PLAIN.query.request() == {"genres": None, "year": None, "season": None, "formats": None,
                                     "sort": "POPULARITY_DESC"}


def test_genre_chips_are_the_designs_ten_of_anilists_genres():
    assert set(GENRE_CHIPS) <= set(GENRES) and len(GENRE_CHIPS) == 10


def test_more_genres_are_anilists_other_eight():
    assert len(MORE_GENRES) == 8 and set(MORE_GENRES) == set(GENRES) - set(GENRE_CHIPS)
    assert "Ecchi" in MORE_GENRES


@pytest.mark.parametrize("query, labels", [
    (BrowseQuery(), ("Year: Any", "Format: Any", "Sort: Trending")),
    (BrowseQuery(year=2024, format="MOVIE", sort="SCORE_DESC"), ("Year: 2024", "Format: Movie", "Sort: Top rated")),
    (BrowseQuery(format="TV_SHORT", sort="POPULARITY_DESC"), ("Year: Any", "Format: TV Short", "Sort: Most popular")),
])
def test_the_pickers_say_what_is_chosen(query, labels):
    assert picker_labels(query) == labels


def test_a_reply_counts_only_while_its_request_is_the_one_waited_for():
    old, new = BrowseQuery(), BrowseQuery(genres=frozenset({"Action"}))
    waiting = Loading(2, new)
    assert answered(waiting, Shown(1, old, (media(1),))) is waiting
    assert answered(waiting, Failed(1, old, "AniList error (HTTP 500)")) is waiting
    assert answered(waiting, Shown(2, new, (media(2),))) == Shown(2, new, (media(2),))
    again = Loading(3, old)                                                  # the old choices, asked again
    assert answered(again, Failed(1, old, "AniList error (HTTP 500)")) is again
    assert answered(again, Shown(3, old, (media(1),))) == Shown(3, old, (media(1),))
    shown = Shown(2, new, (media(2),))
    assert answered(shown, Shown(2, new, (media(3),))) is shown              # (already answered)


def test_placeholders_hold_the_grid_while_anilist_answers():
    view = browse_view(Loading(1, BrowseQuery()), True)
    assert (view.cards, view.placeholders, view.message) == ((), PLACEHOLDERS, "")
    assert PLACEHOLDERS == 16                                                 # Browse.png's two rows of 8


def test_results_are_posters_with_format_and_year():
    view = browse_view(Shown(1, BrowseQuery(), (media(1), media(2, "MOVIE", 2025), media(3, "ONA", None))), True)
    assert [(c.key, c.title, c.subtitle) for c in view.cards] == [
        ("anilist:1", "Show 1", "TV · 2026"), ("anilist:2", "Show 2", "Movie · 2025"), ("anilist:3", "Show 3", "ONA")]
    assert view.placeholders == 0 and view.message == "" and view.cards[0].item == media(1)


def test_18_plus_shows_are_hidden_and_counted_while_the_setting_is_on():
    results = (media(1), media(2, adult=True), media(3, adult=True))
    on = browse_view(Shown(1, BrowseQuery(), results), True)
    assert [c.key for c in on.cards] == ["anilist:1"] and on.hidden == 2
    off = browse_view(Shown(1, BrowseQuery(), results), False)
    assert [(c.key, c.mature) for c in off.cards] == [("anilist:1", False), ("anilist:2", True), ("anilist:3", True)]
    assert off.hidden == 0
    every = browse_view(Shown(1, BrowseQuery(), results[1:]), True)
    assert every.cards == () and every.message == ALL_HIDDEN and every.hidden == 2


def test_nothing_found_and_failure_say_so_plainly():
    assert browse_view(Shown(1, BrowseQuery(), ()), True).message == NOTHING
    failed = browse_view(Failed(1, BrowseQuery(), "AniList error (HTTP 500)"), True)
    assert (failed.message, failed.retry, failed.cards) == (UNREACHABLE, True, ())
    assert "HTTP" not in UNREACHABLE and "AniList" in UNREACHABLE
    busy = browse_view(Failed(1, BrowseQuery(), "AniList rate limit reached", busy=True), True)
    assert (busy.message, busy.retry) == (BUSY, True)


# -- the page ------------------------------------------------------------------------------------------

def settle(ctx) -> None:
    """Let every background job finish and call back while its page is still there, so none lands
    in the next test after the page is gone (as tests/test_library_view.py's fixtures do)."""
    def idle() -> bool:
        return all(r.wait(0) and not r.pending() for r in (ctx.runner, ctx.images.runner))
    pump(idle, 5)


@pytest.fixture
def ctx(tmp_path):
    c = ui_fakes.fake_context(tmp_path)
    yield c
    c.runner.wait(2000)
    c.images.runner.wait(2000)
    c.shutdown()


@pytest.fixture
def page(ctx):
    p = QuickBrowsePage(ctx)
    p.resize(1280, 744)
    p.show()
    p.model.menu_test = True
    yield p
    settle(ctx)
    p.close()
    p.deleteLater()
    ctx.runner.wait(2000)


@pytest.fixture
def win(step4_win):
    """tests/test_step4.py's window, settled before it's closed."""
    yield step4_win
    settle(step4_win.ctx)


def asked(ctx) -> list[dict]:
    """The variables of each browse AniList is sent, from now on (none answered from the cache)."""
    sent: list[dict] = []
    transport = ctx.catalog.anilist.transport
    ctx.catalog.anilist.cache = None

    def anilist(payload):
        body = json.loads(payload)
        if "media(type: ANIME, isAdult: false" in body["query"]:
            sent.append(body["variables"])
        return transport(payload)
    ctx.catalog.anilist.transport = anilist
    return sent


def titles(page) -> list[str]:
    return [c.title for c in page.cards.items]


def items(item):
    for child in item.childItems():
        yield child
        yield from items(child)


def drawn(page) -> list[str]:
    """The cards' titles QML draws."""
    grid = page.rootObject().findChild(QQuickItem, "grid")
    return sorted(i.property("title") for i in items(grid)
                  if i.metaObject().className().startswith("PosterCard") and i.isVisible())


def placeholders_drawn(page) -> int:
    """The placeholders QML draws (the message under them is hidden while they're there)."""
    footer = page.rootObject().findChild(QQuickItem, "placeholders")
    return 0 if footer is None else sum(1 for i in footer.childItems()
                                        if i.metaObject().className().startswith("QQuickColumn") and i.isVisible())


def choose_from(menu, label: str) -> None:
    next(a for a in menu.actions() if a.text() == label).trigger()


def test_trending_shows_anilists_answer_with_the_title_and_pickers(ctx, page):
    page.open(origin("trending"))
    assert page.errors() == []
    assert pump(lambda: titles(page))
    model = page.model
    assert model.get("title") == "Browse" and model.get("sortLabel") == "Sort: Trending"
    assert (model.get("yearLabel"), model.get("formatLabel"), model.get("season"), model.get("genres")) == (
        "Year: Any", "Format: Any", "", [])
    assert titles(page)[:3] == ["Starfall Academy", "The Lantern Keeper", "Ashen Blade"]
    assert pump(lambda: "Starfall Academy" in drawn(page))
    assert page.rootObject().findChild(QQuickItem, "title").property("text") == "Browse"


def test_each_picker_changes_the_anilist_request(ctx, page):
    sent = asked(ctx)
    model = page.model

    def sort_menu():
        model.sortMenu(0, 0)
        assert [a.text() for a in model.last_menu.actions()] == ["Most popular", "Top rated", "Trending", "Newest"]
        choose_from(model.last_menu, "Top rated")
    for n, choice in enumerate((lambda: page.open(origin("trending")),
                                lambda: model.toggleGenre("Action"),
                                lambda: model.toggleGenre("Sci-Fi"),
                                lambda: model.chooseSeason("SPRING"),
                                lambda: (model.yearMenu(0, 0), choose_from(model.last_menu, "2024")),
                                lambda: (model.formatMenu(0, 0), choose_from(model.last_menu, "Movie")),
                                sort_menu,
                                lambda: model.toggleGenre("Action"),                 # off again
                                lambda: model.chooseSeason(""),                      # Any season
                                model.anyGenre), 1):
        choice()
        assert pump(lambda: len(sent) == n)                               # (each after the wait for more)
    page_vars = [{k: v for k, v in s.items() if k not in ("page", "perPage")} for s in sent]
    assert page_vars == [
        {"sort": ["TRENDING_DESC"]},
        {"genres": ["Action"], "sort": ["TRENDING_DESC"]},
        {"genres": ["Action", "Sci-Fi"], "sort": ["TRENDING_DESC"]},
        {"genres": ["Action", "Sci-Fi"], "season": "SPRING", "sort": ["TRENDING_DESC"]},
        {"genres": ["Action", "Sci-Fi"], "season": "SPRING", "year": 2024, "sort": ["TRENDING_DESC"]},
        {"genres": ["Action", "Sci-Fi"], "season": "SPRING", "year": 2024, "formats": ["MOVIE"],
         "sort": ["TRENDING_DESC"]},
        {"genres": ["Action", "Sci-Fi"], "season": "SPRING", "year": 2024, "formats": ["MOVIE"],
         "sort": ["SCORE_DESC"]},
        {"genres": ["Sci-Fi"], "season": "SPRING", "year": 2024, "formats": ["MOVIE"], "sort": ["SCORE_DESC"]},
        {"genres": ["Sci-Fi"], "year": 2024, "formats": ["MOVIE"], "sort": ["SCORE_DESC"]},
        {"year": 2024, "formats": ["MOVIE"], "sort": ["SCORE_DESC"]},
    ]
    assert (model.get("yearLabel"), model.get("formatLabel"), model.get("sortLabel")) == (
        "Year: 2024", "Format: Movie", "Sort: Top rated")
    model.sortMenu(0, 0)
    assert [a.text() for a in model.last_menu.actions() if a.isChecked()] == ["Top rated"]
    model.yearMenu(0, 0)
    choose_from(model.last_menu, "Any year")
    assert pump(lambda: len(sent) == 11)
    assert sent[-1]["sort"] == ["SCORE_DESC"] and "year" not in sent[-1]
    assert model.get("yearLabel") == "Year: Any"


def test_more_menu_lists_the_eight_genres_outside_the_chips(ctx, page):
    model = page.model
    ctx.set_pref("hide_mature", False)
    model.moreMenu(0, 0)
    actions = model.last_menu.actions()
    assert [a.text() for a in actions] == [genre_label(g) for g in MORE_GENRES]
    assert all(a.isCheckable() and not a.isChecked() for a in actions)
    assert "Ecchi" in [a.text() for a in actions]
    ctx.set_pref("hide_mature", True)
    model.moreMenu(0, 0)
    actions = model.last_menu.actions()
    assert [a.text() for a in actions] == [genre_label(g) for g in MORE_GENRES if g != "Ecchi"]
    assert len(actions) == 7 and "Ecchi" not in [a.text() for a in actions]


def test_more_genre_changes_the_request_the_chip_and_any_genre_clears_it(ctx, page):
    sent = asked(ctx)
    page.open(origin("trending"))
    assert pump(lambda: len(sent) == 1)
    model = page.model
    more = page.rootObject().findChild(QQuickItem, "more")
    assert model.get("moreLabel") == "More" and model.get("moreOn") is False
    ctx.set_pref("hide_mature", False)
    model.moreMenu(0, 0)
    choose_from(model.last_menu, "Horror")
    assert model.get("moreLabel") == "More · 1" and model.get("moreOn") is True
    assert model.get("genres") == ["Horror"]
    assert pump(lambda: more.property("text") == "More · 1" and more.property("on"))
    assert pump(lambda: len(sent) == 2)
    assert sent[-1].get("genres") == ["Horror"]
    model.moreMenu(0, 0)
    assert [a.text() for a in model.last_menu.actions() if a.isChecked()] == ["Horror"]
    choose_from(model.last_menu, "Thriller")
    assert model.get("moreLabel") == "More · 2" and model.get("moreOn") is True
    assert model.get("genres") == ["Horror", "Thriller"]
    assert pump(lambda: len(sent) == 3)
    assert sent[-1].get("genres") == ["Horror", "Thriller"]
    model.moreMenu(0, 0)
    assert [a.text() for a in model.last_menu.actions() if a.isChecked()] == ["Horror", "Thriller"]
    model.anyGenre()
    assert model.get("moreLabel") == "More" and model.get("moreOn") is False
    assert model.get("genres") == []
    assert pump(lambda: not more.property("on") and more.property("text") == "More")
    assert pump(lambda: len(sent) == 4)
    assert "genres" not in sent[-1]


def test_turning_on_hide_18_plus_clears_ecchi_and_the_more_chip_matches_its_menu(ctx, page):
    """Ecchi is only in the More menu while Hide 18+ shows is off: turning it on drops Ecchi from
    the choices, so it can't stay picked out of sight, and the chip's count is what the menu shows."""
    sent = asked(ctx)
    ctx.set_pref("hide_mature", False)
    page.open(origin("trending"))
    assert pump(lambda: len(sent) == 1)
    model = page.model
    model.moreMenu(0, 0)
    choose_from(model.last_menu, "Ecchi")
    assert model.get("genres") == ["Ecchi"]
    assert model.get("moreLabel") == "More · 1" and model.get("moreOn") is True
    assert pump(lambda: len(sent) == 2)
    assert sent[-1].get("genres") == ["Ecchi"]
    ctx.set_pref("hide_mature", True)                                    # Settings › Content
    assert model.get("genres") == []
    assert model.get("moreLabel") == "More" and model.get("moreOn") is False
    assert pump(lambda: len(sent) == 3)
    assert "genres" not in sent[-1]                                      # AniList asked again without it
    model.moreMenu(0, 0)
    actions = model.last_menu.actions()
    assert "Ecchi" not in [a.text() for a in actions] and not any(a.isChecked() for a in actions)


def test_the_more_chip_has_the_chevron_the_pickers_have(ctx, page):
    """Browse.html's More chip: the pickers' down arrow, at their size, in the chip's text colour."""
    page.open(origin("trending"))
    root = page.rootObject()
    more = root.findChild(QQuickItem, "more")
    chevron = more.findChild(QQuickItem, "chipChevron")
    year_icon = next(i for i in items(root.findChild(QQuickItem, "year"))
                     if i.metaObject().className().startswith("Icon"))
    more_label = next(i for i in items(more) if i.metaObject().className().startswith("QQuickText"))
    assert chevron is not None and pump(lambda: chevron.isVisible())
    assert chevron.property("path") == year_icon.property("path") == "m6 9 6 6 6-6"
    assert chevron.property("size") == year_icon.property("size") == 16      # Theme.libraryToolIcon
    assert chevron.property("color") == more_label.property("color")


def test_quick_choices_ask_anilist_once_for_the_last_of_them(ctx, page):
    """Fast clicks share the runner with Play's stream lookup: only the last of them goes out, and
    the placeholders still come at the first click."""
    sent = asked(ctx)
    page.open(origin("trending"))                                             # a See all asks at once
    assert pump(lambda: len(sent) == 1)
    page.model.toggleGenre("Action")
    assert page.model.get("placeholders") == PLACEHOLDERS and titles(page) == []
    page.model.toggleGenre("Drama")
    page.model.chooseSeason("FALL")
    assert pump(lambda: len(sent) == 2)
    pump(timeout=0.5)
    assert len(sent) == 2
    assert {k: v for k, v in sent[-1].items() if k not in ("page", "perPage")} == {
        "genres": ["Action", "Drama"], "season": "FALL", "sort": ["TRENDING_DESC"]}
    assert pump(lambda: page.model.get("placeholders") == 0)


def test_browse_asks_anilist_exactly_what_todays_search_filters_ask(ctx, page):
    """The same choices, the same request: Browse reuses AniListClient.browse as Search does."""
    sent = asked(ctx)
    page.open(origin("trending"))
    page.model.toggleGenre("Comedy")
    page.model.chooseSeason("FALL")
    page.model.yearMenu(0, 0)
    choose_from(page.model.last_menu, "2026")
    page.model.formatMenu(0, 0)
    choose_from(page.model.last_menu, "TV")
    assert pump(lambda: page.model.get("placeholders") == 0)
    browse_asked = sent[-1]
    before = len(sent)
    search = SearchPage(ctx)
    bar = search.filter_bar
    bar.set_values(year=2026, season="FALL", format="TV", sort="TRENDING_DESC")
    bar.set_genres(["Comedy"])
    # Search asks once per change, in an order that varies with timing (CI's macOS saw the request
    # without the genre come last): one of its requests, with every choice in it, is Browse's.
    assert pump(lambda: browse_asked in sent[before:])                   # Search's request is Browse's
    assert pump(lambda: search.grid.cards.cards() and not search.grid.cards.cards()[0].is_skeleton)
    assert [c.title for c in search.grid.cards.cards()] == titles(page) != []
    search.deleteLater()


class HeldAniList:
    """AniList answering only when told to, so answers can arrive in any order."""

    def __init__(self, ctx) -> None:
        self.calls: list[tuple[dict, threading.Event]] = []
        self.failing: set[int] = set()
        self.real = ctx.catalog.anilist.browse
        ctx.catalog.anilist.browse = self.browse

    def browse(self, **kwargs):
        n, gate = len(self.calls), threading.Event()
        self.calls.append((kwargs, gate))
        gate.wait(5)
        if n in self.failing:
            raise AniListError("AniList error (HTTP 500)")
        return self.real(**kwargs)

    def release(self, n: int, fail: bool = False) -> None:
        if fail:
            self.failing.add(n)
        self.calls[n][1].set()


def test_a_reply_to_older_choices_never_replaces_a_newer_one(ctx, page):
    held = HeldAniList(ctx)
    page.open(origin("trending"))
    assert pump(lambda: len(held.calls) == 1)
    assert page.model.get("placeholders") == PLACEHOLDERS and titles(page) == []
    assert pump(lambda: placeholders_drawn(page) == PLACEHOLDERS)
    page.model.toggleGenre("Drama")                                      # changed while Trending is out
    assert pump(lambda: len(held.calls) == 2)
    assert page.model.get("genres") == ["Drama"] and page.model.get("placeholders") == PLACEHOLDERS
    held.release(1)                                                     # the newer answer first
    drama = ["The Lantern Keeper", "Iron Orchard", "Spirit Rail", "Paper Crane Requiem"]
    assert pump(lambda: titles(page) == drama)
    held.release(0)                                                     # then the older one
    ctx.runner.wait(2000)
    pump(timeout=0.3)
    assert titles(page) == drama and page.model.get("placeholders") == 0
    assert pump(lambda: drawn(page) == sorted(drama)) and placeholders_drawn(page) == 0


def test_back_to_earlier_choices_shows_the_newest_answer_though_the_first_fails_late(ctx, page):
    """Trending → Drama → Trending again: three requests, two of them for the same choices. The
    first failing after the third was sent must not stand in for the third's answer."""
    held = HeldAniList(ctx)
    page.open(origin("trending"))                                             # request 1
    assert pump(lambda: len(held.calls) == 1)
    page.model.toggleGenre("Drama")                                      # request 2
    assert pump(lambda: len(held.calls) == 2)
    page.model.toggleGenre("Drama")                                      # Trending again: request 3
    assert pump(lambda: len(held.calls) == 3)
    held.release(0, fail=True)                                           # request 1 fails, late
    pump(timeout=0.3)
    assert page.model.get("message") == "" and page.model.get("placeholders") == PLACEHOLDERS
    held.release(2)
    assert pump(lambda: titles(page)[:3] == ["Starfall Academy", "The Lantern Keeper", "Ashen Blade"])
    held.release(1)                                                      # Drama's answer, too late
    ctx.runner.wait(2000)
    pump(timeout=0.3)
    assert titles(page)[:1] == ["Starfall Academy"] and page.model.get("genres") == []


def test_choosing_while_shown_brings_placeholders_at_once(ctx, page):
    page.open(origin("trending"))
    assert pump(lambda: titles(page))
    held = HeldAniList(ctx)
    page.model.formatMenu(0, 0)
    choose_from(page.model.last_menu, "Movie")
    assert titles(page) == [] and page.model.get("placeholders") == PLACEHOLDERS
    assert pump(lambda: placeholders_drawn(page) == PLACEHOLDERS and drawn(page) == [])
    assert pump(lambda: len(held.calls) == 1)
    held.release(0)
    assert pump(lambda: titles(page) == ["Spirit Rail"])


def test_18_plus_shows_are_left_out_with_a_note_that_shows_them(ctx, page):
    page.open(origin("trending"))
    assert pump(lambda: titles(page))
    assert "Pocket Dungeon Diaries" not in titles(page)                  # 18+ (ui_fakes.MATURE)
    assert page.model.get("hiddenNote") == "1 result hidden by your 18+ setting"
    note = page.rootObject().findChild(QQuickItem, "hiddenNote")
    assert pump(lambda: note.isVisible())
    page.model.showHidden()                                              # "Show them"
    assert ctx.pref("hide_mature") is False
    assert "Pocket Dungeon Diaries" in titles(page) and page.model.get("hiddenNote") == ""
    card = next(c for c in page.cards.items if c.title == "Pocket Dungeon Diaries")
    assert card.mature                                                   # with its 18+ mark
    assert pump(lambda: not note.isVisible())
    ctx.set_pref("hide_mature", True)                                    # (Settings › Content)
    assert "Pocket Dungeon Diaries" not in titles(page)


def test_anilist_unreachable_says_so_plainly_and_try_again_asks_again(ctx, page, monkeypatch):
    real = ctx.catalog.anilist.browse

    def down(**_kwargs):
        raise AniListError("AniList error (HTTP 500)")
    monkeypatch.setattr(ctx.catalog.anilist, "browse", down)
    page.open(origin("trending"))
    assert pump(lambda: page.model.get("message") == UNREACHABLE)
    assert page.model.get("retry") and page.model.get("placeholders") == 0 and titles(page) == []
    message = page.rootObject().findChild(QQuickItem, "message")
    assert pump(lambda: message.isVisible())
    monkeypatch.setattr(ctx.catalog.anilist, "browse", real)
    page.model.tryAgain()
    assert page.model.get("placeholders") == PLACEHOLDERS
    assert pump(lambda: titles(page)) and page.model.get("message") == ""


def test_anilist_rate_limiting_says_its_busy_not_to_check_your_connection(ctx, page):
    ctx.catalog.anilist.cache = None
    ctx.catalog.anilist.transport = lambda _payload: Response(429, {"retry-after": "120"}, b"{}")
    page.open(origin("trending"))
    assert pump(lambda: page.model.get("message") == BUSY)
    assert "connection" not in BUSY and page.model.get("retry") and titles(page) == []


def test_an_answer_after_the_page_is_gone_is_dropped(ctx, monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *exc: errors.append(exc))
    held = HeldAniList(ctx)
    gone = QuickBrowsePage(ctx)
    gone.open(origin("trending"))
    assert pump(lambda: len(held.calls) == 1)
    gone.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    held.release(0)
    ctx.runner.wait(2000)
    pump(timeout=0.3)
    assert errors == []


def test_a_card_opens_its_show(ctx, page):
    opened = []
    page.openItem.connect(opened.append)
    page.open(origin("trending"))
    assert pump(lambda: titles(page))
    page.model.open("anilist:502")
    assert [m.display_title for m in opened] == ["Ashen Blade"] and isinstance(opened[0], Media)


# -- the window ----------------------------------------------------------------------------------------

def on_browse(win) -> bool:
    return win.built("browse") is not None and win.stack.currentWidget() is win.browse


def test_launch_doesnt_make_browse(tmp_path):
    from ui.main_window import MainWindow
    ctx = ui_fakes.fake_context(tmp_path)
    ctx.set_pref("new_look", True)
    w = MainWindow(ctx)
    w.show()
    assert pump(lambda: w.built("quick_home") is not None)
    assert w.built("browse") is None
    w.close()
    ctx.shutdown()
    w.deleteLater()


def test_see_all_with_new_look_on_opens_browse_with_its_choices_and_title_browse(win):
    new_look(win)
    assert win.built("browse") is None
    win.quick_home.seeAllRequested.emit("trending")
    assert on_browse(win) and win.browse.model.get("title") == "Browse"
    assert win.browse.model.get("sortLabel") == "Sort: Trending"
    model = win.browse.model
    assert (model.get("genres"), model.get("season"), model.get("yearLabel"), model.get("formatLabel")) == (
        [], "", "Year: Any", "Format: Any")
    assert win.topbar.model.get("current") == "browse"                   # Browse tab underlined
    assert pump(lambda: open_tab(win) == ["Browse"])
    assert win.browse.rootObject().findChild(QQuickItem, "back") is None
    assert pump(lambda: win.browse.rootObject().findChild(QQuickItem, "title").property("text") == "Browse")
    assert pump(lambda: titles(win.browse)[:1] == ["Starfall Academy"])
    assert win.built("search") is None                                   # today's Search isn't made
    win.back()
    win.quick_home.seeAllRequested.emit("season")
    assert on_browse(win) and win.browse.model.get("title") == "Browse"
    assert win.topbar.model.get("current") == "browse"
    season_name, year = current_season()
    assert (win.browse.model.get("season"), win.browse.model.get("yearLabel"),
            win.browse.model.get("sortLabel")) == (season_name, f"Year: {year}", "Sort: Most popular")
    season = [SHOWS[i][0] for i in sorted(ui_fakes.SEASON) if i != ui_fakes.MATURE]
    assert pump(lambda: titles(win.browse) == season)
    assert win.browse.model.get("hiddenNote") == "1 result hidden by your 18+ setting"
    assert win.browse.errors() == []


def test_browse_tab_opens_the_plain_page_and_underlines_browse(win):
    new_look(win)
    sent = asked(win.ctx)
    click(win, "Browse")
    assert pump(lambda: on_browse(win) and open_tab(win) == ["Browse"])
    model = win.browse.model
    assert model.get("title") == "Browse"
    assert (model.get("genres"), model.get("season")) == ([], "")
    assert (model.get("yearLabel"), model.get("formatLabel"), model.get("sortLabel")) == (
        "Year: Any", "Format: Any", "Sort: Most popular")
    assert win.browse.rootObject().findChild(QQuickItem, "back") is None
    assert pump(lambda: len(sent) == 1)
    assert sent[0].get("sort") == ["POPULARITY_DESC"]
    assert {k: v for k, v in sent[0].items() if k not in ("page", "perPage")} == {"sort": ["POPULARITY_DESC"]}
    assert win.built("search") is None
    assert win.browse.errors() == []


def test_clicking_browse_tab_while_on_browse_returns_to_plain_at_the_top(win):
    new_look(win)
    win.resize(1280, 600)                                                # (short enough for the grid to scroll)
    click(win, "Browse")
    assert pump(lambda: titles(win.browse))
    model = win.browse.model
    grid = win.browse.rootObject().findChild(QQuickItem, "grid")
    top = grid.property("contentY")
    model.toggleGenre("Action")
    assert pump(lambda: model.get("genres") == ["Action"])
    assert pump(lambda: model.get("placeholders") == 0)
    grid.setProperty("contentY", top + 120)
    assert pump(lambda: grid.property("contentY") > top)
    click(win, "Browse")
    assert pump(lambda: model.get("genres") == [] and model.get("title") == "Browse")
    assert (model.get("season"), model.get("yearLabel"), model.get("formatLabel"), model.get("sortLabel")) == (
        "", "Year: Any", "Format: Any", "Sort: Most popular")
    assert pump(lambda: abs(grid.property("contentY") - top) < 1)
    assert pump(lambda: open_tab(win) == ["Browse"])


def test_clicking_browse_tab_after_see_all_is_plain_and_back_still_works(win):
    new_look(win)
    win.quick_home.seeAllRequested.emit("trending")
    assert pump(lambda: on_browse(win) and win.browse.model.get("sortLabel") == "Sort: Trending")
    click(win, "Browse")
    assert pump(lambda: win.browse.model.get("title") == "Browse")
    assert win.browse.model.get("sortLabel") == "Sort: Most popular"
    assert pump(lambda: win.topbar.model.get("current") == "browse")
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.quick_home)


def test_see_all_with_new_look_off_opens_todays_search_filters_as_before(win):
    new_look(win, False)
    win._see_all("trending")
    assert win.stack.currentWidget() is win.search
    assert win.search.filter_bar.filters().sort == "TRENDING_DESC"
    win._see_all("season")
    filters = win.search.filter_bar.filters()
    assert (filters.season, filters.year) == current_season()
    assert win.built("browse") is None and win.topbar is None


def test_see_all_starts_from_its_rows_choices_each_time(win):
    new_look(win)
    win.quick_home.seeAllRequested.emit("trending")
    win.browse.model.toggleGenre("Comedy")
    win.back()
    win.quick_home.seeAllRequested.emit("trending")
    assert win.browse.model.get("genres") == [] and win.browse.model.get("sortLabel") == "Sort: Trending"


def test_back_and_esc_return_home(win):
    new_look(win)
    home = win.quick_home
    for leave in (lambda: win.go_actions["Back"].trigger(),              # ⌘[
                  lambda: (front(win), QTest.keyClick(win, Qt.Key.Key_Escape))):
        home.seeAllRequested.emit("trending")
        assert on_browse(win)
        leave()
        assert pump(lambda: win.stack.currentWidget() is home)
        assert win.topbar.model.get("current") == "home"


def test_a_card_opens_the_show_page_and_back_returns_to_browse(win):
    new_look(win)
    win.quick_home.seeAllRequested.emit("trending")
    assert pump(lambda: titles(win.browse))
    win.browse.model.open("anilist:501")
    assert pump(lambda: win.stack.currentWidget() is win.quick)
    win.back()
    assert on_browse(win) and titles(win.browse)
    win.back()
    assert win.stack.currentWidget() is win.quick_home


class FakeTouchID:
    def __init__(self, answer: bool) -> None:
        self.answer, self.asked = answer, []

    def available(self) -> bool:
        return True

    def ask(self, reason: str, done) -> None:
        self.asked.append(reason)
        done(self.answer)


def test_an_18_plus_card_asks_the_18_plus_lock_first(win):
    """Settings › Lock 18+ shows: an 18+ card from Browse asks Touch ID, as from anywhere else."""
    new_look(win)
    win.ctx.set_pref("hide_mature", False)
    win.ctx.set_pref("lock_mature", True)
    win.gate.backend = touch = FakeTouchID(False)
    win.quick_home.seeAllRequested.emit("trending")
    assert pump(lambda: "Pocket Dungeon Diaries" in titles(win.browse))
    win.browse.model.open(f"anilist:{500 + ui_fakes.MATURE}")
    assert pump(lambda: touch.asked == ["open 18+ shows"])
    pump(timeout=0.3)
    assert on_browse(win)                                                # refused: still on Browse
    touch.answer = True
    win.browse.model.open(f"anilist:{500 + ui_fakes.MATURE}")
    assert pump(lambda: win.stack.currentWidget() is win.quick)
    assert len(touch.asked) == 2


def test_browse_takes_the_holiday_look(win):
    new_look(win)
    win.quick_home.seeAllRequested.emit("trending")
    plain = win.browse.model.get("tokens")["accent"]
    win.ctx.set_pref("holiday_theme", "auto")
    win.apply_holiday(today=dt.date(2026, 12, 11), animate=False)
    assert win.holiday_pkg is not None
    assert win.browse.model.get("tokens")["accent"] != plain


def test_turning_new_look_off_on_browse_goes_to_todays_home(win):
    new_look(win)
    win.quick_home.seeAllRequested.emit("trending")
    new_look(win, False)
    assert pump(lambda: win.stack.currentWidget() is win.home)
    assert win.sidebar.isVisible()
