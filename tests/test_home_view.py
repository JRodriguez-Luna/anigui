"""AniGUI 3.0's Home in Qt Quick (ui/home_view.py, design/3.0/screens/Main and Main-Christmas), behind
New look. Checked against today's Home (ui/home_page.py) on the same data, so no row users have
disappears; then the local-first refresh, the holiday package and when its decorations move."""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import ui_fakes  # noqa: E402
from core import holiday, home_snapshot, recommend  # noqa: E402
from core.anilist import Media  # noqa: E402
from test_new_look import new_look  # noqa: E402
from test_step4 import pump, win  # noqa: E402,F401
from ui import holiday_package, motion, theme  # noqa: E402
from ui.holiday_package import PackageError, parse  # noqa: E402
from ui.home_page import HomePage  # noqa: E402
from ui.home_view import (HomeState, QuickHomePage, Watching, effects_mode,  # noqa: E402
                          home_view, watching_line)
from ui.playback import PlaybackController  # noqa: E402

STARFALL = ui_fakes.slug(ui_fakes.SHOWS[0][0], 0)
TEA = ui_fakes.slug(ui_fakes.SHOWS[4][0], 4)
TIDE = ui_fakes.slug(ui_fakes.SHOWS[9][0], 9)
PAPER = ui_fakes.slug(ui_fakes.SHOWS[10][0], 10)
CHRISTMAS = holiday_package.package("christmas")
XMAS_IDS = (501, 500, 502, 503)                       # the fixture's AniList only knows its own shows


@pytest.fixture
def ctx(tmp_path):
    c = ui_fakes.fake_context(tmp_path)
    yield c
    c.shutdown()


@pytest.fixture
def page(ctx):
    p = QuickHomePage(ctx, PlaybackController(ctx))
    p.resize(1280, 744)
    p.show()
    yield p
    p.close()
    p.deleteLater()


def medias(ctx, ids) -> list[Media]:
    return [ctx.catalog.anilist.media(500 + i) for i in ids]


def items(page):
    def walk(item):
        yield item
        for child in item.childItems():
            yield from walk(child)
    return list(walk(page.rootObject()))


def rows_of(page) -> dict[str, list[str]]:
    return {row.key: [c.key for c in row.cards] for row in page.rows.items}


# -- the same rows as today's Home ----------------------------------------------------------------

def everything(ctx, monkeypatch):
    """Data for every row today's Home has: watching (one rewatch), a queue, new episodes, Saved,
    a list of yours on Home, Because you watched, Christmas, an 18+ show and one you're not
    interested in."""
    store = ctx.store
    for aid, i in ((STARFALL, 0), (TEA, 4), (TIDE, 9), (PAPER, 10)):
        store.set_anilist_match(aid, 500 + i, 1.0)                           # (Because you watched needs links)
    store.start_rewatch(TIDE, "1")
    store.enqueue(TEA, "8")
    store.set_latest(STARFALL, "4", seen=True)
    store.set_latest(STARFALL, "6")
    ctx.set_pref("alerts", True)
    lid = store.create_list("Movie night", "🎬")
    store.add_to_list(lid, PAPER)
    ctx.set_pref("home_rows", f"queue:1,new:1,continue:1,xmas:1,trending:1,season:1,because:1,saved:1,list:{lid}:1")
    ctx.set_pref("hide_mature", True)                                        # Pocket Dungeon Diaries goes
    store.set_not_interested(511, "Galaxy Noodle Express", True)
    monkeypatch.setattr(holiday, "CHRISTMAS_IDS", XMAS_IDS)
    anilist = ctx.catalog.anilist
    return (anilist.trending(per_page=24), anilist.season(per_page=24),
            recommend.because_rows(store, anilist.related), [m for m in anilist.airing(list(XMAS_IDS)).values()])


def old_rows(home: HomePage) -> dict[str, list[str]]:
    """Today's Home as it lays its rows out: (title -> card keys) of the rows showing."""
    out = {}
    box = home.rows_box
    for i in range(box.count()):
        holder = box.itemAt(i).widget()
        if holder is None or holder.isHidden() or holder not in home.holders.values():
            continue
        for row in holder.findChildren(type(home.trending_row), options=Qt.FindChildOption.FindDirectChildrenOnly):
            if not row.isHidden() and row.model().cards():
                out[row.title.text()] = [c.key for c in row.model().cards()]
    return out


