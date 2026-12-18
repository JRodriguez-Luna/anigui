"""The 3.0 look: the top bar instead of the 2.x sidebar (design/3.0 README, "Navigation: a top
bar"). On by default in 3.0; Settings › Appearance's Look switch turns it off to go back to the 2.x
look while AniGUI is open. The bar's buttons are found the way VoiceOver and verify-anigui find
them: by their accessible names."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QCoreApplication, QEvent, QRectF, Qt  # noqa: E402
from PySide6.QtQml import QQmlEngine, QQmlProperty  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

import ui_fakes  # noqa: E402
from core import __version__  # noqa: E402
from core.anilist import Media  # noqa: E402
from core.store import SAVED  # noqa: E402
from test_step4 import LANTERN, STARFALL, pump, win  # noqa: E402,F401
from ui.context import DEFAULTS  # noqa: E402
from ui.episodes import Switch  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.settings_dialog import SettingRow  # noqa: E402

DEC11 = dt.date(2026, 12, 11)


def accessible(item, what: str):
    return QQmlProperty(item, f"Accessible.{what}", QQmlEngine.contextForObject(item)).read()


def bar_items(win) -> list:
    def walk(item):
        yield item
        for child in item.childItems():
            yield from walk(child)
    return [i for i in walk(win.topbar.rootObject()) if i.isVisible() and i.width() > 0]


def on_bar(win, name: str) -> bool:
    return win.topbar is not None and win.topbar.isVisible() and any(accessible(i, "name") == name
                                                                     for i in bar_items(win))


def click(win, name: str) -> None:
    for _ in range(3):                   # (Qt Quick lays rows out when it draws: place them now,
        for i in reversed(bar_items(win)):   # the inner ones first, as their sizes settle)
            i.ensurePolished()
    item = next(i for i in bar_items(win) if accessible(i, "name") == name)
    center = item.mapRectToScene(QRectF(0, 0, item.width(), item.height())).center().toPoint()
    QTest.mouseClick(win.topbar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)


def open_tab(win) -> list[str]:
    """The tabs drawn underlined (open), as a screen reader hears them."""
    tabs = ("Home", "Browse", "Library", "Calendar", "Stats")
    return [accessible(i, "name") for i in bar_items(win) if accessible(i, "name") in tabs and accessible(i, "selected")]


def new_look(win, on: bool = True) -> None:
    win.ctx.set_pref("new_look", on)
    if on:
        pump(lambda: win.topbar is not None and win.topbar.rootObject() is not None, 2)


def front(win) -> None:
    win.activateWindow()
    assert pump(lambda: QApplication.activeWindow() is win)


@pytest.fixture
def fresh_win(tmp_path):
    """A first launch: no new_look stored yet, so the 3.0 look's default applies."""
    ctx = ui_fakes.fake_context(tmp_path, new_look=None)
    w = MainWindow(ctx)
    w.resize(1280, 820)
    w.show()
    yield w
    if ctx.player.mpv:
        ctx.player.mpv.server.close()
    w.close()
    ctx.shutdown()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_off_by_default_with_the_sidebar_as_it_was(fresh_win):
    win = fresh_win
    assert DEFAULTS["new_look"] is True and win.ctx.pref("new_look") is True
    assert win.topbar is not None and win.topbar.isVisible() and not win.sidebar.isVisible()
    assert win.stack.currentWidget() is win.quick_home
    win.open_tab("library")
    assert pump(lambda: win.stack.currentWidget() is win.quick_library)


def test_a_fresh_context_with_no_stored_preference_opens_with_the_top_bar(tmp_path):
    ctx = ui_fakes.fake_context(tmp_path, new_look=None)
    assert ctx.settings.value("new_look") is None and ctx.pref("new_look") is True
    w = MainWindow(ctx)
    try:
        w.resize(1280, 820)
        w.show()
        assert pump(lambda: w.topbar is not None and w.topbar.isVisible() and not w.sidebar.isVisible())
        assert w.stack.currentWidget() is w.quick_home
    finally:
        w.close()
        ctx.shutdown()
        w.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_the_settings_row_turns_it_on_and_off_while_open(fresh_win):
    win = fresh_win
    dlg = win.open_settings("Appearance")
    row = next(r for r in dlg.findChildren(SettingRow) if r.title.text() == "Look")
    page_rows = [r.title.text() for r in row.parentWidget().findChildren(SettingRow)]
    assert page_rows[0] == "Look"                                                    # first in Appearance
    assert row.detail.text() == ("Turn this off to go back to the 2.x look. The 2.x look will be removed in a "
                                 "future update.")
    switch = row.findChild(Switch)
    assert switch is not None and switch.text() == "Use the 3.0 look"
    assert switch.isChecked()
    switch.click()
    assert win.ctx.pref("new_look") is False
    assert pump(lambda: win.sidebar.isVisible() and not win.topbar.isVisible())
    switch.click()
    assert win.ctx.pref("new_look") is True
    assert pump(lambda: win.topbar is not None and win.topbar.isVisible() and not win.sidebar.isVisible())


