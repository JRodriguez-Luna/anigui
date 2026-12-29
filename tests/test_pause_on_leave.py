"""No mini-player: leaving the show page pauses the episode, and it waits there, paused, for you
to come back. Scrolling the page and full screen don't change."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from test_step4 import LANTERN, STARFALL, pump, win  # noqa: E402,F401
from test_v1110 import play_inside  # noqa: E402
from test_v221 import drawn_buttons  # noqa: E402
from ui import playback, player_view, theme  # noqa: E402

PAUSE = ["set_property", "pause", True]


def playing_at(win, seconds: float = 600.0):
    mpv = play_inside(win)
    host = win.player_host
    mpv.set_prop("duration", 1440.0)
    mpv.set_prop("pause", False)
    mpv.set_prop("time-pos", seconds)
    assert pump(lambda: host.mode == "theater" and host.controls.position == seconds and not host.controls.paused)
    return mpv, host


def resumed(mpv) -> bool:
    """Did anything ask mpv to play again?"""
    return any(c[:2] == ["cycle", "pause"] or c == ["set_property", "pause", False] for c in mpv.commands)


def away_and_paused(win, mpv) -> bool:
    host = win.player_host
    return (win.stack.currentWidget() is not win.detail or not win.detail.theater_on) \
        and host.mode == "away" and not host.isVisible() and PAUSE in mpv.commands


def other_show(win):
    win.ctx.store.upsert_show(LANTERN, "The Lantern Keeper")
    win.open_item(win.ctx.store.get_show(LANTERN))


def reopen(win):
    win.open_item(win.ctx.store.get_show(STARFALL))           # (Home's Continue, Library, Search…)


LEAVE = {                                                     # how you leave, how you come back
    "a tab": (lambda win: win.nav_buttons["library"].click(), lambda win: win.back()),
    "the player's Back": (lambda win: win.player_host.controls.action.emit("back"), reopen),
    "Go → Back": (lambda win: win.go_actions["Back"].trigger(), reopen),
    "the Go menu": (lambda win: win.go_actions["Search"].trigger(), lambda win: win.go_actions["Back"].trigger()),
    "a notification": (lambda win: win._show_from_notification(), reopen),
    "another show": (other_show, lambda win: win.back()),
}


@pytest.mark.parametrize("how", LEAVE)
def test_leaving_the_show_pauses_and_coming_back_finds_it_paused_in_place(win, how):
    leave, come_back = LEAVE[how]
    mpv, host = playing_at(win, 600.0)
    leave(win)
    assert pump(lambda: away_and_paused(win, mpv))
    assert win.playback.session is not None and win.playback.session.alive     # waiting, not closed
    mpv.set_prop("pause", True)                                               # (mpv says it paused)
    assert pump(lambda: host.controls.paused)
    come_back(win)
    slot = win.detail.theater.slot
    assert pump(lambda: win.stack.currentWidget() is win.detail and host.mode == "theater" and host.isVisible())
    assert host.parentWidget() is slot and host.geometry() == slot.rect()     # in its place on the page
    assert host.controls.paused and host.controls.position == 600.0           # paused at the same spot
    pump(timeout=0.3)
    assert not resumed(mpv)                                                   # it never starts by itself
    host.controls.action.emit("play")                                         # one click resumes
    assert pump(lambda: ["cycle", "pause"] in mpv.commands)


def test_a_related_show_that_cant_be_found_still_pauses_it(win):
    mpv, host = playing_at(win)

    def nowhere(_media):
        raise RuntimeError("Neither hianime nor Miruro has this show yet")
    win.ctx.catalog.find_streamable = nowhere
    win.detail.openItem.emit(win.ctx.catalog.anilist.media(501))             # "You might also like"
    assert pump(lambda: away_and_paused(win, mpv))
    win.back()
    assert pump(lambda: host.mode == "theater" and host.parentWidget() is win.detail.theater.slot)


def test_play_after_coming_back_plays(win):
    mpv, host = playing_at(win)
    win.go(win.home)
    assert pump(lambda: away_and_paused(win, mpv))
    mpv.set_prop("pause", True)
    win.back()
    assert pump(lambda: host.mode == "theater")
    win.detail.theater.episodeClicked.emit("6")                               # Play another episode
    assert pump(lambda: ["set_property", "pause", False] in mpv.commands, 8)  # (mpv stays paused otherwise)
    mpv.set_prop("pause", False)
    pump(timeout=0.3)
    assert mpv.commands.count(PAUSE) == 1 and not host.controls.paused        # and it isn't held again


def test_it_stays_paused_while_away_whatever_asks_it_to_play(win):
    mpv, host = playing_at(win)
    win.go(win.home)
    assert pump(lambda: away_and_paused(win, mpv))
    mpv.set_prop("pause", True)
    assert pump(lambda: host.controls.paused)
    mpv.set_prop("pause", False)                                              # ⏯ on the keyboard, a Play found late
    assert pump(lambda: mpv.commands.count(PAUSE) == 2)
    assert not host.awake.held


def test_auto_play_into_another_show_brings_its_page(win):
    mpv, host = playing_at(win)
    win.ctx.store.upsert_show(LANTERN, "The Lantern Keeper")
    session = win.playback.session
    session._target = playback._Target(LANTERN, "The Lantern Keeper", "1", "From your queue: The Lantern Keeper")
    session.play_next_now()                                                   # Up next's Play now
    assert pump(lambda: session.now.anime_id == LANTERN, 8)
    assert pump(lambda: win.stack.currentWidget() is win.detail and win.detail.anime_id == LANTERN)
    assert pump(lambda: host.mode == "theater" and host.isVisible() and host.parentWidget() is win.detail.theater.slot)
    assert PAUSE not in mpv.commands
    win.back()                                                                # Back: the show before
    assert pump(lambda: win.detail.anime_id == STARFALL and away_and_paused(win, mpv))


def test_leaving_stops_a_next_season_from_starting_meanwhile(win):
    mpv, host = playing_at(win)
    session = win.playback.session
    session._waiting_for_season = True                                        # (the last episode ended)
    win.go(win.home)
    assert pump(lambda: away_and_paused(win, mpv))
    assert not session._waiting_for_season


def test_no_snow_while_its_out_of_sight(win, monkeypatch):
    monkeypatch.setattr(theme, "HOLIDAY", True)
    monkeypatch.setattr(player_view, "reduce_motion", lambda: False)
    mpv, host = playing_at(win)
    mpv.set_prop("pause", True)
    assert pump(lambda: host.controls._snow.isActive())                      # paused on the page: it snows
    win.go(win.home)
    assert pump(lambda: away_and_paused(win, mpv))
    assert not host.controls._snow.isActive()
    win.back()
    assert pump(lambda: host.controls._snow.isActive())


def test_progress_is_kept_when_you_leave(win):
    mpv, host = playing_at(win, 700.0)
    win.go(win.home)
    assert pump(lambda: away_and_paused(win, mpv))
    host.close_player()                                                       # (saves, as before)
    p = win.ctx.store.get_progress(STARFALL, "5")
    assert p and abs(p.position - 700.0) < 1


def test_leaving_stops_up_next_from_starting_the_next_episode(win, monkeypatch):
    monkeypatch.setattr(playback, "COUNTDOWN_S", 30)
    mpv, host = playing_at(win)
    session = win.playback.session
    assert pump(lambda: session.episodes)          # (the episode list loads on a thread)
    session._advance()
    assert pump(lambda: host.controls.countdown is not None)
    win.go(win.home)
    assert pump(lambda: host.controls.countdown is None and not session.advance_when_ready)
    assert session.now.episode == "5"


def test_scrolling_the_show_page_keeps_it_playing(win):
    mpv, host = playing_at(win)
    win.resize(1100, 640)
    slot = win.detail.theater.slot
    sb = win.detail.verticalScrollBar()
    for value in (sb.maximum(), sb.maximum() // 2, 0):
        sb.setValue(value)
        pump(timeout=0.2)
        assert host.mode == "theater" and host.parentWidget() is slot and host.geometry() == slot.rect()
    assert PAUSE not in mpv.commands


def test_full_screen_still_works(win):
    mpv, host = playing_at(win)
    QApplication.sendEvent(host, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F, Qt.KeyboardModifier.NoModifier))
    assert host.mode == "full" and host.parentWidget() is win.centralWidget()
    assert host.geometry() == win.centralWidget().rect()
    win._escape()
    assert pump(lambda: host.mode == "theater" and host.parentWidget() is win.detail.theater.slot)
    assert PAUSE not in mpv.commands


def test_no_mini_player_button(win):
    playing_at(win)
    assert drawn_buttons(win.player_host) == {"back", "play", "back10", "fwd10", "next", "mute", "full", "menu"}


def test_close_player_is_in_the_menu(win):
    mpv, host = playing_at(win, 650.0)
    host.menu_test = True
    menu = host._menu()
    close = next(a for a in menu.actions() if a.text() == "Close player")
    assert menu.actions()[-1] is close                                        # last, after a line
    close.trigger()
    assert pump(lambda: not host.active and host.isHidden())
    assert not win.detail.theater_on and not win.detail.header.isHidden()
    p = win.ctx.store.get_progress(STARFALL, "5")
    assert p and abs(p.position - 650.0) < 1


def test_battery_hint_shows_whole_over_the_theater(win):
    theme.apply_theme(QApplication.instance())                                # (its buttons' real padding)
    mpv, host = playing_at(win)
    win.resize(win.minimumSize())                                             # the smallest theater
    assert pump(lambda: host.size() == win.detail.theater.slot.size())
    hint = host.battery_hint
    hint.offer()
    assert hint.isVisible()
    assert host.rect().contains(hint.geometry())
    for label in (hint.title, hint.text, hint.use_iina, hint.keep):
        box = label.geometry().translated(hint.pos())
        assert host.rect().contains(box), label
    for button in (hint.use_iina, hint.keep):                                 # "Use IINA…" not cut off
        assert button.width() >= button.sizeHint().width(), button.text()
