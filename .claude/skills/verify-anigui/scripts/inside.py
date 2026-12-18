"""Runs AniGUI's own main.main() with a control socket, on disposable data. Started by verify.py.

Nothing in the app is changed on disk. In this process only: settings come from an INI file,
ANIGUI_HOME points at the run's folder, and (fixture mode) the outside world is tests/ui_fakes.
Clicks and keys are real Qt events sent to the widget a person would hit.
"""
import html
import json
import os
import re
import sys
import traceback
import warnings

CFG = json.loads(os.environ["ANIGUI_VERIFY"])
REPO = CFG["repo"]
sys.path[0] = REPO                      # (was this folder)
os.chdir(REPO)
sys.argv = ["AniGUI"]

import main as app_main  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSettings, Qt, QTimer  # noqa: E402
from PySide6.QtGui import (QContextMenuEvent, QHoverEvent, QKeySequence, QMouseEvent,  # noqa: E402
                           QTextDocumentFragment, QWheelEvent)
from PySide6.QtNetwork import QLocalServer  # noqa: E402
from PySide6.QtQml import QQmlEngine, QQmlProperty  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtQuickWidgets import QQuickWidget  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractScrollArea, QAbstractSlider, QApplication,  # noqa: E402
                               QCheckBox, QComboBox, QLabel, QLineEdit, QMenu, QPlainTextEdit,
                               QRadioButton, QScrollArea, QWidget)

import core.player as core_player  # noqa: E402
import ui.context as uictx  # noqa: E402
from core import http, paths  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

Btn, Mod = Qt.MouseButton, Qt.KeyboardModifier

# -- the outside world -------------------------------------------------------------------------

app_main.refresh_signer_agent = lambda: None
core_player._IPC_DIR = CFG["dir"]       # mpv's control socket: in the run's folder, not a new one in /tmp
QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)   # so they can be driven
REAL_SETTINGS = QSettings("AniGUI", "AniGUI")    # only for doctor's check that these can't be read
uictx.QSettings = lambda *_a, **_k: QSettings(CFG["ini"], QSettings.Format.IniFormat)

if CFG["fixture"]:
    def _blocked(url, *_a, **_k):
        print(f"verify: network is off in fixture mode, refused {url}", flush=True)
        raise OSError("Network is off (verification fixture).")

    http.request = http.open_stream = _blocked
    from core.hianime import FetchResult, HianimeClient
    HianimeClient.fetch = lambda self, url, referer=None: (
        print(f"verify: network is off in fixture mode, refused {url}", flush=True), FetchResult(6, None, ""))[1]

    def _create(_cls):
        sys.path.insert(1, os.path.join(REPO, "tests"))
        import ui_fakes
        from core import holiday
        holiday.CHRISTMAS_IDS = (501, 500, 502, 503)     # the Christmas row: the fixture's AniList knows only its shows
        from core.player import Player
        first = not (paths.data_dir() / "anigui.db").exists()
        ui_fakes.FakePlayer = Player              # the real one: libmpv inside AniGUI
        ctx = ui_fakes.fake_context(paths.data_dir(), with_history=first and not CFG["fresh"])
        ctx.settings = QSettings(CFG["ini"], QSettings.Format.IniFormat)
        if first and not CFG["fresh"]:
            show = ui_fakes.slug(ui_fakes.SHOWS[0][0], 0)          # Starfall Academy
            for ep, clip in (CFG.get("clips") or {}).items():      # saved episodes: playback with no network
                ctx.store.add_download(show, ep, clip, None, None, os.path.getsize(clip))
            if CFG.get("clips"):
                ctx.store.record_progress(show, "4", 30, 120)
        return ctx

    uictx.AppContext.create = classmethod(_create)

if not CFG["sound"]:
    _embedded = core_player.embedded_options

    def _silent(*a, **k):
        opts, url = _embedded(*a, **k)
        return {**opts, "ao": "null"}, url

    core_player.embedded_options = _silent

# -- what's on screen ----------------------------------------------------------------------------


