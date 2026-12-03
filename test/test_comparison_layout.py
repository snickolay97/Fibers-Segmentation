"""Keep both image viewers usable when an inline comparison is narrow."""

import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.image_comparison import ImageComparisonWindow, add_comparison
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets
from src.desktop.widgets import ImageViewer

if BINDING == 'PySide6':
    from PySide6.QtTest import QTest
else:
    from PyQt6.QtTest import QTest


class ComparisonLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_fitted_comparison_panes_can_be_dragged_independently(self):
        tabs = QtWidgets.QTabWidget()
        self.addCleanup(tabs.close)
        tabs.resize(900, 680)
        left, right = ImageViewer(), ImageViewer()
        for viewer, title in ((left, 'Source'), (right, 'Mask')):
            tabs.addTab(viewer, title)
            image = QtGui.QImage(800, 650, QtGui.QImage.Format.Format_RGB32)
            image.fill(QtGui.QColor('gray'))
            viewer.set_image_frame(image, title)
        comparison = add_comparison(tabs, 0, 1, 'image_comparison')
        tabs.setCurrentWidget(comparison)
        tabs.show()
        QTest.qWait(40)

        def center(viewer):
            return viewer.view.mapToScene(viewer.view.viewport().rect().center())

        def check_drag(viewer, other):
            viewer.fit()
            QTest.qWait(30)
            view = viewer.view
            viewport = view.viewport()
            self.assertGreaterEqual(viewport.width(), view.transform().m11() * 800)
            self.assertGreaterEqual(viewport.height(), view.transform().m22() * 650)
            start, other_start = center(viewer), center(other)
            origin = viewport.rect().center()
            target = origin + QtCore.QPoint(38, 32)
            button = QtCore.Qt.MouseButton.LeftButton
            QTest.mousePress(viewport, button, pos=origin)
            QTest.mouseMove(viewport, target, 20)
            QTest.mouseRelease(viewport, button, pos=target)
            self.assertLess(center(viewer).x(), start.x())
            self.assertLess(center(viewer).y(), start.y())
            self.assertEqual(center(other), other_start)

        check_drag(left, right)
        tabs.cornerWidget().click()
        popup = tabs.findChild(ImageComparisonWindow)
        self.assertIsNotNone(popup)
        try:
            check_drag(right, left)
        finally:
            popup.close()

        tabs.setCurrentIndex(0)
        left.fit()
        QTest.qWait(30)
        self.assertEqual(left.view.horizontalScrollBar().maximum(), 0)
        self.assertEqual(left.view.verticalScrollBar().maximum(), 0)

    def test_compact_comparison_can_reveal_both_viewers_actions(self):
        tabs = QtWidgets.QTabWidget()
        self.addCleanup(tabs.close)
        tabs.setFixedSize(370, 210)
        tabs.setStyleSheet('QWidget {font-size: 17px;} QToolButton {padding: 4px 6px;}')
        first, second = ImageViewer(), ImageViewer()
        tabs.addTab(first, 'Source')
        tabs.addTab(second, 'Filtered')
        splitter = add_comparison(tabs, 0, 1, 'image_comparison')
        tabs.setCurrentWidget(splitter)
        image = QtGui.QImage(600, 400, QtGui.QImage.Format.Format_RGB32)
        image.fill(QtGui.QColor('#3d515a'))
        for viewer in (first, second):
            viewer.set_image_frame(image, 'A long specimen name for optical microscopy', original_size=(1200, 800))
        tabs.show()
        QTest.qWait(35)

        for index, viewer in enumerate((first, second)):
            for control in (*viewer._actions.buttons, viewer._view_help):
                with self.subTest(pane=index, control=control.accessibleName() or control.objectName()):
                    ancestor = control.parentWidget()
                    while ancestor is not None and not isinstance(ancestor, QtWidgets.QScrollArea):
                        ancestor = ancestor.parentWidget()
                    if ancestor is not None:
                        ancestor.ensureWidgetVisible(control, 0, 0)
                        self.app.processEvents()
                    self.assertTrue(control.isVisible())
                    self.assertEqual(control.visibleRegion().boundingRect(), control.rect())
