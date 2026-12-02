"""Generic table presentation must preserve source values and interaction policies."""

import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

try:
    from src.desktop.qt import QtCore, QtGui, QtWidgets
    from src.desktop.table_style import configure_table
    QT_AVAILABLE = True
except ImportError:
    QT_AVAILABLE = False


@unittest.skipUnless(QT_AVAILABLE, 'Qt binding is not installed')
class TableStyleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_generic_table_preserves_values_and_interaction_policies(self):
        table = QtWidgets.QTableWidget(2, 3)
        self.addCleanup(table.close)
        table.setHorizontalHeaderLabels(['Sample code', 'Temperature, C', 'Notes'])
        table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        values = [('0012', '0.000000381294', '=literal text'), ('field sample', '-12.75', 'Long description')]
        for i, row in enumerate(values):
            for j, value in enumerate(row):
                table.setItem(i, j, QtWidgets.QTableWidgetItem(value))
        configure_table(table)
        self.assertFalse(table.showGrid())
        self.assertTrue(table.alternatingRowColors())
        self.assertEqual(table.editTriggers(), QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.assertEqual(table.selectionBehavior(), QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.assertEqual(table.horizontalHeader().sectionResizeMode(0), QtWidgets.QHeaderView.ResizeMode.Stretch)
        for i, row in enumerate(values):
            for j, value in enumerate(row):
                self.assertEqual(table.item(i, j).text(), value)
        numeric = QtWidgets.QStyleOptionViewItem()
        table.itemDelegate().initStyleOption(numeric, table.model().index(0, 1))
        self.assertTrue(numeric.displayAlignment & QtCore.Qt.AlignmentFlag.AlignRight)
        identifier = QtWidgets.QStyleOptionViewItem()
        table.itemDelegate().initStyleOption(identifier, table.model().index(0, 0))
        self.assertFalse(identifier.displayAlignment & QtCore.Qt.AlignmentFlag.AlignRight)

    def test_spacing_tracks_font_changes_without_replacing_custom_delegate(self):
        table = QtWidgets.QTableView()
        self.addCleanup(table.close)

        class ExistingDelegate(QtWidgets.QStyledItemDelegate):
            pass

        custom = ExistingDelegate(table)
        table.setItemDelegate(custom)
        configure_table(table)
        self.assertIs(table.itemDelegate(), custom)
        first = table.verticalHeader().defaultSectionSize()
        font = QtGui.QFont(table.font())
        font.setPixelSize(30)
        table.setFont(font)
        self.assertGreater(table.verticalHeader().defaultSectionSize(), first)
        self.assertLess(table.horizontalHeader().maximumSectionSize(), 5000)
        configure_table(table)
        self.assertIs(table.itemDelegate(), custom)