RENAMED = {"Continue Watching": "Continue watching", "Trending Now": "Trending"}       # Main.html's words


def test_every_row_todays_home_has_with_the_same_cards(ctx, page, monkeypatch):
    trending, season, because, xmas = everything(ctx, monkeypatch)
    theme.set_holiday(True)
    old = HomePage(ctx)
    old._on_trending(trending)
    old._on_season(season)
    old._on_because(because)
    old._xmas = xmas
    old._because_key = "set"                                                 # (no fetch: the rows above)
    old.refresh_local()
    old._on_xmas(xmas)
    old.apply_rows()

    m = page.model
    m.trending, m.season, m.because, m.picks = trending, season, because, xmas
    m.package = CHRISTMAS
    view = m.refresh()

    want = {RENAMED.get(title, title): keys for title, keys in old_rows(old).items()}
    got = {row.title: [c.key for c in row.cards] for row in view.rows}
    assert got == want
    assert {row.key.split(":")[0] for row in view.rows} == {"queue", "new", "continue", "xmas", "trending", "season",
                                                            "because", "saved", "list"}
    titles = [row.title for row in view.rows]
    assert titles[:2] == ["Continue watching", "Trending"]                   # the wireframe's, under the hero
    assert titles[2:] == [RENAMED.get(t, t) for t in old_rows(old) if RENAMED.get(t, t) not in titles[:2]]
    assert all(c.item.anilist_id != 508 for r in view.rows for c in r.cards if isinstance(c.item, Media))   # 18+
    assert "anilist:511" not in got["Trending"]                                                         # not interested
    old.deleteLater()


def test_a_row_you_switched_off_stays_off_and_empty_rows_hide(ctx, page):
    ctx.set_pref("home_rows", "continue:0,trending:1")
    page.model.trending = medias(ctx, [1, 2])
    keys = [row.key for row in page.model.refresh().rows]
    assert "continue" not in keys and keys[0] == "trending"
    assert "queue" not in keys and "new" not in keys                        # nothing in them
    ctx.set_pref("home_rows", "")
    assert [row.key for row in page.model.refresh().rows][:2] == ["continue", "trending"]


def test_continue_watching_cards_say_how_much_is_left(ctx):
    item = next(i for i in ctx.store.continue_watching(limit=20) if i.show.anime_id == STARFALL)
    assert watching_line(Watching(item)) == "Ep 4 · 14 min left"                # 610 of 1420 s
    assert watching_line(Watching(item, rewatching=True)) == "Rewatching · Ep 4 · 14 min left"
    view = home_view(HomeState(watching=(Watching(item),)))
    card = view.rows[0].cards[0]
    assert view.rows[0].kind == "wide" and card.progress == pytest.approx(610 / 1420) and card.item.anime_id == STARFALL


def test_the_hero_is_the_seasons_show_or_the_holiday_pick():
    a, b, c = (Media.from_json(ui_fakes.media_json(i)) for i in (7, 1, 2))      # 7: a movie, no key art
    plain = home_view(HomeState(season=(a, b), trending=(c,)))
    assert plain.hero.kicker == "Featured this season" and plain.hero.title == b.display_title
    assert plain.hero.meta == "Fall 2026 · 12 episodes" and plain.hero.play == "Play episode 1"
    xmas = home_view(HomeState(season=(a, b), picks=(c,), package=CHRISTMAS))
    assert xmas.hero.kicker == "Holiday pick" and xmas.hero.media is c
    assert home_view(HomeState(picks=(c,))).hero is None                       # (no package: no pick)


# -- local first: the snapshot, then AniList in place ---------------------------------------------------

