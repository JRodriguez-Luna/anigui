"""Home's AniList rows as they were when AniGUI quit (3.0 design, "Data and caching").

Home shows them at once on the next launch, then refreshes them in the background and updates
the rows in place (stale-while-revalidate). Trending, This season and Because you watched only:
Continue Watching, your queue and your lists come from the database and are always current.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass

from pathlib import Path

from .anilist import Media
from .recommend import BecauseRow

VERSION = 1


@dataclass(frozen=True)
class Snapshot:
    trending: list[Media]
    season: list[Media]
    because: list[BecauseRow]


NAME = "home-snapshot.json"       # next to the database it came with


def save(folder: Path, trending: list[Media], season: list[Media], because: list[BecauseRow]) -> None:
    data = {"version": VERSION,
            "trending": [m.to_dict() for m in trending], "season": [m.to_dict() for m in season],
            "because": [{"anilist_id": b.anilist_id, "title": b.title, "picks": [m.to_dict() for m in b.picks]}
                        for b in because]}
    path = folder / NAME
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".part")      # written whole or not at all
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def load(folder: Path) -> Snapshot | None:
    """The last snapshot, or None when there's none (or it's from another version, or damaged)."""
    try:
        data = json.loads((folder / NAME).read_text(encoding="utf-8"))
        if data.get("version") != VERSION:
            return None
        return Snapshot([Media.from_dict(m) for m in data["trending"]],
                        [Media.from_dict(m) for m in data["season"]],
                        [BecauseRow(b["anilist_id"], b["title"], [Media.from_dict(m) for m in b["picks"]])
                         for b in data["because"]])
    except (OSError, ValueError, KeyError, TypeError):
        return None