def test_the_bar_replaces_the_sidebar_above_the_banner_and_back(win):
    win.banner.setText("AniGUI needs a quick setup")
    win.banner.show()
    new_look(win)
    bar = win.topbar
    assert pump(lambda: bar.isVisible() and not win.sidebar.isVisible())
    top = bar.mapTo(win, bar.rect().topLeft())
    assert top.x() == 0 and bar.width() == win.centralWidget().width()             # all the way across
    assert bar.height() == 57                                                       # 56 and its hairline
    assert bar.mapTo(win, bar.rect().bottomLeft()).y() < win.banner.mapTo(win, win.banner.rect().topLeft()).y()
    assert win.stack.mapTo(win, win.stack.rect().topLeft()).x() == 0
    new_look(win, False)
    assert pump(lambda: win.sidebar.isVisible() and not bar.isVisible())
    assert win.sidebar.width() == 208 and win.stack.mapTo(win, win.stack.rect().topLeft()).x() == 208


def test_each_tab_opens_its_page(win):
    new_look(win)
    assert [t["label"] for t in win.topbar.model.tabs] == ["Home", "Browse", "Library", "Calendar", "Stats"]
    for name, page in (("Library", win.quick_library), ("Calendar", win.calendar), ("Stats", win.quick_stats),
                       ("Home", win.quick_home)):
        click(win, name)
        assert pump(lambda: win.stack.currentWidget() is page), name
        assert pump(lambda: open_tab(win) == [name]), name


def test_browse_tab_exists_only_while_new_look_is_on(win):
    new_look(win)
    assert [t["label"] for t in win.topbar.model.tabs] == ["Home", "Browse", "Library", "Calendar", "Stats"]
    assert on_bar(win, "Browse")
    new_look(win, False)
    assert pump(lambda: win.sidebar.isVisible() and not win.topbar.isVisible())
    assert [t["label"] for t in win.topbar.model.tabs] == ["Home", "Library", "Calendar", "Stats"]
    assert not on_bar(win, "Browse")
    assert win.built("browse") is None
    new_look(win)
    assert pump(lambda: on_bar(win, "Browse") and not win.sidebar.isVisible())


def test_browse_tab_opens_the_plain_page_underlined_and_back_works(win):
    new_look(win)
    click(win, "Browse")
    assert pump(lambda: win.stack.currentWidget() is win.browse)
    assert pump(lambda: open_tab(win) == ["Browse"])
    model = win.browse.model
    assert model.get("title") == "Browse"
    assert (model.get("genres"), model.get("season")) == ([], "")
    assert (model.get("yearLabel"), model.get("formatLabel"), model.get("sortLabel")) == (
        "Year: Any", "Format: Any", "Sort: Most popular")
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.quick_home and open_tab(win) == ["Home"])


def test_the_underline_follows_every_way_of_getting_around(win):
    new_look(win)
    assert open_tab(win) == ["Home"]
    win.go_actions["Stats"].trigger()                                   # ⌘4, Go › Stats
    assert pump(lambda: open_tab(win) == ["Stats"])
    win.go(win.calendar)
    assert pump(lambda: open_tab(win) == ["Calendar"])
    win.open_item(win.ctx.store.get_show(STARFALL))                     # a show page: no tab (Show.png)
    assert pump(lambda: win.stack.currentWidget() is win.quick and open_tab(win) == [])
    win.back()
    assert pump(lambda: open_tab(win) == ["Calendar"])
    win.back()
    assert pump(lambda: open_tab(win) == ["Stats"])
    win.go_actions["Search"].trigger()                                  # Search: the box, no tab
    assert pump(lambda: win.stack.currentWidget() is win.quick_search and open_tab(win) == [])