def test_the_snapshot_paints_at_once_and_anilist_updates_in_place(ctx, page):
    home_snapshot.save(ctx.store.path.parent, medias(ctx, [3, 1, 2]), medias(ctx, [2]), [])
    page.load_remote()                                     # nothing has been pumped: the snapshot's rows
    assert rows_of(page)["trending"] == ["anilist:503", "anilist:501", "anilist:502"]
    assert page.model.get("hasHero") and page.model.get("heroTitle") == ui_fakes.SHOWS[2][0]
    rows_model, trending = page.rows, page.rows.cards["trending"]
    changes = []
    for model in (rows_model, trending):
        for signal in ("modelReset", "rowsInserted", "rowsRemoved"):
            getattr(model, signal).connect(lambda *_a, model=model, signal=signal: changes.append((model, signal)))
    assert pump(lambda: len(rows_of(page)["trending"]) == 11)            # AniList's 12, less the 18+ one
    assert page.rows.cards["trending"] is trending                        # the same row, updated
    assert not [c for c in changes if c[1] == "modelReset"]
    assert (rows_model, "rowsRemoved") not in changes                    # no row went away and came back
    assert rows_of(page)["trending"][:3] == ["anilist:500", "anilist:501", "anilist:502"]


def test_never_an_empty_home_with_a_snapshot_and_no_network(ctx, page):
    home_snapshot.save(ctx.store.path.parent, medias(ctx, [3]), medias(ctx, [2]), [])
    ctx.runner.submit = lambda *_a, **_k: None                               # AniList never answers
    page.load_remote()
    assert set(rows_of(page)) == {"continue", "trending", "season", "saved"}


def test_the_snapshot_is_saved_on_quit(ctx, page):
    page.model.trending = medias(ctx, [1])
    page.save_snapshot()
    assert [m.anilist_id for m in home_snapshot.load(ctx.store.path.parent).trending] == [501]


def test_cover_colour_is_each_pictures_placeholder(ctx, page):
    page.model.trending = medias(ctx, [1])
    page.model.refresh()
    model = page.rows.cards["trending"]
    role = {bytes(v).decode(): k for k, v in model.roleNames().items()}
    assert model.data(model.index(0), role["color"]) == ui_fakes.SHOWS[1][7]


# -- what you do -----------------------------------------------------------------------------------------

def test_a_continue_card_plays_and_others_open(ctx, page):
    page.model.trending = medias(ctx, [1])
    page.model.refresh()
    played, opened = [], []
    page.playItem.connect(played.append)
    page.openItem.connect(opened.append)
    page.model.openCard("continue", f"show:{STARFALL}")
    page.model.openCard("trending", "anilist:501")
    assert [s.anime_id for s in played] == [STARFALL] and [m.anilist_id for m in opened] == [501]


def test_resting_on_a_continue_card_for_300_ms_warms_its_link(ctx, page):
    page.refresh_local()
    warmed = []
    page.model.playback.warm = lambda *a: warmed.append(a)
    page.model.hoverCard("continue", f"show:{STARFALL}", True)
    page.model.hoverCard("continue", f"show:{STARFALL}", False)            # moved away first: nothing
    pump(timeout=0.45)
    assert warmed == []
    page.model.hoverCard("continue", f"show:{STARFALL}", True)
    assert pump(lambda: warmed, 1.0)
    assert warmed == [(STARFALL, ui_fakes.SHOWS[0][0], "4")]


def test_the_pointer_resting_on_a_card_in_the_page_warms_it(ctx, page):
    warmed = []
    page.model.playback.warm = lambda *a: warmed.append(a)
    page.refresh_local()
    assert pump(lambda: any(i.objectName() == "row-continue" and i.property("count") for i in items(page)))
    pump(timeout=0.2)
    card = next(i for i in items(page) if i.metaObject().className().startswith("WideCard")
                and i.property("title") == ui_fakes.SHOWS[0][0])
    QTest.mouseMove(page, card.mapRectToScene(QRectF(0, 0, card.width(), 40)).center().toPoint())
    assert pump(lambda: warmed, 1.5)
    assert warmed == [(STARFALL, ui_fakes.SHOWS[0][0], "4")]


def test_the_hero_plays_opens_and_saves(ctx, page):
    page.model.season = medias(ctx, [1])
    page.model.refresh()
    played, opened = [], []
    page.playItem.connect(played.append)
    page.openItem.connect(opened.append)
    page.model.playHero()
    page.model.heroDetails()
    assert played[0].anilist_id == 501 and opened[0].anilist_id == 501
    assert not page.model.get("heroSaved")
    page.model.heroSave()                                        # finds where it streams, then saves it
    assert pump(lambda: page.model.get("heroSaved"), 5)
    assert ctx.store.find_by_anilist(501).in_library


