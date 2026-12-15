"""Keep pointer, painting and prompt controls reachable beside the image."""
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language
from src.desktop.project import Project
from src.desktop.qt import BINDING, QtCore, QtWidgets, configure_font
from src.desktop.training_editor import TrainingEditor

if BINDING == 'PySide6':
    from PySide6.QtTest import QTest
else:
    from PyQt6.QtTest import QTest


class TrainingToolstripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.addClassCleanup(cls.app.setFont, cls.app.font())
        cls.addClassCleanup(cls.app.setStyle, cls.app.style().objectName())
        configure_font()

    def open_editor(self, language='en', *, microscopy=False, dark=False, scale=1.0):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.addCleanup(set_language, get_language())
        set_language(language)
        parent = QtWidgets.QWidget()
        parent._ui_scale = scale
        parent.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft if language == 'he'
                                  else QtCore.Qt.LayoutDirection.LeftToRight)
        stylesheet = (f'QWidget{{font-size:{round(13 * scale)}px;}} '
                      f'QToolButton{{padding:{round(5 * scale)}px {round(8 * scale)}px; border:1px solid #aaa;}}')
        if dark:
            stylesheet += 'QWidget{color:#eef1f5; background:#171c24;}'
        parent.setStyleSheet(stylesheet)
        self.addCleanup(parent.deleteLater)
        editor = TrainingEditor(Project.create(Path(temporary.name) / 'project.json'), parent=parent,
                                microscopy=microscopy)
        self.addCleanup(self.dispose_editor, editor)
        if not microscopy:
            image = np.full((80, 100), 70, np.uint8)
            editor.open_region(image, np.ones(image.shape, dtype=bool), dict(source_id='demo'))
        editor.resize(1050, 710)
        editor.show()
        editor.activateWindow()
        self.app.processEvents()
        return editor

    def dispose_editor(self, editor):
        editor.close()
        editor.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(editor, QtCore.QEvent.Type.DeferredDelete)

    def get_controls(self, editor):
        strip = editor.findChild(QtWidgets.QWidget, 'annotationToolbar')
        self.assertIsNotNone(strip, 'Common tools should be visible beside the image')
        buttons = {button.defaultAction().data(): button for button in strip.findChildren(QtWidgets.QToolButton)
                   if button.defaultAction() is not None}
        more = strip.findChild(QtWidgets.QToolButton, 'annotationMoreTools')
        self.assertIsNotNone(more)
        return buttons, more

    def test_brush_button_paints_and_canvas_shortcut_updates_selection(self):
        editor = self.open_editor()
        buttons, _ = self.get_controls(editor)
        self.assertTrue(buttons['select'].isChecked())
        QTest.mouseClick(buttons['paint'], QtCore.Qt.MouseButton.LeftButton)
        self.assertTrue(buttons['paint'].isChecked())
        self.assertFalse(buttons['select'].isChecked())
        self.assertIn('(B)', buttons['paint'].toolTip())
        view = editor.viewer.view
        point = view.mapFromScene(QtCore.QPointF(20.5, 30.5))
        QTest.mouseClick(view.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=point)
        self.assertTrue(editor.session.objects[editor.session.selected_id]['mask'][30, 20])
        view.setFocus()
        QTest.keyClick(view, QtCore.Qt.Key.Key_H)
        self.assertTrue(buttons['select'].isChecked())
        self.assertFalse(buttons['paint'].isChecked())

    def test_more_tools_retains_selected_action_and_measurement_clears_active_highlight(self):
        editor = self.open_editor()
        buttons, more = self.get_controls(editor)
        actions = {action.data(): action for action in more.menu().actions()}
        self.assertEqual(set(actions), {'ignore', 'unignore', 'split_line', 'split_markers', 'trace_fiber'})
        menu = more.menu()

        def choose_ignore():
            QTest.mouseClick(menu, QtCore.Qt.MouseButton.LeftButton,
                             pos=menu.actionGeometry(actions['ignore']).center())
            menu.close()

        QtCore.QTimer.singleShot(25, choose_ignore)
        QTest.mouseClick(more, QtCore.Qt.MouseButton.LeftButton)
        self.assertEqual(editor.tools.currentData(), 'ignore')
        self.assertTrue(actions['ignore'].isChecked())
        self.assertTrue(more.isChecked())
        self.assertTrue(editor.brush_controls.isVisible())
        self.assertFalse(any(button.isChecked() for button in buttons.values()))
        editor.viewer.ruler.set_active(True)
        self.assertFalse(more.isChecked())
        self.assertFalse(actions['ignore'].isChecked())
        QTest.mouseClick(buttons['positive'], QtCore.Qt.MouseButton.LeftButton)
        self.assertFalse(editor.viewer.ruler.active)
        self.assertTrue(buttons['positive'].isChecked())
        prompt_hint = editor.status.text()
        self.assertTrue(prompt_hint)
        QTest.mouseClick(buttons['paint'], QtCore.Qt.MouseButton.LeftButton)
        self.assertNotEqual(editor.status.text(), prompt_hint)

    def test_common_tools_fit_the_window_in_all_three_languages(self):
        for language, eraser in [('en', 'Eraser'), ('ru', 'Ластик'), ('he', 'מחק')]:
            with self.subTest(language=language):
                editor = self.open_editor(language)
                buttons, more = self.get_controls(editor)
                self.assertEqual(editor.width(), 1050)
                direction = QtCore.Qt.LayoutDirection
                self.assertEqual(editor.layoutDirection(), direction.RightToLeft if language == 'he'
                                 else direction.LeftToRight)
                self.assertEqual(editor.viewer.view.layoutDirection(), direction.LeftToRight)
                self.assertEqual(buttons['erase'].text(), eraser)
                self.assertFalse(editor.help_button.icon().isNull())
                self.assertTrue(editor.help_button.text())
                self.assertEqual(editor.sam_heading.text(), 'SAM')
                self.assertGreater(editor.sam_heading.mapTo(editor, QtCore.QPoint()).x(), editor.width() * .8)
                trace = next(action for action in more.menu().actions() if action.data() == 'trace_fiber')
                trace.trigger()
                self.app.processEvents()
                self.assertEqual(editor.width(), 1050)
                self.assertEqual(more.toolTip(), trace.text())
                for button in (*buttons.values(), more):
                    self.assertTrue(button.isVisible())
                    self.assertTrue(button.accessibleName())
                    self.assertTrue(button.toolTip())
                    position = button.mapTo(editor, QtCore.QPoint())
                    self.assertTrue(editor.rect().contains(QtCore.QRect(position, button.size())))

    def test_microscopy_keeps_controls_visible_but_omits_fiber_trace(self):
        editor = self.open_editor(microscopy=True)
        buttons, more = self.get_controls(editor)
        self.assertTrue(buttons['paint'].isVisible())
        self.assertFalse(any(action.data() == 'trace_fiber' for action in more.menu().actions()))
        self.assertTrue(any(action.data() == 'split_markers' for action in more.menu().actions()))
        QTest.mouseClick(buttons['paint'], QtCore.Qt.MouseButton.LeftButton)
        self.assertTrue(editor.brush_controls.isVisible())

    def test_annotation_tools_wrap_when_a_scaled_toolbar_outgrows_the_dialog(self):
        editor = self.open_editor('ru', scale=1.5)
        buttons, more = self.get_controls(editor)
        self.assertEqual(editor.size(), QtCore.QSize(1050, 710))
        canvas = buttons['paint'].mapTo(editor, QtCore.QPoint())
        prompts = buttons['positive'].mapTo(editor, QtCore.QPoint())
        self.assertGreater(prompts.y(), canvas.y())
        self.assertTrue(editor.rect().contains(QtCore.QRect(more.mapTo(editor, QtCore.QPoint()), more.size())))
        editor.resize(1550, 710)
        self.app.processEvents()
        self.assertEqual(buttons['paint'].mapTo(editor, QtCore.QPoint()).y(),
                         buttons['positive'].mapTo(editor, QtCore.QPoint()).y())

    def test_action_icons_use_the_inherited_dark_foreground(self):
        editor = self.open_editor(dark=True)
        buttons, _ = self.get_controls(editor)
        for button in (buttons['paint'], editor.save_button):
            with self.subTest(action=button.accessibleName()):
                glyph = button.icon().pixmap(18, 18).toImage()
                lightness = [pixel.lightness() for y in range(glyph.height()) for x in range(glyph.width())
                             if (pixel := glyph.pixelColor(x, y)).alpha() > 200]
                self.assertGreater(max(lightness, default=0), 180)