def clean(text: str) -> str:
    if "<" in text and ">" in text:
        text = QTextDocumentFragment.fromHtml(text).toPlainText()
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def plain(text: str) -> str:
    """For matching: lower case, without the icons and punctuation around a label ("▶  Play" -> "play")."""
    return re.sub(r"^[^\w+]+|[^\w+…?!)%]+$", "", clean(text).replace("&", "").lower()).strip()


def windows() -> list[QWidget]:
    return [w for w in QApplication.topLevelWidgets() if w.isVisible() and w.width() > 1 and w.height() > 1]


def title_of(win: QWidget) -> str:
    return win.windowTitle() or type(win).__name__


def blocker() -> QWidget | None:
    """The menu or dialog that has to be answered first."""
    return QApplication.activePopupWidget() or QApplication.activeModalWidget()


def reachable() -> list[QWidget]:
    b = blocker()
    return [b.window()] if b is not None else windows()


def main_window() -> MainWindow | None:
    return next((w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow)), None)


def name_of(w: QWidget) -> str:
    for attr in ("accessibleName", "text", "placeholderText", "currentText"):
        fn = getattr(w, attr, None)
        if callable(fn) and not (isinstance(w, QLineEdit) and attr == "text"):
            try:
                value = clean(str(fn() or ""))
            except TypeError:
                continue
            if value and attr != "currentText":
                return value
    row = w.parentWidget()                      # an unlabelled control: the label beside it
    while row is not None and not row.isWindow():
        labels = [x for x in row.findChildren(QLabel, options=Qt.FindChildOption.FindDirectChildrenOnly) if x.text()]
        if labels and row.objectName() in ("SettingRow",):
            return clean(labels[0].text())
        row = row.parentWidget()
    return clean(w.toolTip()) or w.objectName() or type(w).__name__


def section_of(w: QWidget) -> str:
    p = w
    while p is not None and not p.isWindow():
        t = getattr(p, "title", None)
        if isinstance(t, QLabel) and t is not w and clean(t.text()) and type(p).__name__ in ("CardRow", "SeasonsRow"):
            return clean(t.text())
        p = p.parentWidget()
    return ""


class Item:
    def __init__(self, role, name, widget, rect=None, index=None, section="", extra="", hit=None, alt="", qml=None):
        self.role, self.name, self.widget, self.index, self.hit, self.qml = role, name, widget, index, hit, qml
        self.rect = QRect(rect) if rect is not None else widget.rect()
        self.section, self.extra, self.alt = section, extra, alt
        self.window = widget.window()
        at = widget.mapTo(self.window, self.rect.topLeft()) if widget is not self.window else self.rect.topLeft()
        self.at = QRect(at, self.rect.size())

    @property
    def on_screen(self) -> bool:
        return not self.widget.visibleRegion().intersected(self.rect).isEmpty()

    def as_dict(self) -> dict:
        return {"role": self.role, "name": self.name, "section": self.section, "extra": self.extra,
                "window": title_of(self.window), "on_screen": self.on_screen,
                "at": [self.at.x(), self.at.y(), self.at.width(), self.at.height()]}


def _clickable(w: QWidget) -> bool:
    return any("mousePressEvent" in k.__dict__ or "mouseReleaseEvent" in k.__dict__
               for k in type(w).__mro__ if k.__module__.startswith("ui."))