def test_right_click_menus_are_todays(ctx, page):
    page.model.menu_test = True
    ctx.store.enqueue(TEA, "8")
    page.model.trending = medias(ctx, [1])
    page.model.refresh()
    labels = lambda: [a.text() for a in page.model.last_menu.actions()]   # noqa: E731
    page.model.cardMenu("continue", f"show:{STARFALL}")
    assert labels() == ["Remove from Continue Watching", "Clear All Watch History…"]
    page.model.cardMenu("queue", f"queue:{TEA}")
    assert labels() == ["Watch this first", "Remove from your queue"]
    page.model.cardMenu("trending", "anilist:501")
    assert labels() == ["Not interested"]
    page.model.last_menu.actions()[0].trigger()
    assert "anilist:501" not in rows_of(page).get("trending", [])
    page.model.cardMenu("continue", f"show:{STARFALL}")
    page.model.last_menu.actions()[0].trigger()
    assert f"show:{STARFALL}" not in rows_of(page)["continue"]


def test_see_all_goes_somewhere_that_exists(ctx, page):
    ctx.store.enqueue(TEA, "8")
    page.model.trending = medias(ctx, [1])
    page.model.refresh()
    asked = []
    page.seeAllRequested.connect(asked.append)
    for key in ("continue", "trending", "saved", "queue"):
        page.model.seeAll(key)
    assert asked == ["library", "trending", "saved"]                      # the queue has nowhere yet


# -- the holiday package -----------------------------------------------------------------------------------

def test_the_christmas_package_is_a_folder_and_a_manifest():
    pkg = CHRISTMAS
    assert pkg.kicker == "Holiday pick" and pkg.shelf == "Christmas anime ❄"
    assert pkg.tokens["accent"] == "#CC343C" and pkg.tokens["textOnAccent"] == "#FFFFFF"
    assert pkg.lights.picture.name == "lights.svg" and pkg.lights.twinkle.picture.name == "lights-glow.svg"
    assert pkg.snow.flake.is_file() and pkg.snow.still.is_file()
    folder = holiday_package.FOLDER / "christmas"
    assert (folder / "NOTE.md").is_file() and "placeholder" in (folder / "NOTE.md").read_text().lower()
    assert not [p for p in folder.iterdir() if p.suffix in (".qml", ".py", ".js")]       # no drawing code


def bad(tmp_path, change) -> str:
    folder = tmp_path / "bad"
    if folder.exists():
        for p in folder.iterdir():
            p.unlink()
    folder.mkdir(exist_ok=True)
    data = json.loads((holiday_package.FOLDER / "christmas" / "manifest.json").read_text())
    for name in ("lights.svg", "lights-glow.svg", "flake.svg", "snow-still.svg"):
        (folder / name).write_text((holiday_package.FOLDER / "christmas" / name).read_text())
    change(data)
    (folder / "manifest.json").write_text(json.dumps(data))
    with pytest.raises(PackageError) as err:
        parse(folder)
    return str(err.value)


def test_the_loader_takes_only_what_it_knows(tmp_path):
    assert "isn't a token" in bad(tmp_path, lambda d: d["tokens"].update(bg="#000000"))
    assert "colour" in bad(tmp_path, lambda d: d["tokens"].update(accent="red; x"))
    assert "in the package's folder" in bad(tmp_path, lambda d: d["lights"].update(picture="../christmas/lights.svg"))
    assert "in the package's folder" in bad(tmp_path, lambda d: d["snow"].update(flake="missing.svg"))
    assert "per_second" in bad(tmp_path, lambda d: d["snow"].update(per_second="lots"))
    assert "kicker" in bad(tmp_path, lambda d: d.pop("kicker"))
    with pytest.raises(PackageError):
        parse(tmp_path / "nowhere")


