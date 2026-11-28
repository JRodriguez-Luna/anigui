"""Search and opening a show while hianime is down (3.0): Miruro answers instead, matched by
AniList id. With hianime up nothing changes, and with both down the error is hianime's."""

import pytest

from core.ani_cli import StreamInfo
from core.hianime import UNREACHABLE_MESSAGE, HianimeClient, SiteUnreachable
from core.miruro import MiruroError, MiruroShow
from core.resolver import Resolved
from test_step4 import pump, win  # noqa: F401
from ui import playback
from ui_fakes import MATURE, SHOWS, fake_context, slug

LANTERN, STARFALL = 501, 500          # the fake AniList's ids for SHOWS[1] and SHOWS[0]


class FakeMiruro:
    """Miruro's search lists shows in its own order (here: the reverse of hianime's) and
    gives each its AniList id; one result has none."""

    def __init__(self):
        self.down = False
        self.searched, self.resolved = [], []

    def _answer(self):
        if self.down:
            raise MiruroError("Miruro didn't answer (check your connection or VPN).")

    @staticmethod
    def _show(i):
        return MiruroShow(f"m{i}", 500 + i, 900 + i, SHOWS[i][0], SHOWS[i][3], 0)

    def search(self, query):
        self._answer()
        self.searched.append(query)
        hits = [self._show(i) for i, s in enumerate(SHOWS) if any(w in s[0].lower() for w in query.lower().split())]
        return [MiruroShow("no-ids", None, None, "Lantern Keeper (fan upload)", 3, 0)] + hits[::-1]

    def show_for(self, anilist_id, title):
        self._answer()
        if not 0 <= anilist_id - 500 < len(SHOWS):
            raise MiruroError("This show isn't on Miruro (or its search didn't find it).")
        return self._show(anilist_id - 500)

    def episode_numbers(self, show, dub=False):
        return [str(n) for n in range(1, show.sub_episodes + 1)]

    def resolve(self, show, *, show_title, episode, dub=False, quality="best"):
        self._answer()
        self.resolved.append((show.anilist_id, episode))
        info = StreamInfo(f"https://miruro-cdn.example/{show.miruro_id}/{episode}.m3u8", "https://ultracloud.example/",
                          f"{show_title} Episode {episode}", origin="https://ultracloud.example")
        return Resolved(info, show.mal_id, ("1080p",))


def hianime_down(ctx):
    def down(*_a, **_k):
        raise SiteUnreachable(UNREACHABLE_MESSAGE)
    ctx.catalog.hianime.search = ctx.catalog.hianime.episodes = down


@pytest.fixture
def ctx(tmp_path):
    c = fake_context(tmp_path)
    c.catalog.miruro = FakeMiruro()
    yield c
    c.runner.wait(2000)
    c.store.close()


def lantern_media(ctx):
    return ctx.catalog.anilist.media(LANTERN)


def play(ctx, anime_id, title, episode):
    res = playback.StreamResolver(ctx)
    got = {}
    res.prepare(anime_id, title, episode, on_ready=lambda i: got.setdefault("info", i),
                on_fail=lambda m: got.setdefault("error", m))
    assert pump(lambda: got, 5)
    return got


# -- hianime down ------------------------------------------------------------------------------

def test_hianime_down_search_comes_from_miruro_in_its_order(ctx):
    hianime_down(ctx)
    results = ctx.catalog.search_rated("Starfall Lantern")
    assert [(r.index, r.anime_id, r.title) for r in results] == [
        (1, f"anilist:{LANTERN}", "The Lantern Keeper"), (2, f"anilist:{STARFALL}", "Starfall Academy")]
    assert [r.poster for r in results] == ["fake://cover/1", "fake://cover/0"]       # AniList's covers, by id


def test_hianime_down_search_still_knows_18plus(ctx):
    hianime_down(ctx)
    [result] = ctx.catalog.search_rated(SHOWS[MATURE][0])
    assert ctx.catalog.is_mature(result)


def test_hianime_down_a_search_result_opens_and_plays_from_miruro(ctx):
    hianime_down(ctx)
    result = ctx.catalog.search_rated("Lantern")[0]
    ctx.store.upsert_show(result.anime_id, result.title, result.poster)        # what opening it saves
    anime_id, title, eps = ctx.catalog.episodes_for(result.anime_id, result.title)
    assert anime_id == f"anilist:{LANTERN}" and [e.number for e in eps] == [str(n) for n in range(1, 13)]
    assert ctx.catalog.enrich(anime_id, title).anilist_id == LANTERN              # details by id, no title guess
    got = play(ctx, anime_id, title, "2")
    assert got["info"].url == "https://miruro-cdn.example/m1/2.m3u8" and ctx.bridge.requests == []


