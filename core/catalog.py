"""Links hianime (what can be streamed) with AniList (how it looks) and the Store.

All methods block on the network; call them from worker threads (core/tasks.py).
"""

from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from .ani_cli import ResolveRequest
from .anilist import AniListClient, Media, Related
from .hianime import Episode, HianimeClient, HianimeError, SearchResult, normalize_query
from .miruro import MiruroClient, MiruroError
from . import seasons
from .seasons import Series
from .store import ContinueItem, Progress, Store, episode_key

AUTO_MATCH = 0.85          # minimum score to link automatically
NO_MATCH_TTL = 7 * 24 * 3600   # AniList has no entry for this hianime title
NOT_STREAMABLE_TTL = 24 * 3600  # hianime has no match for this AniList entry (yet)
LOCATE_TTL = 15 * 60            # search order can shift; keep only for a binge session
SEARCH_SIZE = 30                # AniList results for a typed search

_ROMAN = {"ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6}
_SEASON_PATTERNS = [
    re.compile(r"\bseason (\d+)\b"),
    re.compile(r"\b(\d+)(?:st|nd|rd|th) season\b"),
    re.compile(r"\bpart (\d+)\b"),
    re.compile(r"\bcour (\d+)\b"),
]


MIRURO_EPISODE = "miruro:"    # an episode id from Miruro's list (hianime was down)
ANILIST_SHOW = "anilist:"     # a show found on Miruro while hianime was down, named by its AniList id
EPISODE_IDS_TTL_S = 30 * 60      # an episode's id doesn't change; new episodes are fetched when missing
KEEP_TTL = 30 * 24 * 3600        # the show page's details on disk (3.0): outlive AniList's 24 h cache entries


def anilist_show_id(anilist_id: int) -> str:
    return f"{ANILIST_SHOW}{anilist_id}"


def anilist_id_of(anime_id: str) -> int | None:
    """The AniList id in a show id from Miruro ("anilist:6033"); None for hianime's ids."""
    rest = anime_id.removeprefix(ANILIST_SHOW)
    return int(rest) if rest != anime_id and rest.isdigit() else None


class CatalogError(RuntimeError):
    pass


@dataclass(frozen=True)
class Located:
    query: str
    index: int
    result: SearchResult


# -- Title matching ------------------------------------------------------------------

def normalize_title(title: str) -> tuple[str, int | None]:
    """Return (comparable text, season number or None). Season 1 is treated as None."""
    t = unicodedata.normalize("NFKD", title)
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).lower()
    t = re.sub(r"[’‘`']", "", t)
    t = re.sub(r"[^\w\s]", " ", t)
    t = " ".join(t.split())

    season: int | None = None
    for pattern in _SEASON_PATTERNS:
        m = pattern.search(t)
        if m:
            season = int(m.group(1))
            t = pattern.sub(" ", t)
            break
    else:
        words = t.split()
        if words and words[-1] in _ROMAN:
            season = _ROMAN[words.pop()]
            t = " ".join(words)
        elif len(words) > 1 and words[-1].isdigit() and 1 < int(words[-1]) < 10:
            season = int(words.pop())  # "Shingeki no Kyojin 2"
            t = " ".join(words)
    if season == 1:
        season = None
    return " ".join(t.split()), season


def title_score(a: str, b: str) -> float:
    ta, sa = normalize_title(a)
    tb, sb = normalize_title(b)
    if not ta or not tb:
        return 0.0
    score = 1.0 if ta == tb else SequenceMatcher(None, ta, tb).ratio()
    if sa != sb:
        score *= 0.5 if (sa and sb) else 0.6  # different seasons, or a sequel vs. the original
    return score


def best_media_match(title: str, candidates: list[Media]) -> tuple[Media | None, float]:
    best, best_score = None, 0.0
    for rank, media in enumerate(candidates):
        score = max((title_score(title, t) for t in media.all_titles), default=0.0)
        score -= rank * 0.001  # earlier AniList results win ties
        if score > best_score:
            best, best_score = media, score
    return best, round(best_score, 4)


