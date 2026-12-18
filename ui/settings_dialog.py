"""Settings window (⌘,): playback, skipping, new-episode alerts, history, connection, updates."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from core import __version__

from .context import AppContext
from .episodes import Switch
from .widgets import Combo
from .detail_page import QUALITIES
from .showprefs import SUB_COLORS, SUB_SIZES

PLAYERS = [("AniGUI (built-in)", "anigui"), ("Auto (IINA, then mpv)", "auto"), ("IINA", "iina"), ("mpv", "mpv")]
AUDIO = [("Sub (original audio, subtitles)", False), ("Dub (English audio)", True)]
SCOPES = [("Saved", "library"), ("Saved and Continue Watching", "library+continue")]
VPN_LABELS = {"warp": "Cloudflare WARP", "own": "Your own VPN", "none": "No VPN"}


HOLIDAY_MODES = [("Auto", "auto"), ("Early (from Nov 1)", "early"), ("Off", "off")]


class SettingRow(QWidget):
    """Title and explanation on the left, a control on the right."""

    def __init__(self, title: str, detail: str, control: QWidget | None, parent=None) -> None:
        super().__init__(parent, objectName="SettingRow")
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = QLabel(title, objectName="SettingTitle")
        text.addWidget(self.title)
        self.detail = QLabel(detail, objectName="Muted", wordWrap=True)
        self.detail.setVisible(bool(detail))
        text.addWidget(self.detail)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(16)
        row.addLayout(text, 1)
        if control is not None:
            row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)


class SettingsDialog(QDialog):
    """Every control writes straight to the preferences; there's no Save button."""

    clearHistoryRequested = Signal()
    setupRequested = Signal()
    checkUpdatesRequested = Signal()
    checkEpisodesRequested = Signal()
    whatsNewRequested = Signal()
    privacyPageRequested = Signal()
    backupRequested = Signal()
    restoreRequested = Signal()
    backupsFolderRequested = Signal()
    importAniListRequested = Signal(str)
    importMalRequested = Signal()

    SECTIONS = ("Playback", "Skipping", "Content", "Privacy", "Make it yours", "Your data", "Appearance",
                "New Episodes", "History", "Connection", "Updates")

    def __init__(self, ctx: AppContext, parent=None, section: str | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Settings")
        self.setObjectName("SettingsDialog")
        self.setFixedSize(820, 560)
        self.controls: dict[str, QWidget] = {}

        self.nav = QListWidget(objectName="SettingsNav")
        self.nav.setFixedWidth(190)
        self.nav.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.pages = QStackedWidget()
        for name, build in zip(self.SECTIONS, (self._playback, self._skipping, self._content, self._privacy,
                                               self._yours, self._data, self._appearance,
                                               self._episodes,
                                               self._history, self._connection, self._updates)):
            self.nav.addItem(QListWidgetItem(name))
            self.pages.addWidget(self._page(name, build()))
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(self.SECTIONS.index(section) if section in self.SECTIONS else 0)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.nav)
        row.addWidget(self.pages, 1)

        ctx.events.changed.connect(self._pref_changed)

    def show_section(self, name: str) -> None:
        self.nav.setCurrentRow(self.SECTIONS.index(name))

    # -- building blocks ----------------------------------------------------------------

    def _page(self, title: str, rows: list[QWidget]) -> QWidget:
        body = QWidget(objectName="SettingsPage")
        col = QVBoxLayout(body)
        col.setContentsMargins(28, 24, 28, 24)
        col.setSpacing(12)
        col.addWidget(QLabel(title, objectName="DialogTitle"))
        group = QFrame(objectName="SettingsGroup")
        group_col = QVBoxLayout(group)
        group_col.setContentsMargins(0, 4, 0, 4)
        group_col.setSpacing(0)
        for i, row in enumerate(rows):
            if isinstance(row, QLabel):  # a note under the group
                continue
            if i:
                group_col.addWidget(QFrame(objectName="SettingsDivider", frameShape=QFrame.Shape.HLine))
            group_col.addWidget(row)
        col.addWidget(group)
        for note in (r for r in rows if isinstance(r, QLabel)):
            col.addWidget(note)
        col.addStretch(1)
        scroll = QScrollArea(objectName="SettingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        return scroll

    def _check(self, key: str) -> QCheckBox:
        box = QCheckBox(cursor=Qt.CursorShape.PointingHandCursor)
        box.setChecked(bool(self.ctx.pref(key)))
        box.toggled.connect(lambda on, k=key: self.ctx.set_pref(k, on))
        self.controls[key] = box
        return box

    def _switch(self, key: str, text: str) -> Switch:
        switch = Switch(text)
        switch.setChecked(bool(self.ctx.pref(key)))
        switch.toggled.connect(lambda on, k=key: self.ctx.set_pref(k, on))
        self.controls[key] = switch
        return switch

    def _choice(self, key: str, options: list[tuple[str, Any]]) -> QComboBox:
        combo = Combo(cursor=Qt.CursorShape.PointingHandCursor)
        combo.setFixedWidth(250)
        for label, value in options:
            combo.addItem(label, value)
        self._select(combo, self.ctx.pref(key))
        combo.currentIndexChanged.connect(lambda _i, k=key, c=combo: self.ctx.set_pref(k, c.currentData()))
        self.controls[key] = combo
        return combo

    @staticmethod
    def _select(combo: QComboBox, value: Any) -> None:
        for i in range(combo.count()):
            if str(combo.itemData(i)).lower() == str(value).lower():
                combo.setCurrentIndex(i)
                return

    @staticmethod
    def _button(text: str, slot: Callable[[], None], primary: bool = False) -> QPushButton:
        btn = QPushButton(text, objectName="Primary" if primary else "", cursor=Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    @staticmethod
    def _note(text: str) -> QLabel:
        label = QLabel(text, objectName="SettingsNote", wordWrap=True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        label.setOpenExternalLinks(True)
        return label

    # -- sections -----------------------------------------------------------------------

    def _player_choice(self) -> QWidget:
        """The AniGUI player or IINA, side by side, measured on this Mac (2.0.1)."""
        from .player_choice import PlayerChooser
        win = self.parent()
        playback = getattr(win, "playback", None)

        def busy() -> bool:
            s = getattr(playback, "session", None)
            return bool(s is not None and s.alive)

        resolver = getattr(self.ctx.downloads, "resolver", None) or getattr(playback, "resolver", None)
        self.player_choice = PlayerChooser(self.ctx, self.controls, resolver, busy)
        return self.player_choice

    def _playback(self) -> list[QWidget]:
        return [
            self._player_choice(),
            SettingRow("Audio", "Episodes without a dub play subbed.", self._choice("dub", AUDIO)),
            SettingRow("Subtitles with dubs", "Subtitles are made for the Japanese audio, so with a dub they're often "
                       "out of sync and don't match what's said. Off: you can still turn them on in the player's "
                       "Subtitles menu.", self._check("dub_subtitles")),
            SettingRow("Quality", "Falls back to the best available if this one isn't offered.",
                       self._choice("quality", QUALITIES)),
            SettingRow("Auto-play next episode", "Counts down at the end of an episode, then plays the next one.",
                       self._check("autoplay")),
            SettingRow("Media keys and Now Playing", "Your keyboard's ⏯ and ⏭ keys, AirPods and Control Center "
                       "control the built-in player, and show what's playing. It stays on your Mac.",
                       self._check("media_keys")),
            SettingRow("New player (preview)", "Tries the AniGUI 3.0 player: frosted-glass controls over a picture "
                       "that's never dimmed. Starts with the next episode you play.", self._check("new_player")),
            SettingRow("Sharper picture", "Cleans up and sharpens the picture with Anime4K, on your Mac's graphics "
                       "chip. Best for 1080p and lower; uses more battery. Built-in player only. You can also switch "
                       "it in the player's ⚙ menu.", self._check("sharper")),
            SettingRow("Subtitle size", "A show can have its own size: its page's ⚙ menu.",
                       self._choice("sub_size", [(n, k) for k, n, _v in SUB_SIZES])),
            SettingRow("Subtitle color", "", self._choice("sub_color", [(n, k) for k, n, _v in SUB_COLORS])),
            SettingRow("Subtitle box", "A dark box behind subtitles, easier to read over bright scenes.",
                       self._check("sub_box")),
        ]

    def _skipping(self) -> list[QWidget]:
        return [
            SettingRow("Skip intros", "Jumps past the opening song.", self._check("skip_intro")),
            SettingRow("Skip endings", "Jumps past the ending credits; with auto-play on, the next episode starts sooner.",
                       self._check("skip_ending")),
            SettingRow("Skip recaps", "Jumps past \"previously on\" recaps.", self._check("skip_recap")),
            SettingRow("Skip fillers", "Up Next and auto-play jump over filler episodes. "
                       "You can still click any episode to watch it.", self._check("skip_fillers")),
            self._note("Intro, ending and recap times come from <a href='https://aniskip.com' style='color:#FF8559'>"
                       "AniSkip</a>, a community database; episodes nobody has timed yet play normally. Fillers come "
                       "from <a href='https://www.animefillerlist.com' style='color:#FF8559'>Anime Filler List</a>. "
                       "Works with IINA and mpv; nothing extra to install."),
        ]

    def _content(self) -> list[QWidget]:
        return [
            SettingRow("Hide 18+ shows", "Keeps them out of Home, Search, the Calendar and Related. Shows you added "
                       "yourself stay, with blurred posters, and ask before opening.", self._check("hide_mature")),
            SettingRow("Spoiler shield", "Episodes you haven't reached keep their picture blurred and their title "
                       "hidden. The one you're on, and anything you've watched, show as usual.",
                       self._check("spoiler_shield")),
            SettingRow("Not interested", "Shows you right-clicked away from Home and suggestions. Search still "
                       "finds them.", self._button("Bring one back…", self._bring_back)),
            self._note("A show counts as 18+ when AniList's community rates nudity (70+ out of 100) or sexual "
                       "violence (60+) as a big part of it. Fan service, violence and gore alone don't, but they're "
                       "listed under Content on the show page, and nudity is listed from 60. Hover a tag there to see its "
                       "rating and where the 18+ line is."),
        ]

    def _privacy(self) -> list[QWidget]:
        can = bool(getattr(self.ctx, "lock_available", True))
        app_lock, mature_lock = self._check("lock_app"), self._check("lock_mature")
        for box in (app_lock, mature_lock):
            box.setEnabled(can)
        rows = [
            SettingRow("Lock AniGUI", "Asks for Touch ID (or your Mac's password) when AniGUI opens, and after "
                       "Lock Now (⌘⌥L in the Privacy menu).", app_lock),
            SettingRow("Lock 18+ shows", "Asks once before the first 18+ show you open, until AniGUI quits.",
                       mature_lock),
            SettingRow("Private mode", "While it's on, what you watch isn't added to your history, Continue Watching "
                       "or your timeline. Turn it on and off with ⌘⇧N (History menu). It turns off when AniGUI quits.",
                       None),
            SettingRow("What leaves your Mac", "Every place AniGUI connects to, what it sends and why, and what it "
                       "has contacted since it opened.", self._button("Show", self.privacyPageRequested.emit)),
            self._note("To lock one of your lists, use its ⋯ menu (or right-click it in the sidebar). "
                       "AniGUI never sees your fingerprint or password, only whether it worked."
                       + ("" if can else " This Mac can't ask for Touch ID or a password, so locks are off.")),
        ]
        return rows

    def _yours(self) -> list[QWidget]:
        from . import theme
        from .yours import HOME_ROWS, join_rows, parse_rows

        swatches = QWidget()
        row = QHBoxLayout(swatches)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        group = QButtonGroup(swatches)
        current = str(self.ctx.pref("accent"))
        for key, name, hexcolor in theme.ACCENTS:
            b = QPushButton(objectName="Swatch", checkable=True, cursor=Qt.CursorShape.PointingHandCursor)
            b.setFixedSize(28, 28)
            b.setToolTip(name)
            b.setStyleSheet(f"QPushButton#Swatch {{ background: {hexcolor}; border-radius: 14px; border: 2px solid transparent; }}"
                            f"QPushButton#Swatch:checked {{ border: 2px solid #FFFFFF; }}")
            b.setChecked(key == current)
            b.clicked.connect(lambda _c=False, k=key: self.ctx.set_pref("accent", k))
            group.addButton(b)
            row.addWidget(b)
        self.controls["accent"] = swatches

        name = QLineEdit(str(self.ctx.pref("your_name") or ""), placeholderText="Your name", objectName="TagBox")
        name.setFixedWidth(200)
        name.editingFinished.connect(lambda: self.ctx.set_pref("your_name", name.text().strip()))
        self.controls["your_name"] = name

        rows = QListWidget(objectName="HomeRows")
        rows.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        rows.setFixedHeight(230)
        labels = dict(HOME_ROWS)
        lists = {f"list:{sl.list_id}": sl for sl in self.ctx.store.lists() if sl.list_id != 0 and not sl.locked}
        order = parse_rows(self.ctx.pref("home_rows"))
        for key in lists:
            if key not in (k for k, _ in order):
                order.append((key, False))
        for key, on in order:
            if key in labels:
                text = labels[key]
            elif key in lists:
                sl = lists[key]
                text = f"{sl.emoji}  {sl.name}" if sl.emoji else sl.name
            else:
                continue
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
            item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            rows.addItem(item)

        def save(*_a):
            out = [(rows.item(i).data(Qt.ItemDataRole.UserRole),
                    rows.item(i).checkState() == Qt.CheckState.Checked) for i in range(rows.count())]
            self.ctx.set_pref("home_rows", join_rows(out))
        rows.itemChanged.connect(save)
        rows.model().rowsMoved.connect(save)
        self.controls["home_rows"] = rows

        return [
            SettingRow("Accent color", "Buttons, highlights and the progress bar. (The holiday theme's red and "
                       "green take over in December.)", swatches),
            SettingRow("App icon", "The Dock icon, in AniGUI's orange or in your accent color.",
                       self._choice("app_icon", [("Classic", "classic"), ("In your color", "accent")])),
            SettingRow("Greeting", "Home says hello with your name. Leave it empty for no greeting.", name),
            SettingRow("Home", "Tick the rows you want on Home and drag them into your order. Your lists can be "
                       "rows too.", None),
            rows,
        ]

    def _data(self) -> list[QWidget]:
        user = QLineEdit(placeholderText="AniList username", objectName="TagBox")
        user.setFixedWidth(170)
        go = self._button("Import", lambda: user.text().strip() and self.importAniListRequested.emit(user.text().strip()))
        user.returnPressed.connect(go.click)
        anilist = QWidget()
        row = QHBoxLayout(anilist)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(user)
        row.addWidget(go)
        self.controls["import_user"] = user
        return [
            SettingRow("Back up", "Saves your history, lists, ratings, notes and settings in one file, anywhere "
                       "you like.", self._button("Back up now…", self.backupRequested.emit)),
            SettingRow("Restore", "Puts everything back from a backup. What's there now is backed up first.",
                       self._button("Restore…", self.restoreRequested.emit)),
            SettingRow("Automatic backups", "One a day when AniGUI opens; the newest 7 are kept.",
                       self._check("auto_backup")),
            SettingRow("Backups folder", "Where automatic backups (and the one before a restore or import) go.",
                       self._button("Show", self.backupsFolderRequested.emit)),
            SettingRow("From AniList", "Your public list, by username. No sign-in. Statuses become lists, scores "
                       "become ratings, and progress marks episodes watched.", anilist),
            SettingRow("From MyAnimeList", "Use the file from MyAnimeList's Export (your profile → Export).",
                       self._button("Choose file…", self.importMalRequested.emit)),
            self._note("Importing reads your list once and never writes to AniList or MyAnimeList. Shows hianime "
                       "doesn't have are skipped. A backup is made first, so you can undo it with Restore."),
            self._downloads_row(),
        ]

    def _downloads_row(self) -> QWidget:
        from .downloads import folder

        where = QLabel("", objectName="Muted")
        where.setText(str(folder(self.ctx, create=False)).replace(str(Path.home()), "~"))

        def choose():
            from PySide6.QtWidgets import QFileDialog
            path = QFileDialog.getExistingDirectory(self, "Downloads folder", str(folder(self.ctx, create=False)))
            if path:
                self.ctx.set_pref("downloads_folder", path)
                where.setText(path.replace(str(Path.home()), "~"))

        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(where)
        row.addWidget(self._button("Change…", choose))
        if self.ctx.downloads is not None:
            row.addWidget(self._button("Show", lambda: self.ctx.downloads.show_in_finder()))
        self.controls["downloads_folder"] = where
        return SettingRow("Downloads folder", "Where downloaded episodes go. Episodes already downloaded stay where "
                          "they are.", box)

    def _bring_back(self) -> None:
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QMenu

        items = self.ctx.store.not_interested()
        menu = QMenu(self)
        if not items:
            menu.addAction("Nothing here: you haven't hidden any shows").setEnabled(False)
        for anilist_id, title in items:
            menu.addAction(title).triggered.connect(
                lambda _c=False, i=anilist_id, t=title: (self.ctx.store.set_not_interested(i, t, False),
                                                         self.ctx.set_pref("not_interested_changed", i)))
        menu.exec(QCursor.pos())

    def _appearance(self) -> list[QWidget]:
        from core import holiday
        first = holiday.season_start("auto", holiday.current_day().year)
        start = f"{first:%b} {first.day}"
        return [
            SettingRow("Look", "Turn this off to go back to the 2.x look. The 2.x look will be removed in a "
                       "future update.", self._switch("new_look", "Use the 3.0 look")),
            SettingRow("Holiday theme", "Red-and-green colors, snow on Home and a few festive touches. "
                       f"Auto starts the day after Thanksgiving ({start}); Early starts Nov 1. Both end after "
                       "New Year's Day.\nSnow and lights use a little more battery. Turn the holiday theme off to save it.",
                       self._choice("holiday_theme", HOLIDAY_MODES)),
            SettingRow("Lights around the player", "With the holiday theme: lights above the built-in player and a "
                       "garland under it.", self._check("player_lights")),
            SettingRow("Snow around the player", "Light snow beside the built-in player (never over the picture).",
                       self._check("player_snow")),
        ]

    def _episodes(self) -> list[QWidget]:
        self.episodes_status = QLabel("", objectName="Muted")
        check = self._button("Check Now", self.checkEpisodesRequested.emit)
        self.check_episodes_btn = check
        return [
            SettingRow("Look for new episodes", "Checks airing shows when AniGUI opens and every hour while it's open.",
                       self._check("alerts")),
            SettingRow("Shows to watch", "", self._choice("alerts_scope", SCOPES)),
            SettingRow("Mac notifications", "Shows a notification when a new episode is out. "
                       "New episodes always appear at the top of Home.", self._check("notify")),
            SettingRow("Check now", "", check),
            self._note("An episode counts as out once it's on hianime, which can be a few hours after it airs "
                       "in Japan. Dubs usually come later."),
        ]

    def _history(self) -> list[QWidget]:
        return [
            SettingRow("Clear watch history", "Empties Continue Watching and removes resume points and watched "
                       "marks. Saved shows and your lists stay.", self._button("Clear History…", self.clearHistoryRequested.emit)),
            SettingRow("Include Terminal history", "Also shows what you watch with ani-cli in Terminal.",
                       self._check("import_history")),
        ]

    def _connection(self) -> list[QWidget]:
        self.vpn_label = QLabel("", objectName="Muted")
        self._update_vpn_label()
        return [
            SettingRow("Setup & connection", "Checks ani-cli, your video player and whether hianime is reachable "
                       "on this network.", self._button("Open Setup…", self.setupRequested.emit)),
            SettingRow("VPN", "Your choice from Setup. Change it there.", self.vpn_label),
        ]

    def _updates(self) -> list[QWidget]:
        self.versions = QLabel(f"AniGUI {__version__}", objectName="Muted")
        return [
            SettingRow("Version", "", self.versions),
            SettingRow("Check for updates automatically", "Looks for new versions of AniGUI once a day. ani-cli comes with AniGUI updates, already tested.",
                       self._check("check_updates")),
            SettingRow("Check now", "", self._button("Check for Updates", self.checkUpdatesRequested.emit)),
            SettingRow("What's new", "See what changed in each version.",
                       self._button("What's New", self.whatsNewRequested.emit)),
        ]

    # -- live updates -------------------------------------------------------------------

    def set_versions(self, ani_cli: str | None) -> None:
        self.versions.setText(f"AniGUI {__version__}" + (f"  ·  ani-cli {ani_cli}" if ani_cli else ""))

    def set_episodes_status(self, text: str, busy: bool = False) -> None:
        self.check_episodes_btn.setEnabled(not busy)
        rows = self.pages.widget(self.SECTIONS.index("New Episodes")).widget().findChildren(SettingRow)
        rows[-1].detail.setTextFormat(Qt.TextFormat.PlainText)
        rows[-1].detail.setText(text)
        rows[-1].detail.setVisible(bool(text))

    def _update_vpn_label(self) -> None:
        self.vpn_label.setText(VPN_LABELS.get(str(self.ctx.pref("vpn_choice", "")), "Not needed so far"))

    def _pref_changed(self, key: str, value) -> None:
        control = self.controls.get(key)
        if isinstance(control, (QCheckBox, Switch)):
            control.blockSignals(True)
            control.setChecked(bool(self.ctx.pref(key)))
            control.blockSignals(False)
        elif isinstance(control, QComboBox):
            control.blockSignals(True)
            self._select(control, self.ctx.pref(key))
            control.blockSignals(False)
        elif key == "vpn_choice":
            self._update_vpn_label()
