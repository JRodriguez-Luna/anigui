"""Times finding an episode's stream.

    .venv/bin/python tools/bench_resolve.py [how many shows, default 4] [rounds, default 2]
    .venv/bin/python tools/bench_resolve.py sources --label warp-on      # hianime vs Miruro, ~30 episodes
    .venv/bin/python tools/bench_resolve.py report bench-sources-warp-on.json bench-sources-warp-off.json

The first form uses your Continue Watching shows (their latest episode): ani-cli (2.x) against the
in-app resolver (3.0), alternated so neither gets a warmer network, checking both found the same
stream. Writes bench-resolve.txt.

`sources` asks both in-app sources, hianime and Miruro, for about 30 episodes (shows airing now,
older finished shows, long-running shows and dubs), each from cold: a new client and an empty store
per episode, except that Miruro keeps the provider that worked in the store, as the app does
(2.1.0), so only its first episode starts from the page's order. It records whether a stream was found, whether its first video segment downloads with
the player's own headers, how long finding the show and the stream took, and which Miruro
provider worked. Writes bench-sources-<label>.json; `report` prints the tables and the decision.
Needs the same network access as playing (a VPN such as Cloudflare WARP where hianime is blocked).
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.ani_cli import AniCliError, origin_header, resolve_stream  # noqa: E402
from core.anilist import AniListClient  # noqa: E402
from core.catalog import Catalog  # noqa: E402
from core.hianime import HianimeError  # noqa: E402
from core.miruro import MiruroClient, MiruroError  # noqa: E402
from core.resolver import Resolver  # noqa: E402
from core.store import Store  # noqa: E402


def timed(fn):
    t0 = time.monotonic()
    try:
        return fn(), time.monotonic() - t0, None
    except (AniCliError, HianimeError, OSError, ValueError) as exc:
        return None, time.monotonic() - t0, str(exc)[:120]


def same_stream(a, b) -> str:
    if a is None or b is None:
        return "–"
    ua, ub = urlsplit(a.url), urlsplit(b.url)
    checks = {
        "host": ua.netloc == ub.netloc,
        "path": ua.path == ub.path,
        "referer": a.referrer == b.referrer,
        "audio": bool(a.audio_url) == bool(b.audio_url),
        "subs": bool(a.subtitle_url) == bool(b.subtitle_url),
        "title": a.title == b.title,
    }
    bad = [k for k, ok in checks.items() if not ok]
    return "same" if not bad else "differs: " + ", ".join(bad)


def continue_watching() -> int:
    shows = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    store = Store()
    catalog = Catalog(store)
    resolver = Resolver(catalog.hianime)
    items = store.continue_watching(shows)
    lines = [f"Stream lookup: ani-cli 5.1.8 vs in-app resolver · {time.strftime('%Y-%m-%d %H:%M')}", ""]
    times: dict[str, list[float]] = {"ani-cli": [], "in-app (list cached)": [], "in-app (list fetched)": [],
                                     "Miruro (second source)": []}
    for item in items:
        show, ep = item.show, item.last.episode
        lines.append(f"{show.title} · episode {ep}")
        for r in range(rounds):
            req = catalog.play_request(show.anime_id, ep, title=show.title)
            a, ta, ea = timed(lambda: resolve_stream(req))

            def cold():
                _id, _title, eps = catalog.episodes_for(show.anime_id, show.title)
                match = next(e for e in eps if e.number == ep)
                return resolver.resolve(match.episode_id, show_title=show.title, episode=ep).info, match

            cold_result, tc, ec = timed(cold)
            b, match = cold_result if cold_result else (None, None)
            if match is not None:
                w, tw, ew = timed(lambda: resolver.resolve(match.episode_id, show_title=show.title, episode=ep).info)
            else:
                w, tw, ew = None, 0.0, "no episode id"
            times["ani-cli"].append(ta) if not ea else None
            times["in-app (list fetched)"].append(tc) if not ec else None
            times["in-app (list cached)"].append(tw) if not ew else None
            def from_miruro():
                show_m = catalog.miruro_show(show.anime_id)
                if show_m is None:
                    raise ValueError("no AniList match")
                return catalog.miruro.resolve(show_m, show_title=show.title, episode=ep).info

            m, tm, em = timed(from_miruro)
            if not em:
                times["Miruro (second source)"].append(tm)
            lines.append(f"  round {r + 1}: Miruro {tm:5.2f} s{' (' + em + ')' if em else ''} · "
                         f"{'origin ' + (m.origin or '-') + ' · audio ' + ('yes' if m.audio_url else 'no') + ' · subs ' + ('yes' if m.subtitle_url else 'no') if m else ''}")
            print(lines[-1], flush=True)
            lines.append(f"  round {r + 1}: ani-cli {ta:5.2f} s{' (' + ea + ')' if ea else ''} · "
                         f"in-app {tw:5.2f} s{' (' + ew + ')' if ew else ''} cached list, "
                         f"{tc:5.2f} s{' (' + ec + ')' if ec else ''} fetching it · stream: {same_stream(a, w)}")
            print(lines[-1], flush=True)
        lines.append("")
    lines.append("Median")
    for name, xs in times.items():
        lines.append(f"  {name:24s} {statistics.median(xs):5.2f} s  ({len(xs)} runs)" if xs else f"  {name:24s} –")
    text = "\n".join(lines)
    (ROOT / "bench-resolve.txt").write_text(text + "\n")
    print(text)
    return 0


# -- hianime vs Miruro on a fixed mix of episodes ------------------------------------------------------

@dataclass(frozen=True)
class Case:
    kind: str           # airing | finished | long-running | dub
    anilist_id: int
    episode: str
    dub: bool = False


FIXED = [
    *(Case("finished", aid, ep) for aid, ep in (
        (1, "5"), (5114, "10"), (9253, "12"), (1535, "2"), (16498, "1"),
        (20665, "3"), (21507, "4"), (101348, "6"), (154587, "8"), (1575, "1"))),
    *(Case("long-running", aid, ep) for aid, ep in (
        (21, "1000"), (21, "1100"), (235, "500"), (1735, "300"), (269, "200"), (20, "50"))),
    *(Case("dub", aid, ep, True) for aid, ep in (
        (5114, "1"), (1535, "5"), (101922, "1"), (113415, "2"), (140960, "3"), (16498, "2"))),
]
AIRING = 8
PLAYER_UA = "libmpv"     # what the built-in player sends; it adds the stream's Referer and Origin


def airing_cases(anilist) -> list[Case]:
    """This season's most popular shows that are airing, each at its latest aired episode."""
    shows = [m for m in anilist.season(per_page=50) if m.status == "RELEASING" and (m.next_episode or 0) > 1]
    shows.sort(key=lambda m: -(m.popularity or 0))
    return [Case("airing", m.anilist_id, str(m.next_episode - 1)) for m in shows[:AIRING]]


