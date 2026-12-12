"""Exercise compact object labels, narrow gallery controls and safe shortcuts."""
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language
from src.desktop.object_classifier import ObjectClassifier
from src.desktop.qt import BINDING, QtCore, QtGui, QtWidgets, configure_font

if BINDING == 'PyQt6':
    from PyQt6.QtTest import QTest
else:
    from PySide6.QtTest import QTest


class CompactClassPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        cls.font_family = configure_font()

    def setUp(self):
        self.addCleanup(set_language, get_language())
        self.scroll = QtWidgets.QScrollArea()
        self.addCleanup(self.scroll.close)
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("""
            QWidget { font-family: "APPLICATION_FONT"; font-size: 13px; }
            QPushButton { border: 1px solid #bbb; padding: 6px 11px; }
            QToolButton { border: 1px solid #bbb; padding: 5px 8px; }
            QComboBox { padding: 6px; }
        """.replace('APPLICATION_FONT', self.font_family))
        self.panel = ObjectClassifier()
        self.addCleanup(self.panel.dispose)
        self.scroll.setWidget(self.panel)
        self.panel.set_progress(12, 456)
        self.panel.set_object(dict(Tile_Name='sample_' * 25 + 'tile_0001', Object_ID=10,
                                   Manual_Class='self_crossed_tube'))

    def test_all_six_labels_fit_in_compact_and_narrow_gallery_views(self):
        panel = self.panel
        for language in ('ru', 'he', 'en'):
            set_language(language)
            panel.retranslate()
            self.scroll.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft if language == 'he'
                                           else QtCore.Qt.LayoutDirection.LeftToRight)
            for compact, width in ((True, 315), (False, 285)):
                with self.subTest(language=language, compact=compact):
                    panel.set_compact_mode(compact)
                    self.scroll.resize(width, 345)
                    self.scroll.show()
                    QTest.qWait(30)
                    self.assertEqual(self.scroll.horizontalScrollBar().maximum(), 0)
                    self.assertIn('10', panel.object_label.text())
                    self.assertIn(panel.class_combo.currentText(), panel.object_label.text())
                    self.assertIn('tile_0001', panel.object_label.toolTip())
                    self.assertIn('U', panel.unlabeled_button.text())
                    for button in panel.class_buttons.values():
                        self.assertTrue(QtGui.QRegion(button.rect()).subtracted(button.visibleRegion()).isEmpty(),
                                        (button.text(), button.geometry(), self.scroll.viewport().size()))
                        self.assertLessEqual(button.sizeHint().width(), button.width(), button.text())
                        self.assertLessEqual(button.sizeHint().height(), button.height(), button.text())
                    panel.advanced_toggle.setChecked(True)
                    QTest.qWait(10)
                    self.assertEqual(self.scroll.horizontalScrollBar().maximum(), 0)
                    panel.advanced_toggle.setChecked(False)

    def test_scaled_inspector_keeps_all_class_labels_visible(self):
        panel = self.panel
        panel.set_compact_mode(True)
        panel.retranslate('ru')
        style = self.scroll.styleSheet()
        for scale in (1.5, 2):
            with self.subTest(scale=scale):
                self.scroll.setStyleSheet(style.replace('13px', f'{round(13 * scale)}px'))
                self.scroll.resize(round(315 * scale), round(345 * scale))
                self.scroll.show()
                QTest.qWait(30)
                self.assertEqual(self.scroll.horizontalScrollBar().maximum(), 0)
                for button in panel.class_buttons.values():
                    self.assertTrue(QtGui.QRegion(button.rect()).subtracted(button.visibleRegion()).isEmpty())
                    self.assertLessEqual(button.sizeHint().width(), button.width())
                    self.assertLessEqual(button.sizeHint().height(), button.height())

    def test_manual_assignments_and_prediction_queue_are_independent(self):
        panel = self.panel
        panel.set_compact_mode(True)
        panel.set_object(dict(Tile_Name='sample', Object_ID=10))
        actions, queue = [], []
        panel.apply_class.connect(lambda key, advance: actions.append((key, advance)))
        panel.review_selection_changed.connect(queue.append)
        panel.review_checkbox.click()
        self.assertEqual(queue, [True])
        self.assertEqual(actions, [])
        panel.class_buttons['fiber'].click()
        panel.auto_advance.setChecked(False)
        panel.class_buttons['particle'].click()
        panel.save_next_button.click()
        self.assertEqual(actions, [('fiber', True), ('particle', False), ('particle', True)])
        self.assertEqual(queue, [True])
        panel.set_object(None)
        panel.class_buttons['fiber'].click()
        self.assertFalse(panel.review_checkbox.isEnabled())
        self.assertEqual(panel.object_label.accessibleName(), '')
        self.assertEqual(len(actions), 3)

    def test_hidden_panel_never_receives_numeric_shortcuts(self):
        panel = self.panel
        panel.set_compact_mode(True)
        panel.set_shortcut_scope(self.scroll)
        panel.auto_advance.setChecked(False)
        self.scroll.show()
        self.scroll.activateWindow()
        self.scroll.setFocus()
        QTest.qWait(20)
        events = []
        panel.apply_class.connect(lambda *args: events.append(args))
        self.assertFalse(any(key.autoRepeat() for key, kind in panel._shortcuts if kind == 'class'))
        QTest.keyClick(self.scroll, QtCore.Qt.Key.Key_2)
        panel.hide()
        QTest.keyClick(self.scroll, QtCore.Qt.Key.Key_1)
        panel.show()
        QTest.keyClick(self.scroll, QtCore.Qt.Key.Key_6)
        self.assertEqual(events, [('fiber', False), ('adhered_objects', False)])
