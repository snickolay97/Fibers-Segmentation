"""Exercise the actual SAM prompt toolbar without starting a model worker."""
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.project import Project
from src.desktop.qt import QtCore, QtGui, QtWidgets, configure_font
from src.desktop.training_editor import TrainingEditor


class SamPromptStyleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.addClassCleanup(cls.app.setFont, cls.app.font())
        cls.addClassCleanup(cls.app.setStyle, cls.app.style().objectName())
        configure_font()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        project = Project.create(Path(temp.name) / 'project.json')
        self.host = QtWidgets.QWidget()
        self.host.resize(880, 550)
        self.editor = TrainingEditor(project, parent=self.host, embedded=True)
        QtWidgets.QVBoxLayout(self.host).addWidget(self.editor)
        self.addCleanup(self.dispose)
        self.host.show()
        self.host.activateWindow()
        self.assertTrue(self.editor.set_annotation_mode('deep'))
        self.tools = self.editor.guide.tools
        self.theme(False)

    def dispose(self):
        self.editor.close()
        self.host.close()
        self.host.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.host, QtCore.QEvent.Type.DeferredDelete)

    def theme(self, dark):
        background = '#171d26' if dark else '#f3f5f8'
        self.host.setStyleSheet(f'QWidget {{ background: {background}; font-size: 14px; }}'
                                'QToolButton { border: 1px solid gray; padding: 5px 8px; }'
                                'QToolButton:checked { background: teal; }')
        self.app.processEvents()

    @staticmethod
    def sample(button, y=4):
        image = button.grab().toImage()
        return image.pixelColor(image.width() // 2, round(y * image.devicePixelRatio()))

    def test_checked_tools_keep_distinct_colors_and_shapes_on_a_narrow_strip(self):
        for dark in (False, True, False):
            self.theme(dark)
            for tool, channel in (('positive', 1), ('negative', 0), ('box', 2)):
                with self.subTest(dark=dark, tool=tool):
                    button = self.tools[tool]
                    self.assertEqual(button.toolButtonStyle(), QtCore.Qt.ToolButtonStyle.ToolButtonIconOnly)
                    self.assertTrue(button.accessibleName())
                    self.tools['select'].click()
                    idle = self.sample(button)
                    self.assertEqual(idle.lightness() < 128, dark)
                    button.click()
                    self.assertEqual(self.editor.tools.currentData(), tool)
                    active = self.sample(button)
                    self.assertNotEqual(active, idle)
                    rgb = active.getRgb()[:3]
                    self.assertEqual(max(rgb), rgb[channel])
                    for mode in (QtGui.QIcon.Mode.Normal, QtGui.QIcon.Mode.Disabled):
                        glyph = button.icon().pixmap(QtCore.QSize(48, 48), 1., mode, QtGui.QIcon.State.On).toImage()
                        # The horizontal stroke distinguishes both point tools
                        # from the box. Only the plus has a vertical stroke.
                        self.assertEqual(glyph.pixelColor(24, 24).alpha() > 127, tool != 'box')
                        self.assertEqual(glyph.pixelColor(24, 18).alpha() > 127, tool == 'positive')
                    button.defaultAction().setEnabled(False)
                    self.assertNotEqual(self.sample(button), active)
                    button.defaultAction().setEnabled(True)

    def test_hover_and_keyboard_focus_are_visible_without_selecting_a_tool(self):
        for dark in (False, True):
            self.theme(dark)
            button = self.tools['positive']
            self.tools['select'].setFocus()
            button.setAttribute(QtCore.Qt.WidgetAttribute.WA_UnderMouse, False)
            idle = self.sample(button)
            button.setAttribute(QtCore.Qt.WidgetAttribute.WA_UnderMouse, True)
            self.assertNotEqual(self.sample(button), idle)
            button.setAttribute(QtCore.Qt.WidgetAttribute.WA_UnderMouse, False)
            edge = self.sample(button, 1)
            button.setFocus(QtCore.Qt.FocusReason.TabFocusReason)
            self.app.processEvents()
            self.assertTrue(button.hasFocus())
            self.assertNotEqual(self.sample(button, 1), edge)
            self.assertEqual(self.editor.tools.currentData(), 'select')