def test_hianime_down_an_anilist_card_opens_from_miruro(ctx):
    hianime_down(ctx)
    found = ctx.catalog.find_streamable(lantern_media(ctx))
    assert found.anime_id == f"anilist:{LANTERN}" and found.title == "The Lantern Keeper"
    assert ctx.catalog.find_streamable(lantern_media(ctx)).anime_id == found.anime_id     # remembered


def test_back_on_hianime_the_show_moves_over_with_its_progress(ctx):
    hianime_down(ctx)
    found = ctx.catalog.find_streamable(lantern_media(ctx))
    ctx.store.record_progress(found.anime_id, "3", 300, 1420)
    del ctx.catalog.hianime.search, ctx.catalog.hianime.episodes                       # hianime is back
    anime_id, _title, eps = ctx.catalog.episodes_for(found.anime_id, found.title)
    assert anime_id == slug(SHOWS[1][0], 1) and eps[0].episode_id == "10001"          # hianime's ids again
    assert "3" in ctx.store.show_progress(anime_id) and ctx.store.get_show(found.anime_id) is None


# -- Miruro down (hianime up) ----------------------------------------------------------------

def test_miruro_down_changes_nothing_while_hianime_answers(ctx):
    ctx.catalog.miruro.down = True
    results = ctx.catalog.search_rated("Lantern")
    assert [r.anime_id for r in results] == [slug(SHOWS[1][0], 1)]
    found = ctx.catalog.find_streamable(lantern_media(ctx))
    assert found.anime_id == slug(SHOWS[1][0], 1)
    assert ctx.catalog.miruro.searched == []                                          # never asked


# -- both down ---------------------------------------------------------------------------------

def test_both_down_search_says_hianime_cant_be_reached(ctx):
    hianime_down(ctx)
    ctx.catalog.miruro.down = True
    with pytest.raises(SiteUnreachable) as err:
        ctx.catalog.search_rated("Lantern")
    assert str(err.value) == UNREACHABLE_MESSAGE


def test_both_down_opening_a_card_fails_without_saying_its_not_on_hianime(ctx):
    hianime_down(ctx)
    ctx.catalog.miruro.down = True
    with pytest.raises(SiteUnreachable):
        ctx.catalog.find_streamable(lantern_media(ctx))
    del ctx.catalog.hianime.search, ctx.catalog.hianime.episodes                       # hianime is back
    assert ctx.catalog.find_streamable(lantern_media(ctx)).anime_id == slug(SHOWS[1][0], 1)


def test_both_down_a_show_from_miruro_says_so_and_never_asks_ani_cli(ctx):
    hianime_down(ctx)
    found = ctx.catalog.find_streamable(lantern_media(ctx))
    ctx.catalog.miruro.down = True
    got = play(ctx, found.anime_id, found.title, "1")
    assert "Miruro didn't answer" in got["error"] and ctx.bridge.requests == []


# -- the whole way, on screen -------------------------------------------------------------------

def test_hianime_down_search_open_and_play_in_the_window(win):
    hianime_down(win.ctx)
    win.ctx.catalog.miruro = FakeMiruro()
    win.go(win.search)
    win.search.box.setText("lantern")
    assert pump(lambda: win.search.grid.cards.cards() and not win.search.grid.cards.is_loading(), timeout=3)
    cards = win.search.grid.cards.cards()
    assert [c.title for c in cards] == ["The Lantern Keeper"]
    assert win.search.status.text() == "1 result for “lantern”"
    win.open_item(cards[0].payload)
    assert pump(lambda: win.detail.grid.model_.items)
    assert len(win.detail.grid.model_.items) == 12
    win.detail.play("3")
    assert pump(lambda: win.ctx.player.launched)
    assert win.ctx.player.launched[-1][0].url == "https://miruro-cdn.example/m1/3.m3u8"
    assert win.ctx.bridge.requests == []


# -- forcing it, for testing on a real Mac ---------------------------------------------------------

def test_anigui_source_miruro_makes_hianime_unreachable_without_asking_it(monkeypatch):
    from core import privacy

    def hianime_requests():
        return sum(count for host, count, _t, _d in privacy.LOG.snapshot() if host.startswith("hianime."))
    monkeypatch.setenv("ANIGUI_SOURCE", "miruro")
    before = hianime_requests()
    with pytest.raises(SiteUnreachable):
        HianimeClient(curl="/nonexistent/curl").search("frieren")
    assert hianime_requests() == before                                             # nothing left the Mac
