"""Poster cards: model, painter, horizontal rows and wrapping grids."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from PySide6.QtCore import (
    QAbstractListModel, QEasingCurve, QEvent, QModelIndex, QPersistentModelIndex, QPropertyAnimation,
    QPoint, QRectF, QSize, Qt, Signal,
)
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QListView, QPushButton, QStyle, QStyledItemDelegate,
    QStyleOptionViewItem, QVBoxLayout, QWidget,
)

from . import festive, theme
from .paintcache import CARDS
from .images import ImageLoader
from .motion import Ticker, Tween, reduce_motion, shimmer_phase

CARD_ROLE = Qt.ItemDataRole.UserRole + 1
SKELETON = "__skeleton__"


@dataclass(frozen=True)
class Card:
    key: str
    title: str
    subtitle: str = ""
    cover: str | None = None
    color: str | None = None        # AniList's dominant cover color, used while loading
    progress: float | None = None   # 0..1 bar along the bottom of the poster
    badge: str | None = None        # e.g. "★ 89" or "EP 4"
    payload: Any = None             # Media, SearchResult, Show... whatever the page needs
    mature: bool = False            # 18+: red badge in the corner
    blur: bool = False              # 18+ and Hide 18+ shows is on (your own shows only)

    @property
    def is_skeleton(self) -> bool:
        return self.key.startswith(SKELETON)


class CardModel(QAbstractListModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._cards: list[Card] = []

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._cards)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        card = self._cards[index.row()]
        if role == CARD_ROLE:
            return card
        if role == Qt.ItemDataRole.DisplayRole:
            return card.title
        if role == Qt.ItemDataRole.ToolTipRole and not card.is_skeleton:
            return card.title
        return None

    def cards(self) -> list[Card]:
        return list(self._cards)

    def set_cards(self, cards: list[Card]) -> None:
        self.beginResetModel()
        self._cards = list(cards)
        self.endResetModel()

    def set_loading(self, count: int = 8) -> None:
        self.set_cards([Card(f"{SKELETON}{i}", "") for i in range(count)])

    def is_loading(self) -> bool:
        return bool(self._cards) and self._cards[0].is_skeleton

    def update_card(self, key: str, **changes: Any) -> None:
        for row, card in enumerate(self._cards):
            if card.key == key:
                self._cards[row] = replace(card, **changes)
                idx = self.index(row)
                self.dataChanged.emit(idx, idx)
                return


def shimmer(p: QPainter, rect: QRectF) -> None:
    """The soft highlight that sweeps across loading placeholders (still with Reduce motion)."""
    if reduce_motion():
        return
    phase = shimmer_phase()
    band = rect.width() * 0.6
    x = rect.left() - band + (rect.width() + band) * phase
    grad = QLinearGradient(x, 0, x + band, 0)
    grad.setColorAt(0.0, QColor(255, 255, 255, 0))
    grad.setColorAt(0.5, QColor(255, 255, 255, 14))
    grad.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillRect(rect, grad)


class CardDelegate(QStyledItemDelegate):
    W, H = 150, 225          # 2:3 poster
    TEXT_H = 46

    def __init__(self, images: ImageLoader, parent=None) -> None:
        super().__init__(parent)
        self.images = images
        self.title_font = theme.font(13, QFont.Weight.DemiBold)
        self.sub_font = theme.font(12)
        self.badge_font = theme.font(11, QFont.Weight.Bold)

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        return QSize(self.W, self.H + self.TEXT_H)

    def paint(self, p: QPainter, option: QStyleOptionViewItem, index) -> None:
        card: Card = index.data(CARD_ROLE)
        if card is None:
            return
        r = option.rect
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver) and not card.is_skeleton
        view = self.parent()
        lift = view.lift(index.row()) if hasattr(view, "lift") and not card.is_skeleton else 0.0
        if card.is_skeleton or hover or lift > 0:
            self._draw(p, QRectF(r), card, hover, lift, view)      # moving or lit up: draw it live
            return
        key = ("card", card.key, card.title, card.subtitle, card.cover, card.color, card.progress,
               card.badge, card.mature, card.blur)
        CARDS.draw(p, QRectF(r.x(), r.y(), self.W, self.H + self.TEXT_H), key,
                   lambda q, rr: self._draw(q, rr, card, False, 0.0, view), margin=8)

    def _draw(self, p: QPainter, r: QRectF, card: Card, hover: bool, lift: float, view) -> bool:
        """Draw the card at r's top-left; True when it's final (its cover has arrived)."""
        poster = QRectF(r.x(), r.y() - 4 * lift, self.W, self.H)

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(poster, theme.RADIUS, theme.RADIUS)
        p.setClipPath(clip)

        load = self.images.blurred if card.blur else self.images.pixmap
        pm = None if card.is_skeleton else load(card.cover, self.W, self.H)
        fade = self.images.alpha(card.cover) if pm is not None else 1.0
        final = (pm is not None and fade >= 1) or not card.cover
        if pm is None or fade < 1:
            self._placeholder(p, poster, card)
        if pm is not None:
            p.setOpacity(fade)
            p.drawPixmap(poster.toRect(), pm)
            p.setOpacity(1.0)
        if card.blur:
            p.fillRect(poster, QColor(0, 0, 0, 70))
            self._eye_off(p, poster.center())

        if hover:
            p.fillRect(poster, QColor(255, 255, 255, 16))
        if card.badge:
            self._badge(p, poster, card.badge)
        if card.mature:
            self._mature(p, poster)
        if card.progress is not None:
            bar = QRectF(poster.left(), poster.bottom() - 4, poster.width(), 4)
            p.fillRect(bar, QColor(255, 255, 255, 70))
            festive.progress_bar(p, bar, card.progress, theme.ACCENT)
        p.setClipping(False)
        if not card.is_skeleton:
            festive.snow_cap(p, poster)

        outline = max(lift, 1.0 if hover and reduce_motion() else 0.0) if hasattr(view, "lift") else float(hover)
        if outline > 0:
            pen = QColor(theme.ACCENT)
            pen.setAlphaF(outline)
            p.setPen(QPen(pen, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(poster.adjusted(1, 1, -1, -1), theme.RADIUS, theme.RADIUS)

        text_top = poster.bottom() + 8
        if card.is_skeleton:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.SURFACE_2))
            p.drawRoundedRect(QRectF(r.x(), text_top + 2, self.W * 0.8, 10), 4, 4)
            p.drawRoundedRect(QRectF(r.x(), text_top + 20, self.W * 0.5, 9), 4, 4)
            shimmer(p, QRectF(r.x(), text_top, self.W, 30))
        else:
            p.setFont(self.title_font)
            p.setPen(QColor(theme.TEXT if not hover else "#FFFFFF"))
            title = p.fontMetrics().elidedText(card.title, Qt.TextElideMode.ElideRight, self.W)
            p.drawText(QRectF(r.x(), text_top, self.W, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
            if card.subtitle:
                p.setFont(self.sub_font)
                p.setPen(QColor(theme.MUTED))
                sub = p.fontMetrics().elidedText(card.subtitle, Qt.TextElideMode.ElideRight, self.W)
                p.drawText(QRectF(r.x(), text_top + 19, self.W, 17), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, sub)
        p.restore()
        return final

    def _placeholder(self, p: QPainter, rect: QRectF, card: Card) -> None:
        base = QColor(card.color) if card.color else QColor(theme.SURFACE_2)
        if card.is_skeleton:
            p.fillRect(rect, QColor(theme.SURFACE))
            shimmer(p, rect)
            return
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0, base.darker(140))
        grad.setColorAt(1, QColor(theme.SURFACE))
        p.fillRect(rect, grad)
        p.setPen(QColor(255, 255, 255, 150))
        p.setFont(self.title_font)
        p.drawText(rect.adjusted(12, 12, -12, -12),
                   Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, card.title)

    def _mature(self, p: QPainter, poster: QRectF) -> None:
        p.setFont(self.badge_font)
        w = p.fontMetrics().horizontalAdvance("18+") + 12
        pill = QRectF(poster.right() - w - 8, poster.top() + 8, w, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.MATURE))
        p.drawRoundedRect(pill, 5, 5)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, "18+")

    @staticmethod
    def _eye_off(p: QPainter, c) -> None:
        """A closed eye: 'hidden'."""
        p.setPen(QPen(QColor(255, 255, 255, 230), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        eye = QPainterPath()
        eye.moveTo(c.x() - 14, c.y())
        eye.quadTo(c.x(), c.y() - 12, c.x() + 14, c.y())
        eye.quadTo(c.x(), c.y() + 12, c.x() - 14, c.y())
        p.drawPath(eye)
        p.drawEllipse(c, 3.5, 3.5)
        p.drawLine(int(c.x() - 13), int(c.y() + 11), int(c.x() + 13), int(c.y() - 11))

    def _badge(self, p: QPainter, poster: QRectF, text: str) -> None:
        p.setFont(self.badge_font)
        w = p.fontMetrics().horizontalAdvance(text) + 14
        top = 14 if theme.HOLIDAY else 8          # below the snow cap
        if theme.HOLIDAY and text.startswith("NEW"):
            festive.gift_tag(p, QRectF(poster.left() + 6, poster.top() + top, w + 10, 20), text)
            return
        pill = QRectF(poster.left() + 8, poster.top() + top, w, 20)
        p.setPen(Qt.PenStyle.NoPen)
        # "NEW…" badges use the accent color so new episodes stand out
        p.setBrush(QColor(theme.ACCENT) if text.startswith("NEW") else QColor(10, 10, 15, 190))
        p.drawRoundedRect(pill, 10, 10)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)


class CardView(QListView):
    """Shared setup for rows and grids. Emits the Card that was clicked."""

    cardActivated = Signal(object)
    cardMenuRequested = Signal(object, QPoint)   # Card, global position (right-click)

    def __init__(self, images: ImageLoader, parent=None) -> None:
        super().__init__(parent)
        self.model_ = CardModel(self)
        self.delegate = CardDelegate(images, self)
        self.setModel(self.model_)
        self.setItemDelegate(self.delegate)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QListView.SelectionMode.NoSelection)
        self.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.setFrameShape(QListView.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setHorizontalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clicked.connect(self._on_click)
        images.loaded.connect(lambda _url: self.viewport().update())
        self._lift = Tween(self.viewport().update, 140, self)
        self._hovered: int | None = None
        self._shimmer = Ticker(self.viewport().update, lambda: self.model_.is_loading() and self.isVisible(), self)
        self.model_.modelReset.connect(self._shimmer.poke)

    def lift(self, row: int) -> float:
        """0..1: how far the poster under the pointer has lifted."""
        return self._lift.value(row)

    def _hover(self, row: int | None) -> None:
        if row == self._hovered:
            return
        if self._hovered is not None:
            self._lift.set(self._hovered, 0.0)
        self._hovered = row
        if row is not None:
            self._lift.set(row, 1.0)
        self.viewport().update()

    def mouseMoveEvent(self, event) -> None:
        idx = self.indexAt(event.position().toPoint())
        card = idx.data(CARD_ROLE) if idx.isValid() else None
        self._hover(idx.row() if card is not None and not card.is_skeleton else None)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover(None)
        super().leaveEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._shimmer.poke()

    def _on_click(self, index) -> None:
        card: Card = index.data(CARD_ROLE)
        if card and not card.is_skeleton:
            self.cardActivated.emit(card)

    def contextMenuEvent(self, event) -> None:
        card = self.indexAt(event.pos()).data(CARD_ROLE)
        if card and not card.is_skeleton:
            self.cardMenuRequested.emit(card, event.globalPos())

    @property
    def cards(self) -> CardModel:
        return self.model_


class CardRow(QWidget):
    """Section title plus a single horizontally scrolling line of cards."""

    cardActivated = Signal(object)
    cardMenuRequested = Signal(object, QPoint)
    SPACING = 14

    def __init__(self, title: str, images: ImageLoader, parent=None) -> None:
        super().__init__(parent)
        self.title = QLabel(title, objectName="SectionTitle")
        self.count = QLabel("", objectName="SectionCount")
        self.left = QPushButton("‹", objectName="Arrow", cursor=Qt.CursorShape.PointingHandCursor)
        self.right = QPushButton("›", objectName="Arrow", cursor=Qt.CursorShape.PointingHandCursor)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        header.addWidget(self.title)
        header.addWidget(self.count)
        self.header = header
        header.addStretch(1)
        header.addWidget(self.left)
        header.addWidget(self.right)

        self.view = _RowView(images, self)
        self.view.setFlow(QListView.Flow.LeftToRight)
        self.view.setWrapping(False)
        self.view.setSpacing(self.SPACING // 2)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setFixedHeight(CardDelegate.H + CardDelegate.TEXT_H + self.SPACING + 2)
        self.view.cardActivated.connect(self.cardActivated)
        self.view.cardMenuRequested.connect(self.cardMenuRequested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.view)

        self._anim = QPropertyAnimation(self.view.horizontalScrollBar(), b"value", self)
        self._anim.setDuration(380)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.left.clicked.connect(lambda: self._page(-1))
        self.right.clicked.connect(lambda: self._page(1))
        self.view.horizontalScrollBar().rangeChanged.connect(lambda *_: self._update_arrows())
        self.view.horizontalScrollBar().valueChanged.connect(lambda *_: self._update_arrows())

    def set_cards(self, cards: list[Card], hide_when_empty: bool = True) -> None:
        self.view.cards.set_cards(cards)
        self.count.setText(str(len(cards)) if cards else "")
        self.setVisible(bool(cards) or not hide_when_empty)
        self.view.horizontalScrollBar().setValue(0)
        self._update_arrows()

    def add_action(self, text: str, tooltip: str = "") -> QPushButton:
        """A small text button next to the section title (e.g. "Clear")."""
        button = QPushButton(text, objectName="RowAction", cursor=Qt.CursorShape.PointingHandCursor)
        button.setToolTip(tooltip)
        self.header.insertWidget(2, button, 0, Qt.AlignmentFlag.AlignVCenter)
        return button

    def set_loading(self) -> None:
        self.view.cards.set_loading()
        self.count.setText("")
        self.setVisible(True)

    def model(self) -> CardModel:
        return self.view.cards

    def _page(self, direction: int) -> None:
        bar = self.view.horizontalScrollBar()
        step = int(self.view.viewport().width() * 0.85)
        target = max(bar.minimum(), min(bar.maximum(), bar.value() + direction * step))
        self._anim.stop()
        self._anim.setStartValue(bar.value())
        self._anim.setEndValue(target)
        self._anim.start()

    def _update_arrows(self) -> None:
        bar = self.view.horizontalScrollBar()
        self.left.setEnabled(bar.value() > bar.minimum())
        self.right.setEnabled(bar.value() < bar.maximum())
        scrollable = bar.maximum() > 0
        self.left.setVisible(scrollable)
        self.right.setVisible(scrollable)


class _RowView(CardView):
    def wheelEvent(self, event) -> None:
        delta = event.angleDelta()
        if abs(delta.y()) > abs(delta.x()):
            event.ignore()  # vertical scrolling belongs to the page, not the row
            return
        super().wheelEvent(event)


class CardGrid(CardView):
    """Wrapping grid that scrolls vertically (search results, My List)."""

    def __init__(self, images: ImageLoader, parent=None) -> None:
        super().__init__(images, parent)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setSpacing(0)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._fit_columns()

    GAP = 10          # least space between two posters
    ROW_GAP = 20      # space under each card's text

    def viewportEvent(self, event) -> bool:
        # the viewport, not the view: it also narrows when the scroll bar appears
        if event.type() == QEvent.Type.Resize:
            self._fit_columns()
        return super().viewportEvent(event)

    def _fit_columns(self) -> None:
        """Share the row's spare width between the columns, so the grid reaches the right
        edge instead of stopping short of it."""
        d = self.delegate
        # The width Qt lays a wrapping list out in: the whole view less room for a scroll bar
        # (kept whether or not one is showing). A row wraps once it reaches the last pixel.
        bar = self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, self.verticalScrollBar())
        width = self.maximumViewportSize().width() - bar - 1
        cols = max(1, (width + self.GAP) // (d.W + self.GAP))
        size = QSize(max(d.W, width // cols), d.H + d.TEXT_H + self.ROW_GAP)
        if size != self.gridSize():
            self.setGridSize(size)


FORMAT_LABELS = {
    "TV": "TV", "TV_SHORT": "TV Short", "MOVIE": "Movie", "SPECIAL": "Special",
    "OVA": "OVA", "ONA": "ONA", "MUSIC": "Music",
}


def format_label(fmt: str | None) -> str | None:
    return FORMAT_LABELS.get(fmt or "", fmt.title() if fmt else None)


def genre_label(genre: str) -> str:
    """An AniList genre as the 3.0 designs write it: "Slice of Life" reads "Slice of life"."""
    return genre.capitalize() if " " in genre else genre


def media_card(media) -> Card:
    """Card for an AniList Media."""
    bits = [b for b in (format_label(media.format),
                        f"{media.episodes} eps" if media.episodes and media.format != "MOVIE" else None,
                        str(media.year) if media.year else None) if b]
    return Card(
        key=f"anilist:{media.anilist_id}",
        title=media.display_title,
        subtitle=" · ".join(bits),
        cover=media.cover,
        color=media.cover_color,
        badge=f"★ {media.score}" if media.score else None,
        payload=media,
    )