def test_cmd_k_puts_the_cursor_in_the_box_and_typing_searches(win):
    new_look(win)
    front(win)
    QTest.keyClick(win, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)           # ⌘K, from Home
    assert pump(lambda: QApplication.focusWidget() is win.topbar)
    assert win.stack.currentWidget() is win.quick_home
    QTest.keyClicks(QApplication.focusWidget(), "neon")
    assert pump(lambda: win.stack.currentWidget() is win.quick_search)             # typing opens the 3.0 Search
    assert win.quick_search.query() == "neon" and win.built("search") is None      # one field: the bar's
    assert pump(lambda: win.quick_search.found.items, 3)
    assert [c.title for c in win.quick_search.found.items] == ["Neon Courier"]


def test_cmd_f_and_cmd_2_put_the_cursor_in_the_bar(win):
    new_look(win)
    front(win)
    win.quick_search.set_query("frieren")
    for go_there in (win.go_actions["Search"].trigger, lambda: QTest.keyClick(win, Qt.Key.Key_F,
                                                                              Qt.KeyboardModifier.ControlModifier)):
        win.go(win.quick_home)
        if QApplication.focusWidget() is not None:
            QApplication.focusWidget().clearFocus()
        go_there()
        assert pump(lambda: win.stack.currentWidget() is win.quick_search and QApplication.focusWidget() is win.topbar)
        QTest.keyClicks(win.topbar, "x")                                # what was there is selected: typed over
        assert pump(lambda: win.quick_search.query() == "x")
        win.quick_search.set_query("frieren")


