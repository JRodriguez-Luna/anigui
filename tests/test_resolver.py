"""The in-app resolver (3.0): same answers as ani-cli 5.1.8's hianime_m3u8 + select_quality."""

import base64
import json

import pytest

from core import resolver
from core.hianime import FetchResult, HianimeClient
from core.resolver import (ResolveError, Resolver, deobfuscate, embed_for, master_and_subs, player_settings,
                           select_quality, variants)

EMBED = "https://embed.zoko.example/e/abc123/mal/52991/ep/5"
MASTER = "https://cdn.zoko.example/hls/abc/master.m3u8?t=1"


def obfuscate(text: str) -> str:
    raw = text.encode()
    return base64.b64encode(bytes(b ^ resolver._KEY[i % len(resolver._KEY)] for i, b in enumerate(raw))).decode()


def servers_page(sub_hash: str | None, dub_hash: str | None = None) -> str:
    items = []
    if sub_hash:
        items.append(f'<div class="server-item" data-type="sub" data-id="1" data-server-name="ZokoAnime" data-hash="{sub_hash}">Zoko</div>')
        items.append('<div class="server-item" data-type="sub" data-id="2" data-server-name="Other" data-hash="eHh4">Other</div>')
    if dub_hash:
        items.append(f'<div class="server-item" data-type="dub" data-id="3" data-server-name="ZokoAnime" data-hash="{dub_hash}">Zoko</div>')
    # served as JSON, so the HTML's quotes come escaped (\"), like hianime's API
    return json.dumps({"status": True, "html": "".join(items)})


SETTINGS = {
    "src": MASTER,
    "subtitles": [
        {"src": "https://cdn.zoko.example/subs/es.vtt", "label": "Spanish", "default": False},
        {"src": "https://cdn.zoko.example/subs/en.vtt", "label": "English", "default": True},
    ],
}

PLAYLIST = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Japanese",DEFAULT=YES,URI="audio/ja.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,AUDIO="aud"
360/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080,AUDIO="aud"
1080/index.m3u8
#EXT-X-I-FRAME-STREAM-INF:BANDWIDTH=90000,URI="iframes.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720,AUDIO="aud"
https://cdn2.zoko.example/720/index.m3u8
"""


def b64(s: str) -> str:
    return base64.b64encode(s.encode()).decode()


def test_deobfuscate_round_trips_the_players_settings():
    text = json.dumps(SETTINGS)
    assert deobfuscate(obfuscate(text)) == text


def test_the_zoko_embed_is_picked_for_the_right_mode():
    page = servers_page(b64(EMBED), b64(EMBED.replace("abc123", "dub999")))
    assert embed_for(page, "sub") == EMBED
    assert "dub999" in embed_for(page, "dub")
    with pytest.raises(ResolveError, match="dubbed"):
        embed_for(servers_page(b64(EMBED)), "dub")


def test_player_settings_give_the_master_and_the_default_subtitles():
    page = f'<html><script>window.__P="{obfuscate(json.dumps(SETTINGS))}";</script></html>'
    master, subs = master_and_subs(player_settings(page))
    assert master == MASTER and subs.endswith("/en.vtt")
    with pytest.raises(ResolveError):
        player_settings("<html>nothing here</html>")


def test_variants_best_first_relative_links_resolved_and_audio_found():
    links, audio = variants(PLAYLIST, MASTER)
    assert [q for q, _ in links] == ["1080p", "720p", "360p"]
    assert links[0][1] == "https://cdn.zoko.example/hls/abc/1080/index.m3u8"
    assert links[1][1] == "https://cdn2.zoko.example/720/index.m3u8"
    assert audio == "https://cdn.zoko.example/hls/abc/audio/ja.m3u8"


def test_quality_choice_matches_ani_cli():
    links, _ = variants(PLAYLIST, MASTER)
    assert select_quality(links, "best").endswith("/1080/index.m3u8")
    assert select_quality(links, "worst").endswith("/360/index.m3u8")
    assert select_quality(links, "720").endswith("/720/index.m3u8")
    assert select_quality(links, "480").endswith("/1080/index.m3u8")     # not there: best


class FakeClient(HianimeClient):
    def __init__(self, pages: dict[str, str]) -> None:
        self.curl, self.timeout = "curl", 10
        self.pages = pages
        self.asked: list[tuple[str, str | None]] = []

    def fetch(self, url, referer=None):
        self.asked.append((url, referer))
        if url not in self.pages:
            return FetchResult(0, 404, "not found")
        return FetchResult(0, 200, self.pages[url])


def test_three_requests_and_the_same_streaminfo_ani_cli_gives():
    client = FakeClient({
        resolver.SERVERS_URL.format("777"): servers_page(b64(EMBED)),
        EMBED: f'<script>window.__P="{obfuscate(json.dumps(SETTINGS))}"</script>',
        MASTER: PLAYLIST,
    })
    r = Resolver(client).resolve("777", show_title="Starfall Academy", episode="5")
    assert len(client.asked) == 3
    assert client.asked[2] == (MASTER, "https://embed.zoko.example/")     # the stream wants the embed as Referer
    info = r.info
    assert info.url.endswith("/1080/index.m3u8")
    assert info.referrer == "https://embed.zoko.example/"
    assert info.title == "Starfall Academy Episode 5"
    assert info.audio_url.endswith("/audio/ja.m3u8") and info.subtitle_url.endswith("/en.vtt")
    assert r.mal_id == 52991 and r.qualities == ("1080p", "720p", "360p")


def test_hostile_links_are_refused():
    bad = dict(SETTINGS, src="file:///etc/passwd.m3u8")
    with pytest.raises(ResolveError):
        master_and_subs(bad)
    assert embed_for(servers_page(b64("javascript:alert(1)")) + servers_page(b64(EMBED)), "sub") == EMBED
