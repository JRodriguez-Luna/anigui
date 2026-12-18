"""AniGUI 3.0's Stats (design/3.0/screens/Stats-History), behind `new_look`: the Stats title and a
Numbers | History switch, over the view you chose.

3.0 has no Numbers design yet, so Numbers is today's Stats page (ui/stats_page.StatsPage), made
and wired by the window exactly as today's Stats tab is (`make_numbers`). History is Qt Quick
(ui/history_view.QuickHistoryView). Each is made the first time it's shown.

How the two are put together: this page is a plain widget, painted #0E0F13 (3.0's Theme.bg), with
the header drawn by widgets in 3.0's tokens (Inter, the switch from Stats-History.html) and a stack
under it. Today's Stats page is see-through, so it sits on that same colour; History's Qt Quick
view clears to it too. The header doesn't move or repaint when the view changes, so switching
shows no seam.
"""

from __future__ import annotations

from typing import Callable, Literal

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from .holiday_package import HolidayPackage
from .quick_player import load_inter

StatsView = Literal["numbers", "history"]
VIEWS: dict[str, str] = {"numbers": "Numbers", "history": "History"}

# Stats-History.html: the page (main), the title (h1) and the switch (.seg). (The app's style sheet
# sets every widget's font size, so the fonts are set here too.)
STYLE = """
QWidget#QuickStats { background: #0E0F13; }
QLabel#QuickStatsTitle { color: #EDEEF1; background: transparent; font-family: "%(font)s"; font-size: 28px;
                         font-weight: 800; }
QFrame#StatsSwitch { background: #17181D; border: 1px solid #24262E; border-radius: 12px; }
QPushButton#StatsView { min-height: 34px; max-height: 34px; padding: 0 16px; border: 0; border-radius: 8px;
                        background: transparent; color: #A3A6B0; font-family: "%(font)s"; font-size: 13px;
                        font-weight: 500; }
QPushButton#StatsView:hover { color: #EDEEF1; }
QPushButton#StatsView:checked { background: #2A2C34; color: #EDEEF1; font-weight: 600; }
"""


class QuickStatsPage(QWidget):
    """The 3.0 Stats. The window opens a view on it (show_view), refreshes it as it comes into view,
    and answers what History asks for (openItem, playMoment)."""

    openItem = Signal(object)          # Show: a timeline row's show page
    playMoment = Signal(object)        # Moment_: play from that second

    def __init__(self, ctx, make_numbers: Callable[[], QWidget], parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.make_numbers = make_numbers
        self.view: StatsView = "numbers"
        self.numbers: QWidget | None = None          # today's Stats page, once shown
        self.history = None                          # QuickHistoryView, once shown
        self.hidden = lambda: set()                  # the window's: shows only in locked lists
        self.package: HolidayPackage | None = None
        self.setObjectName("QuickStats")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        family = load_inter()[0]
        self.setStyleSheet(STYLE % {"font": family})
        title = QLabel("Stats", objectName="QuickStatsTitle")
        font = QFont(family)
        font.setPixelSize(28)
        font.setWeight(QFont.Weight.ExtraBold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.02 * 28)
        title.setFont(font)
        title.setAccessibleName("Stats")

        switch = QFrame(objectName="StatsSwitch")
        row = QHBoxLayout(switch)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(4)
        self.buttons: dict[str, QPushButton] = {}
        self.group = QButtonGroup(self)
        for key, label in VIEWS.items():
            button = QPushButton(label, objectName="StatsView", checkable=True, cursor=Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _c=False, k=key: self.show_view(k))
            self.group.addButton(button)
            self.buttons[key] = button
            row.addWidget(button)
        switch.setAccessibleName("Stats views")

        head = QHBoxLayout()
        head.setContentsMargins(32, 28, 32, 20)
        head.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        head.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.stack = QStackedWidget()
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addLayout(head)
        col.addWidget(self.stack, 1)
        self.buttons[self.view].setChecked(True)

    def show_view(self, view: StatsView, refresh: bool = True) -> None:
        """Numbers or History, made the first time it's shown, and refreshed as it comes into view
        (`refresh` False: the window refreshes this page as it opens it)."""
        self.view = view
        self.buttons[view].setChecked(True)
        was = self.stack.currentWidget()
        page = self._page(view)
        self.stack.setCurrentWidget(page)
        if refresh and page is not was:
            page.refresh()

    def refresh(self) -> None:
        """The page came into view (or what it shows changed): the view on show catches up."""
        self._page(self.view).refresh()

    def refresh_history(self) -> None:
        """A moment was kept: History catches up if it's the view on show."""
        if self.view == "history" and self.history is not None:
            self.history.refresh()

    def _page(self, view: StatsView) -> QWidget:
        if view == "numbers":
            if self.numbers is None:
                self.numbers = self.make_numbers()
                self.numbers.under_header()
                self.stack.addWidget(self.numbers)
            return self.numbers
        if self.history is None:
            from .history_view import QuickHistoryView
            self.history = QuickHistoryView(self.ctx)
            self.history.hidden = lambda: self.hidden()
            self.history.openItem.connect(self.openItem)
            self.history.playMoment.connect(self.playMoment)
            self.history.set_holiday(self.package)
            self.stack.addWidget(self.history)
        return self.history

    def set_holiday(self, package: HolidayPackage | None, on: bool) -> None:
        """History takes the holiday's accent; Numbers, today's holiday look."""
        self.package = package
        if self.history is not None:
            self.history.set_holiday(package)
        if self.numbers is not None:
            self.numbers.set_holiday(on)
