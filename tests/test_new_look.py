"""New look (preview, 3.0): the top bar instead of the sidebar (design/3.0 README, "Navigation: a
top bar"). Off by default; Settings › Appearance turns it on and off while AniGUI is open. The bar's
buttons are found the way VoiceOver and verify-anigui find them: by their accessible names."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtWidgets import QLabel  # noqa: E402

from core import __version__  # noqa: E402
from test_step4 import win  # noqa: E402,F401
from ui.settings_dialog import SettingRow  # noqa: E402


def test_version_line_is_first_in_settings_updates(win):
    dlg = win.open_settings("Updates")
    page = dlg.pages.widget(dlg.SECTIONS.index("Updates")).widget()
    first = page.findChildren(SettingRow)[0]
    assert first.title.text() == "Version"
    assert f"AniGUI {__version__}" in " ".join(lbl.text() for lbl in first.findChildren(QLabel))
