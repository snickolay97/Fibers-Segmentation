"""Shared table appearance without changing a view's data or interaction rules."""

import math
import re

from .qt import QtCore, QtWidgets


_NUMBER = re.compile(r'[+-]?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z')


class _TableValues(QtWidgets.QStyledItemDelegate):
    """Align numeric displays while keeping identifiers and underlying values intact."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.data(QtCore.Qt.ItemDataRole.TextAlignmentRole) is not None:
            return
        value = index.data(QtCore.Qt.ItemDataRole.DisplayRole)
        numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
        if isinstance(value, str) and _NUMBER.fullmatch(value):
            numeric = True
        if numeric:
            option.displayAlignment = (QtCore.Qt.AlignmentFlag.AlignRight
                                       | QtCore.Qt.AlignmentFlag.AlignVCenter)

    def helpEvent(self, event, view, option, index):
        if event.type() == QtCore.QEvent.Type.ToolTip and index.isValid():
            text = index.data(QtCore.Qt.ItemDataRole.ToolTipRole)
            if text is None:
                text = index.data(QtCore.Qt.ItemDataRole.DisplayRole)
            if text is not None and str(text):
                QtWidgets.QToolTip.showText(event.globalPos(), str(text), view)
                return True
        return super().helpEvent(event, view, option, index)


class _TableSpacing(QtCore.QObject):
    """Keep row padding proportional to the application's live font scale."""

    def update(self, table):
        height = max(28, math.ceil(table.fontMetrics().height() * 2.2))
        header = table.verticalHeader()
        header.setMinimumSectionSize(height)
        header.setDefaultSectionSize(height)
        table.horizontalHeader().setMaximumSectionSize(
            max(320, table.fontMetrics().horizontalAdvance('M') * 60))

    def eventFilter(self, table, event):
        if event.type() in (QtCore.QEvent.Type.FontChange, QtCore.QEvent.Type.StyleChange):
            self.update(table)
        return False


def configure_table(table):
    """Apply readable spacing while preserving selection, editing and column policies."""
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.horizontalHeader().setDefaultAlignment(
        QtCore.Qt.AlignmentFlag.AlignCenter)
    table.horizontalHeader().setHighlightSections(False)
    table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
    table.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
    if type(table.itemDelegate()) is QtWidgets.QStyledItemDelegate:
        table.setItemDelegate(_TableValues(table))
    spacing = getattr(table, '_table_spacing', None)
    if spacing is None:
        spacing = _TableSpacing(table)
        table._table_spacing = spacing
        table.installEventFilter(spacing)
    spacing.update(table)
    return table


def table_stylesheet(dark=False):
    """Use the reviewed workbook's navy header with theme-aware table surfaces."""
    if dark:
        surface, alternate, text, border, selection = (
            '#192832', '#20323e', '#edf3f8', '#3c5363', '#315d7e')
    else:
        surface, alternate, text, border, selection = (
            '#ffffff', '#f1f5f9', '#1e293b', '#d5dfe8', '#315d7e')
    return f"""
        QTableView {{ background: {surface}; alternate-background-color: {alternate};
                     color: {text}; border: 1px solid {border}; border-radius: 6px;
                     selection-background-color: {selection}; selection-color: white; }}
        QTableView::item {{ padding: 5px 10px; border: none; }}
        QTableView::item:selected {{ background: {selection}; color: white; }}
        QTableView QHeaderView {{ background: #1e3a50; }}
        QTableView QHeaderView::section {{ background: #1e3a50; color: white;
            border: none; border-right: 1px solid #577083;
            border-bottom: 1px solid #577083; padding: 9px 10px; font-weight: 600; }}
        QTableCornerButton::section {{ background: #1e3a50; border: none; }}
    """
