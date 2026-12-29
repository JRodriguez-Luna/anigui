"""AniGUI 3.0's Stats with its Numbers | History switch (ui/stats_view.py, ui/history_view.py,
design/3.0/screens/Stats-History), behind New look: today's Timeline and Moments side by side, a row
opens its show, a moment plays from its second and keeps today's menu, a locked list is never named,
Numbers is today's Stats, and the window's every way to Stats."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402

from core.store import Moment, Moment_  # noqa: E402
import ui_fakes  # noqa: E402
from test_new_look import click, new_look, open_tab  # noqa: E402
from test_step4 import pump, win  # noqa: E402,F401
from ui.history_view import (EMPTY_MOMENTS, EMPTY_TIMELINE, HistoryState, QuickHistoryView, clock,  # noqa: E402
                             finished_shows, history_view)
from ui.stats_page import StatsPage  # noqa: E402
from ui.show_view import ShowPictures  # noqa: E402
from ui.stats_view import QuickStatsPage  # noqa: E402

SHOWS = ui_fakes.SHOWS
STARFALL = ui_fakes.slug(SHOWS[0][0], 0)
LANTERN = ui_fakes.slug(SHOWS[1][0], 1)
TEA = ui_fakes.slug(SHOWS[4][0], 4)
TODAY = dt.date(2026, 12, 14)


def at(day: dt.date, hour: int, minute: int) -> float:
    """A moment in local time, so the clock reads the same in every time zone."""
    return dt.datetime(day.year, day.month, day.day, hour, minute).timestamp()


def event(kind: str, anime_id: str, detail: str, when: float, title: str = "") -> Moment:
    return Moment(when, dt.date.fromtimestamp(when).isoformat(), kind, anime_id, detail, title or anime_id.title())


def kept(moment_id: int, anime_id: str, episode: str, position: float, note: str = "") -> Moment_:
    return Moment_(moment_id, anime_id, episode, position, f"/frames/{moment_id}.jpg", note, 0.0, anime_id.title())


YESTERDAY = TODAY - dt.timedelta(days=1)
EVENTS = (event("watched", "a", "8", at(TODAY, 21, 41)), event("rated", "b", "8", at(TODAY, 20, 2)),
          event("saved", "c", "", at(YESTERDAY, 23, 15)), event("listed", "d", "Watching", at(YESTERDAY, 18, 48)))
MOMENTS = (kept(3, "a", "12", 872), kept(2, "b", "8", 190, "the rooftop"), kept(1, "c", "5", 3725))


# -- pure ----------------------------------------------------------------------------------------------

def test_the_timeline_is_todays_words_by_day_newest_first():
    view = history_view(HistoryState(EVENTS, (), TODAY, lists=frozenset({"watching"})))
    assert [(r.day, r.what, r.title, r.time) for r in view.rows] == [
        ("Today", "Watched episode 8", "A", "9:41 PM"), ("Today", "Rated it ★★★★", "B", "8:02 PM"),
        ("Yesterday", "Saved it", "C", "11:15 PM"), ("Yesterday", "Added to Watching", "D", "6:48 PM")]
    assert view.timeline_empty == ""


def test_kept_a_moment_and_finished_the_show_rows_sort_newest_first_within_each_day():
    events = (event("rated", "b", "8", at(TODAY, 20, 2)), event("watched", "a", "8", at(TODAY, 21, 41)),
              event("listed", "d", "Watching", at(YESTERDAY, 18, 48)), event("saved", "c", "", at(YESTERDAY, 23, 15)))
    finished = (event("finished", "d", "", at(YESTERDAY, 22, 30)),)
    moments = (Moment_(21, "a", "12", 872, "/m/1.jpg", "", at(TODAY, 21, 20), "A"),
               Moment_(22, "c", "5", 190, "/m/2.jpg", "", at(YESTERDAY, 20, 0), "C"))
    view = history_view(HistoryState(events, moments, TODAY, lists=frozenset({"watching"}), finished=finished))
    assert [(r.day, r.what, r.title, r.time) for r in view.rows] == [
        ("Today", "Watched episode 8", "A", "9:41 PM"), ("Today", "Kept a moment", "A", "9:20 PM"),
        ("Today", "Rated it ★★★★", "B", "8:02 PM"),
        ("Yesterday", "Saved it", "C", "11:15 PM"), ("Yesterday", "Finished the show", "D", "10:30 PM"),
        ("Yesterday", "Kept a moment", "C", "8:00 PM"), ("Yesterday", "Added to Watching", "D", "6:48 PM")]


def test_finished_the_show_is_the_time_the_last_episode_finished(ctx, monkeypatch):
    store = ctx.store
    store.upsert_show(TEA, "Tea House on Cloud Street")
    store.save_episodes(TEA, [("1", "tea-1", None), ("2", "tea-2", None), ("3", "tea-3", None)])
    clock = [at(YESTERDAY, 21, 0)]

    class Clock:
        @staticmethod
        def time() -> float:
            return clock[0]

    monkeypatch.setattr("core.store.time", Clock)
    for ep, when in (("1", at(YESTERDAY, 21, 0)), ("2", at(YESTERDAY, 21, 30)), ("3", at(YESTERDAY, 22, 30))):
        clock[0] = when
        store.mark_watched(TEA, ep)
    finished = finished_shows(store, ctx.catalog, TODAY)
    assert [(m.kind, m.anime_id, m.title, m.at, m.day) for m in finished] == [
        ("finished", TEA, "Tea House on Cloud Street", at(YESTERDAY, 22, 30), "2026-12-13")]
    store.mark_watched(TEA, "3", False)
    assert finished_shows(store, ctx.catalog, TODAY) == ()


def test_moments_say_where_in_the_episode_and_your_note_if_you_wrote_one():
    view = history_view(HistoryState((), MOMENTS, TODAY))
    assert [(c.title, c.line) for c in view.moments] == [
        ("A · Ep 12", "14:32 · click to watch from here"), ("B · Ep 8", "03:10 · the rooftop"),
        ("C · Ep 5", "1:02:05 · click to watch from here")]
    assert view.kept == "3 kept" and view.moments_empty == ""
    assert view.moments[1].moment is MOMENTS[1]


@pytest.mark.parametrize("seconds, text", [(0, "00:00"), (59.9, "00:59"), (190, "03:10"), (3600, "1:00:00")])
def test_clock(seconds, text):
    assert clock(seconds) == text


def test_a_show_only_in_locked_lists_you_havent_opened_is_left_out_of_both():
    view = history_view(HistoryState(EVENTS, MOMENTS, TODAY, hidden=frozenset({"a"})))
    assert "A" not in [r.title for r in view.rows]
    assert [c.title for c in view.moments] == ["B · Ep 8", "C · Ep 5"] and view.kept == "2 kept"


def test_only_a_list_you_can_see_now_is_named():
    events = EVENTS + (event("listed", "a", "Late night", at(TODAY, 22, 0)),         # locked now
                       event("listed", "b", "late NIGHT", at(TODAY, 22, 1)),
                       event("listed", "c", "Guilty pleasures", at(TODAY, 22, 2)))   # renamed or deleted since
    view = history_view(HistoryState(events, (), TODAY, lists=frozenset({"watching", "misc"})))
    assert not any("night" in r.what.casefold() or "Guilty" in r.what for r in view.rows)
    assert "Added to Watching" in [r.what for r in view.rows]                      # an open list still is
    assert len(view.rows) == len(EVENTS)


def test_nothing_yet_uses_todays_words():
    view = history_view(HistoryState((), (), TODAY))
    assert (view.rows, view.moments, view.kept) == ((), (), "")
    assert view.timeline_empty == EMPTY_TIMELINE == "Your timeline fills in as you watch, save, list and rate shows."
    assert view.moments_empty == EMPTY_MOMENTS == ("Press B (or ⌘S) while an episode plays to keep that frame. "
                                                   "Your moments show up here; click one to watch from that second.")


# -- the view -------------------------------------------------------------------------------------------

@pytest.fixture
def ctx(tmp_path):
    ctx = ui_fakes.fake_context(tmp_path)
    yield ctx
    ctx.runner.wait(2000)
    ctx.images.runner.wait(2000)
    ctx.shutdown()


def frame(tmp_path: Path, name: str) -> str:
    path = tmp_path / f"{name}.jpg"
    img = QImage(64, 36, QImage.Format.Format_RGB32)
    img.fill(QColor("#336699"))
    img.save(str(path))
    return str(path)


def fill(ctx, tmp_path) -> None:
    store = ctx.store
    store.upsert_show(LANTERN, SHOWS[1][0])
    store.set_in_library(LANTERN, True)
    store.set_rating(TEA, 8)
    store.add_moment(STARFALL, "4", 872, frame(tmp_path, "starfall"))
    store.add_moment(TEA, "7", 190, frame(tmp_path, "tea"), "the rooftop")


@pytest.fixture
def view(ctx, tmp_path):
    fill(ctx, tmp_path)
    v = QuickHistoryView(ctx)
    v.resize(1280, 700)
    v.show()
    v.model.menu_test = True
    v.refresh()
    yield v
    v.close()
    v.deleteLater()


def items(item):
    for child in item.childItems():
        yield child
        yield from items(child)


def drawn(v, name: str) -> list[str]:
    """The words QML draws in a column ("timeline" or "moments"), top to bottom."""
    col = v.rootObject().findChild(QQuickItem, name)
    texts = [i for i in items(col) if i.metaObject().className() == "QQuickText" and i.isVisible() and i.property("text")]
    return [i.property("text") for i in sorted(texts, key=lambda i: (round(i.mapToScene(i.position()).y()),
                                                                     i.mapToScene(i.position()).x()))]


def test_history_draws_the_timeline_by_day_and_the_moments(ctx, view):
    assert view.errors() == []
    assert pump(lambda: drawn(view, "timeline")[:1] == ["Today"])
    words = drawn(view, "timeline")
    assert "Rated it ★★★★" in words and "Tea House on Cloud Street" in words and "Saved it" in words
    assert pump(lambda: "Tea House on Cloud Street · Ep 7" in drawn(view, "moments"))
    assert "03:10 · the rooftop" in drawn(view, "moments") and "14:32 · click to watch from here" in drawn(view, "moments")
    assert view.model.get("kept") == "2 kept"
    hint = view.rootObject().findChild(QQuickItem, "hint")
    assert hint.property("text") == "Press B (or ⌘S) while an episode plays to keep that frame."
    assert "Kept a moment" in words


def test_history_draws_kept_a_moment_and_finished_the_show_rows(ctx, tmp_path, monkeypatch):
    store = ctx.store
    store.upsert_show(TEA, "Tea House on Cloud Street")
    store.save_episodes(TEA, [("1", "tea-1", None), ("2", "tea-2", None)])
    now = [at(TODAY, 22, 30)]

    class Clock:
        @staticmethod
        def time() -> float:
            return now[0]

    monkeypatch.setattr("core.store.time", Clock)
    store.mark_watched(TEA, "1")
    store.mark_watched(TEA, "2")
    store.add_moment(TEA, "2", 190, frame(tmp_path, "tea"))
    v = QuickHistoryView(ctx)
    v.resize(1280, 700)
    v.show()
    v.model.today = lambda: TODAY
    try:
        v.refresh()
        assert v.errors() == []
        assert pump(lambda: "Kept a moment" in drawn(v, "timeline") and "Finished the show" in drawn(v, "timeline"))
        words = drawn(v, "timeline")
        assert words.index("Finished the show") < words.index("Kept a moment")   # same day, newest first
        rows = [(r.what, r.time) for r in v.timeline.items if r.anime_id == TEA
                and r.what in ("Finished the show", "Kept a moment")]
        assert rows == [("Finished the show", "10:30 PM"), ("Kept a moment", "10:30 PM")]
    finally:
        v.close()
        v.deleteLater()


def test_a_moments_frame_is_read_from_this_mac(ctx, view):
    key = view.moments.items[0].key
    picture = view.moments.data(view.moments.index(0), view.moments.roleNames() and
                                next(r for r, n in view.moments.roleNames().items() if n == b"picture"))
    assert picture and key.startswith("moment:")
    assert pump(lambda: view.pictures.file(picture, 64, 36, 0).startswith("file://"))


def test_a_frame_still_being_written_shows_once_it_is_there(ctx, tmp_path):
    """A moment is kept before mpv has written its frame (screenshot-to-file doesn't wait), and
    History, if it's on show, asks for the picture at once."""
    pictures = ShowPictures(ctx.images)
    later = tmp_path / "later.jpg"
    key = pictures.source_file(str(later))
    asked = []

    def ask() -> None:                                             # as Picture.qml does
        asked.append(pictures.file(key, 64, 36, 0))
    pictures.ready.connect(lambda k: k == key and ask())
    ask()
    assert pump(lambda: ctx.images.runner.pending() == 0) and asked == [""]     # not there yet
    frame(tmp_path, "later")                                       # mpv wrote it
    assert pump(lambda: asked[-1].startswith("file://"), timeout=5)


def test_a_row_opens_its_show_and_a_moment_plays_from_its_second(ctx, view):
    opened, played = [], []
    view.openItem.connect(opened.append)
    view.playMoment.connect(played.append)
    rated = next(r for r in view.timeline.items if r.what.startswith("Rated"))
    view.model.openRow(rated.key)
    assert [s.anime_id for s in opened] == [TEA]
    first = view.moments.items[0]
    view.model.play(first.key)
    assert [(m.anime_id, m.episode, m.position) for m in played] == [(TEA, "7", 190)]


def test_a_moment_keeps_todays_menu_a_note_and_delete(ctx, view, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, **_k: ("Best fight", True))
    starfall = next(c for c in view.moments.items if c.moment.anime_id == STARFALL)
    view.model.momentMenu(starfall.key)
    actions = view.model.last_menu.actions()
    assert [a.text() for a in actions] == ["Add a note…", "Delete this moment"]
    actions[0].trigger()
    assert next(c for c in view.moments.items if c.key == starfall.key).line == "14:32 · Best fight"
    view.model.momentMenu(starfall.key)
    view.model.last_menu.actions()[1].trigger()
    assert [c.moment.anime_id for c in view.moments.items] == [TEA]
    assert not Path(starfall.frame).exists() and view.model.get("kept") == "1 kept"


def test_deleting_a_moment_deletes_the_pictures_history_made_of_its_frame(ctx, view):
    starfall = next(c for c in view.moments.items if c.moment.anime_id == STARFALL)
    tea = next(c for c in view.moments.items if c.moment.anime_id == TEA)
    made = {}
    for card in (starfall, tea):
        key = view.pictures.source_file(card.frame)
        assert pump(lambda: view.pictures.file(key, 64, 36, 0).startswith("file://")
                    and view.pictures.file(key, 128, 72, 40).startswith("file://"))
        made[card.key] = [Path(QUrl(view.pictures.file(key, *size)).toLocalFile()) for size in ((64, 36, 0), (128, 72, 40))]
    assert all(p.is_file() for paths in made.values() for p in paths)
    view.model.momentMenu(starfall.key)
    view.model.last_menu.actions()[1].trigger()
    assert not any(p.exists() for p in made[starfall.key])
    assert all(p.is_file() for p in made[tea.key])                 # another moment's stay


# -- the page: Numbers | History -------------------------------------------------------------------------

@pytest.fixture
def page(ctx):
    made = []

    def numbers():
        made.append(StatsPage(ctx))
        return made[-1]
    p = QuickStatsPage(ctx, make_numbers=numbers)
    p.made = made
    p.resize(1280, 744)
    p.show()
    yield p
    p.close()
    p.deleteLater()


def test_numbers_is_todays_stats_under_the_header_and_history_is_made_when_first_shown(ctx, page):
    page.show_view("numbers")
    assert page.made == [page.numbers] and page.stack.currentWidget() is page.numbers
    assert page.numbers.title.isHidden() and not page.numbers.wrapped_btn.isHidden()     # one title: the header's
    assert page.history is None
    page.show_view("history")
    assert isinstance(page.history, QuickHistoryView) and page.stack.currentWidget() is page.history
    assert page.buttons["history"].isChecked() and not page.buttons["numbers"].isChecked()
    page.buttons["numbers"].click()
    assert page.view == "numbers" and page.stack.currentWidget() is page.numbers and len(page.made) == 1


def test_numbers_keeps_todays_holiday_look_without_a_second_title(ctx, page):
    page.show_view("numbers")
    page.set_holiday(None, True)
    assert page.numbers.sweater.isHidden()                       # (the knitted band sits behind a title)


# -- the window ----------------------------------------------------------------------------------------------

def test_new_look_stats_tab_opens_the_3_0_stats_made_only_then(win):
    new_look(win)
    assert win.built("quick_stats") is None
    click(win, "Stats")
    page = win.built("quick_stats")
    assert pump(lambda: win.stack.currentWidget() is page)
    assert isinstance(page, QuickStatsPage) and isinstance(page.numbers, StatsPage) and page.history is None
    assert open_tab(win) == ["Stats"] and win.built("stats") is None


def test_open_stats_can_ask_for_history(win):
    new_look(win)
    win.open_stats(view="history")
    page = win.quick_stats
    assert win.stack.currentWidget() is page and page.view == "history" and page.history.errors() == []
    assert page.numbers is None                                   # never shown, never made
    win.open_tab("home")
    win.open_tab("stats")
    assert page.view == "history"                                 # where you left it


def test_a_timeline_row_opens_the_show_and_a_moment_plays_from_its_second(win, tmp_path, monkeypatch):
    win.ctx.store.add_moment(TEA, "7", 190, frame(tmp_path, "tea"))
    win.ctx.store.set_rating(TEA, 8)
    new_look(win)
    win.open_stats(view="history")
    history = win.quick_stats.history
    played = []
    monkeypatch.setattr(win.playback, "play", lambda *a, **k: played.append((a, k)))
    rated = next(r for r in history.timeline.items if r.what.startswith("Rated"))
    history.model.openRow(rated.key)
    assert pump(lambda: win.stack.currentWidget() is win.quick and win.quick.anime_id == TEA)
    win.back()
    assert win.stack.currentWidget() is win.quick_stats
    history.model.play(history.moments.items[0].key)
    assert played == [((TEA, "Tea House on Cloud Street", "7"), {"start": 188})]


def test_a_moment_kept_while_history_is_on_show_appears(win):
    new_look(win)
    win.open_stats(view="history")
    history = win.quick_stats.history
    assert history.moments.items == []
    win.ctx.store.add_moment(TEA, "7", 190, "")
    win.player_host.momentSaved.emit()
    assert [c.title for c in history.moments.items] == ["Tea House on Cloud Street · Ep 7"]


def test_a_locked_list_is_never_named_and_its_only_shows_stay_out(win):
    store = win.ctx.store
    secret = store.create_list("Late night")
    store.upsert_show(LANTERN, SHOWS[1][0])
    store.add_to_list(secret, LANTERN)                            # only there
    store.add_to_list(secret, TEA)                                # Tea is saved too
    store.set_list_locked(secret, True)
    new_look(win)
    win.open_stats(view="history")
    rows = win.quick_stats.history.timeline.items
    assert rows and not any("Late night" in r.what for r in rows)
    assert all(r.anime_id != LANTERN for r in rows)


def test_a_list_renamed_then_locked_is_never_named(win):
    store = win.ctx.store
    secret = store.create_list("Guilty pleasures")
    store.add_to_list(secret, TEA)                                # Tea is saved too
    store.rename_list(secret, "Misc")
    store.set_list_locked(secret, True)
    new_look(win)
    win.open_stats(view="history")
    rows = win.quick_stats.history.timeline.items
    assert any(r.anime_id == TEA for r in rows)
    assert not any("Guilty pleasures" in r.what or "Misc" in r.what for r in rows)


def test_new_look_off_keeps_todays_stats_and_never_makes_the_3_0_one(win):
    new_look(win, False)
    win.open_tab("stats")
    assert isinstance(win.stack.currentWidget(), StatsPage) and win.stack.currentWidget() is win.stats
    assert not win.stats.title.isHidden()
    win.open_stats(view="history")                                # (no History in today's look)
    assert win.stack.currentWidget() is win.stats
    assert win.built("quick_stats") is None


def test_turning_new_look_on_or_off_on_stats_stays_on_stats(win):
    win.open_tab("stats")
    new_look(win)
    assert pump(lambda: win.stack.currentWidget() is win.built("quick_stats"))
    new_look(win, False)
    assert pump(lambda: win.stack.currentWidget() is win.built("stats"))
