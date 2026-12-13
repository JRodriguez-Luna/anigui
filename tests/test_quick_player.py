"""The 3.0 player in Qt Quick (ui/quick_player.py, ui/qml/Player.qml): it loads, shows the state
PlayerHost gives it, and hands back the same actions the 2.x controls did."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from test_step4 import pump  # noqa: F401

quick_player = pytest.importorskip("ui.quick_player")


@pytest.fixture
def view():
    v = quick_player.QuickPlayer(None, "", [])
    v.resize(1280, 800)
    v.show()
    pump(lambda: v.rootObject() is not None, 1)
    yield v
    v.close()
    v.deleteLater()


def test_the_qml_loads_cleanly(view):
    assert view.errors() == [] and view.rootObject() is not None
    assert view.item is not None and view.mpv is None                    # no engine without options


def test_the_player_uses_the_inter_it_brings(view):
    """The design's font ships with AniGUI (ui/qml/AniGUI/fonts, with its licence)."""
    assert "Inter Variable" in quick_player.load_inter()
    fonts = quick_player.QML_DIR / "AniGUI" / "fonts"
    assert (fonts / "Inter-LICENSE.txt").read_text().count("SIL Open Font License") >= 1
    theme = view.engine().singletonInstance("AniGUI", "Theme")
    assert theme.property("font") == "Inter Variable"


def test_what_playerhost_sets_reaches_the_screen(view):
    s = view.state
    view.title = "Frieren · Episode 6"
    assert (s.get("showTitle"), s.get("episodeTitle")) == ("Frieren", "Episode 6")
    view.position, view.duration = None, None
    assert view.position is None and view.duration is None and s.get("position") == -1.0
    view.position, view.duration = 748.0, 1440.0
    assert view.position == 748.0 and s.get("duration") == 1440.0
    view.segments = [SimpleNamespace(start=0.0, end=90.0)]
    assert s.get("segments") == [[0.0, 90.0]] and view.segments[0].end == 90.0
    view.skip_label = "intro"
    assert s.get("skipLabel") == "intro" and view.skip_label == "intro"
    view.skip_label = None
    assert view.skip_label is None
    view.set_countdown("Episode 7", 8)
    assert (s.get("countdownLabel"), s.get("countdownSecs")) == ("Episode 7", 8) and view.countdown == ("Episode 7", 8)
    view.countdown = None
    assert s.get("countdownSecs") == -1
    view.set_paused(True)
    view.muted = True
    view.mode = "full"
    assert view.paused and view.muted and s.get("mode") == "full"
    view.show_message("That's the last episode", 2500)
    assert s.get("message") == "That's the last episode"


def test_what_you_do_comes_back_as_the_2x_actions(view):
    got = []
    view.action.connect(lambda name: got.append(("action", name)))
    view.seekTo.connect(lambda t: got.append(("seek", t)))
    view.skip.connect(lambda: got.append(("skip",)))
    view.upNext.connect(lambda play: got.append(("upnext", play)))
    s = view.state
    s.act("full")
    s.seek(300.0)
    s.skip()
    s.upNext(True)
    s.menuAt(10, 20, 44, 44)
    assert got == [("action", "full"), ("seek", 300.0), ("skip",), ("upnext", True)]
    assert view._hits["btn:menu"].topLeft().toPoint() == QPoint(10, 20)


def test_hidden_controls_dont_follow_the_position(view):
    """Nothing on screen changes, so nothing may be redrawn (a redraw draws the video again)."""
    root, chrome = view.rootObject(), view.rootObject().findChild(quick_player.QObject, "chrome")
    view.position = 10.0
    assert root.property("position") == 10.0
    root.setProperty("shown", False)
    assert pump(lambda: not chrome.property("visible"), 2)
    view.position = 60.0
    assert root.property("position") == 10.0
    view.poke()
    assert pump(lambda: root.property("position") == 60.0, 2)      # shown again: the right time


def test_clicking_the_back_pill_goes_back(view):
    got = []
    view.action.connect(got.append)
    view.title = "Frieren · Episode 6"
    pump(lambda: False, 0.2)
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(60, 43))
    assert pump(lambda: got, 1)
    assert got == ["back"]


# -- in the app, behind "New player (preview)" -------------------------------------------------------

from test_step4 import win  # noqa: E402,F401
from test_v1110 import play_inside  # noqa: E402


def test_the_2x_player_stays_the_default(win):
    from ui.player_view import PlayerControls
    assert win.ctx.pref("new_player") is False
    play_inside(win)
    assert isinstance(win.player_host.controls, PlayerControls)
    assert any(c[2] == "time-pos" for c in win.ctx.player.mpv.named("observe_property"))   # told, as always


def test_the_preview_plays_with_the_same_session_and_keys(win):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    win.ctx.set_pref("new_player", True)
    mpv = play_inside(win)
    host = win.player_host
    view = host.video
    assert isinstance(view, quick_player.QuickPlayer) and host.controls is view and host.widget_controls.isHidden()
    s = view.state
    assert s.get("showTitle") == "Starfall Academy" and s.get("episodeTitle") == "Episode 5"
    mpv.set_prop("duration", 1440.0)
    mpv.set_prop("time-pos", 600.0)
    mpv.set_prop("demuxer-cache-time", 900.0)
    mpv.set_prop("pause", True)
    assert pump(lambda: s.get("position") == 600.0 and s.get("paused") and s.get("buffered") == 900.0)
    s.act("play")                                                         # the glass pill's pause button
    assert pump(lambda: ["cycle", "pause"] in mpv.commands)
    s.seek(300.0)
    assert pump(lambda: any(c[:1] == ["seek"] and c[-1] == "absolute" for c in mpv.commands))
    host.setFocus()
    host.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
    assert pump(lambda: ["seek", "10", "relative"] in mpv.commands)        # keys still go to PlayerHost
    s.act("full")
    assert host.mode == "full" and s.get("mode") == "full"
    s.act("full")
    assert host.mode != "full"