def view_items(view: QAbstractItemView):
    model = view.model()
    if model is None:
        return
    section = section_of(view)
    for row in range(model.rowCount()):
        idx = model.index(row, 0)
        rect = view.visualRect(idx)
        name, extra, role, kind = clean(str(idx.data() or "")), "", "item", type(view).__name__
        obj = next((o for o in (idx.data(Qt.ItemDataRole.UserRole + k) for k in (1, 2)) if o is not None), None)
        if type(obj).__name__ == "Card":
            if obj.is_skeleton:
                continue
            role = "card"
            bits = [obj.subtitle, obj.badge, "18+" if obj.mature else "", "blurred" if obj.blur else ""]
            if obj.progress is not None:
                bits.append(f"{obj.progress:.0%} bar")
            extra = " · ".join(b for b in bits if b)
        elif type(obj).__name__ == "EpisodeItem":
            role, name = "episode", clean(str(idx.data(Qt.ItemDataRole.ToolTipRole) or f"Episode {obj.number}"))
            bits = [obj.state, f"{obj.fraction:.0%}" if obj.fraction else "", "up next" if obj.up_next else "",
                    "playing" if obj.playing else "", obj.busy or "", obj.upcoming or "", "shielded" if obj.shield else "",
                    f"download {obj.saved}" if obj.saved else ""]
            extra = " · ".join(b for b in bits if b)
        elif not name and isinstance(obj, tuple):            # the timeline's (kind, value)
            kind_, value = obj
            name = clean(value if isinstance(value, str) else f"{getattr(value, 'title', '')}")
            extra = "" if isinstance(value, str) else f"{getattr(value, 'kind', '')} {getattr(value, 'detail', '')}".strip()
        elif not name:
            name = clean(str(idx.data(Qt.ItemDataRole.ToolTipRole) or f"{kind} {row}"))
        state = idx.data(Qt.ItemDataRole.CheckStateRole)
        if state is not None:
            extra = ("checked " if Qt.CheckState(state) == Qt.CheckState.Checked else "unchecked ") + extra
        if type(view).__name__ == "QListWidget" and idx == view.currentIndex():
            extra += " selected"
        yield Item(role, name, view.viewport(), rect, index=idx, section=section, extra=extra.strip(),
                   alt=f"Episode {obj.number}" if role == "episode" else "")


def qml_texts(item) -> list[str]:
    own = [clean(str(item.property("text")))] if item.metaObject().className() == "QQuickText" else []
    return own + [x for c in item.childItems() if c.isVisible() for x in qml_texts(c) if x]


def qml_name(area, root) -> str:
    """What a Qt Quick MouseArea is for: the accessible name, label or words of the thing it fills."""
    if area.parentItem() is root:
        return "picture"
    owner = area.parentItem()
    while True:
        ctx = QQmlEngine.contextForObject(owner)
        name = (QQmlProperty(owner, "Accessible.name", ctx).read() if ctx else "") or owner.property("label")
        up = owner.parentItem()
        if name or up is None or up is root or qml_rect(up) != qml_rect(owner):
            break
        owner = up                              # (a frosted-glass pill wraps what's inside it)
    return clean(name or " ".join(qml_texts(owner))) or "unnamed button"


def qml_rect(item) -> QRect:
    return item.mapRectToScene(QRectF(0, 0, item.width(), item.height())).toRect()


def qml_items(view: QWidget):
    """A Qt Quick screen (the 3.0 player): what can be clicked, and the text."""
    def walk(item):
        if not item.isVisible():                # (a faded-out parent counts)
            return
        cls, rect = item.metaObject().className(), qml_rect(item).intersected(view.rect())
        if not rect.isEmpty():
            if cls.startswith("QQuickMouseArea") and item.isEnabled():
                yield Item("player", qml_name(item, view.rootObject()), view, rect, section="player", qml=item)
            elif cls == "QQuickText" and clean(str(item.property("text"))):
                yield Item("text", clean(str(item.property("text"))), view, rect, section="player")
        for child in item.childItems():
            yield from walk(child)
    if view.rootObject() is not None:
        yield from walk(view.rootObject())


def is_player(w: QWidget) -> bool:
    return hasattr(w, "rootObject") or isinstance(getattr(w, "_hits", None), dict)


def show_controls() -> None:
    """Move the pointer over the video, the way a person brings back controls that faded out."""
    found = [w for win in reachable() for w in win.findChildren(QWidget) if w.isVisible() and is_player(w)]
    for w in found:
        hover(w, w.rect().center() + QPoint(9, 9))
        hover(w, w.rect().center())
    if found:
        QTest.qWait(400)


