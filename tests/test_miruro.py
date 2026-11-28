"""Miruro, the second source (3.0): reading its pages, picking streams, and the fallbacks."""

import pytest

from core import miruro
from core.ani_cli import StreamInfo, origin_header
from core.jsobj import Ref, parse_at
from core.miruro import MiruroClient, MiruroError, MiruroShow, candidates, parse_search
from core.player import build_player_command, embedded_options

# Shaped like miruro.cx's pages (November 2026): JavaScript, not JSON.
SEARCH = ('<script>const data={items:[{id:"kaiID123",external_ids:{mal:["6033"],anilist:["6033"],tvdb:["88031"]},'
          'title:{romaji:"Dragon Ball Kai",english:"Dragon Ball Z Kai",native:"x"},format:"TV",episode_count:97,'
          'episode_counts:{raw:97,sub:97,dub:95},next_airing:null},'
          '{id:"finalID",external_ids:{mal:["20635"],anilist:["20635"]},title:{romaji:"Kai Final",english:null},'
          'episode_counts:{raw:69,sub:69,dub:null}}],entityItems:[]};</script>')

WATCH = ('<script>var c=[],f=[];c[0]={language:"es",label:"Spanish",file:"https://subs.example/es.vtt"};'
         'c[1]={language:"en",label:"English",file:"https://subs.example/en.vtt",default:true};'
         'f[0]={language:"en",label:"English",file:"https://subs.example/dub-en.vtt"};'
         'x={tracks:[{track:"ssub",providers:['
         '{provider:"sun",skipTimes:b,servers:[{server:"icarus-2-1",headers:{Origin:"https://ultracloud.example",'
         'Referer:"https://ultracloud.example/"},embed:null,streams:[{url:"https://cdn-a.example/m/one.m3u8",'
         'format:"hls",quality:null}]},{server:"vault-6",headers:{Origin:"https://ultracloud.example",'
         'Referer:"https://ultracloud.example/"},streams:[{url:"https://cdn-b.example/m/two.m3u8",format:"hls"}]}],'
         'subtitles:[{language:"en",label:"English",file:"https://subs.example/sun-en.vtt",format:"vtt",default:true}]},'
         '{provider:"bee",servers:[{server:"HD-1",headers:{Referer:"https://megaplay.example/"},'
         'streams:[{url:"https://cdn-c.example/master.m3u8?token=a.b",format:"hls"}]}],subtitles:c}]},'
         '{track:"dub",providers:[{provider:"bee",servers:[{server:"HD-1",headers:{Referer:"https://megaplay.example/"},'
         'streams:[{url:"https://cdn-c.example/dub.m3u8",format:"hls"}]}],subtitles:f}]},'
         '{track:"sub",providers:[]}],config:{sun:{}}};</script>')