def _curl(curl: str, url: str, info, out: Path, byte_range: str | None = None) -> tuple[int | None, int]:
    cmd = [curl, "-sL", "--max-time", "20", "-A", PLAYER_UA, "-o", str(out), "-w", "%{http_code} %{size_download}"]
    if info.referrer:
        cmd += ["-e", info.referrer]
    if origin_header(info):
        cmd += ["-H", origin_header(info)]
    if byte_range:
        cmd += ["-r", byte_range]
    try:
        p = subprocess.run(cmd + [url], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return None, 0
    code, _, size = p.stdout.strip().partition(" ")
    return (int(code) if code.isdigit() and code != "000" else None), int(float(size or 0))


def _kind(head: bytes, encrypted: bool) -> str:
    if encrypted:
        return "encrypted"
    if head[:1] == b"\x47":
        return "ts"
    if any(tag in head[:64] for tag in (b"ftyp", b"moof", b"styp")):
        return "fmp4"
    if head.startswith((b"\x89PNG", b"\xff\xd8\xff", b"GIF8")):
        return "image-wrapped"
    return "other"


def first_segment(curl: str, info, tmp: Path) -> tuple[bool, str]:
    """Download the stream's first video segment the way the player would (playlist, then the
    first variant if it's a master playlist, then the first segment's first 64 KB)."""
    page = tmp / "seg"
    url, encrypted = info.url, False
    for _hop in range(3):
        if ".m3u8" not in urlsplit(url).path and not url.endswith(".m3u8"):
            break
        status, _size = _curl(curl, url, info, page)
        if status != 200:
            return False, f"playlist HTTP {status}"
        text = page.read_text(errors="replace")
        if "#EXTM3U" not in text:
            return False, "playlist isn't a playlist"
        lines = [ln.strip() for ln in text.splitlines()]
        encrypted = encrypted or any(ln.startswith("#EXT-X-KEY") and "NONE" not in ln for ln in lines)
        uri = next((ln for ln in lines if ln and not ln.startswith("#")), None)
        if uri is None:
            return False, "empty playlist"
        url = urljoin(url, uri)
        if "#EXT-X-STREAM-INF" not in text:
            break
    status, size = _curl(curl, url, info, page, "0-65535")
    if status not in (200, 206) or size < 1024:
        return False, f"segment HTTP {status}, {size} bytes"
    return True, _kind(page.read_bytes()[:64], encrypted)


def run_hianime(case: Case, media, store: Store, anilist, tmp: Path) -> dict:
    catalog = Catalog(store, anilist=anilist)
    out = {"provider": None}
    t0 = time.monotonic()
    try:
        found = catalog._hianime_match(media)          # how a Home card finds hianime's show
        if found is None:
            return {**out, "error": "show not matched on hianime", "show_s": time.monotonic() - t0}
        ep = next((e for e in catalog.hianime.episodes(found.anime_id) if e.number == case.episode), None)
        out["show_s"] = time.monotonic() - t0
        if ep is None:
            return {**out, "error": "episode not listed on hianime"}
        t1 = time.monotonic()
        info = Resolver(catalog.hianime).resolve(ep.episode_id, show_title=found.title, episode=case.episode,
                                                 dub=case.dub).info
        out["stream_s"] = time.monotonic() - t1
    except (HianimeError, OSError, ValueError) as exc:
        return {**out, "error": str(exc)[:160], "show_s": out.get("show_s", time.monotonic() - t0)}
    out["plays"], out["segment"] = first_segment(catalog.hianime.curl, info, tmp)
    return out


def run_miruro(case: Case, media, tmp: Path, memory: Store) -> dict:
    client = MiruroClient(memory=memory)          # a new client, but the app's saved working provider
    out = {"provider": None}
    t0 = time.monotonic()
    try:
        show = client.show_for(media.anilist_id, media.title_english or media.title_romaji or "")
        out["show_s"] = time.monotonic() - t0
        if int(case.episode) > (show.dub_episodes if case.dub else show.sub_episodes):
            return {**out, "error": "episode not listed on Miruro"}
        t1 = time.monotonic()
        info = client.resolve(show, show_title=show.title, episode=case.episode, dub=case.dub).info
        out["stream_s"] = time.monotonic() - t1
        out["provider"] = client._worked or "direct file"
    except (MiruroError, HianimeError, OSError, ValueError) as exc:
        return {**out, "error": str(exc)[:160], "show_s": out.get("show_s", time.monotonic() - t0)}
    out["plays"], out["segment"] = first_segment(client.curl, info, tmp)
    return out


def sources() -> int:
    label = sys.argv[sys.argv.index("--label") + 1] if "--label" in sys.argv else time.strftime("%Y%m%d-%H%M")
    with tempfile.TemporaryDirectory(prefix="anigui-bench-") as d:
        tmp = Path(d)
        shared = Store(tmp / "anilist.db")      # AniList answers, and Miruro's saved provider (as in the app)
        anilist = AniListClient(cache=shared)
        cases = airing_cases(anilist) + FIXED
        rows = []
        for i, case in enumerate(cases):
            media = anilist.media(case.anilist_id)
            title = media.display_title if media else f"#{case.anilist_id}"
            order = ("hianime", "Miruro") if i % 2 == 0 else ("Miruro", "hianime")
            for source in order:
                store = Store(tmp / f"{i}-{source}.db")
                r = (run_hianime(case, media, store, anilist, tmp) if source == "hianime"
                     else run_miruro(case, media, tmp, shared))
                store.close()
                row = {"source": source, "kind": case.kind, "anilist_id": case.anilist_id, "title": title,
                       "episode": case.episode, "dub": case.dub, "found": "stream_s" in r, **r}
                rows.append(row)
                print(f"{source:8s} {case.kind:12s} {title[:34]:34s} ep {case.episode:>5}{' dub' if case.dub else '    '} "
                      f"{'found' if row['found'] else 'FAILED':6s} {'plays' if r.get('plays') else '     ':5s} "
                      f"show {r.get('show_s', 0):5.2f} s  stream {r.get('stream_s', 0):5.2f} s  "
                      f"{r.get('provider') or ''} {r.get('segment') or r.get('error') or ''}", flush=True)
    out = ROOT / f"bench-sources-{label}.json"
    out.write_text(json.dumps({"label": label, "when": time.strftime("%Y-%m-%d %H:%M"), "rows": rows}, indent=1))
    print(f"\nwrote {out}")
    return report([out])


def _table(rows: list[dict]) -> list[str]:
    n = len(rows)
    found = [r for r in rows if r["found"]]
    plays = [r for r in found if r.get("plays")]
    times = sorted(r["stream_s"] for r in found)
    totals = sorted(r["show_s"] + r["stream_s"] for r in found)

    def pct(k):
        return f"{k}/{n} ({100 * k / n:.0f}%)" if n else "–"
    med = f"{statistics.median(times):.2f} s" if times else "–"
    worst = f"{times[-1]:.2f} s" if times else "–"
    total = f"{statistics.median(totals):.2f} s" if totals else "–"
    return [pct(len(found)), pct(len(plays)), med, worst, total]


def report(paths: list[Path]) -> int:
    runs = [json.loads(Path(p).read_text()) for p in paths]
    head = ("source", "network", "found a stream", "plays", "median stream", "worst stream", "median show+stream")
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for run in runs:
        for source in ("hianime", "Miruro"):
            rows = [r for r in run["rows"] if r["source"] == source]
            lines.append("| " + " | ".join([source, run["label"], *_table(rows)]) + " |")
    lines.append("")
    for run in runs:
        lines.append(f"By kind ({run['label']}): found / plays")
        for kind in ("airing", "finished", "long-running", "dub"):
            cells = []
            for source in ("hianime", "Miruro"):
                rows = [r for r in run["rows"] if r["source"] == source and r["kind"] == kind]
                cells.append(f"{source} {sum(r['found'] for r in rows)}/{sum(bool(r.get('plays')) for r in rows)} of {len(rows)}")
            lines.append(f"  {kind:13s} " + " · ".join(cells))
        providers = Counter(r["provider"] for r in run["rows"] if r["source"] == "Miruro" and r["found"])
        lines.append("  Miruro providers that worked: " + ", ".join(f"{p} {c}" for p, c in providers.most_common()))
        failures = [r for r in run["rows"] if not r["found"] or not r.get("plays")]
        for r in failures:
            lines.append(f"  {r['source']:8s} {r['title'][:34]:34s} ep {r['episode']}{' dub' if r['dub'] else ''}: "
                         f"{r.get('error') or r.get('segment')}")
        lines.append("")
    on = next((run for run in runs if run["label"] == "warp-on"), runs[0])
    h = [r for r in on["rows"] if r["source"] == "hianime"]
    m = [r for r in on["rows"] if r["source"] == "Miruro"]

    def plays_rate(rows):
        return sum(bool(r.get("plays")) for r in rows) / len(rows) if rows else 0.0

    def median_stream(rows):
        xs = [r["stream_s"] for r in rows if r["found"]]
        return statistics.median(xs) if xs else float("inf")
    ok_plays = plays_rate(m) >= plays_rate(h)
    ok_time = median_stream(m) <= median_stream(h) * 1.10
    lines.append(f"Decision ({on['label']}): Miruro plays {plays_rate(m):.0%} vs hianime {plays_rate(h):.0%} "
                 f"({'ok' if ok_plays else 'fails'}); median stream {median_stream(m):.2f} s vs hianime "
                 f"{median_stream(h):.2f} s + 10% = {median_stream(h) * 1.10:.2f} s ({'ok' if ok_time else 'fails'}). "
                 f"Miruro first for Play: {'yes' if ok_plays and ok_time else 'no'}.")
    print("\n".join(lines))
    return 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "sources":
        return sources()
    if len(sys.argv) > 1 and sys.argv[1] == "report":
        return report([Path(p) for p in sys.argv[2:]])
    return continue_watching()


if __name__ == "__main__":
    sys.exit(main())
