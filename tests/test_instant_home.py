"""Home at once (3.0 design, "Data and caching"): the rows saved when AniGUI quit show at launch,
AniList refreshes them in place, and the first posters on screen come from disk before the
window's first paint, so they don't fade in."""

from __future__ import annotations

import json

from core import home_snapshot
from core.covers import CoverCache
from core.recommend import BecauseRow
from test_step4 import pump, win  # noqa: F401
from ui.images import ImageLoader
from ui_fakes import SHOWS, fake_art


def medias(win, ids):
    return [win.ctx.catalog.anilist.media(500 + i) for i in ids]


# -- the snapshot ---------------------------------------------------------------------------------

def test_the_snapshot_keeps_rows_as_they_were(win, tmp_path):
    trending, season = medias(win, [0, 1, 8]), medias(win, [2])
    because = [BecauseRow(504, "Tea House on Cloud Street", medias(win, [3, 5]))]
    home_snapshot.save(tmp_path, trending, season, because)
    snap = home_snapshot.load(tmp_path)
    assert snap.trending == trending and snap.season == season and snap.because == because
    assert snap.trending[2].maturity.mature                              # 18+ still known offline


def test_a_damaged_or_old_snapshot_is_ignored(tmp_path):
    assert home_snapshot.load(tmp_path) is None
    (tmp_path / home_snapshot.NAME).write_text("{not json")
    assert home_snapshot.load(tmp_path) is None
    (tmp_path / home_snapshot.NAME).write_text(json.dumps({"version": 0, "trending": []}))
    assert home_snapshot.load(tmp_path) is None


# -- Home ---------------------------------------------------------------------------------------------

def test_home_shows_the_saved_rows_at_once(win):
    folder = win.ctx.store.path.parent
    home_snapshot.save(folder, medias(win, [3, 1]), medias(win, [2]), [])
    win.ctx.runner.submit = lambda *_a, **_k: None                       # AniList hasn't answered
    win.home.load_remote()
    assert win.home.hero.items[0].anilist_id == 503                     # on screen: before the first paint
    win.home.hero.update()
    assert pump(lambda: win.home.trending_row.model().cards())          # further down: right after it
    assert [c.title for c in win.home.trending_row.model().cards()] == [SHOWS[3][0], SHOWS[1][0]]
    assert [c.title for c in win.home.season_row.model().cards()] == [SHOWS[2][0]]


def test_a_fresher_answer_isnt_overwritten_by_the_snapshot(win):
    home_snapshot.save(win.ctx.store.path.parent, medias(win, [3, 1]), [], [])
    win.ctx.runner.submit = lambda *_a, **_k: None
    win.home.load_remote()
    win.home._on_trending(medias(win, [5]))                             # AniList answered first
    win.home.hero.update()
    pump(lambda: False, 0.3)
    assert [c.title for c in win.home.trending_row.model().cards()] == [SHOWS[5][0]]


def loaded(win):
    win.home.load_remote()
    assert pump(lambda: getattr(win.home, "_trending", None) and not win.home.trending_row.model().is_loading())


def test_the_refresh_updates_rows_in_place(win):
    loaded(win)
    home = win.home
    before = (home.trending_row.height(), home.widget().sizeHint().height(), home.hero.current)
    same = list(home._trending)
    home._on_trending(same)                                             # the same answer again
    assert (home.trending_row.height(), home.widget().sizeHint().height(), home.hero.current) == before
    fresh = list(reversed(same))
    home._on_trending(fresh)                                            # a new order: cards change, nothing moves
    assert [c.title for c in home.trending_row.model().cards()][0] == fresh[0].display_title
    assert home.trending_row.height() == before[0]


def test_closing_the_window_saves_the_snapshot(win):
    loaded(win)
    win.close()
    snap = home_snapshot.load(win.ctx.store.path.parent)
    assert snap is not None and [m.anilist_id for m in snap.trending] == [m.anilist_id for m in win.home._trending]


# -- posters from disk before the first paint ----------------------------------------------------------

def test_preload_uses_pictures_already_on_disk_and_never_downloads(tmp_path):
    asked = []
    covers = CoverCache(tmp_path / "covers", fetcher=lambda url: asked.append(url) or fake_art(url))
    covers.get("fake://cover/1")                                        # on disk from an earlier launch
    asked.clear()
    images = ImageLoader(covers)
    assert images.preload([("fake://cover/1", 150, 225), ("fake://cover/2", 150, 225)]) == 1
    assert asked == []                                                  # cover 2 wasn't downloaded
    assert images.pixmap("fake://cover/1", 150, 225) is not None        # ready for the first paint…
    assert images.alpha("fake://cover/1") == 1.0                        # …with no fade


def test_home_warms_the_posters_on_screen(win):
    images = win.ctx.images
    cards = win.home.continue_row.model().cards()
    for c in cards:
        images.covers.get(c.cover)                                      # on disk from last time
    images._cache.clear()
    assert win.home.warm_posters() == len({c.cover for c in cards if c.cover})
    assert all(images.pixmap(c.cover, 150, 225) is not None for c in cards if c.cover)
