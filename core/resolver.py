"""Finding an episode's stream inside AniGUI (3.0), instead of running ani-cli for every Play.

A port of ani-cli 5.1.8's `hianime_m3u8` and `select_quality`. ani-cli searches the show by
title and lists its episodes on every run before it gets here; AniGUI already knows the show
and has its episode list (with hianime's episode ids), so a Play needs three requests:

1. the episode's servers (hianime.fm), for the ZokoAnime embed in the right mode (sub/dub)
2. the embed page, which carries the player's settings as an obfuscated blob
3. the master playlist, for the quality variants and a separate audio track

Requests go through HianimeClient, so the same curl binary and TLS settings as ani-cli are
used and Cloudflare sees the same traffic. The result is the same StreamInfo ani-cli's capture
gives (link, Referer, title, audio, subtitles), so the rest of the app can't tell them apart.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from urllib.parse import urljoin

from .ani_cli import StreamInfo, is_web_url
from .hianime import BASE_URL, HianimeClient, HianimeError

SERVERS_URL = BASE_URL + "/api/theme/episode/servers?episodeId={}"
_KEY = b"otaku-embed-v1"

_SERVER = re.compile(r'data-type="(sub|dub)".*data-server-name="ZokoAnime".*data-hash="([^"]*)"')
_BLOB = re.compile(r'window\.__P="([^"]*)"')
_MAL = re.compile(r"/mal/([0-9]+)/")
_RESOLUTION = re.compile(r"RESOLUTION=\d+x(\d+)")
_AUDIO = re.compile(r'^#EXT-X-MEDIA:TYPE=AUDIO,.*DEFAULT=YES.*URI="([^"]*)"')


class ResolveError(HianimeError):
    """No stream for this episode in this mode (or the page wasn't what we expect)."""


@dataclass(frozen=True)
class Resolved:
    info: StreamInfo
    mal_id: int | None
    qualities: tuple[str, ...]          # e.g. ("1080p", "720p", "360p"), best first


def deobfuscate(blob: str) -> str:
    """The embed page's settings: base64 of the JSON XOR "otaku-embed-v1" (ani-cli's
    deobfuscate_blob, which spells each byte as octal for printf)."""
    try:
        data = base64.b64decode(blob + "=" * (-len(blob) % 4))
    except (binascii.Error, ValueError) as exc:
        raise ResolveError("The player's settings couldn't be read.") from exc
    return bytes(b ^ _KEY[i % len(_KEY)] for i, b in enumerate(data)).decode("utf-8", "replace")


def embed_for(servers_page: str, mode: str) -> str:
    """The ZokoAnime embed address for sub or dub (the only player ani-cli understands)."""
    page = servers_page.replace('\\"', '"').replace("server-item", "\nserver-item")
    for line in page.split("\n"):
        m = _SERVER.search(line)
        if m and m.group(1) == mode:
            try:
                embed = base64.b64decode(m.group(2) + "=" * (-len(m.group(2)) % 4)).decode("utf-8", "replace").strip()
            except (binascii.Error, ValueError):
                continue
            if is_web_url(embed):
                return embed
    raise ResolveError(f"No {'dubbed' if mode == 'dub' else 'subtitled'} version of this episode was found.")


def player_settings(embed_page: str) -> dict:
    m = _BLOB.search(embed_page)
    if not m:
        raise ResolveError("The video page didn't have a player.")
    text = deobfuscate(m.group(1))
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict):
        return data
    # ani-cli reads it with sed; keep working if the JSON is ever slightly off
    src = re.search(r'"src":"([^"]*\.m3u8[^"]*)"', text)
    return {"src": src.group(1).replace("\\/", "/")} if src else {}


def master_and_subs(settings: dict) -> tuple[str, str | None]:
    master = settings.get("src") if isinstance(settings.get("src"), str) else None
    if not master:
        for value in settings.values():          # tolerate {"sources":[{"src":...}]} shapes
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict) and isinstance(item.get("src"), str) and ".m3u8" in item["src"]:
                        master = item["src"]
                        break
            if master:
                break
    if not master or ".m3u8" not in master or not is_web_url(master):
        raise ResolveError("The player didn't give a stream.")
    subs = None
    tracks = settings.get("subtitles")
    if isinstance(tracks, list):
        default = [t for t in tracks if isinstance(t, dict) and t.get("default") is True]
        if default and isinstance(default[0].get("src"), str) and is_web_url(default[0]["src"]):
            subs = default[0]["src"]
    return master, subs


def variants(playlist: str, master: str) -> tuple[list[tuple[str, str]], str | None]:
    """[(quality, url)] best first, and the default separate audio track if there is one."""
    lines = [ln.strip() for ln in playlist.splitlines()]
    found: list[tuple[int, int, str, str]] = []
    audio = None
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF"):
            url = next((n for n in lines[i + 1:] if n and not n.startswith("#")), None)
            if not url:
                continue
            m = _RESOLUTION.search(line)
            height = int(m.group(1)) if m else 0
            label = f"{height}p" if height else "auto"
            found.append((height, len(found), label, urljoin(master, url)))
        elif audio is None:
            m = _AUDIO.search(line)
            if m:
                audio = urljoin(master, m.group(1))
    # ani-cli: sort -g -r -s (numeric, highest first, ties keep their order)
    found.sort(key=lambda f: (-f[0], f[1]))
    return [(label, url) for _h, _i, label, url in found if is_web_url(url)], audio


def select_quality(links: list[tuple[str, str]], quality: str) -> str:
    if not links:
        raise ResolveError("The stream had no video.")
    if quality == "worst":
        numbered = [u for q, u in links if q[:-1].isdigit()]
        return numbered[-1] if numbered else links[0][1]
    if quality not in ("best", ""):
        for q, u in links:
            if quality in q:
                return u
    return links[0][1]


class Resolver:
    def __init__(self, client: HianimeClient | None = None) -> None:
        self.client = client or HianimeClient()

    def resolve(self, episode_id: str, *, show_title: str, episode: str, dub: bool = False,
                quality: str = "best") -> Resolved:
        mode = "dub" if dub else "sub"
        embed = embed_for(self.client._get(SERVERS_URL.format(episode_id)), mode)
        referrer = re.sub(r"^(https?://[^/]*).*$", r"\1/", embed)
        mal = _MAL.search(embed)
        master, subs = master_and_subs(player_settings(self.client._get(embed)))
        links, audio = variants(self.client._get(master, referer=referrer), master)
        url = select_quality(links, quality)
        info = StreamInfo(url, referrer, f"{show_title} Episode {episode}", audio, subs, ())
        return Resolved(info, int(mal.group(1)) if mal else None, tuple(q for q, _u in links))
