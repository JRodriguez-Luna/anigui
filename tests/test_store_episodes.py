"""3.0 local-first data for the show page: each show's episode list in the new `episodes` table,
and its AniList details kept for 30 days, so the page paints from disk and refreshes in place."""

from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import ui_fakes  # noqa: E402
from core import store as store_mod  # noqa: E402
from core.anilist import AniListClient  # noqa: E402
from core.catalog import Catalog  # noqa: E402
from core.store import Store  # noqa: E402

STARFALL = ui_fakes.slug("Starfall Academy", 0)


def catalog(tmp_path) -> Catalog:
    s = Store(tmp_path / "anigui.db")
    return Catalog(s, hianime=ui_fakes.FakeHianime(),
                   anilist=AniListClient(cache=s, transport=ui_fakes.fake_anilist_transport),
                   miruro=ui_fakes.OfflineMiruro())


def test_episodes_are_saved_and_read_back(tmp_path):
    s = Store(tmp_path / "anigui.db")
    s.upsert_show("show-1", "Show")
    before = time.time()
    s.save_episodes("show-1", [("1", "101", "Pilot"), ("1.5", "102", None)])
    episodes, fetched_at = s.saved_episodes("show-1")
    assert episodes == [("1", "101", "Pilot"), ("1.5", "102", None)] and fetched_at >= before
    s.save_episodes("show-1", [("1", "101", "Pilot"), ("2", "103", "Two")])       # replaced, not appended
    assert [n for n, _i, _t in s.saved_episodes("show-1")[0]] == ["1", "2"]
    assert s.saved_episodes("nobody") is None


def test_only_saved_shows_keep_episodes_and_they_go_with_the_show(tmp_path):
    s = Store(tmp_path / "anigui.db")
    s.save_episodes("not-saved", [("1", "1", None)])
    assert s.saved_episodes("not-saved") is None
    s.upsert_show("old-id", "Show")
    s.save_episodes("old-id", [("1", "1", None)])
    s.rename_show("old-id", "new-id", "Show")              # a stale id repaired: the list is refetched
    assert s.saved_episodes("old-id") is None


def test_the_table_needs_no_schema_bump_so_2x_still_opens_the_database(tmp_path):
    path = tmp_path / "anigui.db"
    conn = sqlite3.connect(path)                            # a database 2.x made: no episodes table
    conn.executescript(store_mod._SCHEMA.split("CREATE TABLE IF NOT EXISTS episodes")[0])
    conn.execute(f"PRAGMA user_version={store_mod.SCHEMA_VERSION}")
    conn.close()
    s = Store(path)
    assert s.upgraded_from is None and s.upgrade_backup is None      # nothing to back up: no upgrade
    s.upsert_show("show-1", "Show")
    s.save_episodes("show-1", [("1", "1", None)])
    version = sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0]
    assert version == 3                                     # 2.x (schema 3) opens anything up to 3


def test_fetching_episodes_saves_them_for_next_time(tmp_path):
    c = catalog(tmp_path)
    c.store.upsert_show(STARFALL, "Starfall Academy")
    assert c.saved_episodes(STARFALL) == []
    fetched = c.episodes(STARFALL)
    assert c.saved_episodes(STARFALL) == fetched and len(fetched) == 24


def test_kept_details_outlive_anilists_cache(tmp_path):
    c = catalog(tmp_path)
    c.store.upsert_show(STARFALL, "Starfall Academy")
    media = c.show_media(STARFALL, "Starfall Academy")
    related, recs = c.related(media.anilist_id)
    assert related and recs
    with c.store._tx() as conn:                             # a month later: AniList's answers expired
        conn.execute("UPDATE cache SET expires_at = ? WHERE key LIKE 'anilist:%'", (time.time() - 1,))
    assert c.store.cache_get_json("anilist:anything") is None
    kept = c.kept_media(media.anilist_id)
    assert kept == media and kept.maturity == media.maturity
    kept_related, kept_recs = c.kept_related(media.anilist_id)
    assert [(r.relation, r.media) for r in kept_related] == [(r.relation, r.media) for r in related]
    assert kept_recs == recs
    assert c.kept_media(None) is None and c.kept_related(999) is None