MASTER = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=854x480
480.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=4000000,RESOLUTION=1920x1080
1080.m3u8
"""


def test_jsobj_reads_unquoted_keys_variables_and_nesting():
    text = 'x={a:1,b:"two",c:[true,false,null,void 0],d:{e:Ref1,"f g":-2.5},h:\'it\\\'s\'};'
    value, end = parse_at(text, 2)
    assert value == {"a": 1, "b": "two", "c": [True, False, None, None], "d": {"e": Ref("Ref1"), "f g": -2.5},
                     "h": "it's"}
    assert text[end] == ";"
    with pytest.raises(ValueError):
        parse_at("{a:", 0)


def test_search_matches_by_anilist_id_with_episode_counts():
    shows = parse_search(SEARCH)
    assert shows[0] == MiruroShow("kaiID123", 6033, 6033, "Dragon Ball Z Kai", 97, 95)
    assert shows[1].title == "Kai Final" and shows[1].dub_episodes == 0


def test_sub_prefers_soft_subs_and_english_subtitles_even_from_variables():
    found = candidates(WATCH, dub=False)
    assert [(c.track, c.provider, c.server) for c in found] == [
        ("ssub", "sun", "icarus-2-1"), ("ssub", "sun", "vault-6"), ("ssub", "bee", "HD-1")]
    assert found[0].origin == "https://ultracloud.example" and found[0].referrer == "https://ultracloud.example/"
    assert found[0].subtitle == "https://subs.example/sun-en.vtt"
    assert found[2].subtitle == "https://subs.example/en.vtt"            # c[1], the default English one
    assert found[2].origin == "https://megaplay.example"                  # from the Referer when no Origin is given


def test_dub_uses_the_dub_track():
    found = candidates(WATCH, dub=True)
    assert [c.url for c in found] == ["https://cdn-c.example/dub.m3u8"]
    assert found[0].subtitle == "https://subs.example/dub-en.vtt"


class FakeMiruro(MiruroClient):
    def __init__(self, pages, memory=None):
        super().__init__(curl="curl", memory=memory)
        self.pages, self.asked = pages, []

    def fetch(self, url, referrer=None, origin=None):
        self.asked.append((url, referrer, origin))
        page = self.pages.get(url)
        return (200, page) if page is not None else (404, "")


def test_resolve_tries_the_next_server_when_one_fails():
    client = FakeMiruro({
        miruro.SEARCH_URL.format("Dragon%20Ball%20Z%20Kai"): SEARCH,
        miruro.WATCH_URL.format("kaiID123", "3"): WATCH,
        "https://cdn-b.example/m/two.m3u8": MASTER,          # the first server's link is dead (404)
    })
    show = client.show_for(6033, "Dragon Ball Z Kai")
    r = client.resolve(show, show_title="Dragon Ball Z Kai", episode="3")
    info = r.info
    assert info.url == "https://cdn-b.example/m/1080.m3u8"
    assert info.referrer == "https://ultracloud.example/" and info.origin == "https://ultracloud.example"
    assert info.subtitle_url == "https://subs.example/sun-en.vtt" and info.title == "Dragon Ball Z Kai Episode 3"
    assert client.asked[-1] == ("https://cdn-b.example/m/two.m3u8", "https://ultracloud.example/", "https://ultracloud.example")
    assert client.show_for(6033, "anything") is show                  # remembered: no second search
    assert sum(1 for u, _r, _o in client.asked if "/search" in u) == 1


def test_a_show_that_isnt_there_says_so():
    client = FakeMiruro({miruro.SEARCH_URL.format("Nope"): SEARCH})
    with pytest.raises(MiruroError, match="isn't on Miruro"):
        client.show_for(999, "Nope")


def test_origin_reaches_every_player_and_is_checked():
    info = StreamInfo("https://cdn.example/a.m3u8", "https://r.example/", "T", origin="https://ultracloud.example")
    assert origin_header(info) == "Origin: https://ultracloud.example"
    opts, _url = embedded_options(info, "T")
    assert opts["http-header-fields"] == "Origin: https://ultracloud.example"
    assert "--http-header-fields=Origin: https://ultracloud.example" in build_player_command("mpv", "mpv", info, "T")
    assert "--mpv-http-header-fields=Origin: https://ultracloud.example" in build_player_command("iina", "iina", info, "T")
    for bad in ("https://a.example,Cookie: x", "javascript:x", "https://a.example/path", "https://a.example\nX: y"):
        assert origin_header(StreamInfo("https://cdn.example/a.m3u8", None, "T", origin=bad)) is None


KAI_PAGES = {
    miruro.SEARCH_URL.format("Dragon%20Ball%20Z%20Kai"): SEARCH,
    **{miruro.WATCH_URL.format("kaiID123", ep): WATCH for ep in ("3", "4", "5")},
    "https://cdn-c.example/master.m3u8?token=a.b": MASTER,
}


class Refusing(FakeMiruro):
    """Provider "sun" (cdn-a, cdn-b) refuses with 403; "bee" (cdn-c) works unless told to refuse."""
    refuse = ("cdn-a", "cdn-b")

    def fetch(self, url, referrer=None, origin=None):
        if any(host in url for host in self.refuse):
            self.asked.append((url, referrer, origin))
            return 403, "Forbidden"
        return super().fetch(url, referrer, origin)

    def streams_tried(self, episode):
        client_show = self.show_for(6033, "Dragon Ball Z Kai")
        self.asked.clear()
        try:
            self.resolve(client_show, show_title="Kai", episode=episode)
        except MiruroError:
            pass
        return [u for u, _r, _o in self.asked if "watch" not in u]


def test_a_refusing_provider_goes_last_and_the_working_one_first():
    pages = KAI_PAGES
    client = Refusing(pages)
    show = client.show_for(6033, "Dragon Ball Z Kai")
    r = client.resolve(show, show_title="Kai", episode="3")
    assert r.info.url.startswith("https://cdn-c.example/") and r.info.referrer == "https://megaplay.example/"
    client.asked.clear()
    client.resolve(show, show_title="Kai", episode="4")
    streams = [u for u, _r, _o in client.asked if "watch" not in u]
    assert streams == ["https://cdn-c.example/master.m3u8?token=a.b"]      # straight to the provider that worked


def test_failures_people_see_are_plain():
    client = FakeMiruro({miruro.SEARCH_URL.format("Dragon%20Ball%20Z%20Kai"): SEARCH,
                         miruro.WATCH_URL.format("kaiID123", "3"): WATCH})       # every stream link is dead
    show = client.show_for(6033, "Dragon Ball Z Kai")
    for episode in ("3", "4"):                                                 # 4: the page itself is missing
        with pytest.raises(MiruroError) as err:
            client.resolve(show, show_title="Kai", episode=episode)
        assert str(err.value) == miruro.UNAVAILABLE and "HTTP" not in str(err.value)


def test_the_working_provider_is_remembered_across_launches_for_a_day(tmp_path, monkeypatch):
    import time
    from core.store import Store
    saved = Store(tmp_path / "anigui.db")
    first = Refusing(KAI_PAGES, memory=saved)
    assert first.streams_tried("3")[-1].startswith("https://cdn-c.example/")      # "bee", after "sun" refused
    next_launch = Refusing(KAI_PAGES, memory=saved)
    assert next_launch.streams_tried("4") == ["https://cdn-c.example/master.m3u8?token=a.b"]
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 25 * 3600)
    a_day_later = Refusing(KAI_PAGES, memory=saved)
    assert a_day_later.streams_tried("5")[0].startswith("https://cdn-a.example/")  # the page's order again


def test_a_remembered_provider_that_refuses_goes_last(tmp_path):
    from core.store import Store
    saved = Store(tmp_path / "anigui.db")
    Refusing(KAI_PAGES, memory=saved).streams_tried("3")                            # remembers "bee"
    client = Refusing(dict(KAI_PAGES), memory=saved)
    client.refuse = ("cdn-a", "cdn-c")                                              # now "bee" refuses, "sun"'s cdn-b works
    client.pages["https://cdn-b.example/m/two.m3u8"] = MASTER
    assert client.streams_tried("4")[0].startswith("https://cdn-c.example/")       # tried first once…
    assert client.streams_tried("5")[0].startswith("https://cdn-a.example/")       # …then last
