"""Can people still play episodes? Tries 3 known episodes through each source, the way Play does.

    python tools/stream_check.py run result.json             # check now, write the result
    python tools/stream_check.py decide previous.json result.json

`run` asks hianime (in-app resolver) and Miruro for each episode, then downloads the first
video segment with the player's own headers (tools/bench_resolve.py). A source passes when all
three episodes play. `decide` compares this result with the previous run's and prints what the
nightly workflow (.github/workflows/stream-check.yml) should do with its issue:
`action=report|close|none`, the failing sources, and a Markdown body.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

SOURCES = ("hianime", "Miruro")
# Shows that have been on both sources for years, with AniList ids (never matched by title alone)
EPISODES = ((21, "1"), (154587, "1"), (1535, "1"))      # ONE PIECE, Frieren, Death Note
ISSUE_TITLE = "Stream check: episodes don't play from a source"


def run() -> dict:
    from bench_resolve import Case, run_hianime, run_miruro
    from core.anilist import AniListClient
    from core.store import Store

    with tempfile.TemporaryDirectory(prefix="anigui-stream-check-") as d:
        tmp = Path(d)
        shared = Store(tmp / "shared.db")
        anilist = AniListClient(cache=shared)
        result = {source: {"ok": True, "episodes": []} for source in SOURCES}
        for i, (anilist_id, episode) in enumerate(EPISODES):
            case = Case("check", anilist_id, episode)
            try:
                media = anilist.media(anilist_id)
            except Exception as exc:  # noqa: BLE001 - AniList down: neither source can be asked
                media, problem = None, f"AniList didn't answer ({exc})"
            for source in SOURCES:
                title = media.display_title if media else f"AniList #{anilist_id}"
                if media is None:
                    row = {"error": problem}
                elif source == "hianime":
                    store = Store(tmp / f"{i}-hianime.db")
                    row = run_hianime(case, media, store, anilist, tmp)
                    store.close()
                else:
                    row = run_miruro(case, media, tmp, shared)
                plays = bool(row.get("plays"))
                result[source]["episodes"].append({
                    "title": title, "episode": episode, "plays": plays,
                    "what": row.get("error") or row.get("segment") or ""})
                result[source]["ok"] &= plays
                print(f"{source:8s} {title[:32]:32s} ep {episode}: "
                      f"{'plays' if plays else 'FAILED'} {row.get('error') or row.get('segment') or ''}", flush=True)
        shared.close()
    return result


def failing(result: dict | None) -> set[str]:
    if not result:
        return set()
    return {s for s in SOURCES if not result.get(s, {}).get("ok", True)}


def decide(previous: dict | None, current: dict, run_url: str = "") -> dict:
    """What to do with the issue: report a source that failed this run and the one before,
    close it when both pass, else nothing."""
    now = failing(current)
    twice = sorted(now & failing(previous), key=SOURCES.index)
    if twice:
        lines = [f"**{', '.join(twice)}** couldn't play these episodes two checks in a row:", ""]
        for source in twice:
            for ep in current[source]["episodes"]:
                if not ep["plays"]:
                    lines.append(f"- {source}: {ep['title']} episode {ep['episode']}: {ep['what'] or 'no stream'}")
        if run_url:
            lines += ["", f"Run: {run_url}"]
        return {"action": "report", "sources": twice, "body": "\n".join(lines)}
    if not now:
        return {"action": "close", "sources": [], "body": f"Both sources play all three episodes again. {run_url}".strip()}
    return {"action": "none", "sources": sorted(now, key=SOURCES.index), "body": ""}


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "run":
        result = run()
        Path(sys.argv[2]).write_text(json.dumps(result, indent=1))
        return 0
    if len(sys.argv) >= 4 and sys.argv[1] == "decide":
        prev_path, cur_path = Path(sys.argv[2]), Path(sys.argv[3])
        previous = json.loads(prev_path.read_text()) if prev_path.is_file() else None
        current = json.loads(cur_path.read_text())
        out = decide(previous, current, run_url=sys.argv[4] if len(sys.argv) > 4 else "")
        Path("issue.md").write_text(out["body"] + "\n")
        print(f"action={out['action']}")
        print(f"title={ISSUE_TITLE}")
        print(f"sources={', '.join(out['sources'])}")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
