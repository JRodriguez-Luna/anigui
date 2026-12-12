"""The 3.0 Show screen (ui/show_view.py, ui/qml/Show.qml): what the episode grid and the Play
button show, that it matches the 2.x page on the same data, that it paints from disk before the
network answers and then updates in place, and what each thing you can do on it does."""

from __future__ import annotations

import re
import sys
import threading
import time
from dataclasses import fields
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import (Q_ARG, QBuffer, QCoreApplication, QMetaObject, QPoint, QPointF,  # noqa: E402
                            Qt, QUrl)
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import ui_fakes  # noqa: E402
from core.anilist import Media  # noqa: E402
from core.covers import CoverError  # noqa: E402
from core.fillers import FILLER, FillerInfo  # noqa: E402
from core.hianime import Episode  # noqa: E402
from core.store import Progress  # noqa: E402
from ui import theme  # noqa: E402
from ui.playback import PlaybackController  # noqa: E402
from ui.show_view import QuickShowPage, ShowState, episode_view, tile_label  # noqa: E402

STARFALL = ui_fakes.slug("Starfall Academy", 0)      # the fixture has you partway through episode 4
TIDECALLER = ui_fakes.slug("Tidecaller", 9)


def pump(cond=lambda: False, timeout: float = 5.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return cond()


# -- the pure state ----------------------------------------------------------------------------------

def eps(n: int) -> tuple[Episode, ...]:
    return tuple(Episode(str(i), str(100 + i), f"Title {i}") for i in range(1, n + 1))


def progress(*rows) -> dict[str, Progress]:
    """rows: (episode, position, duration, completed); later rows were watched more recently."""
    return {ep: Progress("show", ep, pos, dur, done, "gui", float(t))
            for t, (ep, pos, dur, done) in enumerate(rows, start=1)}


def by_number(items):
    return {i.number: i for i in items}


def test_states_labels_and_what_play_does():
    p = progress(("1", 1400, 1400, True), ("2", 1400, 1400, True), ("3", 610, 1420, False))
    items, play = episode_view(ShowState(episodes=eps(6), progress=p))
    assert (play.kind, play.number, play.label) == ("resume", "3", "Resume episode 3 · 10:10")
    assert play.short == "Resume 3" and not play.rewatching
    shown = by_number(items)
    assert [tile_label(shown[n]) for n in "1234"] == [
        "Episode 1 · Watched", "Episode 2 · Watched", "Episode 3 · 14 min left", "Episode 4"]
    assert [n for n, i in shown.items() if i.up_next] == ["3"]

    _items, play = episode_view(ShowState(episodes=eps(6), progress=progress(("2", 1400, 1400, True))))
    assert (play.kind, play.label) == ("next", "Play episode 3")
    _items, play = episode_view(ShowState(episodes=eps(2), progress=progress(("1", 1, 1, True), ("2", 1, 1, True))))
    assert (play.kind, play.number, play.label) == ("rewatch", "1", "Watch again")
    items, play = episode_view(ShowState(episodes=eps(3)))
    assert (play.kind, play.label) == ("play", "Play episode 1") and not any(i.up_next for i in items)
    _items, play = episode_view(ShowState(episodes=eps(3), progress=progress(("1", 1, 1, True)), rewatch=("2", 1)))
    assert (play.label, play.rewatching) == ("Rewatch episode 2", True)
    assert episode_view(ShowState())[1].number is None


def test_skip_and_hide_fillers():
    fillers = FillerInfo({"4": FILLER, "5": FILLER}, complete=True)
    p = progress(("3", 1, 1, True))
    _items, play = episode_view(ShowState(episodes=eps(8), progress=p, fillers=fillers, skip_fillers=True))
    assert play.number == "6"                                  # Skip fillers: Up next steps over 4 and 5
    items, _play = episode_view(ShowState(episodes=eps(8), progress=p, fillers=fillers, hide_fillers=True))
    assert [i.number for i in items] == ["1", "2", "3", "4", "6", "7", "8"]   # 4 is Up next: it stays
    items, _play = episode_view(ShowState(episodes=eps(8), progress=p, fillers=fillers, hide_fillers=True,
                                          jumped_to="5"))
    assert "5" in [i.number for i in items] and by_number(items)["5"].hit


def test_shield_coming_soon_new_busy_and_playing():
    p = progress(("1", 1, 1, True))
    items, _play = episode_view(ShowState(
        episodes=eps(6), progress=p, spoiler_shield=True, coming=(7, 4102444800), new=frozenset({"6"}),
        busy=("3", "Starting…"), playing="2", christmas=frozenset({"5"}), saved=lambda n: "saved" if n == "1" else None,
        stills={"2": "https://img/2.jpg"}))
    shown = by_number(items)
    assert not shown["1"].shield and not shown["2"].shield     # watched, and the one playing
    assert shown["4"].shield and shown["4"].title is None      # past where you are: blurred, no title
    assert items[-1].upcoming and items[-1].number == "7" and tile_label(items[-1]).startswith("Episode 7 · ")
    assert shown["6"].new and not shown["5"].new and shown["5"].christmas
    assert shown["3"].busy == "Starting…" and shown["2"].playing and tile_label(shown["2"]) == "Episode 2 · Playing"
    assert shown["1"].saved == "saved" and shown["2"].still == "https://img/2.jpg"
    items, _play = episode_view(ShowState(episodes=eps(6), coming=(9, 4102444800)))
    assert not items[-1].upcoming                              # not the next one after the last: no card


# -- the page ----------------------------------------------------------------------------------------

@pytest.fixture
def ctx(tmp_path):
    c = ui_fakes.fake_context(tmp_path)
    yield c
    c.shutdown()


@pytest.fixture
def playback(ctx, monkeypatch):
    pb = PlaybackController(ctx)
    pb.played, pb.warmed = [], []
    monkeypatch.setattr(pb, "play", lambda aid, title, ep, player=None, start=None: pb.played.append((aid, title, ep)))
    monkeypatch.setattr(pb, "warm", lambda aid, title, ep: pb.warmed.append((aid, ep)))
    return pb


@pytest.fixture
def page(ctx, playback):
    p = QuickShowPage(ctx, playback)
    p.resize(1280, 800)
    p.show()
    yield p
    p.close()
    p.deleteLater()


def open_starfall(page, title="Starfall Academy", anime_id=STARFALL, **kw):
    page.open_show(anime_id, title, **kw)
    assert pump(lambda: page.episodes_model.items and page.show_model.media and page.show_model.fillers)


def item_named(page, name: str) -> QQuickItem | None:
    """An item on screen by objectName (the grid's tiles are visual children only)."""
    todo = [page.rootObject()]
    while todo:
        item = todo.pop()
        if item.objectName() == name:
            return item
        todo.extend(item.childItems())
    return None


def qml_text(page, name: str) -> str:
    item = item_named(page, name)
    return item.property("text") if item is not None else None


def picture(page, name: str) -> QQuickItem | None:
    """The image a Picture shows inside an item on screen (the cover, a tile)."""
    todo = [item_named(page, name)]
    while todo:
        item = todo.pop()
        if item.inherits("QQuickImage"):
            return item
        todo.extend(item.childItems())
    return None


def shown(image: QQuickItem) -> bool:
    """The picture is loaded and has faded in."""
    return image.property("opacity") == 1


def center_of(page, name: str) -> QPoint:
    item = item_named(page, name)
    p = item.mapToScene(QPointF(item.width() / 2, 40))
    return QPoint(int(p.x()), int(p.y()))


def test_the_qml_loads_cleanly_and_shows_the_show(page):
    assert page.errors() == []
    open_starfall(page)
    assert pump(lambda: qml_text(page, "title") == "Starfall Academy")
    assert qml_text(page, "watched") == "0 of 24 watched"
    assert item_named(page, "tile-4") is not None
    m = page.show_model
    assert m.get("playLabel") == "Resume episode 4 · 10:10"
    assert "24 episodes" in m.get("meta") and m.get("genres") == ["Action", "Fantasy"]
    assert m.get("wash") != "#1c1e25"
    assert pump(lambda: shown(picture(page, "cover")))


def test_resume_is_warmed_and_play_calls_playback(page, playback):
    open_starfall(page)
    assert (STARFALL, "4") in playback.warmed                  # Play starts at once (3.0)
    page.show_model.play()
    assert playback.played[-1] == (STARFALL, "Starfall Academy", "4")
    assert pump(lambda: item_named(page, "tile-7") is not None)
    QTest.mouseClick(page, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center_of(page, "tile-7"))
    assert pump(lambda: playback.played[-1][2] == "7", 2)


def test_watch_again_starts_a_rewatch(page, ctx, playback):
    for n in range(1, 25):
        ctx.store.mark_watched(STARFALL, str(n))
    open_starfall(page)
    assert page.show_model.get("playLabel") == "Watch again"
    page.show_model.play()
    assert ctx.store.rewatch(STARFALL)[0] == "1" and playback.played[-1][2] == "1"
    assert page.show_model.get("rewatching")
    page.show_model.stopRewatch()
    assert ctx.store.rewatch(STARFALL) is None and page.show_model.get("playLabel") == "Watch again"


def test_resting_on_an_episode_for_300_ms_warms_it(page, playback):
    open_starfall(page)
    m = page.show_model
    m.hoverEpisode("10", True)
    m.hoverEpisode("10", False)                                # just passing over: nothing
    started = time.monotonic()
    m.hoverEpisode("9", True)
    assert pump(lambda: (STARFALL, "9") in playback.warmed, 2)
    assert time.monotonic() - started >= 0.28
    pump(timeout=0.4)
    assert (STARFALL, "10") not in playback.warmed

    assert pump(lambda: item_named(page, "tile-3") is not None)
    QTest.mouseMove(page, center_of(page, "tile-3"))           # the real pointer, through the QML
    assert pump(lambda: (STARFALL, "3") in playback.warmed, 2)


def test_parity_with_the_2x_page(ctx, playback):
    """The new page and DetailPage, on the same data, agree on Play and on every episode."""
    from ui.detail_page import DetailPage

    old = DetailPage(ctx, playback)
    new = QuickShowPage(ctx, playback)
    new.resize(1280, 800)

    def norm(text: str) -> str:
        return re.sub(r"\s+", " ", text.lstrip("▶↺ ")).strip().lower()

    def compare(anime_id, title):
        old.open_show(anime_id, title)
        new.open_show(anime_id, title)
        assert pump(lambda: old.grid.model_.items and old.fillers and new.show_model.fillers
                    and new.episodes_model.items, 8)
        pump(timeout=0.2)
        assert norm(old.play_btn.text()) == norm(new.show_model.get("playLabel"))
        assert (not old.rewatch_btn.isHidden()) == new.show_model.get("rewatching")
        mine = by_number(new.episodes_model.items)
        skip = {"still", "new", "left"}
        for item in old.grid.model_.items:
            other = mine[item.number]
            for f in fields(item):
                if f.name not in skip:
                    assert getattr(item, f.name) == getattr(other, f.name), (title, item.number, f.name)

    compare(STARFALL, "Starfall Academy")                      # partway through 4
    ctx.catalog.hianime.counts[TIDECALLER] = 250               # a long show, deep in: 2.x's third page
    ctx.store.upsert_show(TIDECALLER, "Tidecaller")
    for n in range(1, 206):
        ctx.store.mark_watched(TIDECALLER, str(n))
    compare(TIDECALLER, "Tidecaller")
    ctx.set_pref("skip_fillers", True)                         # 5-7 are filler: Up next steps over them
    ctx.set_pref("hide_fillers", True)
    lantern = ui_fakes.slug("The Lantern Keeper", 1)
    ctx.store.upsert_show(lantern, "The Lantern Keeper")
    for n in "1234":
        ctx.store.mark_watched(lantern, n)
    compare(lantern, "The Lantern Keeper")
    ctx.set_pref("spoiler_shield", True)
    ctx.store.start_rewatch(lantern, "2")
    compare(lantern, "The Lantern Keeper")
    new.close()
    new.deleteLater()
    old.deleteLater()


def test_new_episodes_are_marked_and_opening_clears_the_badge(page, ctx):
    ctx.store.set_latest(STARFALL, "20")                       # last time you opened it: 20 episodes
    ctx.store.set_latest(STARFALL, "24")                       # four came out since
    assert any(n.show.anime_id == STARFALL for n in ctx.store.new_episodes())
    changed = []
    page.libraryChanged.connect(lambda: changed.append(1))
    open_starfall(page)
    model = page.episodes_model
    is_new = {role: name for role, name in model.roleNames().items()}
    role = next(r for r, n in is_new.items() if n == b"isNew")
    assert [i.number for i in model.items if model.data(model.index(model.row_of(i.number)), role)] == \
        ["21", "22", "23", "24"]
    assert not any(n.show.anime_id == STARFALL for n in ctx.store.new_episodes()) and changed


def test_roles_qml_reads(page):
    open_starfall(page)
    model = page.episodes_model
    roles = {name.decode(): role for role, name in model.roleNames().items()}
    row = model.row_of("4")
    data = {name: model.data(model.index(row), role) for name, role in roles.items()}
    assert data["label"] == "Episode 4 · 14 min left" and data["upNext"] and data["watch"] == "progress"
    assert data["title"] == "Chapter 4: The Gate" and data["isNew"] is False
    assert "://" not in data["still"]          # a key for the page's pictures, never an address


def test_paints_from_disk_before_the_network_answers(ctx, playback):
    ctx.catalog.episodes(STARFALL)                             # opened before: its list and details are on disk
    ctx.catalog.related(ctx.catalog.show_media(STARFALL, "Starfall Academy").anilist_id)

    class Stalled:                                             # the network never answers
        def __init__(self):
            self.calls = []

        def submit(self, fn, *args, **kwargs):
            self.calls.append(getattr(fn, "__name__", str(fn)))

    real, ctx.runner = ctx.runner, Stalled()
    page = QuickShowPage(ctx, playback)
    page.resize(1280, 800)
    page.show()
    try:
        page.open_show(STARFALL, "Starfall Academy")
        m = page.show_model
        assert len(page.episodes_model.items) == 24                       # no waiting
        assert m.get("title") == "Starfall Academy" and "24 episodes" in m.get("meta")
        assert m.get("playLabel") == "Resume episode 4 · 10:10" and m.get("related")
        assert {"episodes_for", "show_media"} <= set(ctx.runner.calls)     # and it still asks
        assert pump(lambda: qml_text(page, "title") == "Starfall Academy", 1)
        assert pump(lambda: item_named(page, "tile-1") is not None, 1)
    finally:
        ctx.runner = real
        page.close()
        page.deleteLater()


def test_fresh_episodes_slide_in_without_a_reset(page, ctx):
    ctx.store.upsert_show(STARFALL, "Starfall Academy")
    ctx.store.save_episodes(STARFALL, [(str(n), str(10_000 + n), f"Old {n}") for n in range(1, 13)])
    page.open_show(STARFALL, "Starfall Academy")
    model = page.episodes_model
    assert len(model.items) == 12                              # last time's list, at once
    resets, inserted, changed = [], [], []
    model.modelReset.connect(lambda: resets.append(1))
    model.rowsInserted.connect(lambda _p, first, last: inserted.append((first, last)))
    model.dataChanged.connect(lambda a, b, *_: changed.append((a.row(), b.row())))
    assert pump(lambda: len(model.items) == 24)
    assert resets == [] and inserted == [(12, 23)] and changed           # new ones in, titles updated
    assert model.items[0].title == "Chapter 1: The Rival"


def test_jump_to_an_episode_on_a_long_show(page, ctx):
    ctx.catalog.hianime.counts[STARFALL] = 1122
    open_starfall(page)
    m = page.show_model
    assert m.get("paged") and [r["label"] for r in m.get("ranges")][:2] == ["1–100", "101–200"]
    assert len(page.episodes_model.items) == 1122              # one list, no pages
    rows = []
    m.scrollTo.connect(rows.append)
    m.jump("845")
    assert page.episodes_model.item("845").hit and rows == [page.episodes_model.row_of("845")]
    assert pump(lambda: item_named(page, "tile-845") is not None)       # scrolled to it
    assert pump(lambda: any(nums[0] == "801" for _id, nums in ctx.stills.calls))   # its range's stills
    m.jump("5000")
    assert m.get("jumpError") == "No episode 5000" and page.episodes_model.item("845").hit
    m.editJump()
    assert m.get("jumpError") == ""



def test_a_range_chip_shows_its_own_range(page, ctx):
    """Episodes 1001–1100 brought into view: the chips and the compact bar say 1001–1100, not the
    range before it (the row sits below the sticky bar, where the probe has to look)."""
    ctx.catalog.hianime.counts[STARFALL] = 1122
    open_starfall(page)
    root = page.rootObject()
    row = page.episodes_model.row_of("1001")
    QMetaObject.invokeMethod(root, "bringIntoView", Q_ARG("QVariant", row), Q_ARG("QVariant", 0))  # GridView.Beginning
    assert pump(lambda: root.property("currentRange") == 10)
    assert pump(lambda: any(nums[0] == "1001" for _id, nums in ctx.stills.calls))

def test_hide_fillers_follows_settings(page, ctx):
    open_starfall(page)
    m = page.show_model
    assert m.get("hasFillers") and "3 of 24 episodes are filler" in m.get("fillerNote")
    m.setHideFillers(True)
    assert ctx.pref("hide_fillers") and m.get("hideFillers")
    numbers = [i.number for i in page.episodes_model.items]
    assert "5" not in numbers and "7" not in numbers and "4" in numbers
    ctx.set_pref("hide_fillers", False)                        # switched off in Settings
    assert not m.get("hideFillers") and "5" in [i.number for i in page.episodes_model.items]


def menu_action(menu, text):
    for act in menu.actions():
        if act.text() == text:
            return act
        if act.menu() is not None:
            found = menu_action(act.menu(), text)
            if found is not None:
                return found
    return None


def test_episode_menu(page, ctx):
    class Downloads:
        def __init__(self):
            self.started = []

        def start(self, aid, title, ep):
            self.started.append(ep)
            return True

        def states_for(self, _aid):
            return lambda n: "saved" if n in self.started else None

    ctx.downloads = Downloads()
    open_starfall(page)
    m = page.show_model
    m.menu_test = True
    changed, toasts = [], []
    page.libraryChanged.connect(lambda: changed.append(1))
    page.toast.connect(lambda text, err: toasts.append(text))
    m.episodeMenu("6")
    menu_action(m.last_menu, "Mark episodes up to 6 as watched").trigger()
    assert all(ctx.store.get_progress(STARFALL, str(n)).completed for n in range(1, 7)) and changed
    assert page.episodes_model.item("6").state == "watched" and m.get("watchedLine") == "6 of 24 watched"
    m.episodeMenu("6")
    menu_action(m.last_menu, "Mark as unwatched").trigger()
    assert ctx.store.get_progress(STARFALL, "6") is None or not ctx.store.get_progress(STARFALL, "6").completed
    m.episodeMenu("2")
    menu_action(m.last_menu, "Rewatch from episode 2").trigger()
    assert ctx.store.rewatch(STARFALL)[0] == "2" and m.get("playLabel") == "Rewatch episode 2"
    m.episodeMenu("9")
    menu_action(m.last_menu, "Download").trigger()
    assert ctx.downloads.started == ["9"] and toasts[-1].startswith("Downloading episode 9")
    page.refresh_downloads()
    assert page.episodes_model.item("9").saved == "saved"


def test_right_click_opens_the_menu_as_the_button_goes_down(page, playback):
    """A Mac context menu opens on the press, not the release; the left click still plays."""
    open_starfall(page)
    m = page.show_model
    m.menu_test = True
    assert pump(lambda: item_named(page, "tile-2") is not None)
    QTest.mousePress(page, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, center_of(page, "tile-2"))
    assert pump(lambda: m.last_menu is not None, 2)
    assert "Rewatch from episode 2" in [a.text() for a in m.last_menu.actions()]
    QTest.mouseRelease(page, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, center_of(page, "tile-2"))
    pump(timeout=0.1)
    assert playback.played == []                               # the right button never plays
    QTest.mouseClick(page, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center_of(page, "tile-2"))
    assert pump(lambda: playback.played and playback.played[-1][2] == "2", 2)


def test_settings_lists_and_library(page, ctx):
    lid = ctx.store.create_list("With friends")
    open_starfall(page)
    m = page.show_model
    m.menu_test = True
    m.openSettings()
    menu_action(m.last_menu, "Always").trigger()               # Skip intros: Always
    assert ctx.store.show_settings(STARFALL)["skip_intro"] is True
    m.openLists()
    menu_action(m.last_menu, "With friends").setChecked(True)
    assert lid in ctx.store.lists_for(STARFALL) and m.get("listsText") == "In 1 list"
    m.setDub(True)
    assert m.get("dub") and ctx.store.show_settings(STARFALL)["dub"] is True and ctx.pref("dub")
    m.setQuality("720")
    assert m.get("quality") == "720" and ctx.store.show_settings(STARFALL)["quality"] == "720"

    toasts, bows = [], []
    page.toast.connect(lambda text, err: toasts.append(text))
    m.bowPop.connect(lambda: bows.append(1))
    m.toggleLibrary()
    assert ctx.store.get_show(STARFALL).in_library and m.get("inLibrary") and not toasts
    m.toggleLibrary()
    theme.set_holiday(True)
    m.toggleLibrary()
    assert toasts == ["🎁 Saved"] and bows == [1]


def test_your_rating_tags_and_note(page, ctx):
    open_starfall(page)
    m = page.show_model
    m.setRating(7)
    m.addTag("cozy")
    m.editNote("Stopped at the festival arc")
    assert pump(lambda: ctx.store.notes(STARFALL).note == "Stopped at the festival arc", 2)
    notes = ctx.store.notes(STARFALL)
    assert notes.rating == 7 and notes.tags == ("cozy",) and m.get("tags") == ["cozy"]
    m.removeTag("cozy")
    assert ctx.store.notes(STARFALL).tags == ()
    shown = m.get("note")
    m.editNote("Typing, then the window refreshes the page ")
    page.refresh_if_showing()                                  # what's in the box isn't replaced
    assert m.get("note") == shown
    assert pump(lambda: ctx.store.notes(STARFALL).note == "Typing, then the window refreshes the page", 2)
    m.editNote("Saved when you leave, too")
    page.open_show(TIDECALLER, "Tidecaller")                   # before the 600 ms are up
    assert ctx.store.notes(STARFALL).note == "Saved when you leave, too"


def test_related_not_interested_and_up_next(page, ctx):
    from core.seasons import Season, Series

    tea_media, iron = (Media.from_json(ui_fakes.media_json(i)) for i in (4, 6))
    ctx.catalog.series = lambda media: Series((Season(tea_media, 1, "Season 1"), Season(iron, 2, "Season 2")))
    opened, nexts, toasts = [], [], []
    page.openItem.connect(opened.append)
    page.openNext.connect(nexts.append)
    page.toast.connect(lambda text, err: toasts.append(text))
    tea = ui_fakes.slug("Tea House on Cloud Street", 4)       # a finished season, all watched
    for n in range(1, 13):
        ctx.store.mark_watched(tea, str(n))
    open_starfall(page, "Tea House on Cloud Street", tea)
    m = page.show_model
    assert pump(lambda: m.get("recs") and m.get("upNext").get("title"))
    assert m.get("upNext")["button"] == "Start Season 2"
    m.startNext()
    assert [n.anilist_id for n in nexts] == [iron.anilist_id]
    assert [c["line"] for c in m.get("seasons")] == ["✓ Watched", "Not started"]
    rec = m.get("recs")[0]
    m.openMedia(rec["id"])
    assert opened[-1].anilist_id == rec["id"]
    m.menu_test = True
    m.suggestionMenu(rec["id"])
    menu_action(m.last_menu, "Not interested").trigger()
    assert rec["id"] in ctx.store.not_interested_ids() and rec["id"] not in [c["id"] for c in m.get("recs")]
    assert toasts[-1].startswith("You won't see")


def test_busy_failed_started_and_progress_in_place(page, playback, ctx):
    open_starfall(page)
    m, model = page.show_model, page.episodes_model
    toasts = []
    page.toast.connect(lambda text, err: toasts.append((text, err)))
    playback.busy.emit(STARFALL, "6", "Starting…")
    assert model.item("6").busy == "Starting…" and m.get("status") == "Episode 6: Starting…"
    playback.failed.emit(STARFALL, "6", "Couldn't reach the video server")
    assert model.item("6").busy is None and m.get("status") == ""
    assert toasts[-1] == ("Couldn't play episode 6: Couldn't reach the video server", True)
    playback.started.emit(STARFALL, "6", "mpv")
    assert toasts[-1] == ("Playing episode 6 in mpv", False)

    resets = []
    model.modelReset.connect(lambda: resets.append(1))
    ctx.store.record_progress(STARFALL, "6", 300, 1400)
    playback.progressSaved.emit(STARFALL, "6")
    item = model.item("6")
    assert item.state == "progress" and item.playing and round(item.fraction, 2) == 0.21 and resets == []


def test_open_media_finds_where_it_streams(page, ctx):
    bound = []
    page.bound.connect(bound.append)
    tide = Media.from_json(ui_fakes.media_json(9))
    page.open_media(tide)
    assert pump(lambda: bound == [TIDECALLER])
    unknown = Media.from_json({**ui_fakes.media_json(9), "id": 777, "title": {"english": "Nobody Streams This"}})
    page.open_media(unknown)
    assert page.show_model.get("status") == "Checking availability…"
    assert pump(lambda: (page.show_model.get("message") or "").startswith("Neither hianime nor Miruro has this show"))


def test_autoplay_once_episodes_arrive(page, playback):
    open_starfall(page, autoplay=True)
    assert pump(lambda: playback.played)
    assert playback.played == [(STARFALL, "Starfall Academy", "4")]
    open_starfall(page, autoplay="7")
    assert pump(lambda: len(playback.played) == 2) and playback.played[-1][2] == "7"


def test_a_repaired_id_moves_the_page(page, ctx):
    old_id = "starfall-academy-old"
    real = ctx.catalog.episodes_for
    ctx.catalog.episodes_for = lambda aid, title: real(STARFALL, title)
    changed = []
    page.libraryChanged.connect(lambda: changed.append(1))
    page.open_show(old_id, "Starfall Academy")
    assert pump(lambda: page.anime_id == STARFALL) and changed


def test_a_late_18_plus_check_can_send_you_back(page, ctx):
    asked, back = [], []
    page.mature_ask = lambda title, notes: (asked.append(title), (False, False))[1]
    page.backRequested.connect(lambda: back.append(1))
    pocket = ui_fakes.slug("Pocket Dungeon Diaries", ui_fakes.MATURE)
    page.open_show(pocket, "Pocket Dungeon Diaries")
    assert pump(lambda: back) and asked == ["Pocket Dungeon Diaries"]


def test_scrolling_past_the_header_shows_the_compact_bar(page):
    open_starfall(page)
    sticky = item_named(page, "sticky")
    grid = item_named(page, "grid")
    assert not sticky.property("visible")
    page.show_model.jump("22")                                 # (Jump scrolls the page, like your trackpad)
    assert pump(lambda: sticky.property("visible") and sticky.property("opacity") == 1, 2)
    assert grid.property("contentY") > grid.property("originY") + 300
    assert page.show_model.get("playShort") == "Resume 4"



# -- pictures --------------------------------------------------------------------------------------

def test_a_still_is_a_file_of_the_size_asked_for_with_round_corners(page):
    open_starfall(page)
    image = picture(page, "tile-4")
    assert pump(lambda: shown(image))
    url = image.property("source")
    assert url.isLocalFile()
    request = item_named(page, "tile-4").property("request")
    dpr = page.devicePixelRatioF()
    still = QImage(url.toLocalFile())
    assert (still.width(), still.height()) == (round(request.width() * dpr), round(request.height() * dpr))
    assert still.pixelColor(0, 0).alpha() == 0                                         # the corner
    assert still.pixelColor(still.width() // 2, still.height() // 2).alpha() == 255


def test_a_tile_shows_its_still_once_it_is_ready(page, ctx):
    gate = threading.Event()

    def slow(url):
        gate.wait(5)
        return ui_fakes.fake_art(url)

    ctx.images.covers.fetcher = slow
    open_starfall(page)
    image = picture(page, "tile-5")
    pump(timeout=0.3)
    assert image.property("source").isEmpty()           # not ready yet: the placeholder colour
    gate.set()
    assert pump(lambda: shown(image))
    assert image.property("source").isLocalFile()


def stripes(_url: str) -> bytes:
    """A picture with sharp detail: black and white stripes 8 px wide."""
    img = QImage(640, 360, QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.white)
    p = QPainter(img)
    for x in range(0, 640, 16):
        p.fillRect(x, 0, 8, 360, Qt.GlobalColor.black)
    p.end()
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def test_a_blurred_picture_is_the_sharp_one_softened(page, ctx):
    ctx.images.covers.fetcher = stripes
    pictures, url = page.pictures, "fake://still/0?ep=6"
    sharp, soft = pictures.source(url), pictures.source(url, True)
    for key in (sharp, soft):
        assert pump(lambda: pictures.file(key, 320, 180, 0) != "")
    sharp_img, soft_img = (QImage(QUrl(pictures.file(key, 320, 180, 0)).toLocalFile()) for key in (sharp, soft))

    def roughness(img: QImage) -> int:          # how much neighbouring pixels differ, every 9th row
        return sum(abs(img.pixelColor(x + 1, y).lightness() - img.pixelColor(x, y).lightness())
                   for y in range(0, img.height(), 9) for x in range(img.width() - 1))

    assert sharp_img.size() == soft_img.size() and sharp_img != soft_img
    assert roughness(soft_img) < roughness(sharp_img) / 4


def test_only_pictures_the_page_showed_are_served(page, ctx):
    fetched = []
    ctx.images.covers.fetcher = lambda url: fetched.append(url) or ui_fakes.fake_art(url)
    for key in ("0123456789abcdef0123", "fake://still/0?ep=6", ""):
        assert page.pictures.file(key, 320, 180, 0) == ""
    pump(timeout=0.3)
    assert fetched == [] and page.pictures.file("0123456789abcdef0123", 320, 180, 0) == ""


def test_a_picture_that_fails_keeps_its_colour(page, ctx):
    fetched = []

    def broken(url):
        fetched.append(url)
        raise CoverError("offline")

    ctx.images.covers.fetcher = broken
    open_starfall(page)
    m = page.show_model
    assert pump(lambda: m.get("coverColor") and len(fetched) > 3)
    pump(timeout=0.3)
    cover = item_named(page, "cover")
    assert picture(page, "cover").property("source").isEmpty()
    assert cover.property("color").name() == m.get("coverColor").lower()
    tried = len(fetched)
    page.pictures.file(m.get("coverSource"), 150, 225, 67)       # asked again: not fetched again
    pump(timeout=0.3)
    assert len(fetched) == tried


def test_no_image_providers_in_python():
    """Qt Quick's image thread called a Python image provider while holding the lock the UI thread
    needs to load a picture; the provider waited for Python (the GIL), held by the UI thread waiting
    for that lock, and the app froze for good. Pictures are files Qt reads in C++ (ShowPictures)."""
    banned = re.compile(r"\bQQuick(Async)?Image(Provider|Response)\b")
    found = [f"{path.relative_to(ROOT)}:{n}" for path in sorted((ROOT / "ui").rglob("*.py"))
             for n, line in enumerate(path.read_text().splitlines(), 1) if banned.search(line)]
    assert found == [], "a Python image provider deadlocks Qt Quick's image thread with the UI thread (GIL)"
