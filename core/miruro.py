"""Miruro: AniGUI's second source for streams (3.0).

ani-cli moved from hianime to Miruro in 5.2.0 (November 2026). AniGUI keeps hianime first and
falls back to Miruro when hianime fails, so Play keeps working if hianime goes away.

Miruro names shows by its own id; its search results carry each show's AniList id, which
AniGUI already knows, so a show is matched once (by AniList id, never by title alone) and the
match is remembered. An episode page lists every source: tracks (ssub = soft subs, sub, dub),
providers, servers with the Referer/Origin their streams need, HLS links and subtitles. The
data sits in the page as a JavaScript object, read with core.jsobj (nothing is evaluated).

Like ani-cli 5.2.0: the same browser User-Agent; sub prefers soft subs ("ssub") then "sub";
English subtitles, the default one when there are several. Unlike it, AniGUI fetches one
stream's playlist at a time and stops at the first that works, instead of all of them.
"""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass
from urllib.parse import quote

from . import privacy
from .ani_cli import StreamInfo, is_web_url
from .hianime import USER_AGENT, find_curl
from .jsobj import Ref, parse_at
from .resolver import ResolveError, Resolved, select_quality, variants

BASE_URL = "https://miruro.cx"
SEARCH_URL = BASE_URL + "/search?q={}"
WATCH_URL = BASE_URL + "/watch/{}/x?ep={}"
MAX_STREAMS_TRIED = 12
REFUSED_COOLDOWN_S = 10 * 60   # a provider whose servers refused us is tried last for a while
PROVIDER_KEY = "miruro:provider"  # the provider whose stream worked last, saved across launches
PROVIDER_TTL_S = 24 * 3600
_ORIGIN = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d+)?$")
UNAVAILABLE = "Couldn't load this episode right now. Try again in a minute, or try another episode."
_ENGLISH = re.compile(r"^(en(-[A-Za-z]+)?|eng|english)$", re.I)


class MiruroError(ResolveError):
    pass


@dataclass(frozen=True)
class MiruroShow:
    miruro_id: str
    anilist_id: int | None
    mal_id: int | None
    title: str
    sub_episodes: int
    dub_episodes: int


def _first_int(values) -> int | None:
    if isinstance(values, list) and values:
        try:
            return int(str(values[0]))
        except ValueError:
            return None
    return None


def _value_after(page: str, marker: str):
    i = page.find(marker)
    if i < 0:
        return None
    try:
        value, _end = parse_at(page, i + len(marker))
    except ValueError:
        return None
    return value


def parse_search(page: str) -> list[MiruroShow]:
    items = _value_after(page, "items:")
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or not isinstance(it.get("id"), str):
            continue
        ids = it.get("external_ids") if isinstance(it.get("external_ids"), dict) else {}
        title = it.get("title") if isinstance(it.get("title"), dict) else {}
        counts = it.get("episode_counts") if isinstance(it.get("episode_counts"), dict) else {}
        out.append(MiruroShow(
            it["id"], _first_int(ids.get("anilist")), _first_int(ids.get("mal")),
            str(title.get("english") or title.get("romaji") or ""),
            int(counts.get("sub") or it.get("episode_count") or 0), int(counts.get("dub") or 0)))
    return out


def _english_sub(tracks) -> str | None:
    english = [t for t in tracks if isinstance(t, dict) and isinstance(t.get("file"), str)
               and (_ENGLISH.match(str(t.get("language") or "")) or str(t.get("label") or "").lower().startswith("english"))]
    if not english:
        return None
    chosen = next((t for t in english if t.get("default") is True), english[0])
    return chosen["file"] if is_web_url(chosen["file"]) else None


def _hoisted(page: str, name: str) -> list:
    """Subtitles the page stored in a variable (`c[0]={language:"en",...}`)."""
    out = []
    for m in re.finditer(re.escape(name) + r"\[\d+\]=(?=\{)", page):
        try:
            value, _ = parse_at(page, m.end())
        except ValueError:
            continue
        out.append(value)
    return out


@dataclass(frozen=True)
class Candidate:
    track: str
    provider: str
    server: str
    url: str
    referrer: str | None
    origin: str | None
    hls: bool
    quality: str | None
    subtitle: str | None


def candidates(page: str, dub: bool) -> list[Candidate]:
    """Every stream on an episode page for this mode, in the page's order (ani-cli's order)."""
    tracks = _value_after(page, "tracks:")
    if not isinstance(tracks, list):
        raise MiruroError("The episode page had no sources.")
    wanted = ["dub"] if dub else ["ssub", "sub"]
    out: list[Candidate] = []
    for kind in wanted:
        track = next((t for t in tracks if isinstance(t, dict) and t.get("track") == kind), None)
        if not track:
            continue
        for prov in track.get("providers") or []:
            if not isinstance(prov, dict):
                continue
            subs = prov.get("subtitles")
            if isinstance(subs, Ref):
                subs = _hoisted(page, subs.name)
            sub = _english_sub(subs) if isinstance(subs, list) else None
            for srv in prov.get("servers") or []:
                if not isinstance(srv, dict):
                    continue
                headers = srv.get("headers") if isinstance(srv.get("headers"), dict) else {}
                ref = headers.get("Referer") if isinstance(headers.get("Referer"), str) else None
                origin = headers.get("Origin") if isinstance(headers.get("Origin"), str) else None
                if ref and not is_web_url(ref):
                    ref = None
                if origin is None and ref:
                    origin = re.sub(r"^(https?://[^/]+).*$", r"\1", ref)
                if origin and not _ORIGIN.match(origin):
                    origin = None
                for st in srv.get("streams") or []:
                    if not isinstance(st, dict) or not isinstance(st.get("url"), str) or not is_web_url(st["url"]):
                        continue
                    out.append(Candidate(kind, str(prov.get("provider") or ""), str(srv.get("server") or ""),
                                         st["url"], ref, origin, "hls" in str(st.get("format") or ""),
                                         st.get("quality") if isinstance(st.get("quality"), str) else None, sub))
        if out:
            break
    return out