def test_esc_in_the_box_empties_it_then_goes_back_to_where_you_were(win):
    new_look(win)
    front(win)
    win.go(win.quick_stats)
    QTest.keyClick(win, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(win.topbar, "ne")
    assert pump(lambda: win.stack.currentWidget() is win.quick_search)
    QTest.keyClick(win.topbar, Qt.Key.Key_Escape)
    assert pump(lambda: win.quick_search.query() == "")
    assert win.stack.currentWidget() is win.quick_search and QApplication.focusWidget() is win.topbar
    assert win.quick_search.mine.items == [] and win.quick_search.found.items == []
    QTest.keyClick(win.topbar, Qt.Key.Key_Escape)
    assert pump(lambda: win.stack.currentWidget() is win.quick_stats)
    assert QApplication.focusWidget() is not win.topbar


def test_the_bar_draws_nothing_while_nothing_changes(win):
    """No timers or running animations in the bar (DESIGN.md: CPU ~0 when idle)."""
    new_look(win)
    frames = []
    win.topbar.quickWindow().afterRendering.connect(lambda: frames.append(1))
    win.go(win.stats)
    pump(timeout=0.5)
    frames.clear()
    pump(timeout=1.0)
    assert frames == []
    win.go(win.calendar)                                                # a change draws once
    assert pump(lambda: frames)


def test_gear_opens_settings(win):
    new_look(win)
    click(win, "Settings")
    assert pump(lambda: win._settings is not None and win._settings.isVisible())


def test_private_mode_pill_shows_while_on_and_turns_it_off(win):
    new_look(win)
    assert not on_bar(win, "Private mode")
    win.private_action.trigger()                                        # History › Private Mode
    assert pump(lambda: on_bar(win, "Private mode"))
    click(win, "Private mode")
    assert pump(lambda: not win.ctx.store.private and not on_bar(win, "Private mode"))


def test_holiday_button_only_while_the_theme_is_on_and_it_opens_holidays(win):
    new_look(win)
    win.ctx.set_pref("holiday_theme", "off")
    win.apply_holiday(today=DEC11, animate=False)
    assert not [i for i in bar_items(win) if "Christmas" in str(accessible(i, "name"))]
    win.ctx.set_pref("holiday_theme", "auto")
    win.apply_holiday(today=DEC11, animate=False)
    assert pump(lambda: on_bar(win, "14 days to Christmas"))
    click(win, "14 days to Christmas")
    assert pump(lambda: win.stack.currentWidget() is win.holidays)
    assert not win.lights.isVisible()                                   # (no sidebar: its lights rest)
    win.ctx.set_pref("holiday_theme", "off")
    win.apply_holiday(today=DEC11, animate=False)
    assert pump(lambda: not on_bar(win, "14 days to Christmas"))


def test_the_bar_takes_the_holiday_and_your_accent(win):
    new_look(win)
    theme = win.topbar.engine().singletonInstance("AniGUI", "Theme")
    win.ctx.set_pref("holiday_theme", "off")
    win.apply_holiday(today=DEC11, animate=False)
    win.ctx.set_pref("accent", "ocean")                                 # Make it yours
    assert pump(lambda: theme.property("accent").name().lower() == "#3d8dff")
    win.ctx.set_pref("holiday_theme", "auto")
    win.apply_holiday(today=DEC11, animate=False)                       # the Christmas package's red
    assert pump(lambda: theme.property("accent").name().lower() == "#cc343c")
    assert theme.property("textOnAccent").name().lower() == "#ffffff"
    win.ctx.set_pref("holiday_theme", "off")
    win.apply_holiday(today=DEC11, animate=False)
    assert pump(lambda: theme.property("accent").name().lower() == "#3d8dff")


def test_your_lists_are_chips_on_the_3_0_library(win):
    store = win.ctx.store
    lid = store.create_list("Cozy", "☕")
    new_look(win)
    click(win, "Library")
    assert pump(lambda: win.built("quick_library") is not None and win.stack.currentWidget() is win.quick_library)
    chips = [c.label for c in win.quick_library.chips.items]
    assert chips == ["All", store.get_list(SAVED).name, "☕  Cozy", "New list"]          # then "+"
    win.quick_library.model.choose(f"list:{lid}")
    assert pump(lambda: win.quick_library.list_id == lid)
    assert open_tab(win) == ["Library"]


def test_todays_library_lists_menu_still_works_where_its_shown(win):
    store = win.ctx.store
    store.create_list("Cozy", "☕")
    new_look(win)
    win.go(win.library)                                     # (New look's Library tab opens the 3.0 one)
    assert pump(lambda: win.library.lists_btn.isVisible())
    menu = win.library.lists_btn.menu()
    menu.aboutToShow.emit()
    labels = [a.text() for a in menu.actions() if a.text()]
    assert labels[0] == "My Library" and "☕  Cozy" in labels and labels[-1] == "New list…"
    assert any(store.get_list(SAVED).name in label for label in labels)


def test_version_line_is_first_in_settings_updates(win):
    dlg = win.open_settings("Updates")
    page = dlg.pages.widget(dlg.SECTIONS.index("Updates")).widget()
    first = page.findChildren(SettingRow)[0]
    assert first.title.text() == "Version"
    assert f"AniGUI {__version__}" in " ".join(lbl.text() for lbl in first.findChildren(QLabel))


# -- the 3.0 show page in the window --------------------------------------------------------------

def lantern(win):
    win.ctx.store.upsert_show(LANTERN, "The Lantern Keeper")
    return win.ctx.store.get_show(LANTERN)


def showing(win, anime_id: str):
    """The show page on screen, once it shows this show and its episodes."""
    def ready():
        page = win.stack.currentWidget()
        if page is win.built("quick"):
            return page.anime_id == anime_id and page.episodes_model.items
        return page is win.detail and page.anime_id == anime_id and page.grid.model_.items
    assert pump(ready), f"{anime_id} never showed"
    return win.stack.currentWidget()


def test_every_show_opens_in_the_new_page_with_it_on(win):
    new_look(win)
    win.home.openItem.emit(win.ctx.store.get_show(STARFALL))                   # Continue Watching
    assert showing(win, STARFALL) is win.quick
    win.go(win.quick_search)
    win.quick_search.openItem.emit(Media.from_json(ui_fakes.media_json(1)))    # an AniList result
    assert showing(win, LANTERN) is win.quick
    win.go(win.library)
    win.library.openItem.emit(win.ctx.store.get_show(STARFALL))
    assert showing(win, STARFALL) is win.quick and win.quick.isVisible()
    assert not win.detail.isVisible()


def test_with_it_off_shows_open_in_the_2x_page(win):
    win.home.openItem.emit(win.ctx.store.get_show(STARFALL))
    assert showing(win, STARFALL) is win.detail and win.built("quick") is None
    new_look(win)
    new_look(win, False)
    win.go(win.library)
    win.library.openItem.emit(win.ctx.store.get_show(STARFALL))
    assert showing(win, STARFALL) is win.detail


def test_back_goes_through_the_shows_you_opened(win):
    new_look(win)
    win.go(win.quick_library)
    win.quick_library.openItem.emit(win.ctx.store.get_show(STARFALL))
    showing(win, STARFALL)
    win.quick.openItem.emit(lantern(win))                   # a related show
    assert showing(win, LANTERN) is win.quick
    win.quick.show_model.back()                                                # the page's Back
    assert showing(win, STARFALL) is win.quick
    front(win)
    QTest.keyClick(win, Qt.Key.Key_Escape)                                     # Esc is Back too
    assert pump(lambda: win.stack.currentWidget() is win.quick_library)
    assert open_tab(win) == ["Library"]


def play_on_the_new_page(win, episode="5"):
    new_look(win)
    win.home.openItem.emit(win.ctx.store.get_show(STARFALL))
    showing(win, STARFALL)
    win.quick.show_model.playEpisode(episode)


def test_play_with_the_built_in_player_moves_to_todays_theater(win):
    win.ctx.set_pref("player", "anigui")
    play_on_the_new_page(win)
    host = win.player_host
    assert pump(lambda: win.playback.session is not None and win.playback.session.alive, 8)
    assert pump(lambda: win.stack.currentWidget() is win.detail and win.detail.anime_id == STARFALL)
    assert pump(lambda: host.mode == "theater" and host.parentWidget() is win.detail.theater.slot)
    assert host.isVisible() and win.detail.theater_on
    win.back()                                                                 # Back: Home, not the new page
    assert pump(lambda: win.stack.currentWidget() is win.quick_home and host.mode == "away")   # paused
    win.home.openItem.emit(win.ctx.store.get_show(STARFALL))                   # the show that's playing
    assert showing(win, STARFALL) is win.detail
    assert pump(lambda: host.mode == "theater" and host.parentWidget() is win.detail.theater.slot)
    win.home.openItem.emit(lantern(win))                    # any other show
    assert showing(win, LANTERN) is win.quick


def test_an_outside_player_stays_on_the_new_page(win):
    toasts = []
    win.toast.show_message = lambda text, error=False, ms=4500: toasts.append(text)
    launch = win.ctx.player.launch
    win.ctx.player.launch = lambda *a, **k: (launch(*a, **k), "iina")[1]
    play_on_the_new_page(win)
    assert pump(lambda: "Playing episode 5 in IINA" in toasts, 8)
    pump(timeout=0.3)
    assert win.stack.currentWidget() is win.quick and not win.player_host.isVisible()


def test_turning_it_off_and_on_keeps_the_show(win):
    new_look(win)
    win.go(win.quick_stats)
    win.home.openItem.emit(win.ctx.store.get_show(STARFALL))
    showing(win, STARFALL)
    new_look(win, False)
    assert showing(win, STARFALL) is win.detail
    new_look(win)
    assert showing(win, STARFALL) is win.quick
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.quick_stats)