def slug_base(anime_id: str) -> str:
    """'frieren-beyond-journeys-end-season-2-1665' -> 'frieren-beyond-journeys-end-season-2'."""
    head, _, tail = anime_id.rpartition("-")
    return head if head and tail.isdigit() else anime_id


def best_result_match(titles: tuple[str, ...], results: list[SearchResult]) -> tuple[SearchResult | None, float]:
    best, best_score = None, 0.0
    for result in results:
        score = max((title_score(t, result.title) for t in titles), default=0.0)
        score -= result.index * 0.001
        if score > best_score:
            best, best_score = result, score
    return best, round(best_score, 4)


@dataclass(frozen=True)
class NextSeason:
    anime_id: str
    title: str
    episode: str          # its first episode
    label: str            # "Season 3"
    media: Media


# -- Catalog -------------------------------------------------------------------------

class Catalog:
    def __init__(self, store: Store, hianime: HianimeClient | None = None,
                 anilist: AniListClient | None = None, miruro: MiruroClient | None = None) -> None:
        self.store = store
        self.hianime = hianime or HianimeClient()
        if miruro is None:
            miruro = MiruroClient(getattr(self.hianime, "curl", None), memory=store)
        self.miruro = miruro
        self.anilist = anilist or AniListClient(cache=store)
        self._mature_by_anime: dict[str, int] = {}   # search result -> AniList id (this session)
        self._maturity_tried: set[str] = set()         # saved shows already looked up (this session)
        self._episode_ids: dict[str, tuple[float, dict[str, str]]] = {}   # show -> (when, number -> id)
        self._ids_lock = threading.Lock()

    # hianime -> AniList (artwork and details for something the user found or watched)
    def enrich(self, anime_id: str, title: str, poster: str | None = None) -> Media | None:
        media = self._enrich(anime_id, title, poster)
        if media is not None:
            self.remember_maturity(media)
        return media

    def remember_maturity(self, media: Media) -> None:
        """Save 18+ / content notes, so cards for saved shows know without asking AniList."""
        m = media.maturity
        self.store.set_maturity(media.anilist_id, m.mature, m.notes)

    def _enrich(self, anime_id: str, title: str, poster: str | None = None) -> Media | None:
        self.store.upsert_show(anime_id, title, poster)
        show = self.store.get_show(anime_id)
        anilist_id = (show.anilist_id if show else None) or anilist_id_of(anime_id)
        if anilist_id:
            if show and not show.anilist_id:
                self.store.set_anilist_match(anime_id, anilist_id, 1.0)
            return self.anilist.media(anilist_id)

        miss_key = f"nomatch2:anilist:{anime_id}"   # 2: since 1.8.5 adult entries can match
        if self.store.cache_get(miss_key):
            return None
        media, score = best_media_match(title, self.anilist.search(title))
        if media and score >= AUTO_MATCH:
            self.store.set_anilist_match(anime_id, media.anilist_id, score)
            return media
        self.store.cache_put(miss_key, "1", NO_MATCH_TTL)
        return None

    def search(self, query: str) -> list[Media] | list[SearchResult]:
        """Typed search: AniList's results, in AniList's order. While AniList is down, or finds
        nothing (it doesn't forgive typos; hianime and Miruro do), search_rated()'s instead."""
        try:
            found = self.anilist.search(query, per_page=SEARCH_SIZE)
        except Exception as exc:  # noqa: BLE001 - AniList down: search the streaming sources
            print(f"catalog: AniList search failed ({exc}); searching the streaming sources", flush=True)
            found = []
        for media in found:
            self.remember_maturity(media)
        return found or self.search_rated(query)

    def search_rated(self, query: str) -> list[SearchResult]:
        """hianime's results for a search, with 18+ looked up on AniList (one extra request):
        each result is matched to AniList's results for the same words, and saved. While
        hianime is down, Miruro's results instead."""
        try:
            results = self.hianime.search(query)
        except (HianimeError, OSError) as exc:
            return self._search_miruro(query, exc)
        if not results:
            return results
        try:
            candidates = self.anilist.search(query, per_page=25)
        except Exception:  # noqa: BLE001 - AniList down: results still show, just unrated
            return results
        for r in results:
            media, score = best_media_match(r.title, candidates)
            if media is not None and score >= AUTO_MATCH:
                self.remember_maturity(media)
                self._mature_by_anime[r.anime_id] = media.anilist_id
        return results

    def _search_miruro(self, query: str, first: Exception) -> list[SearchResult]:
        """Miruro's results that carry an AniList id, in Miruro's order, with AniList's covers
        and 18+ status for exactly those ids (one request)."""
        try:
            shows = self.miruro.search(query)
        except (MiruroError, OSError):
            raise first from None
        found = []
        for s in shows:
            if s.anilist_id and all(f.anilist_id != s.anilist_id for f in found):
                found.append(s)
        try:
            media = self.anilist.airing([s.anilist_id for s in found]) if found else {}
        except Exception:  # noqa: BLE001 - AniList down: results still show, just without covers
            media = {}
        results = []
        for s in found:
            m = media.get(s.anilist_id)
            anime_id = anilist_show_id(s.anilist_id)
            self._mature_by_anime[anime_id] = s.anilist_id
            if m is not None:
                self.remember_maturity(m)
            results.append(SearchResult(len(results) + 1, anime_id, s.title or (m.display_title if m else ""),
                                        m.cover if m else None))
        print(f"catalog: hianime failed ({first}); search from Miruro", flush=True)
        return results

    def backfill_maturity(self, shows, max_lookups: int = 10) -> int:
        """Find 18+ status for saved shows that were never checked (e.g. added before 1.8).
        Linked shows go to AniList in one batched request; unlinked ones are matched by
        title (a few per call). Pass shows from claim_maturity(). Returns how many
        shows have a status now."""
        linked: list[int] = []
        unlinked = []
        for show in shows:
            if show.anilist_id:
                if self.store.maturity(show.anilist_id) is None:
                    linked.append(show.anilist_id)
            else:
                unlinked.append(show)
        found = 0
        if linked:
            try:
                for media in self.anilist.airing(linked).values():
                    self.remember_maturity(media)
            except Exception:  # noqa: BLE001 - AniList down: try again next launch
                pass
            # Count every show that has a status now, including ones another lookup
            # (e.g. a cover lookup) saved while this one ran, so the pages redraw for them.
            found += sum(1 for aid in linked if self.store.maturity(aid) is not None)
        for show in unlinked[:max_lookups]:
            try:
                found += self.enrich(show.anime_id, show.title, show.poster) is not None
            except Exception:  # noqa: BLE001
                pass
        return found

    def claim_maturity(self, shows) -> list:
        """The saved shows whose 18+ status is unknown and that no lookup has taken yet.
        Call on the UI thread: claiming before the background lookup starts means two
        pages refreshing at once never start (and then cancel) the same lookup twice."""
        todo = [s for s in shows if s.anime_id not in self._maturity_tried and
                (not s.anilist_id or self.store.maturity(s.anilist_id) is None)]
        self._maturity_tried.update(s.anime_id for s in todo)
        return todo

    def is_mature(self, item) -> bool:
        """18+ for an AniList entry, a search result or a saved show, from what's been looked up so far."""
        if isinstance(item, Media):
            return item.maturity.mature
        anilist_id = self._mature_by_anime.get(getattr(item, "anime_id", ""))
        if anilist_id is None:
            show = self.store.get_show(getattr(item, "anime_id", "")) if getattr(item, "anime_id", None) else None
            anilist_id = show.anilist_id if show else None
        flags = self.store.maturity(anilist_id)
        return bool(flags and flags[0])

    def link_manually(self, anime_id: str, anilist_id: int) -> None:
        self.store.set_anilist_match(anime_id, anilist_id, 1.0, manual=True)

    # AniList -> hianime (a trending card the user clicked)
    def find_streamable(self, media: Media) -> SearchResult | None:
        """The show for an AniList entry: hianime's, else Miruro's (by AniList id) when hianime
        is down or has no match. None when neither has it. Its `index` is not an ani-cli index;
        use locate()."""
        known = self.store.find_by_anilist(media.anilist_id)
        if known:
            return SearchResult(index=0, anime_id=known.anime_id, title=known.title, poster=known.poster)

        miss_key = f"nomatch:hianime:{media.anilist_id}"
        found, first = None, None
        if not self.store.cache_get(miss_key):
            try:
                found = self._hianime_match(media)
            except (HianimeError, OSError) as exc:
                first = exc
            else:
                if found is None:
                    self.store.cache_put(miss_key, "1", NOT_STREAMABLE_TTL)
        return found or self._streamable_on_miruro(media, first)

    def _streamable_on_miruro(self, media: Media, first: Exception | None) -> SearchResult | None:
        """Miruro's show with this AniList id. When Miruro can't give it: hianime's error if
        hianime failed too, else None."""
        try:
            self.miruro.show_for(media.anilist_id, media.title_english or media.title_romaji or media.display_title)
        except (MiruroError, OSError):
            if first is not None:
                raise first from None
            return None
        anime_id, title = anilist_show_id(media.anilist_id), media.display_title
        self.store.upsert_show(anime_id, title, media.cover)
        self.store.set_anilist_match(anime_id, media.anilist_id, 1.0)
        print(f"catalog: {title} from Miruro ({first or 'no match on hianime'})", flush=True)
        return SearchResult(index=0, anime_id=anime_id, title=title, poster=media.cover)

    def _hianime_match(self, media: Media) -> SearchResult | None:
        """hianime's show for an AniList entry, by title (hianime has no AniList ids); saved
        and linked when found."""
        titles = media.all_titles
        tried: set[str] = set()
        for query in (media.title_english, media.title_romaji):
            q = normalize_query(query or "")
            if not q or q.lower() in tried:
                continue
            tried.add(q.lower())
            result, score = best_result_match(titles, self.hianime.search(q))
            if result and score >= AUTO_MATCH:
                self.store.upsert_show(result.anime_id, result.title, result.poster)
                self.store.set_anilist_match(result.anime_id, media.anilist_id, score)
                return result
        return None

    # -- the show page's details, kept on disk (3.0 design, "Data and caching") -------------
    # AniList's own cache entries expire after a day; these copies last 30 days, so a show page
    # always paints its details at once and refreshes them in place.

    def show_media(self, anime_id: str, title: str, poster: str | None = None) -> Media | None:
        """enrich(), keeping what it found."""
        media = self.enrich(anime_id, title, poster)
        if media is not None:
            self.keep_media(media)
        return media

    def keep_media(self, media: Media) -> None:
        self.store.cache_put_json(f"kept:media:{media.anilist_id}", media.to_dict(), KEEP_TTL)

    def kept_media(self, anilist_id: int | None) -> Media | None:
        data = self.store.cache_get_json(f"kept:media:{anilist_id}") if anilist_id else None
        try:
            return Media.from_dict(data) if data else None
        except (TypeError, KeyError):
            return None

    def kept_media_many(self, anilist_ids) -> dict[int, Media]:
        """kept_media for many shows in one query: the ones with details on disk."""
        raw = self.store.cache_get_many([f"kept:media:{i}" for i in set(anilist_ids) if i])
        kept = {}
        for key, value in raw.items():
            try:
                kept[int(key.rsplit(":", 1)[1])] = Media.from_dict(json.loads(value))
            except (TypeError, KeyError, ValueError):
                continue
        return kept

    def related(self, anilist_id: int) -> tuple[list[Related], list[Media]]:
        """AniList's related shows and recommendations, keeping what it found."""
        related, recs = self.anilist.related(anilist_id)
        self.store.cache_put_json(f"kept:related:{anilist_id}", {
            "related": [[r.relation, r.media.to_dict()] for r in related],
            "recs": [m.to_dict() for m in recs],
        }, KEEP_TTL)
        return related, recs

    def kept_related(self, anilist_id: int | None) -> tuple[list[Related], list[Media]] | None:
        data = self.store.cache_get_json(f"kept:related:{anilist_id}") if anilist_id else None
        try:
            return ([Related(Media.from_dict(m), rel) for rel, m in data["related"]],
                    [Media.from_dict(m) for m in data["recs"]]) if data else None
        except (TypeError, KeyError, ValueError):
            return None

    # -- seasons ---------------------------------------------------------------------------

    def series(self, media: Media) -> Series:
        """Every season of the series this show belongs to, plus its movies and specials."""
        return seasons.build(media, lambda anilist_id: self.anilist.related(anilist_id)[0])

    def next_season(self, anime_id: str, title: str) -> NextSeason | None:
        """For auto-play at the end of a season: the next season's hianime show and its first
        episode. Only once the season has finished airing (an airing show's latest episode
        isn't its last), and only when the next season is out and on hianime."""
        media = self.enrich(anime_id, title)
        if media is None or (media.status or "") != "FINISHED":
            return None
        nxt = self.series(media).after(media.anilist_id)
        if nxt is None or (nxt.media.status or "") not in ("FINISHED", "RELEASING"):
            return None
        found = self.find_streamable(nxt.media)
        if found is None:
            return None
        self.store.upsert_show(found.anime_id, found.title, found.poster)
        new_id, new_title, eps = self.episodes_for(found.anime_id, found.title)
        if not eps:
            return None
        first = min(eps, key=lambda e: episode_key(e.number))
        return NextSeason(new_id, new_title, first.number, nxt.label, nxt.media)

    # anime_id -> the (query, index) pair ani-cli -S needs
    def locate(self, anime_id: str, title: str | None = None) -> Located:
        cache_key = f"locate:{anime_id}"
        cached = self.store.cache_get_json(cache_key)
        if cached:
            return Located(cached["query"], cached["index"],
                           SearchResult(cached["index"], anime_id, cached["title"], cached.get("poster")))

        if title is None:
            show = self.store.get_show(anime_id)
            if not show:
                raise CatalogError(f"Unknown show {anime_id}")
            title = show.title

        base = normalize_query(title)
        words = base.split()
        queries = [base]
        if len(words) > 4:
            queries.append(" ".join(words[:4]))  # long titles: hianime search can be picky
        for query in dict.fromkeys(q for q in queries if q):
            for result in self.hianime.search(query):
                if result.anime_id == anime_id:
                    self.store.cache_put_json(cache_key, {
                        "query": query, "index": result.index,
                        "title": result.title, "poster": result.poster,
                    }, LOCATE_TTL)
                    return Located(query, result.index, result)
        raise CatalogError(f"Couldn't find {title} on hianime anymore")

    def episodes(self, anime_id: str) -> list[Episode]:
        if anilist_id_of(anime_id) is not None:       # found on Miruro while hianime was down
            eps = self._miruro_list(self.miruro_show(anime_id))
        else:
            try:
                eps = self.hianime.episodes(anime_id)
            except HianimeError as exc:
                # hianime is down or blocked: a show we've matched to AniList can still list its
                # episodes from Miruro (3.0), and Play finds them there too.
                eps = self._miruro_episodes(anime_id)
                if eps is None:
                    raise
                print(f"catalog: hianime failed ({exc}); episodes from Miruro", flush=True)
        if eps:
            with self._ids_lock:
                self._episode_ids[anime_id] = (time.monotonic(), {e.number: e.episode_id for e in eps})
            self.store.save_episodes(anime_id, [(e.number, e.episode_id, e.title) for e in eps])
        return eps

    def saved_episodes(self, anime_id: str) -> list[Episode]:
        """The episodes as last fetched (3.0: the show page paints these, then refreshes)."""
        saved = self.store.saved_episodes(anime_id)
        return [Episode(n, i, t) for n, i, t in saved[0]] if saved else []

    def saved_episodes_many(self, anime_ids) -> dict[str, list[Episode]]:
        """saved_episodes for many shows in one query: the ones with episodes on disk."""
        return {a: [Episode(n, i, t) for n, i, t in eps] for a, eps in self.store.saved_episodes_many(anime_ids).items()}

    def miruro_show(self, anime_id: str):
        """The Miruro show for one of ours, by its AniList id (None if it has none)."""
        show = self.store.get_show(anime_id)
        anilist_id = (show.anilist_id if show else None) or anilist_id_of(anime_id)
        if not anilist_id:
            return None
        return self.miruro.show_for(anilist_id, show.title if show else "")

    def _miruro_list(self, show) -> list[Episode]:
        return [Episode(n, f"{MIRURO_EPISODE}{n}", None) for n in self.miruro.episode_numbers(show)]

    def _miruro_episodes(self, anime_id: str) -> list[Episode] | None:
        try:
            show = self.miruro_show(anime_id)
        except (MiruroError, OSError):
            return None
        return None if show is None else self._miruro_list(show)

    def episode_id(self, anime_id: str, episode: str, max_age: float = EPISODE_IDS_TTL_S) -> str | None:
        """hianime's id for an episode (what the in-app resolver needs), from the list fetched
        when the show was opened, else fetched now (3.0)."""
        with self._ids_lock:
            hit = self._episode_ids.get(anime_id)
        if hit is None or time.monotonic() - hit[0] > max_age or episode not in hit[1]:
            self.episodes(anime_id)
            with self._ids_lock:
                hit = self._episode_ids.get(anime_id)
        return hit[1].get(episode) if hit else None

    def episodes_for(self, anime_id: str, title: str) -> tuple[str, str, list[Episode]]:
        """Episodes for a saved show, repairing stale ids. Returns (anime_id, title, episodes).

        Ids saved by older ani-cli providers can later point at a different show and
        list nothing for the slug we have. Then search hianime by title, and on a
        confident match move the show's progress to the current id. A show found on Miruro
        while hianime was down moves to hianime's id the same way, once hianime has it.
        """
        if anilist_id_of(anime_id) is not None:
            back = self._back_on_hianime(anime_id)
            if back is None:
                return anime_id, title, self.episodes(anime_id)
            anime_id, title = back.anime_id, back.title
        eps = self.episodes(anime_id)
        if eps:
            return anime_id, title, eps
        fresh = self.relink(anime_id, title)
        if fresh is None:
            return anime_id, title, []
        return fresh.anime_id, fresh.title, self.episodes(fresh.anime_id)

    def _back_on_hianime(self, anime_id: str) -> SearchResult | None:
        """hianime's show for one found on Miruro, with its progress and lists moved over, so
        Play asks hianime first again. None while hianime is down or doesn't have it."""
        anilist_id = anilist_id_of(anime_id)
        miss_key = f"nomatch:hianime:{anilist_id}"
        if self.store.cache_get(miss_key):
            return None
        try:
            media = self.anilist.media(anilist_id)
            found = self._hianime_match(media) if media else None
        except Exception:  # noqa: BLE001 - hianime (or AniList) still down: stay on Miruro
            return None
        if found is None:
            self.store.cache_put(miss_key, "1", NOT_STREAMABLE_TTL)
            return None
        self.store.rename_show(anime_id, found.anime_id, found.title, found.poster)
        print(f"catalog: {found.title} is on hianime again; moved from Miruro", flush=True)
        return found

    def relink(self, anime_id: str, title: str) -> SearchResult | None:
        query = normalize_query(title)
        if not query:
            return None
        candidates = [r for r in self.hianime.search(query) if r.anime_id != anime_id]
        # Same address but a new number ("frieren-...-season-2-1665" -> "-808"): that's it.
        same = [r for r in candidates if slug_base(r.anime_id) == slug_base(anime_id)]
        if len(same) == 1:
            result = same[0]
        else:
            result, score = best_result_match((title,), candidates)
            if not result or score < AUTO_MATCH:
                return None
        self.store.rename_show(anime_id, result.anime_id, result.title, result.poster)
        self.store.cache_delete(f"locate:{anime_id}")
        return result

    def play_request(self, anime_id: str, episode: str, *, title: str | None = None,
                     dub: bool = False, quality: str = "best", skip_intro: bool = False) -> ResolveRequest:
        located = self.locate(anime_id, title)
        return ResolveRequest(query=located.query, index=located.index, episode=episode,
                              dub=dub, quality=quality, skip_intro=skip_intro)

    def verify_stream(self, anime_id: str, stream_title: str | None) -> None:
        """Guard against search order shifting between locate() and ani-cli's own search.

        ani-cli titles streams "<show title> Episode <n>". On a mismatch the cached
        location is dropped and CatalogError is raised so the caller can retry once.
        """
        key = f"locate:{anime_id}"
        located = self.store.cache_get_json(key)
        show = self.store.get_show(anime_id)
        expected = located["title"] if located else (show.title if show else None)
        if not expected or not stream_title:
            return
        if not stream_title.startswith(expected + " Episode "):
            self.store.cache_delete(key)
            raise CatalogError(f"ani-cli picked “{stream_title}” instead of {expected}")

    def mal_id(self, anime_id: str, title: str) -> int | None:
        """MyAnimeList id (for AniSkip) via the show's AniList match."""
        try:
            media = self.enrich(anime_id, title)
        except Exception:  # noqa: BLE001 - AniList down: just no skip times
            return None
        return media.mal_id if media else None

    def cover_for(self, anime_id: str, title: str) -> str | None:
        """Poster URL for a saved show, looking it up on AniList (and saving it) if missing."""
        show = self.store.get_show(anime_id)
        if show and show.poster:
            return show.poster
        media = self.enrich(anime_id, title)
        if media and media.cover:
            self.store.upsert_show(anime_id, title, media.cover)
            return media.cover
        return None

    def resume_episode(self, anime_id: str, episodes: list[Episode],
                       skip: set[str] | frozenset[str] = frozenset()) -> tuple[Episode | None, str]:
        """What the main Play button should do, from this show's progress (resume_target)."""
        return resume_target(self.store.show_progress(anime_id), episodes, skip)

    # Continue Watching
    @staticmethod
    def next_episode(item: ContinueItem, episodes: list[Episode]) -> Episode | None:
        """Resume an unfinished episode, otherwise the one after it. None when caught up."""
        numbers = [e.number for e in episodes]
        if item.last.episode not in numbers:
            return episodes[0] if episodes else None
        i = numbers.index(item.last.episode)
        if not item.last.completed:
            return episodes[i]
        return episodes[i + 1] if i + 1 < len(episodes) else None


def resume_target(progress: dict[str, Progress], episodes: list[Episode],
                  skip: set[str] | frozenset[str] = frozenset()) -> tuple[Episode | None, str]:
    """What the main Play button should do: ("play" | "resume" | "next" | "rewatch").

    `skip`: episode numbers to step over when moving on (Skip fillers). An episode
    you're partway through still resumes, filler or not.
    """
    if not episodes:
        return None, "play"
    if not progress:
        return next((e for e in episodes if e.number not in skip), episodes[0]), "play"
    last = max(progress.values(), key=lambda p: p.updated_at)
    nxt = Catalog.next_episode(ContinueItem(show=None, last=last), episodes)  # type: ignore[arg-type]
    if nxt is not None and nxt.number != last.episode and nxt.number in skip:
        i = episodes.index(nxt)
        nxt = next((e for e in episodes[i:] if e.number not in skip), None)
    if nxt is None:
        return episodes[0], "rewatch"
    return nxt, ("resume" if nxt.number == last.episode else "next")
