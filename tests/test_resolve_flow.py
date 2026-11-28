"""Play's stream lookup (3.0): inside AniGUI first, ani-cli as the fallback, links warmed ahead."""

import pytest

from core.ani_cli import StreamInfo
from core.miruro import MiruroError, MiruroShow
from core.resolver import Resolved, ResolveError
from test_step4 import pump, win  # noqa: F401
from ui import playback
from ui_fakes import SHOWS, fake_context, slug

SHOW = slug(SHOWS[0][0], 0)
TITLE = SHOWS[0][0]


class FakeResolver:
    def __init__(self):
        self.calls = []
        self.fail: str | None = None
        self.no_dub = False

    def resolve(self, episode_id, *, show_title, episode, dub=False, quality="best"):
        self.calls.append((episode_id, episode, dub, quality))
        if self.fail:
            raise ResolveError(self.fail)
        if dub and self.no_dub:
            raise ResolveError("No dubbed version of this episode was found.")
        info = StreamInfo(f"https://zoko.example/{episode_id}/{'dub' if dub else 'sub'}.m3u8",
                          "https://embed.zoko.example/", f"{show_title} Episode {episode}",
                          subtitle_url="https://zoko.example/en.vtt")
        return Resolved(info, 52991, ("1080p", "720p"))


@pytest.fixture
def setup(tmp_path):
    ctx = fake_context(tmp_path)
    res = playback.StreamResolver(ctx)
    fake = FakeResolver()
    res._in_app = fake
    yield ctx, res, fake
    ctx.runner.wait(2000)
    ctx.store.close()


def play(res, episode="3"):
    got = {}
    job = res.prepare(SHOW, TITLE, episode, on_ready=lambda i: got.setdefault("info", i),
                      on_fail=lambda m: got.setdefault("error", m))
    assert pump(lambda: got, 5)
    return job, got


def test_play_finds_the_stream_inside_anigui(setup):
    ctx, res, fake = setup
    job, got = play(res)
    assert got["info"].url == "https://zoko.example/10003/sub.m3u8"
    assert fake.calls == [("10003", "3", False, "best")]          # the episode id from the show's list
    assert ctx.bridge.requests == []                                # ani-cli never ran


def test_ani_cli_takes_over_when_the_in_app_way_fails(setup, capsys):
    ctx, res, fake = setup
    fake.fail = "The video page didn't have a player."
    job, got = play(res)
    assert got["info"].url.startswith("https://cdn.example/fake")  # FakeBridge = ani-cli
    assert len(ctx.bridge.requests) == 1 and job.in_app_failed
    assert "asking ani-cli" in capsys.readouterr().out


def test_no_dub_plays_the_sub_inside_anigui(setup):
    ctx, res, fake = setup
    ctx.set_pref("dub", True)
    fake.no_dub = True
    job, got = play(res)
    assert [c[2] for c in fake.calls] == [True, False]
    assert got["info"].url.endswith("/sub.m3u8") and job.fell_back_to_sub
    assert ctx.bridge.requests == []


def test_a_warmed_link_starts_without_asking_again(setup):
    ctx, res, fake = setup
    res.warm(SHOW, TITLE, "5")
    assert pump(lambda: res.cached_link(SHOW, "5", False, "best") is not None, 5)
    assert len(fake.calls) == 1
    res.warm(SHOW, TITLE, "5")                    # already there: nothing new
    job, got = play(res, "5")
    assert got["info"].url.endswith("10005/sub.m3u8") and len(fake.calls) == 1


def test_old_links_are_looked_up_again(setup, monkeypatch):
    ctx, res, fake = setup
    play(res, "4")
    key = (SHOW, "4", False, "best")
    when, info = res._links[key]
    res._links[key] = (when - playback.LINK_TTL_S - 1, info)
    play(res, "4")
    assert len(fake.calls) == 2


def test_ani_cli_only_when_asked(setup, monkeypatch):
    ctx, res, fake = setup
    monkeypatch.setenv("ANIGUI_RESOLVER", "ani-cli")
    job, got = play(res)
    assert fake.calls == [] and len(ctx.bridge.requests) == 1
    res.warm(SHOW, TITLE, "6")
    assert fake.calls == []


def test_an_episode_the_list_doesnt_have_goes_to_ani_cli(setup):
    ctx, res, fake = setup
    job, got = play(res, "99")
    assert fake.calls == [] and len(ctx.bridge.requests) == 1


def test_the_show_page_warms_its_resume_episode_and_rested_episodes(win, monkeypatch):
    from test_step4 import _show
    warmed = []
    monkeypatch.setattr(win.playback.resolver, "warm", lambda a, t, e: warmed.append((a, e)))
    win.open_item(win.ctx.store.get_show(SHOW) or _show(win, SHOW, TITLE))
    assert pump(lambda: warmed, 5)
    assert warmed[0][0] == SHOW
    win.detail.grid.episodeRested.emit("2")
    assert (SHOW, "2") in warmed


