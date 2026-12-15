"""Render real editor buttons with isolated settings and no SAM worker."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.app_settings import PipelineSettings
from src.block2_slicer import SmartSlicer
from src.desktop.button_colors import DARK, LIGHT, NEUTRAL_DARK, NEUTRAL_LIGHT
from src.desktop.i18n import get_language, set_language
from src.desktop.main_window import MainWindow
from src.desktop.project import Project
from src.desktop.qt import BINDING, QtCore, QtWidgets
from src.desktop.widgets import image_pool

if BINDING == 'PyQt6':
    from PyQt6.QtTest import QTest
else:
    from PySide6.QtTest import QTest


def luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in channels)
    return .2126 * r + .7152 * g + .0722 * b


class ButtonColorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_rest_hover_checked_and_primary_contrast(self):
        for dark, palette, neutral in ((False, LIGHT, NEUTRAL_LIGHT), (True, DARK, NEUTRAL_DARK)):
            for role, colors in dict(palette, neutral=neutral).items():
                text, base, _, hover, active, pressed = colors
                selected = '#101e2b' if dark else '#ffffff'
                for fg, bg in ((text, base), (text, hover), (selected, active), (selected, pressed)):
                    with self.subTest(dark=dark, role=role, foreground=fg, background=bg):
                        low, high = sorted((luminance(fg), luminance(bg)))
                        self.assertGreaterEqual((high + .05) / (low + .05), 4.5)

    def open_editor(self):
        self.addCleanup(set_language, get_language())
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        project = Project.create(root / 'project.json')
        settings = PipelineSettings(target_size=128, overview_size=200)
        project.settings = settings.to_dict()
        pixels = np.zeros((96, 106), np.uint8)
        pixels[10:40, 10:40] = 180
        base = root / 'tiles'
        SmartSlicer(settings=settings).slice(pixels, pixels, pixels > 0, 'Sample', base)
        project.datasets.append(dict(id='one', name='Sample', path=str(base), labels_dir=None,
                                     reviewed=True, results_current=False, settings=project.settings))
        project.active_dataset_id = 'one'
        project.save()
        prefs = QtCore.QSettings(str(root / 'prefs.ini'), QtCore.QSettings.Format.IniFormat)
        prefs.setValue('appearance/scale', '100')
        window = MainWindow(project, language='ru', preferences=prefs)
        self.addCleanup(self.close_window, window)
        window.resize(1280, 820)
        window.show()
        window.sidebar.setCurrentRow(3)
        masks = window.objects_page.masks
        deadline = time.monotonic() + 10
        while masks.editor is None or masks.editor.session is None:
            self.assertLess(time.monotonic(), deadline, masks.note.text())
            QTest.qWait(20)
        return window, masks, masks.editor

    def close_window(self, window):
        with patch('src.desktop.editor_sessions.ask', return_value=QtWidgets.QMessageBox.StandardButton.Discard):
            window.close()
        image_pool().waitForDone(5000)
        window.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(window, QtCore.QEvent.Type.DeferredDelete)

    def set_colors(self, window, enabled):
        def change():
            dialog = self.app.activeModalWidget()
            dialog.tabs.setCurrentWidget(dialog.appearance)
            dialog.button_colors.setChecked(enabled)
            dialog.ok.click()

        QtCore.QTimer.singleShot(0, change)
        window.open_settings()
        self.app.processEvents()
        self.assertEqual(window.property('buttonColors'), enabled)

    @staticmethod
    def fill(button):
        button.setAttribute(QtCore.Qt.WidgetAttribute.WA_UnderMouse, False)
        image = button.grab().toImage()
        return image.pixelColor(image.width() // 2, round(4 * image.devicePixelRatio())).name()

    def test_color_toggle_keeps_live_prompts_and_selection_in_both_windows(self):
        window, masks, editor = self.open_editor()
        self.assertEqual(self.fill(editor.draw_button), LIGHT['draw'][4])
        self.assertEqual(self.fill(editor.new_button), LIGHT['add'][1])
        masks.buttons['deep'].click()
        self.app.processEvents()
        editor.auto_preview.setChecked(False)
        tools = editor.guide.tools
        tools['positive'].click()
        view = editor.viewer.view
        pos = view.mapFromScene(QtCore.QPointF(20.5, 20.5))
        QTest.mouseClick(view.viewport(), QtCore.Qt.MouseButton.LeftButton, pos=pos)
        self.assertEqual(len(editor.points), 1)
        points = list(editor.points)
        session = editor.session
        for dark, palette, neutral in ((False, LIGHT, NEUTRAL_LIGHT), (True, DARK, NEUTRAL_DARK)):
            if dark:
                window.toggle_theme()
                self.app.processEvents()
            for key, role in (('paint', 'draw'), ('erase', 'clear'), ('positive', 'add'),
                              ('negative', 'remove'), ('box', 'save')):
                self.assertEqual(self.fill(tools[key]), palette[role][4 if key == 'positive' else 1])
            self.assertEqual(self.fill(editor.clear_prompts_button), palette['clear'][1])
            self.assertEqual(self.fill(editor.save_button), palette['save'][1])
            self.set_colors(window, False)
            for key, button in tools.items():
                self.assertEqual(self.fill(button), neutral[4 if key == 'positive' else 1])
                self.assertFalse(button.icon().isNull())
                self.assertTrue(button.accessibleName())
            self.assertEqual(self.fill(editor.clear_prompts_button), self.fill(editor.save_button))
            self.assertEqual(self.fill(window.save_button), self.fill(editor.save_button))
            masks.detach.click()
            self.app.processEvents()
            self.assertIs(editor.window(), masks.dialog)
            self.assertEqual(self.fill(tools['negative']), neutral[1])
            masks.dialog.close()
            self.app.processEvents()
            self.set_colors(window, True)
            self.assertEqual(self.fill(tools['positive']), palette['add'][4])
            self.assertIs(masks.editor.session, session)
            self.assertEqual(editor.tools.currentData(), 'positive')
            self.assertEqual(editor.points, points)