def items() -> list[Item]:
    out: list[Item] = []
    for win in reachable():
        if isinstance(win, QMenu):
            for a in win.actions():
                if a.isSeparator() or not a.isVisible():
                    continue
                flags = [] if a.isEnabled() else ["disabled"]
                if a.isCheckable():
                    flags.append("checked" if a.isChecked() else "unchecked")
                if a.menu():
                    flags.append("submenu")
                out.append(Item("menuitem", clean(a.text()), win, win.actionGeometry(a), extra=" ".join(flags)))
            continue
        for w in win.findChildren(QWidget):
            if not w.isVisible() or w.window() is not win:
                continue
            if w.objectName().startswith("qt_") and not isinstance(w, (QLabel, QAbstractButton)):
                continue
            if hasattr(w, "rootObject"):                        # the 3.0 player
                out.extend(qml_items(w))
                continue
            hits = getattr(w, "_hits", None)
            if isinstance(hits, dict):                          # the 2.x player's drawn controls
                for key, rect in list(hits.items()):
                    out.append(Item("player", key, w, rect.toRect(), hit=key, section="player",
                                    extra="" if getattr(w, "alpha", 1.0) > 0.3 else "faded"))
                continue
            off = "" if w.isEnabled() else "disabled"
            if isinstance(w, QAbstractItemView):
                out.extend(view_items(w))
            elif isinstance(w, QAbstractButton):
                role = "checkbox" if isinstance(w, QCheckBox) else "radio" if isinstance(w, QRadioButton) else "button"
                check = ("on" if w.isChecked() else "off") if w.isCheckable() else ""
                out.append(Item(role, name_of(w), w, section=section_of(w), extra=" ".join(x for x in (check, off) if x),
                                alt=f"{clean(w.toolTip())}|{w.objectName()}"))
            elif isinstance(w, QLineEdit):
                out.append(Item("field", name_of(w), w, extra=f"value={w.text()!r} {off}".strip(), alt=w.objectName()))
            elif isinstance(w, QPlainTextEdit):
                out.append(Item("field", name_of(w), w, extra=f"value={w.toPlainText()!r} {off}".strip(), alt=w.objectName()))
            elif isinstance(w, QComboBox):
                label = name_of(w)
                out.append(Item("combo", label if label != w.objectName() else w.currentText(), w,
                                extra=f"value={w.currentText()!r} {off}".strip(), alt=f"{w.currentText()}|{w.objectName()}"))
            elif isinstance(w, QLabel):
                text = clean(w.text())
                if text:
                    out.append(Item("text", text, w, section=section_of(w)))
            elif isinstance(w, QAbstractSlider):
                continue
            elif _clickable(w) and w.width() > 4:
                out.append(Item("area", name_of(w), w, alt=type(w).__name__))
    return out


def find(name: str, role=None, section=None, window=None, any_text=False) -> list[Item]:
    want = plain(name) or clean(name).lower()
    pool = [i for i in items() if (role is None or i.role == role)
            and (section is None or plain(section) in plain(i.section))
            and (window is None or plain(window) in plain(title_of(i.window)))]
    if not any_text and role is None:
        pool = [i for i in pool if i.role != "text"] or pool
    raw = clean(name).lower()
    for test in (lambda i: clean(i.name).lower() == raw,
                 lambda i: plain(i.name) == want,
                 lambda i: want in [plain(a) for a in i.alt.split("|") if a],
                 lambda i: raw in clean(i.name).lower()):
        got = [i for i in pool if test(i)]
        if got:
            return sorted(got, key=lambda i: (not i.on_screen, i.at.y(), i.at.x()))
    return []


class Problem(Exception):
    pass


