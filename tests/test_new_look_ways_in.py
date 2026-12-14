"""With New look on, every way into today's Timeline, Moments, Ratings, Tags and Downloads goes to
its new place (Stats › History, Library's Sort and Filter); with it off, each keeps today's words
and page. The PR lists each one."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_new_look import new_look  # noqa: E402
from test_step4 import STARFALL, pump, win  # noqa: E402,F401
from test_v1110 import play_inside  # noqa: E402
from ui.library_page import LibraryPage  # noqa: E402
from ui.library_view import SORTS  # noqa: E402


@pytest.mark.parametrize("on, toast", [(False, "Moment saved: Library → Moments"),
                                       (True, "Moment saved: Stats › History")])
def test_a_saved_moments_toast_names_where_it_went(win, on, toast):
    play_inside(win)
    win.ctx.set_pref("new_look", on)                 # (the built-in player plays on, in either look)
    host = win.player_host
    said = []
    host.controls.show_message = lambda text, ms=0: said.append(text)
    host.controls.position = 754.0
    assert host.save_moment()
    assert said and said[-1].endswith(toast)


@pytest.mark.parametrize("on, words", [
    (False, "Downloading episode 2. You'll find it in My Library → Downloads."),
    (True, "Downloading episode 2. You'll find it in Library: Filter › Downloaded on this Mac.")])
def test_a_downloads_toast_names_where_it_will_be_on_either_show_page(win, on, words):
    if on:
        new_look(win)
    win.open_item(win.ctx.store.get_show(STARFALL))
    page = win.stack.currentWidget()
    assert pump(lambda: page.anime_id == STARFALL)
    said = []
    page.toast.connect(lambda text, _err: said.append(text))
    win.ctx.downloads.start = lambda *_a: True
    (page.show_model if on else page)._mark("2", "download")     # (the 3.0 page's episodes are its model's)
    assert said == [words]
    if on:                                       # the 2.x page (it plays the built-in player) says the same
        said.clear()
        win.detail.toast.connect(lambda text, _err: said.append(text))
        win.detail.anime_id = STARFALL
        win.detail._mark("2", "download")
        assert said == [words]


def test_saving_a_moment_refreshes_todays_moments_when_new_look_is_off(win):
    win.open_library(None)
    win.library.set_tab("moments")
    win.ctx.store.add_moment(STARFALL, "5", 754.0, "")
    win.player_host.momentSaved.emit()
    assert win.library.moments.model_.rowCount() == 1


def test_with_new_look_nothing_reaches_todays_library_tabs(win):
    new_look(win)
    for way in (lambda: win.open_tab("library"), lambda: win.open_library(None), lambda: win._see_all("library"),
                lambda: win.go_actions["Library"].trigger(), lambda: win.open_tab("stats"),
                lambda: win.go_actions["Stats"].trigger(), lambda: win.open_stats("history")):
        way()
        assert not isinstance(win.stack.currentWidget(), LibraryPage)
    win.ctx.downloads.changed.emit()
    win.player_host.momentSaved.emit()
    assert win.built("library") is None                           # today's Library is never made
    assert SORTS["rating"] == "Rating"                            # Ratings: Library's Sort › Rating