def test_the_preview_asks_for_the_position_instead_of_hearing_every_frame(win):
    win.ctx.set_pref("new_player", True)
    mpv = play_inside(win)
    state = win.player_host.video.state

    def asked() -> int:
        return len([c for c in mpv.named("get_property") if c[1] == "time-pos"])
    assert not any(c[2] in ("time-pos", "demuxer-cache-time") for c in mpv.named("observe_property"))
    mpv.props.update({"time-pos": 61.5, "demuxer-cache-time": 90.0})
    assert pump(lambda: state.get("position") == 61.5 and state.get("buffered") == 90.0)
    mpv.set_prop("pause", True)
    assert pump(lambda: state.get("paused"))
    pump(lambda: False, 0.3)                          # (an answer already on its way)
    before = asked()
    pump(lambda: False, 0.7)
    assert asked() == before                          # paused: nothing to ask
    mpv.props["time-pos"] = 300.0
    mpv.send_event("playback-restart")                # a seek while paused
    assert pump(lambda: state.get("position") == 300.0)
    mpv.set_prop("pause", False)
    mpv.props["time-pos"] = 301.0
    assert pump(lambda: state.get("position") == 301.0)


def test_stopping_the_preview_goes_back_to_the_2x_controls(win):
    from ui.player_view import PlayerControls
    win.ctx.set_pref("new_player", True)
    play_inside(win)
    host = win.player_host
    host.close_player()
    assert pump(lambda: not host.active)
    assert isinstance(host.controls, PlayerControls) and host.controls.countdown is None


def test_the_setting_is_in_playback_and_off(win):
    from ui.settings_dialog import SettingsDialog
    dlg = SettingsDialog(win.ctx, win)
    box = dlg.controls["new_player"]
    assert not box.isChecked()
    box.setChecked(True)
    assert win.ctx.pref("new_player") is True
    dlg.close()


def test_closing_frees_the_renderer_before_mpv():
    """libmpv stops the whole app if mpv goes while its renderer is still attached."""
    order = []
    item = quick_player.MpvItem()
    item.gl = SimpleNamespace(close=lambda: order.append("renderer"))
    item.mpv = SimpleNamespace(close=lambda: order.append("mpv"), handle=1)
    item.close()
    assert order == ["renderer", "mpv"] and item.gl is None and item.mpv is None


def test_no_episode_list_or_floating_window_in_the_preview(win):
    """Removed from both players (Dec 2026): no buttons, and E / P do nothing."""
    from pathlib import Path
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    qml = (Path(quick_player.__file__).parent / "qml" / "Player.qml").read_text()
    assert '"Episodes"' not in qml and "Picture in picture" not in qml and 'act("popout")' not in qml
    win.ctx.set_pref("new_player", True)
    play_inside(win)
    host = win.player_host
    assert host.three_player()
    host.setFocus()
    for key in (Qt.Key.Key_E, Qt.Key.Key_P):
        host.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
    host.video.state.act("list")
    host.video.state.act("popout")
    assert host.mode != "pop" and not hasattr(host, "popout") and not hasattr(host, "drawer")


def test_no_mini_player_in_the_preview(view):
    """Removed from both players (Dec 2026): no small player, its buttons, its Up next line or drag."""
    from pathlib import Path
    qml = (Path(quick_player.__file__).parent / "qml" / "Player.qml").read_text()
    for gone in ('"mini"', "Close the player", "Open the show", 'act("expand")', 'act("close")', "player.drag"):
        assert gone not in qml, gone
    assert not hasattr(view.state, "drag") and not hasattr(view, "dragBy")


def test_the_preview_pauses_when_you_leave_and_waits_in_place(win):
    win.ctx.set_pref("new_player", True)
    mpv = play_inside(win)
    host, pause = win.player_host, ["set_property", "pause", True]
    assert host.three_player()
    mpv.set_prop("duration", 1440.0)
    mpv.set_prop("pause", False)
    mpv.set_prop("time-pos", 600.0)
    assert pump(lambda: host.mode == "theater" and host.controls.position == 600.0)
    sb = win.detail.verticalScrollBar()
    sb.setValue(sb.maximum())                                                 # scrolling: it keeps playing
    pump(lambda: False, 0.2)
    assert host.mode == "theater" and host.parentWidget() is win.detail.theater.slot and pause not in mpv.commands
    sb.setValue(0)
    win.nav_buttons[win.library].click()                                      # leave: it pauses, hidden
    assert pump(lambda: host.mode == "away" and not host.isVisible() and pause in mpv.commands)
    mpv.set_prop("pause", True)
    assert pump(lambda: host.controls.paused)
    win.back()                                                                # back: in its place, paused
    assert pump(lambda: host.mode == "theater" and host.isVisible() and host.parentWidget() is win.detail.theater.slot)
    pump(lambda: False, 0.3)
    assert host.controls.paused and host.controls.position == 600.0
    assert not any(c[:2] == ["cycle", "pause"] or c == ["set_property", "pause", False] for c in mpv.commands)
    host.video.state.act("full")                                              # full screen as before
    assert host.mode == "full" and host.geometry() == win.centralWidget().rect()
    win._escape()
    assert pump(lambda: host.mode == "theater" and host.parentWidget() is win.detail.theater.slot)