class MiruroClient:
    def __init__(self, curl: str | None = None, timeout: float = 10.0, memory=None) -> None:
        """memory: a Store, to remember the provider that worked across launches (a day)."""
        self.curl = curl or find_curl()
        self.timeout = timeout
        self.memory = memory
        self._shows: dict[int, tuple[float, MiruroShow]] = {}
        self._worked: str | None = memory.cache_get(PROVIDER_KEY) if memory is not None else None
        self._refused: dict[str, float] = {}            # provider -> when its servers refused us

    def fetch(self, url: str, referrer: str | None = None, origin: str | None = None) -> tuple[int | None, str]:
        privacy.LOG.record(url)
        cmd = [self.curl, "-sL", "-A", USER_AGENT, "--max-time", str(int(self.timeout)), "-w", " %{http_code}"]
        if referrer:
            cmd += ["-e", referrer]
        if origin:
            cmd += ["-H", f"Origin: {origin}"]
        cmd.append(url)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout + 5)
        except subprocess.TimeoutExpired:
            return None, ""
        body, _, code = proc.stdout.rpartition(" ")
        status = int(code) if code.isdigit() and code != "000" else None
        return status, body

    def _get(self, url: str, referrer: str | None = None, origin: str | None = None) -> str:
        status, body = self.fetch(url, referrer, origin)
        if status is None:
            raise MiruroError("Miruro didn't answer (check your connection or VPN).")
        if "just a moment" in body[:4000].lower():
            raise MiruroError("Miruro is behind a Cloudflare check right now.")
        if not 200 <= status < 300:
            raise MiruroError(f"Miruro answered HTTP {status}.")
        return body

    # -- shows ---------------------------------------------------------------------------------

    def search(self, query: str) -> list[MiruroShow]:
        return parse_search(self._get(SEARCH_URL.format(quote(query.strip()))))

    def show_for(self, anilist_id: int, title: str) -> MiruroShow:
        """The Miruro show with this AniList id, found through a title search (remembered)."""
        hit = self._shows.get(anilist_id)
        if hit and time.monotonic() - hit[0] < 24 * 3600:
            return hit[1]
        for query in dict.fromkeys(q for q in (title, re.sub(r"\s*[:(].*$", "", title)) if q):
            for show in self.search(query):
                if show.anilist_id == anilist_id:
                    self._shows[anilist_id] = (time.monotonic(), show)
                    return show
        raise MiruroError("This show isn't on Miruro (or its search didn't find it).")

    def episode_numbers(self, show: MiruroShow, dub: bool = False) -> list[str]:
        count = show.dub_episodes if dub else show.sub_episodes
        return [str(n) for n in range(1, count + 1)]

    # -- streams -------------------------------------------------------------------------------

    def _order(self, found: list[Candidate]) -> list[Candidate]:
        """Providers that just refused us last, even the one that worked before; else the one that
        worked last first (stable)."""
        now = time.monotonic()

        def rank(c: Candidate) -> int:
            when = self._refused.get(c.provider)
            if when is not None and now - when < REFUSED_COOLDOWN_S:
                return 2
            return 0 if c.provider == self._worked else 1
        return sorted(found, key=rank)

    def resolve(self, show: MiruroShow, *, show_title: str, episode: str, dub: bool = False,
                quality: str = "best") -> Resolved:
        try:
            page = self._get(WATCH_URL.format(quote(show.miruro_id, safe=""), quote(episode, safe=".")))
        except MiruroError as exc:
            if "answered HTTP" not in str(exc):
                raise                                   # "didn't answer" and the like are plain already
            print(f"miruro: episode page failed ({exc})", flush=True)
            raise MiruroError(UNAVAILABLE) from None
        found = candidates(page, dub)
        if not found:
            raise MiruroError(f"No {'dubbed' if dub else 'subtitled'} version of this episode on Miruro.")
        last_error = "no stream worked"
        for cand in self._order(found)[:MAX_STREAMS_TRIED]:
            if not cand.hls:
                info = StreamInfo(cand.url, cand.referrer, f"{show_title} Episode {episode}", None,
                                  cand.subtitle, (), origin=cand.origin)
                return Resolved(info, show.mal_id, (cand.quality or "default",))
            try:
                playlist = self._get(cand.url, cand.referrer, cand.origin)
            except MiruroError as exc:
                last_error = str(exc)
                if "HTTP 403" in last_error or "HTTP 401" in last_error:
                    self._refused[cand.provider] = time.monotonic()
                continue
            if "#EXTM3U" not in playlist:
                last_error = "a stream wasn't a playlist"
                continue
            links, audio = variants(playlist, cand.url)
            if not links:          # a media playlist itself (no variants): play it as it is
                links = [("default", cand.url)]
            url = select_quality(links, quality)
            info = StreamInfo(url, cand.referrer, f"{show_title} Episode {episode}", audio,
                              cand.subtitle, (), origin=cand.origin)
            if self.memory is not None:
                self.memory.cache_put(PROVIDER_KEY, cand.provider, PROVIDER_TTL_S)
            self._worked = cand.provider
            self._refused.pop(cand.provider, None)
            return Resolved(info, show.mal_id, tuple(q for q, _u in links))
        print(f"miruro: no stream worked ({last_error})", flush=True)
        raise MiruroError(UNAVAILABLE)
