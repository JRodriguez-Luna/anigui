"""2.2.1: a simpler player. Picture in picture (the floating window) and the episode list inside
the player are gone, as in the 3.0 player; ⌘2 puts the cursor in the search box."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from test_step4 import STARFALL, pump, win  # noqa: E402,F401
from test_v1110 import play_inside  # noqa: E402


def drawn_buttons(host) -> set[str]:
    """The buttons the player draws right now (painting records where each one is)."""
    c = host.controls
    c.alpha = 1.0
    c.grab()
    return {name[4:] for name in c._hits if name.startswith("btn:")}


def windows_open() -> set:
    return {w for w in QApplication.topLevelWidgets() if w.isVisible() and w.isWindow()}


def press(host, key) -> None:
    QApplication.sendEvent(host, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


def test_player_has_no_pop_out_or_list_button(win):
    play_inside(win)
    host = win.player_host
    assert pump(lambda: host.mode == "theater")
    assert drawn_buttons(host) == {"back", "play", "back10", "fwd10", "next", "mute", "full", "mini", "menu"}
    host._action("mini")
    assert pump(lambda: host.mode == "mini")
    assert drawn_buttons(host) == {"expand", "play", "close"}        # the mini-player: expand and close


def test_p_and_e_keys_do_nothing(win):
    play_inside(win)
    host = win.player_host
    assert pump(lambda: host.mode == "theater")
    before = windows_open()
    for key in (Qt.Key.Key_P, Qt.Key.Key_E):
        press(host, key)
        pump(timeout=0.2)
        assert host.mode == "theater" and host.parentWidget() is win.detail.theater.slot
        assert windows_open() == before                                 # no floating window
        assert [w for w in host.findChildren(QPushButton) if w.isVisible()] == []   # no list slid in


def test_a_saved_pop_out_place_just_plays_in_the_page(win):
    win.ctx.set_pref("popout_rect", [140, 120, 400])      # saved by 2.2.0's floating window
    before = windows_open()
    play_inside(win)
    host = win.player_host
    assert pump(lambda: host.mode == "theater" and host.parentWidget() is win.detail.theater.slot)
    assert windows_open() == before


def test_watch_page_lists_every_episode_without_a_drawer(win):
    play_inside(win)
    t = win.detail.theater
    assert pump(lambda: t.strip.model().rowCount() == 24)
    assert t.strip_count.text() == "5 / 24"
    assert not [b.text() for b in t.findChildren(QPushButton) if "episodes" in b.text().lower()]
    t.episodeClicked.emit("7")                                            # the strip still plays one
    assert pump(lambda: win.playback.session is not None and win.playback.session.now.episode == "7", 8)


def test_right_click_an_episode_in_the_strip_to_mark_it(win):
    play_inside(win)
    strip = win.detail.theater.strip
    assert pump(lambda: strip.model().rowCount() == 24)
    strip.menu_test = True
    strip._menu(strip.visualRect(strip.model().index(1)).center())        # episode 2
    actions = {a.text(): a for a in strip.last_menu.actions() if a.text()}
    assert "Download" in actions and "Mark episodes up to 2 as watched" in actions
    actions["Mark as watched"].trigger()
    assert pump(lambda: (p := win.ctx.store.get_progress(STARFALL, "2")) is not None and p.completed)
    assert pump(lambda: strip.model_.items[1]["watched"])


def test_no_menu_item_for_picture_in_picture(win):
    names = []
    todo = list(win.menuBar().actions())
    while todo:
        act = todo.pop()
        names.append(act.text().lower())
        if act.menu():
            todo.extend(act.menu().actions())
    assert names and not [n for n in names if "picture" in n or "pop out" in n or "float" in n]


def test_esc_still_leaves_full_screen(win):
    play_inside(win)
    host = win.player_host
    assert pump(lambda: host.mode == "theater")
    press(host, Qt.Key.Key_F)
    assert host.mode == "full"
    press(host, Qt.Key.Key_Escape)
    assert pump(lambda: host.mode == "theater")


def test_cmd_2_puts_the_cursor_in_the_search_box(win):
    win.activateWindow()
    assert pump(lambda: QApplication.activeWindow() is win)
    win.search.box.setText("frieren")
    find = next(s for s in win.findChildren(QShortcut) if s.key() == QKeySequence(QKeySequence.StandardKey.Find))
    for go_there in (win.go_actions["Search"].trigger,                    # ⌘2
                     win.nav_buttons[win.search].click,                   # clicking Search
                     find.activated.emit):                                # ⌘F
        for start in (win.home, win.search):
            win.go(start)
            if QApplication.focusWidget() is not None:
                QApplication.focusWidget().clearFocus()                   # (nothing has the keyboard)
            go_there()
            assert pump(lambda: QApplication.focusWidget() is win.search.box)
            assert win.search.box.selectedText() == "frieren"             # ready to type over


def test_back_to_search_leaves_the_search_alone(win):
    win.activateWindow()
    assert pump(lambda: QApplication.activeWindow() is win)
    win.go(win.search)
    win.search.box.setText("starfall")
    win.open_item(win.ctx.store.get_show(STARFALL))
    if QApplication.focusWidget() is not None:
        QApplication.focusWidget().clearFocus()
    win.back()                                                            # Esc, ⌘[ or the player's Back
    assert win.stack.currentWidget() is win.search
    assert win.search.box.selectedText() == ""                            # Space can't type over the search
