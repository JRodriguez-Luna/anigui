"""Typed search from AniList (3.0): AniList's results in AniList's order, opened by AniList id the
way Home's cards are. hianime and Miruro answer the search when AniList is down or finds nothing."""

import pytest

from core.anilist import AniListError, Media
from core.hianime import UNREACHABLE_MESSAGE, SearchResult, SiteUnreachable
from test_miruro_search import FakeMiruro
from test_step4 import pump, win  # noqa: F401
from ui_fakes import MATURE, SHOWS, fake_context, slug

STARFALL, LANTERN = 500, 501


@pytest.fixture
def ctx(tmp_path):
    c = fake_context(tmp_path)
    c.hianime_asked = []
    search = c.catalog.hianime.search
    c.catalog.hianime.search = lambda q: c.hianime_asked.append(q) or search(q)
    yield c
    c.runner.wait(2000)
    c.store.close()


def anilist_down(ctx):
    def down(*_a, **_k):
        raise AniListError("AniList answered HTTP 500.")
    ctx.catalog.anilist.search = down


def hianime_has_nothing(ctx):
    ctx.catalog.hianime.search = lambda q: ctx.hianime_asked.append(q) or []


# -- searching -----------------------------------------------------------------------------------

def test_search_lists_anilists_results_in_anilists_order(ctx):
    results = ctx.catalog.search("e")
    assert all(isinstance(r, Media) for r in results)
    assert [m.anilist_id for m in results] == [m.anilist_id for m in ctx.catalog.anilist.search("e", per_page=30)]
    assert len(results) > 3 and ctx.hianime_asked == []                     # hianime isn't asked


def test_anilist_down_searches_hianime_as_before(ctx):
    anilist_down(ctx)
    results = ctx.catalog.search("Lantern")
    assert [(type(r), r.anime_id) for r in results] == [(SearchResult, slug(SHOWS[1][0], 1))]


def test_a_typo_anilist_cant_place_still_finds_the_show(ctx):
    results = ctx.catalog.search("Lanturn Keeper")        # AniList finds nothing; hianime matches a word
    assert [r.title for r in results] == ["The Lantern Keeper"] and ctx.hianime_asked == ["Lanturn Keeper"]


def test_everything_down_says_hianime_cant_be_reached(ctx):
    anilist_down(ctx)

    def down(_q):
        raise SiteUnreachable(UNREACHABLE_MESSAGE)
    ctx.catalog.hianime.search = down
    with pytest.raises(SiteUnreachable, match="Can't reach hianime"):
        ctx.catalog.search("Lantern")


# -- opening a result ------------------------------------------------------------------------------

def test_a_result_opens_hianimes_show_with_its_episode_names(ctx):
    media = ctx.catalog.search("Lantern")[0]
    found = ctx.catalog.find_streamable(media)
    _id, _title, eps = ctx.catalog.episodes_for(found.anime_id, found.title)
    assert found.anime_id == slug(SHOWS[1][0], 1)
    assert eps[0].title.startswith("Chapter 1: ")                             # hianime's names


def test_a_result_hianime_cant_match_opens_from_miruro(ctx):
    ctx.catalog.miruro = FakeMiruro()
    hianime_has_nothing(ctx)
    media = ctx.catalog.search("Lantern")[0]
    found = ctx.catalog.find_streamable(media)
    _id, _title, eps = ctx.catalog.episodes_for(found.anime_id, found.title)
    assert found.anime_id == f"anilist:{LANTERN}" and eps[0].title is None   # shown as "Episode 1"


def test_a_result_no_source_has_says_so_plainly(win):
    win.ctx.catalog.hianime.search = lambda _q: []                           # and Miruro is offline
    win.open_item(win.ctx.catalog.anilist.media(LANTERN))
    assert pump(lambda: win.detail.message.isVisible() and win.detail.message.text())
    assert win.detail.message.text().startswith("Neither hianime nor Miruro has this show yet")


# -- on screen --------------------------------------------------------------------------------------

def test_the_search_screen_shows_the_same_plain_cards(win):
    win.go(win.search)
    win.search.box.setText("Starfall")
    assert pump(lambda: win.search.grid.cards.cards() and not win.search.grid.cards.is_loading(), timeout=3)
    [card] = win.search.grid.cards.cards()
    assert (card.title, card.cover, card.subtitle, card.badge) == ("Starfall Academy", "fake://cover/0", "", None)
    assert win.search.status.text() == "1 result for “Starfall”"
    win.open_item(card.payload)
    assert pump(lambda: win.detail.grid.model_.items)
    assert win.detail.anime_id == slug(SHOWS[0][0], 0)


def test_18plus_results_are_hidden_and_opening_one_still_asks(win):
    title = SHOWS[MATURE][0]
    win.go(win.search)
    win.search.box.setText(title)
    assert pump(lambda: win.search.hidden_note.isVisible())
    assert "1 result hidden" in win.search.hidden_note.text()
    win.ctx.set_pref("hide_mature", False)
    assert pump(lambda: win.search.grid.cards.cards() and win.search.grid.cards.cards()[0].mature)
    win.ctx.set_pref("hide_mature", True)
    asked = []
    win.mature_ask = lambda t, notes: asked.append(t) or (False, False)
    win.open_item(win.ctx.catalog.anilist.media(500 + MATURE))
    assert asked == [title] and win.stack.currentWidget() is not win.detail