def test_which_package_is_on_comes_from_the_rule_table():
    assert holiday_package.active("auto", dt.date(2026, 12, 25)) is CHRISTMAS
    assert holiday_package.active("auto", dt.date(2026, 7, 4)) is None
    assert holiday_package.active("off", dt.date(2026, 12, 25)) is None
    assert [r.name for r in holiday.RULES] == [p.name for p in holiday_package.FOLDER.iterdir() if p.is_dir()]


def test_anigui_today_pretends_its_another_day(monkeypatch):
    monkeypatch.setenv("ANIGUI_TODAY", "2026-12-25")
    assert holiday.current_day() == dt.date(2026, 12, 25) and holiday.is_christmas()
    from ui.festive import countdown_text
    assert countdown_text() == "🎄 Merry Christmas!"
    monkeypatch.setenv("ANIGUI_TODAY", "not a day")
    assert holiday.current_day() == dt.date.today()


def theme_of(page):
    return page.engine().singletonInstance("AniGUI", "Theme")


def test_the_package_swaps_the_accent_and_back(ctx, page):
    t = theme_of(page)
    assert t.property("accent").name().lower() == theme.user_accent().lower()
    page.set_holiday(CHRISTMAS)
    assert pump(lambda: t.property("accent").name().lower() == "#cc343c")
    assert t.property("textOnAccent").name().lower() == "#ffffff"
    page.set_holiday(None)
    assert pump(lambda: t.property("accent").name().lower() == theme.user_accent().lower())
    assert t.property("textOnAccent").name().lower() == "#1a0e07"


def test_holiday_off_loads_nothing(ctx, page, monkeypatch):
    asked = []
    real = ctx.runner.submit
    ctx.runner.submit = lambda fn, *a, **k: (asked.append(k.get("group")), real(fn, *a, **k))[1]
    page.set_holiday(None)
    pump(timeout=0.3)
    loaders = {i.objectName(): i for i in items(page) if i.metaObject().className() == "QQuickLoader"}
    assert set(loaders) == {"lights", "snow"} or set(loaders) == {"lights"}
    assert all(l.property("source").toString() == "" and l.property("item") is None for l in loaders.values())
    assert not [i for i in items(page) if "Particle" in i.metaObject().className()]
    assert "home3-picks" not in asked

    monkeypatch.setattr(holiday, "CHRISTMAS_IDS", XMAS_IDS)
    page.set_holiday(CHRISTMAS)                                       # on: the lights, the snow, the picks row
    page.model.season = medias(ctx, [1])
    assert pump(lambda: "xmas" in rows_of(page) and page.model.get("heroKicker") == "Holiday pick", 5)
    assert pump(lambda: [i for i in items(page) if "ParticleSystem" in i.metaObject().className()])
    page.set_holiday(None)
    assert pump(lambda: not [i for i in items(page) if "Particle" in i.metaObject().className()])
    assert "xmas" not in rows_of(page) and page.model.get("heroKicker") == "Featured this season"


# -- when the decorations move --------------------------------------------------------------------------

@pytest.mark.parametrize("active, minimized, video, visible, reduce, want", [
    (True, False, False, True, False, "running"),
    (False, False, False, True, False, "paused"),           # in the background
    (True, True, False, True, False, "paused"),             # minimised
    (True, False, True, True, False, "paused"),             # covered by a playing video
    (True, False, False, False, False, "paused"),           # another page is open
    (True, False, False, True, True, "still"),              # Reduce motion: they show and never move
    (False, True, True, False, True, "still"),
])
def test_effects_mode(active, minimized, video, visible, reduce, want):
    assert effects_mode(active, minimized, video, visible, reduce) == want


def test_the_page_follows_the_reasons_to_hold_still(ctx, page):
    motion.set_reduce_motion(False)
    page.update_effects()                       # (the page read Reduce motion when it was shown)
    try:
        page.set_holiday(CHRISTMAS)
        assert page.model.get("effects") == "running"
        motion.set_quiet("video", True)                                # an episode plays
        assert page.model.get("effects") == "paused"
        assert pump(lambda: any(i.metaObject().className() == "QQuickParticleSystem" and i.property("paused")
                                for i in items(page)))
        motion.set_quiet("video", False)
        motion.set_quiet("away", True)                                 # you're in another app
        assert page.model.get("effects") == "paused"
        motion.set_quiet("away", False)
        page.hide()
        assert page.model.get("effects") == "paused"
        page.show()
        motion.set_reduce_motion(True)
        page.update_effects()
        assert page.model.get("effects") == "still"
        assert pump(lambda: not any(i.metaObject().className() == "QQuickParticleSystem" and i.property("running")
                                    for i in items(page)))
    finally:
        motion.reset_quiet()
        motion.set_reduce_motion(None)


