"""Holiday motion: drawn about 30 times a second, pauses in Low Power Mode, and the Settings row
says so (ui/motion.py, ui/home_view.py)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtCore import QCoreApplication, QEvent  # noqa: E402

import ui_fakes  # noqa: E402
from test_step4 import pump  # noqa: E402
from ui import holiday_package, motion  # noqa: E402
from ui.home_view import HOLIDAY_MS, QuickHomePage, effects_mode  # noqa: E402
from ui.playback import PlaybackController  # noqa: E402

CHRISTMAS = holiday_package.package("christmas")


def items(page):
    def walk(item):
        yield item
        for child in item.childItems():
            yield from walk(child)
    return list(walk(page.rootObject()))


def particle_systems(page):
    return [i for i in items(page) if i.metaObject().className() == "QQuickParticleSystem"]


def glow(page):
    loader = next((i for i in items(page)
                   if i.metaObject().className() == "QQuickLoader" and i.objectName() == "lights"), None)
    item = loader.property("item") if loader is not None else None
    children = item.childItems() if item is not None else []
    return children[-1] if children else None


@pytest.fixture
def page(tmp_path):
    motion.set_reduce_motion(False)
    motion.set_low_power_mode(False)
    motion.reset_quiet()
    ctx = ui_fakes.fake_context(tmp_path)
    p = QuickHomePage(ctx, PlaybackController(ctx))
    p.resize(1280, 744)
    p.model.trending = [ctx.catalog.anilist.media(500)]
    p.model.refresh()
    p.show()
    yield p
    p.close()
    p.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    ctx.shutdown()
    motion.reset_quiet()
    motion.set_reduce_motion(None)
    motion.set_low_power_mode(None)


def wait_idle(page) -> None:
    """Let the short full-rate window after a change finish, then wait for the holiday's own pace."""
    assert pump(lambda: time.monotonic() > page._holiday_free_until + 0.05, 5)
    pump(lambda: False, 0.15)


def count_frames(page, seconds: float) -> int:
    frames = []
    window = page.quickWindow()
    window.afterRendering.connect(lambda: frames.append(time.monotonic()))
    try:
        pump(lambda: False, seconds)
    finally:
        window.afterRendering.disconnect()
    return len(frames)


def test_holiday_motion_is_capped_at_about_30_frames_a_second(page):
    page.set_holiday(CHRISTMAS)
    assert page.model.get("effects") == "running"
    assert pump(lambda: particle_systems(page), 5)
    system = particle_systems(page)[0]
    assert system.property("running") and not system.property("paused")
    assert 30 <= HOLIDAY_MS <= 40
    wait_idle(page)
    before_opacity = glow(page).property("opacity")
    frames = count_frames(page, 1.2)
    assert 28 <= frames <= 42                       # about 30, not the screen's rate
    assert glow(page).property("opacity") != before_opacity    # the twinkle is still moving


def test_other_home_activity_is_not_held_to_the_holiday_rate(page):
    page.set_holiday(CHRISTMAS)
    assert pump(lambda: particle_systems(page), 5)
    wait_idle(page)
    page._holiday_activity()                       # input, a row change or a picture arriving
    assert page._holiday_free_until > time.monotonic()
    frames = count_frames(page, 0.25)
    assert frames >= 12                            # faster than 30 a second while something else changes


def test_low_power_mode_pauses_snow_and_lights(page):
    page.set_holiday(CHRISTMAS)
    assert pump(lambda: particle_systems(page), 5)
    assert page.model.get("effects") == "running"
    system = particle_systems(page)[0]
    assert pump(lambda: not system.property("paused"))
    wait_idle(page)
    assert count_frames(page, 0.4) >= 6

    motion.set_low_power_mode(True)
    page.update_effects()
    assert page.model.get("effects") == "paused"
    assert pump(lambda: system.property("paused"))
    pump(lambda: False, 0.35)                      # let a last queued frame land
    opacity = glow(page).property("opacity")
    assert count_frames(page, 0.5) == 0
    assert glow(page).property("opacity") == opacity

    motion.set_low_power_mode(False)
    page.update_effects()
    assert page.model.get("effects") == "running"
    assert pump(lambda: not system.property("paused"))


def test_low_power_mode_refreshes_when_the_setting_changes(monkeypatch, page):
    monkeypatch.setenv("ANIGUI_LOW_POWER_MODE", "0")
    motion.set_low_power_mode(None)
    assert motion.low_power_mode() is False
    page.set_holiday(CHRISTMAS)
    page.update_effects()
    assert page.model.get("effects") == "running"
    monkeypatch.setenv("ANIGUI_LOW_POWER_MODE", "1")
    assert motion.refresh_low_power_mode() is True
    assert page.model.get("effects") == "paused"
    assert pump(lambda: particle_systems(page) and particle_systems(page)[0].property("paused"))
    monkeypatch.setenv("ANIGUI_LOW_POWER_MODE", "0")
    assert motion.refresh_low_power_mode() is False
    assert page.model.get("effects") == "running"


def test_low_power_mode_reads_the_environment_override(monkeypatch):
    monkeypatch.setenv("ANIGUI_LOW_POWER_MODE", "1")
    motion.set_low_power_mode(None)
    assert motion.low_power_mode() is True
    monkeypatch.setenv("ANIGUI_LOW_POWER_MODE", "0")
    motion.set_low_power_mode(None)
    assert motion.low_power_mode() is False


def test_effects_mode_low_power():
    assert effects_mode(True, False, False, True, False, low_power=True) == "paused"
    assert effects_mode(True, False, False, True, True, low_power=True) == "still"


def test_holiday_theme_setting_copy_says_low_power_mode(tmp_path):
    from ui.settings_dialog import SettingRow, SettingsDialog
    ctx = ui_fakes.fake_context(tmp_path)
    try:
        dlg = SettingsDialog(ctx, section="Appearance")
        row = next(r for r in dlg.findChildren(SettingRow) if r.title.text() == "Holiday theme")
        lines = row.detail.text().splitlines()
        assert lines[-2] == "Snow and lights use a little more battery. Turn the holiday theme off to save it."
        assert lines[-1] == "Snow and lights use less battery now, and hold still in Low Power Mode."
        assert row.detail.objectName() == "Muted" and row.detail.isVisibleTo(dlg)
        dlg.close()
    finally:
        ctx.shutdown()
