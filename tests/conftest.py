"""One QApplication for the whole test run (widget tests need it; core tests reuse it)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Reduce motion starts off in every run, whatever the machine's own setting is (CI's macOS
# runners have it on, so the decorations' tests passed on Linux and failed there). A test that
# wants it on says so with motion.set_reduce_motion(True) or ANIGUI_REDUCE_MOTION=1.
os.environ.setdefault("ANIGUI_REDUCE_MOTION", "0")
# Low Power Mode starts off in every run too (a Mac in Low Power Mode pauses the holiday
# decorations, so the tests must not depend on the machine's setting).
os.environ.setdefault("ANIGUI_LOW_POWER_MODE", "0")

try:
    from PySide6.QtWidgets import QApplication

    _APP = QApplication.instance() or QApplication([])
except ImportError:  # PySide6 missing: Qt-dependent tests will fail on their own imports
    _APP = None


def pytest_runtest_logreport(report):
    """On GitHub Actions, turn each failure into an annotation (the run page shows it
    without downloading logs)."""
    if report.failed and os.environ.get("GITHUB_ACTIONS"):
        detail = str(report.longrepr).strip().splitlines()
        tail = " | ".join(line.strip() for line in detail[-12:] if line.strip())
        print(f"\n::error title=test failed: {report.nodeid}::{tail[:1500]}", flush=True)


try:
    import pytest

    @pytest.fixture(autouse=True)
    def _normal_colors():
        """Every test starts in the normal colors. From late November the app switches to the
        holiday colors by itself, and a window made in one test used to leave them on for the
        next (test_colors_switch_and_switch_back failed only in holiday season)."""
        try:
            from ui import theme
        except ImportError:
            yield
            return
        if theme.HOLIDAY:
            theme.set_holiday(False)
        yield
except ImportError:  # pragma: no cover
    pass