def pick(args: dict) -> Item:
    got = find(args["name"], args.get("role"), args.get("section"), args.get("window"))
    if not got:
        show_controls()
        got = find(args["name"], args.get("role"), args.get("section"), args.get("window"))
    if not got:
        b = blocker()
        raise Problem(f"nothing called {args['name']!r} here" + (f"; {title_of(b.window())!r} is open in front" if b else "")
                      + ". List what's here with: verify.py ui")
    nth = args.get("nth")
    if nth:
        if nth > len(got):
            raise Problem(f"only {len(got)} match {args['name']!r}")
        return got[nth - 1]
    if len(got) > 1:
        lines = [f"  --nth {k}: {i.role} {i.name!r}" + (f" in {i.section!r}" if i.section else "")
                 + f" ({title_of(i.window)}{'' if i.on_screen else ', scrolled out'})" for k, i in enumerate(got, 1)]
        raise Problem(f"{len(got)} things match {args['name']!r}; narrow it with --role, --in, --window or --nth:\n" + "\n".join(lines))
    return got[0]


# -- doing things --------------------------------------------------------------------------------

def bring_into_view(i: Item) -> None:
    if i.index is not None:
        view = i.widget.parentWidget()
        view.scrollTo(i.index)
        QApplication.sendPostedEvents()
        i.rect = view.visualRect(i.index)
    p = i.widget.parentWidget()
    while p is not None and not p.isWindow():
        if isinstance(p, QScrollArea) and p.widget() is not None and p.widget().isAncestorOf(i.widget):
            c = i.widget.mapTo(p.widget(), i.rect.center())
            p.ensureVisible(c.x(), c.y(), min(i.rect.width() // 2 + 20, p.viewport().width() // 2),
                            min(i.rect.height() // 2 + 40, p.viewport().height() // 2))
            QApplication.sendPostedEvents()
        p = p.parentWidget()
    if i.index is not None:
        i.rect = i.widget.parentWidget().visualRect(i.index)


def target_point(i: Item) -> tuple[QWidget, QPoint]:
    """The widget that would get a click on this item, and where in it."""
    w, pos = i.widget, i.rect.center()
    if isinstance(w, QAbstractButton) and not w.hitButton(pos):
        pos = next((p for p in (QPoint(10, w.height() // 2), QPoint(w.width() - 10, w.height() // 2)) if w.hitButton(p)), pos)
    if not w.visibleRegion().contains(pos):
        left = w.visibleRegion().intersected(i.rect)
        if left.isEmpty():
            raise Problem(f"{i.name!r} can't be seen (off screen or behind something)")
        pos = left.boundingRect().center()
    if w is w.window():
        return w, pos
    if isinstance(w, QWidget) and not w.isEnabled():
        raise Problem(f"{i.name!r} is switched off (disabled)")
    win = w.window()
    top = win.childAt(w.mapTo(win, pos))
    if top is None or top is w:
        return w, pos
    if w.isAncestorOf(top):
        return top, top.mapFrom(win, w.mapTo(win, pos))
    raise Problem(f"{i.name!r} is covered by {type(top).__name__} {name_of(top)!r}; a person couldn't click it")


def hover(w: QWidget, pos: QPoint) -> None:
    g = w.mapToGlobal(pos)
    QApplication.sendEvent(w, QHoverEvent(QEvent.Type.HoverMove, QPointF(pos), QPointF(g), QPointF(pos)))
    QApplication.sendEvent(w, QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(g), Btn.NoButton, Btn.NoButton,
                                          Mod.NoModifier))


def act_in_front(win: QWidget) -> None:
    """Qt matches shortcuts (and gives typing a place to go) only in its active window. When
    another app is in front, tell Qt, inside this process, that ours is active; the person's
    front app and keyboard aren't touched."""
    if QApplication.activeWindow() is None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            QApplication.setActiveWindow(win)


def do_click(i: Item, button: str, double: bool) -> None:
    act_in_front(i.window)
    w, pos = target_point(i)
    if i.hit is not None:
        hover(w, pos)                           # moving onto the player shows its controls
        rect = w._hits.get(i.hit)
        pos = rect.toRect().center() if rect is not None else pos
    elif i.qml is not None:
        hover(w, pos + QPoint(2, 2))            # (a click on a picture whose controls are hidden only shows them)
        hover(w, pos)
        QTest.qWait(150)
        pos = qml_rect(i.qml).intersected(w.rect()).center()
    if i.index is not None and QApplication.activePopupWidget() is not None:
        for step in (QPoint(-4, -3), QPoint(-2, -1), QPoint(0, 0)):   # a drop-down picks what the pointer is on,
            hover(w, pos + step)                                     # and ignores a click right after it opens
            QTest.qWait(QApplication.doubleClickInterval() // 2)
    if button == "right":
        QTest.mousePress(w, Btn.RightButton, Mod.NoModifier, pos)
        if w:
            QApplication.sendEvent(w, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, w.mapToGlobal(pos)))
    elif double:
        QTest.mouseDClick(w, Btn.LeftButton, Mod.NoModifier, pos)
    else:
        QTest.mouseClick(w, Btn.LeftButton, Mod.NoModifier, pos)


def focus_target() -> QWidget:
    b = blocker()
    act_in_front(b.window() if b is not None else main_window())
    w = QApplication.focusWidget()
    if b is not None:
        return w if w is not None and (w is b or b.isAncestorOf(w)) else (b.focusWidget() or b)
    if w is not None:
        return w
    win = QApplication.activeWindow() or main_window()      # (AniGUI isn't the front app)
    return win.focusWidget() or win


def do_key(text: str) -> None:
    text = re.sub(r"\b(cmd|command)\b", "Ctrl", text, flags=re.I)       # Qt calls ⌘ Ctrl on a Mac
    seq = QKeySequence(text)
    if seq.isEmpty() or seq[0].key() == Qt.Key.Key_unknown:
        raise Problem(f"not a key: {text!r} (like Space, Esc, Return, N, Cmd+2)")
    QTest.keyClick(focus_target(), seq[0].key(), seq[0].keyboardModifiers())


def menu_actions(actions=None, path="") -> list[tuple[str, object]]:
    out = []
    for a in (main_window().menuBar().actions() if actions is None else actions):
        here = f"{path} > {clean(a.text())}" if path else clean(a.text())
        if a.menu():
            out += menu_actions(a.menu().actions(), here)
        elif not a.isSeparator() and a.isVisible():
            out.append((here, a))
    return out


# -- answering verify.py ----------------------------------------------------------------------------

def state() -> dict:
    win = main_window()
    b = blocker()
    page = win.stack.currentWidget() if win else None
    host = getattr(win, "player_host", None)
    toast = getattr(win, "toast", None)
    toast_text = ""
    if toast is not None and toast.isVisible():
        toast_text = clean(toast.text()) if hasattr(toast, "text") else " ".join(clean(x.text()) for x in toast.findChildren(QLabel))
    loading = any(type(v).__name__ in ("_RowView", "CardGrid") and v.isVisible() and v.model().is_loading()
                  for v in (win.findChildren(QAbstractItemView) if win else []))
    session = getattr(getattr(win, "playback", None), "session", None)
    return {
        "page": type(page).__name__ if page else None, "title": win.windowTitle() if win else None,
        "in_front": f"{type(b.window()).__name__}: {title_of(b.window())}" if b else None,
        "other_windows": [title_of(w) for w in windows() if w is not win and not (b and w is b.window())],
        "loading": loading, "toast": toast_text,
        "banner": clean(win.banner.text()) if win and win.banner.isVisible() else "",
        "player": host.mode if host is not None and host.active else None,
        "playing": f"{session.now.title} / {session.now.episode}" if session is not None and not session.closed else None,
    }


def info() -> dict:
    from core import __version__, libmpv
    win = main_window()
    ctx = win.ctx
    try:
        os.listdir(CFG["real"])
        real = "OPEN"
    except PermissionError:
        real = "blocked"
    except FileNotFoundError:
        real = "absent"
    return {"real_data": real, "real_settings": REAL_SETTINGS.contains("setup_done") or REAL_SETTINGS.contains("player"),
            "pid": os.getpid(), "version": __version__, "repo": REPO, "fixture": CFG["fixture"],
            "main_file": app_main.__file__, "data_dir": str(paths.data_dir()), "database": str(ctx.store.path),
            "settings_file": ctx.settings.fileName(), "ipc": getattr(ctx.player, "ipc_path", None),
            "libmpv": libmpv.loaded_path(), "qt_platform": QApplication.platformName(),
            "window": [win.width(), win.height()],
            "front_app": QApplication.applicationState() == Qt.ApplicationState.ApplicationActive, **state()}


def cmd_shot(a: dict) -> dict:
    out = []
    for n, w in enumerate(sorted(windows(), key=lambda w: not isinstance(w, MainWindow))):
        path = f"{a['base']}{'' if n == 0 else '-' + re.sub(r'[^a-z0-9]+', '-', title_of(w).lower()).strip('-')}.png"
        pm = w.grab()
        if pm.isNull() or not pm.save(path):
            raise Problem(f"couldn't save {path}")
        out.append({"path": path, "window": title_of(w), "size": [pm.width(), pm.height()]})
    return {"shots": out}


def quick_items(item):
    """A Qt Quick item and everything under it."""
    yield item
    for child in item.childItems():
        yield from quick_items(child)


def later(reply, ms: int, fn) -> None:
    """Run fn on a fresh turn of the event loop, and answer ms later. The answer still goes out
    when fn opened a menu or dialog and hasn't come back yet."""
    failed: list[str] = []

    def run():
        try:
            fn()
        except Problem as exc:
            failed.append(str(exc))
        except Exception:  # noqa: BLE001
            failed.append(traceback.format_exc())

    QTimer.singleShot(0, run)
    QTimer.singleShot(ms, lambda: reply({"error": failed[0]} if failed else {"ok": True, **state()}))


def handle(a: dict, reply) -> None:
    cmd, ms = a["cmd"], int(a.get("settle", 400))
    if cmd == "info":
        reply(info())
    elif cmd == "ui":
        found = [i.as_dict() for i in items()]
        reply({**state(), "items": found})
    elif cmd == "find":
        got = find(a["name"], a.get("role"), a.get("section"), a.get("window"), any_text=True)
        reply({**state(), "items": [i.as_dict() for i in got]})
    elif cmd in ("click", "hover", "type", "scroll-to"):
        i = pick(a) if a.get("name") else None
        if i is not None:
            bring_into_view(i)
            if "disabled" in i.extra.split():
                raise Problem(f"{i.name!r} is switched off (disabled)")
            target_point(i)                     # say now if it can't be clicked

        def act():
            if i is not None and cmd == "hover":
                w, pos = target_point(i)
                hover(w, pos)
            elif i is not None and cmd in ("click", "type"):
                do_click(i, a.get("button", "left"), a.get("double", False))
            if cmd == "type":
                w = i.widget if i is not None else focus_target()
                if a.get("clear"):
                    QTest.keyClick(w, Qt.Key.Key_A, Mod.ControlModifier)
                    QTest.keyClick(w, Qt.Key.Key_Backspace)
                QTest.keyClicks(w, a["text"])
        later(reply, ms, act)
    elif cmd == "key":
        later(reply, ms, lambda: do_key(a["key"]))
    elif cmd == "menu":
        acts = menu_actions()
        if not a.get("path"):
            reply({"menu": [p + (f"  [{x.shortcut().toString(QKeySequence.SequenceFormat.NativeText)}]" if not x.shortcut().isEmpty() else "")
                            + ("  (on)" if x.isCheckable() and x.isChecked() else "") for p, x in acts]})
            return
        if blocker() is not None:
            raise Problem(f"{title_of(blocker().window())!r} is open in front; answer it first")
        got = [x for p, x in acts if plain(p) == plain(a["path"]) or plain(p.split(" > ")[-1]) == plain(a["path"])]
        if len(got) != 1 or not got[0].isEnabled():
            raise Problem(f"no single enabled menu item {a['path']!r}; list them with: verify.py menu")
        later(reply, ms, got[0].trigger)
    elif cmd == "scroll":
        win = (blocker() or QApplication.activeWindow() or main_window()).window()
        at = QPoint(int(win.width() * 0.6), win.height() // 2)

        def places():
            flicks = [f.property("contentY") for q in win.findChildren(QQuickWidget) if q.isVisible() and q.rootObject()
                      for f in quick_items(q.rootObject()) if f.inherits("QQuickFlickable") and f.isVisible()]
            return [x.verticalScrollBar().value() for x in win.findChildren(QAbstractScrollArea) if x.isVisible()] + flicks

        # One swipe on a trackpad: a begin, a move every 16 ms, an end. Qt Quick pages on a Mac
        # move only a little for wheel turns without these phases, or for moves all sent at once.
        Phase = Qt.ScrollPhase
        left, before = int(a["pixels"]), places()
        steps = [(0, Phase.ScrollBegin)]
        while left:
            steps.append((max(-60, min(60, left)), Phase.ScrollUpdate))
            left -= steps[-1][0]
        steps.append((0, Phase.ScrollEnd))

        def turn(step: int, phase) -> None:
            w = win.childAt(at) or win
            while w is not None:            # Qt hands a real wheel turn up to the page; a made-up one, only to w
                ev = QWheelEvent(QPointF(w.mapFrom(win, at)), QPointF(win.mapToGlobal(at)), QPoint(0, -step),
                                 QPoint(0, -2 * step), Btn.NoButton, Mod.NoModifier, phase, False)
                if QApplication.sendEvent(w, ev) and ev.isAccepted():      # (one notch, 120, is 60 px)
                    break
                w = None if w.isWindow() else w.parentWidget()

        def next_turn() -> None:
            try:
                if steps:
                    turn(*steps.pop(0))
                    QTimer.singleShot(16, next_turn)
                else:
                    QTimer.singleShot(ms, lambda: reply(
                        {"error": "nothing scrolled: this page doesn't, or it's at the end already"}
                        if places() == before else {"ok": True, **state()}))
            except Exception:  # noqa: BLE001
                reply({"error": traceback.format_exc()})
        QTimer.singleShot(0, next_turn)
    elif cmd == "resize":
        later(reply, ms, lambda: main_window().resize(int(a["w"]), int(a["h"])))
    elif cmd == "shot":
        reply(cmd_shot(a))
    elif cmd == "quit":
        reply({"ok": True})

        def leave():
            QApplication.closeAllWindows()
            QApplication.quit()
        QTimer.singleShot(50, leave)
    else:
        raise Problem(f"unknown command {cmd!r}")


class Server(QObject):
    def __init__(self) -> None:
        super().__init__()
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(CFG["sock"])
        if not self.server.listen(CFG["sock"]):
            print(f"verify: can't listen: {self.server.errorString()}", flush=True)
            os._exit(3)
        self.server.newConnection.connect(self._accept)
        self.idle = QTimer(self, singleShot=True, interval=30 * 60 * 1000)     # forgotten: don't stay open for ever
        self.idle.timeout.connect(lambda: (print("verify: 30 minutes without a command, quitting", flush=True),
                                           QApplication.closeAllWindows(), QApplication.quit()))
        self.idle.start()

    def _accept(self) -> None:
        sock = self.server.nextPendingConnection()
        sock.readyRead.connect(lambda: self._read(sock))

    def _read(self, sock) -> None:
        if not sock.canReadLine():
            return
        self.idle.start()
        sent = []

        def reply(obj: dict) -> None:
            if sent:
                return
            sent.append(1)
            sock.write((json.dumps(obj) + "\n").encode())
            sock.flush()
            sock.disconnectFromServer()

        try:
            handle(json.loads(bytes(sock.readLine())), reply)
        except Problem as exc:
            reply({"error": str(exc)})
        except Exception:  # noqa: BLE001
            reply({"error": traceback.format_exc()})


_show = MainWindow.show


def show(self) -> None:
    _show(self)
    if not hasattr(self, "_verify"):
        self._verify = Server()
        print("verify: ready for commands", flush=True)


MainWindow.show = show
sys.exit(app_main.main())