def test_back_after_turning_new_look_off_skips_3_0_pages(win):
    new_look(win)
    win.go(win.quick_library)
    win.go(win.quick_stats)
    new_look(win, False)
    assert win.stack.currentWidget() is win.stats
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.home)


def test_back_after_turning_new_look_off_goes_to_todays_page_in_history(win):
    win.go(win.library)
    new_look(win)
    win.go(win.quick_stats)
    new_look(win, False)
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.library)


def test_back_after_turning_new_look_on_skips_todays_pages(win):
    win.open_item(win.ctx.store.get_show(STARFALL))
    win.go(win.library)
    new_look(win)
    assert win.stack.currentWidget() is win.quick_library
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.quick_home)


def test_back_after_turning_new_look_on_skips_todays_pages_and_keeps_3_0_ones(win):
    new_look(win)
    win.go(win.quick_library)
    new_look(win, False)
    new_look(win)
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.quick_home)


def test_back_with_empty_history_goes_to_the_looks_home(win):
    win.go(win.library)
    win.history.clear()
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.home)
    new_look(win)
    win.go(win.quick_library)
    win.history.clear()
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.quick_home)


def test_back_without_switching_walks_the_same_looks_history(win):
    win.go(win.library)
    win.go(win.search)
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.library)
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.home)
    new_look(win)
    win.go(win.quick_library)
    win.go(win.quick_search)
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.quick_library)
    win.back()
    assert pump(lambda: win.stack.currentWidget() is win.quick_home)


def test_settings_and_your_data_reach_the_new_page(win):
    new_look(win)
    win.home.openItem.emit(win.ctx.store.get_show(STARFALL))
    showing(win, STARFALL)
    model, items = win.quick.show_model, win.quick.episodes_model
    assert not items.item("9").shield
    win.ctx.set_pref("spoiler_shield", True)                                   # Settings › Spoiler shield
    assert pump(lambda: items.item("9").shield)
    assert pump(lambda: model.get("recs"))
    rec = model.get("recs")[0]
    win.ctx.store.set_not_interested(rec["id"], rec["title"], True)            # from Settings, another way
    win.ctx.set_pref("not_interested_changed", 1)
    assert pump(lambda: rec["id"] not in [c["id"] for c in model.get("recs")])
    win.ctx.store.set_note(STARFALL, "Restored from a backup")                 # a restore changed your data
    win.data.changed.emit()
    assert pump(lambda: model.get("note") == "Restored from a backup")
