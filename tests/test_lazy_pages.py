"""Launch makes only the Home on show (design/3.0 DESIGN.md, Rollout step 3: cold launch ≤ 800 ms).
Every other page is made the first time it's opened, in either look, and whatever updates a page
(settings, menus, playback, downloads, your data, the holiday theme, New look turned on and off)
works the same before and after that page is made."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402

import ui_fakes  # noqa: E402
from test_step4 import STARFALL, pump  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui import motion  # noqa: E402

PAGES = ("home", "quick_home", "search", "quick_search", "library", "quick_library", "stats", "quick_stats", "calendar",
         "detail", "quick", "holidays", "privacy_page", "wrapped_page")
HOMES = {"2.x": "home", "3.0": "quick_home"}
DEC11 = dt.date(2026, 12, 11)


@pytest.fixture
def slot_errors(monkeypatch):
    """Exceptions raised inside Qt slots (Qt prints them and carries on: here they fail the test).
    Nothing of the window under test is deleted while it runs, so "already deleted" can only be an
    earlier test's window answering late (its pictures loading): those aren't counted."""
    errors: list = []

    def hook(_type, value, _tb):
        if not (isinstance(value, RuntimeError) and "deleted" in str(value)):
            errors.append(value)
    monkeypatch.setattr(sys, "excepthook", hook)
    return errors


@pytest.fixture(params=list(HOMES))
def launched(request, tmp_path, monkeypatch, slot_errors):
    """AniGUI as it launches, in each look."""
    ctx = ui_fakes.fake_context(tmp_path)
    ctx.set_pref("new_look", request.param == "3.0")
    motion.set_reduce_motion(True)        # (no sleigh: its 2.5 s timer would fire after this window is gone)
    w = MainWindow(ctx)
    monkeypatch.setattr(w.alerts, "start", lambda: None)
    monkeypatch.setattr(w, "_on_status", lambda _status: None)       # (Setup and updates: not about pages)
    w.resize(1280, 820)
    w.show()
    w.start()
    yield w
    w.close()
    ctx.shutdown()
    pump(timeout=0.3)                     # (deliver its finished work while its pages are still there)
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def made(w) -> list[str]:
    return [key for key in PAGES if w.built(key) is not None]


def home_key(w) -> str:
    return HOMES["3.0" if w.ctx.pref("new_look") else "2.x"]


def home_filled(w) -> bool:
    """The Home on show has AniList's rows."""
    page = w.built(home_key(w))
    if home_key(w) == "quick_home":
        return bool(page.rows.items)
    return bool(page.trending_row.model().cards())


def test_launch_makes_only_the_home_on_show(launched, slot_errors):
    w = launched
    assert made(w) == [home_key(w)]
    assert w.stack.currentWidget() is w.built(home_key(w))
    assert pump(lambda: home_filled(w))
    assert (w.topbar is not None) == bool(w.ctx.pref("new_look"))     # no Qt Quick at all in 2.x
    assert slot_errors == []


def test_updates_before_a_page_is_made_leave_it_unmade(launched, slot_errors):
    w = launched
    ctx = w.ctx
    for key, value in (("accent", "ocean"), ("app_icon", "accent"), ("spoiler_shield", True), ("weekly_goal", 3),
                       ("your_name", "Sam"), ("sub_size", "large"), ("home_rows", "continue:1,trending:1"),
                       ("alerts", False), ("hide_mature", False), ("holiday_theme", "off")):
        ctx.set_pref(key, value)
    for key in ("not_interested_changed", "maturity_found"):         # (events, not settings)
        ctx.events.changed.emit(key, None)
    w.alerts.changed.emit()
    w.data.changed.emit()                                             # a restore or an import
    ctx.downloads.changed.emit()
    w.playback.sessionEnded.emit()
    w.playback.progressSaved.emit(STARFALL, "1")
    w.player_host.momentSaved.emit()
    w.player_host.closed.emit()
    w.lock_now()
    ctx.set_pref("holiday_theme", "auto")
    w.apply_holiday(today=DEC11, animate=False)
    w.apply_holiday(today=dt.date(2026, 3, 1), animate=False)
    pump(timeout=0.3)
    assert slot_errors == []
    assert made(w) == [home_key(w)]


def test_each_tab_is_made_for_the_look_it_opens_in(launched, slot_errors):
    w = launched
    on = bool(w.ctx.pref("new_look"))
    for label, key in (("Search", "quick_search" if on else "search"), ("Library", "quick_library" if on else "library"),
                       ("Stats", "quick_stats" if on else "stats"), ("Calendar", "calendar")):
        w.go_actions[label].trigger()
        assert w.stack.currentWidget() is w.built(key), label
    w.go_actions["Home"].trigger()
    assert w.stack.currentWidget() is w.built(home_key(w))            # Home is the Home on show, in either look
    assert w.built(HOMES["2.x" if on else "3.0"]) is None
    assert w.built("search" if on else "quick_search") is None        # and Search is the one on show
    assert w.search.box.isVisibleTo(w.search) is not on                 # New look: the top bar's box instead
    assert w.built("library" if on else "quick_library") is None       # and Library is the one on show
    assert w.built("stats" if on else "quick_stats") is None           # and Stats (Numbers: its own copy)
    library = w.built("quick_library" if on else "library")
    w.go_actions["Library"].trigger()
    library.openItem.emit(w.ctx.store.get_show(STARFALL))             # a page made late is wired like the rest
    assert pump(lambda: w.stack.currentWidget() is w.built("quick" if on else "detail"))
    assert w.built("detail" if on else "quick") is None
    w.back()
    assert w.stack.currentWidget() is library
    assert slot_errors == []


def test_pages_made_later_get_the_holiday_already_on(launched, slot_errors):
    w = launched
    w.ctx.set_pref("holiday_theme", "auto")
    w.apply_holiday(today=DEC11, animate=False)
    assert w.built("stats") is None and w.built("holidays") is None
    assert not w.stats.sweater.isHidden()                             # the knitted band behind Stats' title
    assert w.holidays.today == DEC11
    w.apply_holiday(today=dt.date(2026, 3, 1), animate=False)
    assert w.stats.sweater.isHidden()
    assert slot_errors == []


def test_new_look_on_and_off_while_open(launched, slot_errors):
    w = launched
    started_on = bool(w.ctx.pref("new_look"))
    w.go_actions["Search"].trigger()                                  # made in the first look
    w.go_actions["Home"].trigger()
    for on in (not started_on, started_on, not started_on):
        w.ctx.set_pref("new_look", on)
        assert pump(lambda: w.stack.currentWidget() is w.built(home_key(w)))
        assert pump(lambda: home_filled(w))
        assert w.sidebar.isVisible() is not on
        assert (w.topbar is not None and w.topbar.isVisible()) is on
        assert w.search.box.isVisibleTo(w.search) is not on
        w.go_actions["Library"].trigger()                             # made in whichever look is on now
        assert w.stack.currentWidget() is w.built("quick_library" if on else "library")
        w.go_actions["Home"].trigger()
        assert w.stack.currentWidget() is w.built(home_key(w))
    assert set(made(w)) == {"home", "quick_home", "search", "library", "quick_library"} | (
        {"quick_search"} if started_on else set())
    assert slot_errors == []
