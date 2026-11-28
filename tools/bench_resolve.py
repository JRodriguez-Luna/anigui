"""Times finding an episode's stream: ani-cli (2.x) against the in-app resolver (3.0).

    .venv/bin/python tools/bench_resolve.py [how many shows, default 4] [rounds, default 2]

Uses your Continue Watching shows (their latest episode), alternates the two ways so neither
gets a warmer network, and checks both found the same stream. Writes bench-resolve.txt.
Needs the same network access as playing (a VPN such as Cloudflare WARP where hianime is blocked).
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.ani_cli import AniCliError, resolve_stream  # noqa: E402
from core.catalog import Catalog  # noqa: E402
from core.hianime import HianimeError  # noqa: E402
from core.miruro import MiruroError  # noqa: E402,F401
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


def main() -> int:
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


if __name__ == "__main__":
    sys.exit(main())