def test_nothing_draws_while_nothing_changes(ctx, page):
    page.model.trending = medias(ctx, [1, 2])
    page.model.refresh()
    frames = []
    page.quickWindow().afterRendering.connect(lambda: frames.append(1))
    pump(timeout=1.0)                                                   # pictures land, fades end
    frames.clear()
    pump(timeout=1.0)
    assert frames == []


# -- in the window ------------------------------------------------------------------------------------------

def test_new_look_off_leaves_todays_home_untouched(win):
    new_look(win, False)
    assert win.built("quick_home") is None and win._home() is win.home
    win.ctx.set_pref("new_look", True)
    assert pump(lambda: win.built("quick_home") is not None and win.stack.currentWidget() is win.quick_home)
    assert win.topbar.model.get("current") == "home"
    win.ctx.set_pref("new_look", False)
    assert pump(lambda: win.stack.currentWidget() is win.home)
    assert win._home() is win.home
    win.go(win.stats)
    win.back()
    assert win.stack.currentWidget() is win.home


def test_with_new_look_only_the_new_home_asks_anilist(win, monkeypatch):
    asked = []
    real = win.ctx.runner.submit
    monkeypatch.setattr(win.ctx.runner, "submit", lambda fn, *a, **k: (asked.append(k.get("group")), real(fn, *a, **k))[1])
    win.ctx.set_pref("new_look", True)
    monkeypatch.setattr(win.alerts, "start", lambda: None)
    win.start()
    assert pump(lambda: rows_of(win.quick_home).get("trending"), 5)
    assert "home3-trending" in asked and "home3-season" in asked
    assert not [g for g in asked if g and g.startswith("home-")]              # today's Home stays quiet
    win.go(win.stats)
    win.back()
    assert win.stack.currentWidget() is win.quick_home


def test_the_window_hands_the_holiday_to_the_new_home_and_show_page(win, monkeypatch):
    monkeypatch.setattr(holiday, "CHRISTMAS_IDS", XMAS_IDS)
    win.ctx.set_pref("new_look", True)
    pump(lambda: win.built("quick_home") is not None)
    win.ctx.set_pref("holiday_theme", "auto")
    win.apply_holiday(today=dt.date(2026, 12, 11), animate=False)
    assert win.holiday_pkg is CHRISTMAS
    assert pump(lambda: win.quick_home.model.get("holiday").get("snow"))
    show_theme = theme_of(win.quick)
    assert pump(lambda: show_theme.property("accent").name().lower() == "#cc343c")
    win.ctx.set_pref("holiday_theme", "off")
    win.apply_holiday(today=dt.date(2026, 12, 11), animate=False)
    assert win.holiday_pkg is None and win.quick_home.model.get("holiday") == {}
    assert win.home._xmas is None                                         # today's Home never fetched it


def test_see_all_opens_existing_pages(win):
    win.ctx.set_pref("new_look", True)
    pump(lambda: win.built("quick_home") is not None)
    win.quick_home.seeAllRequested.emit("library")
    assert win.stack.currentWidget() is win.quick_library               # New look: the 3.0 Library
    win.quick_home.seeAllRequested.emit("trending")
    assert win.stack.currentWidget() is win.browse                       # New look: the 3.0 Browse
    assert win.browse.model.get("title") == "Browse"
    assert win.browse.model.get("sortLabel") == "Sort: Trending"


def test_cards_open_the_new_show_page(win):
    win.ctx.set_pref("new_look", True)
    assert pump(lambda: win.built("quick_home") is not None and win.quick_home.rows.items)
    win.quick_home.model.openCard("continue", f"show:{STARFALL}")
    assert pump(lambda: win.stack.currentWidget() is win.quick and win.quick.anime_id == STARFALL)
