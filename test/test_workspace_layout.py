"""User-visible panel detachment, stage switching and layout recovery."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets
from src.desktop.workspace import DockWorkspace

if BINDING == 'PySide6':
    from PySide6.QtTest import QTest
else:
    from PyQt6.QtTest import QTest


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.preferences = QtCore.QSettings(str(Path(self.temporary.name) / 'layout.ini'), QtCore.QSettings.Format.IniFormat)
        self.workspace = self.build_workspace()
        self.workspace.resize(900, 650)
        self.workspace.show()
        self.workspace.activate()
        self.app.processEvents()

    def build_workspace(self):
        workspace = DockWorkspace('test', self.preferences)
        workspace.add_panel('left', 'Processing settings', QtWidgets.QLabel('Settings'))
        workspace.add_panel('right', 'Image previews', QtWidgets.QLabel('Image'), QtCore.Qt.DockWidgetArea.RightDockWidgetArea)
        workspace.finish_layout()
        return workspace

    def tearDown(self):
        self.workspace.dispose()
        self.workspace.close()
        self.workspace.deleteLater()
        self.app.processEvents()
        self.temporary.cleanup()

    def test_detached_panel_hides_with_stage_and_returns_when_activated(self):
        dock = self.workspace.panels['right']
        dock.setFloating(True)
        QTest.qWait(50)
        self.assertTrue(dock.isVisible())
        self.assertFalse(dock.windowFlags() & QtCore.Qt.WindowType.FramelessWindowHint)
        self.assertTrue(dock.windowFlags() & QtCore.Qt.WindowType.WindowMaximizeButtonHint)
        self.assertGreaterEqual(dock.width(), min(1050,dock.screen().availableGeometry().width()-40))
        self.workspace.deactivate()
        self.assertTrue(dock.isHidden())
        self.workspace.activate()
        self.assertTrue(dock.isFloating())
        self.assertTrue(dock.isVisible())

    def test_detaching_loaded_image_keeps_native_window_and_view_visible(self):
        from src.desktop.widgets import ImageViewer

        class VisibilityEvents(QtCore.QObject):
            def __init__(self):
                super().__init__()
                self.hidden = 0

            def eventFilter(self, watched, event):
                if event.type() == QtCore.QEvent.Type.Hide:
                    self.hidden += 1
                return False

        dock = self.workspace.panels['right']
        viewer = ImageViewer()
        frame = QtGui.QImage(1500, 1500, QtGui.QImage.Format.Format_RGB32)
        frame.fill(QtGui.QColor('#345678'))
        viewer.set_image_frame(frame, 'Source-sized image')
        dock.setWidget(viewer)
        self.app.processEvents()
        viewer.zoom(2)
        zoom = viewer.view.transform().m11()
        for _ in range(3):
            dock.titleBarWidget().dock_button.click()
            window_id = int(dock.winId())
            events = VisibilityEvents()
            viewer.installEventFilter(events)
            QTest.qWait(50)
            self.assertEqual(int(dock.winId()), window_id, 'Detachment recreated an already visible native window')
            self.assertEqual(events.hidden, 0, 'Frame configuration hid the loaded image after detachment')
            self.assertTrue(viewer.isVisible())
            self.assertIs(viewer.view.scene(), viewer.scene)
            self.assertAlmostEqual(viewer.view.transform().m11(), zoom)
            viewer.removeEventFilter(events)
            dock.titleBarWidget().dock_button.click()
            QTest.qWait(50)
            self.assertFalse(dock.isFloating())
            self.assertTrue(viewer.isVisible())

    @unittest.skipUnless(BINDING == 'PyQt6', 'Native base-event wrapping is specific to PyQt6')
    def test_native_frame_mouse_events_wrapped_as_qevent_do_not_raise(self):
        from PyQt6 import sip

        dock = self.workspace.panels['right']
        dock.setFloating(True)
        QTest.qWait(50)
        point = QtCore.QPointF(dock.frameGeometry().topLeft())
        for kind in (QtCore.QEvent.Type.NonClientAreaMouseButtonPress,
                     QtCore.QEvent.Type.NonClientAreaMouseButtonDblClick):
            mouse = QtGui.QMouseEvent(kind, QtCore.QPointF(20, 10), point,
                                     QtCore.Qt.MouseButton.LeftButton,
                                     QtCore.Qt.MouseButton.LeftButton,
                                     QtCore.Qt.KeyboardModifier.NoModifier)
            # The native C++ event is a QMouseEvent, but PyQt6 wraps these
            # Windows non-client events as the QEvent base type.
            event = sip.cast(mouse, QtCore.QEvent)
            self.assertNotIsInstance(event, QtGui.QMouseEvent)
            self.assertTrue(event.isPointerEvent())
            dock.event(event)
            self.assertTrue(dock.isFloating())
            if kind == QtCore.QEvent.Type.NonClientAreaMouseButtonPress:
                self.assertEqual(dock._drag_start, point.toPoint())
            else:
                QTest.qWait(40)
                self.assertTrue(dock.isMaximized())
                dock.event(event)
                QTest.qWait(40)
                self.assertFalse(dock.isMaximized())

    def test_bare_nonclient_event_without_mouse_payload_is_ignored(self):
        dock = self.workspace.panels['right']
        dock.setFloating(True)
        QTest.qWait(50)
        for kind in (QtCore.QEvent.Type.NonClientAreaMouseButtonPress,
                     QtCore.QEvent.Type.NonClientAreaMouseButtonDblClick):
            event = QtCore.QEvent(kind)
            self.assertFalse(event.isPointerEvent())
            self.assertFalse(dock.event(event))
            self.assertTrue(dock.isFloating())
            self.assertFalse(dock.isMaximized())

    @unittest.skipUnless(BINDING == 'PyQt6', 'Native base-event wrapping is specific to PyQt6')
    def test_caption_restore_survives_windows_followup_maximize_message(self):
        from PyQt6 import sip

        dock = self.workspace.panels['right']
        dock.setFloating(True)
        QTest.qWait(60)
        dock.resize(700, 450)
        QTest.qWait(30)
        normal_size = dock.size()
        mouse = QtGui.QMouseEvent(QtCore.QEvent.Type.NonClientAreaMouseButtonDblClick,
                                 QtCore.QPointF(20, -10), QtCore.QPointF(20, 20),
                                 QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton,
                                 QtCore.Qt.KeyboardModifier.NoModifier)
        event = sip.cast(mouse, QtCore.QEvent)
        for _ in range(3):
            dock.event(event)
            dock.showMaximized()
            QTest.qWait(40)
            self.assertTrue(dock.isMaximized())
            dock.event(event)
            # Windows can deliver its caption action after the Qt mouse event.
            # The user's restore request must be the final state of the gesture.
            dock.showMaximized()
            QTest.qWait(40)
            self.assertFalse(dock.isMaximized())
            self.assertTrue(dock.isFloating())
            self.assertEqual(dock.size(), normal_size)

    def test_pending_caption_action_does_not_reopen_a_closed_panel(self):
        dock = self.workspace.panels['right']
        dock.setFloating(True)
        QTest.qWait(50)
        event = QtGui.QMouseEvent(QtCore.QEvent.Type.NonClientAreaMouseButtonDblClick,
                                 QtCore.QPointF(20, -10), QtCore.QPointF(20, 20),
                                 QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton,
                                 QtCore.Qt.KeyboardModifier.NoModifier)
        dock.event(event)
        dock.close()
        QTest.qWait(50)
        self.assertTrue(dock.isHidden())
        self.assertFalse(dock.isMaximized())
        dock.toggleViewAction().trigger()
        QTest.qWait(40)
        self.assertTrue(dock.isVisible())

    def test_caption_double_click_uses_state_before_native_restore(self):
        dock = self.workspace.panels['right']
        dock.setFloating(True)
        QTest.qWait(50)
        dock.resize(700, 450)
        dock.showMaximized()
        QTest.qWait(30)
        point = QtCore.QPointF(50, 10)

        def mouse(kind):
            return QtGui.QMouseEvent(kind, QtCore.QPointF(50, -10), point,
                                    QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton,
                                    QtCore.Qt.KeyboardModifier.NoModifier)

        dock.event(mouse(QtCore.QEvent.Type.NonClientAreaMouseButtonPress))
        # Actual Windows input restores this tool window between the first
        # press and the double-click notification. That is already a restore,
        # not a request to maximize it for a second time.
        dock.showNormal()
        dock.event(mouse(QtCore.QEvent.Type.NonClientAreaMouseButtonPress))
        dock.event(mouse(QtCore.QEvent.Type.NonClientAreaMouseButtonDblClick))
        QTest.qWait(40)
        self.assertFalse(dock.isMaximized())
        self.assertTrue(dock.isFloating())
        self.assertEqual(dock.size(), QtCore.QSize(700, 450))

    @unittest.skipUnless(BINDING == 'PyQt6', 'Native base-event wrapping is specific to PyQt6')
    def test_native_caption_press_keeps_maximized_state_and_native_frame(self):
        from PyQt6 import sip

        dock = self.workspace.panels['right']
        dock.setFloating(True)
        QTest.qWait(50)
        dock.showMaximized()
        QTest.qWait(30)
        frame, client = dock.frameGeometry(), dock.geometry()
        if client.top() - frame.top() < 6:
            self.skipTest('This platform does not expose a native caption')
        point = QtCore.QPointF(client.left() + 40, client.top() - 10)
        mouse = QtGui.QMouseEvent(QtCore.QEvent.Type.NonClientAreaMouseButtonPress,
                                 QtCore.QPointF(40, -10), point,
                                 QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton,
                                 QtCore.Qt.KeyboardModifier.NoModifier)
        flags = dock.windowFlags()
        dock.event(sip.cast(mouse, QtCore.QEvent))
        self.assertTrue(dock.isMaximized(), 'Pressing the caption must not start Qt\'s unplug operation')
        self.assertEqual(dock.windowFlags(), flags)

    def test_close_or_stage_switch_cancels_an_unfinished_caption_drag(self):
        dock = self.workspace.panels['right']
        for hide in (dock.close, self.workspace.deactivate):
            self.workspace.activate()
            dock.show()
            dock.setFloating(True)
            QTest.qWait(50)
            event = QtGui.QMouseEvent(QtCore.QEvent.Type.NonClientAreaMouseButtonPress,
                                     QtCore.QPointF(50, -10), QtCore.QPointF(50, 10),
                                     QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton,
                                     QtCore.Qt.KeyboardModifier.NoModifier)
            dock.event(event)
            dock._drag_moved = True
            hide()
            with patch.object(self.workspace, 'dock_from_drop') as finish_drag:
                dock._track_drag()
            finish_drag.assert_not_called()
            self.assertFalse(dock._drag_timer.isActive())
            self.assertTrue(dock.isHidden())

    def test_tile_arrows_fit_styled_buttons_and_navigate(self):
        from src.desktop.segmentation_review import SegmentationReview
        review=SegmentationReview()
        review.setStyleSheet('QToolButton {padding:6px 9px;} QPushButton {padding:8px 12px;}')
        review.resize(1200,700);review.show()
        review.tiles.addItems(['One','Two','Three'])
        self.app.processEvents()
        try:
            for name,arrow in [('previousTile',QtCore.Qt.ArrowType.LeftArrow),('nextTile',QtCore.Qt.ArrowType.RightArrow)]:
                button=review.findChild(QtWidgets.QToolButton,name)
                self.assertIsNotNone(button)
                self.assertEqual(button.arrowType(),arrow)
                option=QtWidgets.QStyleOptionToolButton();option.initFrom(button)
                needed=button.style().sizeFromContents(QtWidgets.QStyle.ContentsType.CT_ToolButton,option,QtCore.QSize(16,16),button)
                self.assertGreaterEqual(button.width(),needed.width())
            review.findChild(QtWidgets.QToolButton,'nextTile').click()
            self.assertEqual(review.tiles.currentIndex(),1)
            review.findChild(QtWidgets.QToolButton,'previousTile').click()
            self.assertEqual(review.tiles.currentIndex(),0)
        finally:
            review.close();review.deleteLater();self.app.processEvents()

    def test_layout_survives_reopen_even_if_floating_stage_is_inactive(self):
        dock = self.workspace.panels['right']
        dock.setFloating(True)
        dock.resize(480, 360)
        self.workspace.deactivate()
        self.workspace.save_layout()
        reopened = self.build_workspace()
        try:
            reopened.show()
            reopened.activate()
            self.app.processEvents()
            self.assertTrue(reopened.panels['right'].isFloating())
            self.assertTrue(reopened.panels['right'].isVisible())
            self.assertGreaterEqual(reopened.panels['right'].width(), 400)
        finally:
            reopened.dispose()
            reopened.close()
            reopened.deleteLater()

    def test_closed_panel_is_recoverable_from_menu_and_reset_redocks_it(self):
        dock = self.workspace.panels['right']
        dock.setFloating(True)
        dock.close()
        self.assertTrue(dock.isHidden())
        menu = QtWidgets.QMenu()
        self.workspace.populate_menu(menu)
        dock.toggleViewAction().trigger()
        self.assertTrue(dock.isVisible())
        menu.actions()[-1].trigger()
        self.assertFalse(dock.isFloating())
        self.assertTrue(dock.isVisible())

    def test_title_controls_maximize_restore_and_return_without_reset(self):
        dock = self.workspace.panels['right']
        title = dock.titleBarWidget()
        title.dock_button.click()
        self.app.processEvents()
        self.assertTrue(dock.isFloating())
        self.assertTrue(title.maximize_button.isVisible())
        title.maximize_button.click()
        self.app.processEvents()
        self.assertTrue(dock.isMaximized())
        title.maximize_button.click()
        self.app.processEvents()
        self.assertFalse(dock.isMaximized())
        title.maximize_button.click()
        title.dock_button.click()
        self.app.processEvents()
        self.assertFalse(dock.isFloating())
        self.assertFalse(dock.isMaximized())
        self.assertTrue(dock.isVisible())

    def test_drop_target_returns_floating_panel_and_keeps_other_panel(self):
        dock = self.workspace.panels['right']
        other = self.workspace.panels['left']
        dock.setFloating(True)
        self.app.processEvents()
        point = self.workspace.mapToGlobal(other.geometry().center())
        self.workspace.preview_drop(dock, point)
        self.assertTrue(self.workspace._drop_preview.isVisible())
        self.assertTrue(self.workspace.dock_from_drop(dock, point))
        self.app.processEvents()
        self.assertFalse(dock.isFloating())
        self.assertTrue(other.isVisible())
        self.assertTrue(dock.isVisible())

    def test_docked_title_can_be_dragged_to_a_new_position_in_one_gesture(self):
        from src.desktop.main_window import MainWindow
        from src.desktop.project import Project

        project = Project.create(Path(self.temporary.name) / 'project.json')
        window = MainWindow(project, preferences=self.preferences)
        try:
            window.resize(1440, 900)
            window.show()
            window.sidebar.setCurrentRow(1)
            QTest.qWait(100)
            workspace = window._workspaces['preparation']
            settings = workspace.panels['settings']
            images = workspace.panels['images']
            title = images.titleBarWidget()
            start = title.mapToGlobal(QtCore.QPoint(45, title.height() // 2))
            settings_box = settings.geometry()
            drop = workspace.mapToGlobal(QtCore.QPoint(settings_box.center().x(), settings_box.top() + 10))
            button = QtCore.Qt.MouseButton.LeftButton
            modifiers = QtCore.Qt.KeyboardModifier.NoModifier
            handle = window.windowHandle()
            cursor = start
            with patch.object(QtGui.QCursor, 'pos', side_effect=lambda: cursor):
                # QTest dispatches Qt mouse events while leaving the system
                # cursor alone. The drag timer also reads the cursor.
                QTest.mousePress(handle, button, modifiers, handle.mapFromGlobal(start))
                try:
                    for step in range(1, 9):
                        cursor = start + (drop - start) * (step / 8)
                        QTest.mouseMove(handle, handle.mapFromGlobal(cursor))
                        QTest.qWait(25)
                finally:
                    QTest.mouseRelease(handle, button, modifiers, handle.mapFromGlobal(cursor))
                QTest.qWait(150)
            self.assertTrue(images.isVisible())
            self.assertFalse(images.isFloating())
            self.assertGreater(settings.geometry().top(), images.geometry().top())
        finally:
            window.close()

    def test_drop_outside_or_in_inactive_stage_keeps_panel_floating(self):
        dock = self.workspace.panels['right']
        dock.setFloating(True)
        self.app.processEvents()
        self.assertFalse(self.workspace.dock_from_drop(dock, QtCore.QPoint(-10000, -10000)))
        self.assertTrue(dock.isFloating())
        self.workspace.deactivate()
        point = self.workspace.mapToGlobal(self.workspace.rect().center())
        self.assertFalse(self.workspace.dock_from_drop(dock, point))
        self.assertTrue(dock.isFloating())


if __name__ == '__main__':
    unittest.main()
