"""A list model for Qt Quick whose rows are known by a key, updated by the difference (3.0).

set_items() works out what changed since the last list (rows that came, went or changed) and tells
the view only that, never a reset unless one side is empty: rows keep their delegates and a list
keeps its scroll position when fresh data lands. The show page's episodes and Home's rows and
cards use it.
"""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any, Callable

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt


class KeyedListModel(QAbstractListModel):
    """`items` as rows, one per item, each named by key(item). ROLES are the names QML reads;
    role() gives an item's value for one (its attribute of that name unless a subclass says)."""

    ROLES: tuple[str, ...] = ()

    def __init__(self, key: Callable[[Any], str], parent=None) -> None:
        super().__init__(parent)
        self.items: list = []
        self._key = key
        self._base = Qt.ItemDataRole.UserRole + 1

    def roleNames(self) -> dict:
        return {self._base + i: name.encode() for i, name in enumerate(self.ROLES)}

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.items) or not 0 <= role - self._base < len(self.ROLES):
            return None
        return self.role(self.items[index.row()], self.ROLES[role - self._base])

    def role(self, item, name: str):
        return getattr(item, name)

    def row_of(self, key: str) -> int | None:
        return next((row for row, item in enumerate(self.items) if self._key(item) == key), None)

    def set_items(self, items: list) -> None:
        if not self.items or not items:
            self.beginResetModel()
            self.items = list(items)
            self.endResetModel()
            return
        old = [self._key(i) for i in self.items]
        new = [self._key(i) for i in items]
        if old != new:
            ops = SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes()
            for tag, i1, i2, j1, j2 in reversed(ops):     # from the end: earlier rows keep their place
                if tag in ("delete", "replace"):
                    self.beginRemoveRows(QModelIndex(), i1, i2 - 1)
                    del self.items[i1:i2]
                    self.endRemoveRows()
                if tag in ("insert", "replace"):
                    self.beginInsertRows(QModelIndex(), i1, i1 + j2 - j1 - 1)
                    self.items[i1:i1] = items[j1:j2]
                    self.endInsertRows()
        changed = [row for row, (a, b) in enumerate(zip(self.items, items)) if a != b]
        self.items = list(items)
        for first, last in _runs(changed):
            self.dataChanged.emit(self.index(first), self.index(last))

    def replace_row(self, row: int, item) -> None:
        """One row's item changed (same key)."""
        if self.items[row] != item:
            self.items[row] = item
            self.dataChanged.emit(self.index(row), self.index(row))


def _runs(rows: list[int]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    for row in rows:
        if runs and runs[-1][1] == row - 1:
            runs[-1] = (runs[-1][0], row)
        else:
            runs.append((row, row))
    return runs