# -- Miruro, when hianime fails (3.0) ------------------------------------------------------------

class FakeMiruroSource:
    def __init__(self):
        self.resolved = []
        self.fail: str | None = None

    def show_for(self, anilist_id, title):
        return MiruroShow("mid", anilist_id, None, title, 12, 12)

    def episode_numbers(self, show, dub=False):
        return [str(n) for n in range(1, 13)]

    def resolve(self, show, *, show_title, episode, dub=False, quality="best"):
        self.resolved.append((show.anilist_id, episode, dub))
        if self.fail:
            raise MiruroError(self.fail)
        info = StreamInfo(f"https://miruro-cdn.example/{episode}.m3u8", "https://ultracloud.example/",
                          f"{show_title} Episode {episode}", origin="https://ultracloud.example")
        return Resolved(info, None, ("1080p",))


@pytest.fixture
def with_miruro(setup):
    ctx, res, fake = setup
    ctx.store.set_anilist_match(SHOW, 6033, 1.0)
    src = FakeMiruroSource()
    ctx.catalog.miruro = src
    return ctx, res, fake, src


def test_hianime_failing_plays_from_miruro(with_miruro):
    ctx, res, fake, src = with_miruro
    fake.fail = "The video page didn't have a player."
    job, got = play(res)
    assert got["info"].url == "https://miruro-cdn.example/3.m3u8" and got["info"].origin == "https://ultracloud.example"
    assert src.resolved == [(6033, "3", False)] and ctx.bridge.requests == []
    assert "Miruro" in job.found_by


def test_hianime_down_lists_episodes_from_miruro_and_plays_them(with_miruro):
    from core.hianime import SiteUnreachable
    ctx, res, fake, src = with_miruro

    def down(_anime_id):
        raise SiteUnreachable("hianime is down")
    ctx.catalog.hianime.episodes = down
    eps = ctx.catalog.episodes(SHOW)
    assert [e.number for e in eps][:3] == ["1", "2", "3"] and eps[0].episode_id == "miruro:1"
    job, got = play(res, "4")
    assert got["info"].url.endswith("/4.m3u8") and fake.calls == []      # straight to Miruro
    assert src.resolved == [(6033, "4", False)]


def test_no_anilist_match_means_ani_cli_as_before(setup):
    ctx, res, fake = setup
    fake.fail = "The video page didn't have a player."
    ctx.catalog.miruro = FakeMiruroSource()
    job, got = play(res)
    assert len(ctx.bridge.requests) == 1        # no AniList id: Miruro can't be asked, ani-cli plays it


# -- Miruro first (2.1.0) ------------------------------------------------------------------------

def test_miruro_answers_first_and_hianime_isnt_asked(with_miruro):
    ctx, res, fake, src = with_miruro
    job, got = play(res)
    assert got["info"].url == "https://miruro-cdn.example/3.m3u8" and job.found_by == "inside AniGUI (Miruro)"
    assert fake.calls == [] and ctx.bridge.requests == []


def test_miruro_failing_plays_from_hianime(with_miruro):
    ctx, res, fake, src = with_miruro
    src.fail = "Miruro's streams for this episode didn't work."
    job, got = play(res)
    assert got["info"].url == "https://zoko.example/10003/sub.m3u8" and job.found_by == "inside AniGUI (hianime)"
    assert src.resolved == [(6033, "3", False)] and ctx.bridge.requests == []


def test_both_failing_hands_the_episode_to_ani_cli(with_miruro):
    ctx, res, fake, src = with_miruro
    src.fail = "Miruro's streams for this episode didn't work."
    fake.fail = "The video page didn't have a player."
    job, got = play(res)
    assert len(ctx.bridge.requests) == 1 and job.found_by == "ani-cli (fallback)"


def test_anigui_source_hianime_asks_hianime_first(with_miruro, monkeypatch):
    ctx, res, fake, src = with_miruro
    monkeypatch.setenv("ANIGUI_SOURCE", "hianime")
    job, got = play(res)
    assert got["info"].url == "https://zoko.example/10003/sub.m3u8" and src.resolved == []


def test_warming_keeps_miruros_link_for_play(with_miruro):
    ctx, res, fake, src = with_miruro
    res.warm(SHOW, TITLE, "5")
    assert pump(lambda: res.cached_link(SHOW, "5", False, "best"), 5)
    job, got = play(res, "5")
    assert got["info"].url == "https://miruro-cdn.example/5.m3u8" and job.found_by == "ready (warmed)"
    assert src.resolved == [(6033, "5", False)]                                   # looked up once
