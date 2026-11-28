"""After hianime fails to answer, it's treated as down for 3 minutes (2.1.0): search, opening a
show and Play go straight to Miruro instead of waiting on hianime again."""

import pytest

from core.hianime import FetchResult, HianimeClient, SiteUnreachable
from test_miruro_search import FakeMiruro
from test_step4 import pump  # noqa: F401
from ui import playback
from ui_fakes import SHOWS, fake_context, slug

TIMED_OUT = FetchResult(28, None, "")
SEARCH_PAGE = ('<div class="film-poster"><img data-src="https://img.example/a.jpg" class="film-poster-img"></div>'
               '<div class="film-detail"><h3 class="film-name"><a href="/the-lantern-keeper-1001" '
               'title="The Lantern Keeper">The Lantern Keeper</a></h3></div>')


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class ScriptedHianime(HianimeClient):
    """hianime that answers from a script: each request takes the next answer, or a timeout."""

    def __init__(self, *answers):
        super().__init__(curl="curl")
        self.answers, self.asked = list(answers), []

    def fetch(self, url, referer=None):
        self.asked.append(url)
        return self.answers.pop(0) if self.answers else TIMED_OUT


@pytest.fixture
def clock(monkeypatch):
    import time
    c = Clock()
    monkeypatch.setattr(time, "monotonic", c)
    return c


def test_after_a_timeout_hianime_isnt_asked_for_three_minutes(clock):
    client = ScriptedHianime(TIMED_OUT, FetchResult(0, 200, SEARCH_PAGE))
    with pytest.raises(SiteUnreachable):
        client.search("lantern")
    clock.now += 179
    with pytest.raises(SiteUnreachable, match="Can't reach hianime"):
        client.search("lantern")
    assert len(client.asked) == 1                                       # the second search sent nothing
    clock.now += 2
    assert [r.title for r in client.search("lantern")] == ["The Lantern Keeper"]
    assert len(client.asked) == 2 and not client.is_down()


def test_a_failing_video_server_doesnt_count_as_hianime_down(clock):
    client = ScriptedHianime(TIMED_OUT, FetchResult(0, 200, SEARCH_PAGE))
    with pytest.raises(SiteUnreachable):
        client._get("https://video-server.example/embed/1")
    assert not client.is_down()
    assert client.search("lantern")[0].title == "The Lantern Keeper"


@pytest.fixture
def ctx(tmp_path, clock):
    c = fake_context(tmp_path)
    c.catalog.hianime = ScriptedHianime()                               # every request times out
    c.catalog.miruro = FakeMiruro()
    yield c
    c.runner.wait(2000)
    c.store.close()


def test_search_and_opening_a_show_skip_hianime_while_its_down(ctx):
    first = ctx.catalog.search_rated("Lantern")
    assert [r.anime_id for r in first] == ["anilist:501"] and len(ctx.catalog.hianime.asked) == 1
    again = ctx.catalog.search_rated("Starfall")
    found = ctx.catalog.find_streamable(ctx.catalog.anilist.media(503))
    saved = slug(SHOWS[0][0], 0)
    ctx.store.set_anilist_match(saved, 500, 1.0)
    eps = ctx.catalog.episodes(saved)
    assert [r.anime_id for r in again] == ["anilist:500"] and found.anime_id == "anilist:503"
    assert eps[0].episode_id == "miruro:1"                               # its episode list from Miruro
    assert len(ctx.catalog.hianime.asked) == 1                          # hianime was asked once in all


def test_play_skips_hianime_and_ani_cli_while_hianime_is_down(ctx):
    saved = slug(SHOWS[0][0], 0)
    ctx.store.set_anilist_match(saved, 500, 1.0)
    with pytest.raises(SiteUnreachable):
        ctx.catalog.hianime.search("anything")                          # hianime just timed out
    ctx.catalog.miruro.down = True
    res = playback.StreamResolver(ctx)
    got = {}
    res.prepare(saved, SHOWS[0][0], "1", on_ready=lambda i: got.setdefault("info", i),
                on_fail=lambda m: got.setdefault("error", m))
    assert pump(lambda: got, 5)
    assert "Miruro didn't answer" in got["error"] and ctx.bridge.requests == []
    assert len(ctx.catalog.hianime.asked) == 1
