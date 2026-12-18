"""The 3.0 top bar (design/3.0 README, "Navigation: a top bar"), behind "New look (preview)".

TopBarModel is what ui/qml/TopBar.qml shows and where its clicks go; the QML only draws.
MainWindow sets the model from its own state (the open page, Private mode, the holiday theme,
the colour tokens) and decides what each click does, the way it runs the 2.x sidebar.
"""

from __future__ import annotations

from PySide6.QtCore import Property, Qt, QUrl, Signal, Slot
from PySide6.QtQuickWidgets import QQuickWidget

from .holiday_package import theme_tokens
from .quick_player import QML_DIR, ViewState, _prop, load_inter, use_opengl

TABS = (("home", "Home"), ("browse", "Browse"), ("library", "Library"), ("calendar", "Calendar"),
        ("stats", "Stats"))


class TopBarModel(ViewState):
    """What the bar shows (`set` from Python) and what you did in it (the signals)."""

    tabOpened = Signal(str)
    searched = Signal(str, bool)          # what's in the search box; True: Return (search now)
    moved = Signal(str)                   # an arrow key in the box on Search: "up", "down", "left", "right"
    escaped = Signal()
    settingsOpened = Signal()
    holidayOpened = Signal()
    privateOff = Signal()
    focusSearch = Signal()                # to the QML: put the cursor in the search box

    current, currentChanged = _prop("current", str, "")              # the open page's key, "" for others
    browseOn, browseOnChanged = _prop("browseOn", bool, True)        # Browse is a tab only while New look is on
    searchText, searchTextChanged = _prop("searchText", str, "")
    holidayLabel, holidayLabelChanged = _prop("holidayLabel", str, "")   # "" hides the button
    privateOn, privateOnChanged = _prop("privateOn", bool, False)
    selecting, selectingChanged = _prop("selecting", bool, False)    # a result is selected: ← → move it, not the cursor
    tokens, tokensChanged = _prop("tokens", "QVariantMap", theme_tokens(None, "#FF7A3D"))   # Theme.apply

    @Property("QVariantList", notify=browseOnChanged)
    def tabs(self) -> list:
        return [{"key": key, "label": label} for key, label in TABS
                if key != "browse" or self.browseOn]

    @Slot(str)
    def openTab(self, key: str) -> None:
        self.tabOpened.emit(key)

    @Slot(str, bool)
    def search(self, text: str, now: bool) -> None:
        self.searched.emit(text, now)

    @Slot(str)
    def move(self, direction: str) -> None:
        self.moved.emit(direction)

    @Slot()
    def escape(self) -> None:
        self.escaped.emit()

    @Slot()
    def openSettings(self) -> None:
        self.settingsOpened.emit()

    @Slot()
    def holidayClicked(self) -> None:
        self.holidayOpened.emit()

    @Slot()
    def privateClicked(self) -> None:
        self.privateOff.emit()


class TopBar(QQuickWidget):
    """The bar: one Qt Quick view across the top of the window, above the pages."""

    def __init__(self, parent=None) -> None:
        use_opengl()                     # (the 3.0 player needs every Qt Quick view on OpenGL)
        load_inter()
        super().__init__(parent)
        self.model = TopBarModel(self)
        self.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.engine().addImportPath(str(QML_DIR))
        self.rootContext().setContextProperty("bar", self.model)
        self.setSource(QUrl.fromLocalFile(str(QML_DIR / "TopBar.qml")))
        for err in self.errors():
            print(f"top bar (3.0): {err.toString()}", flush=True)
        root = self.rootObject()
        self.setFixedHeight(int(root.implicitHeight()) if root is not None else 57)

    def focus_search(self) -> None:
        """⌘K: the cursor in the search box, what's there selected to type over."""
        self.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.model.focusSearch.emit()
