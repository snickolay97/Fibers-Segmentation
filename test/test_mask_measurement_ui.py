"""Offscreen checks of the mask report viewer on synthetic row data."""
import copy
import json
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language
from src.desktop.mask_measurement_inputs import _MASK, _SOURCE
from src.desktop.mask_measurement_ui import MeasurementPanel, _FieldDialog, choose_fields
from src.desktop.qt import QtCore, QtWidgets
from src.mask_metrics import METRIC_FIELDS


class MaskMeasurementUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')
        self.report = dict(
            fields=list(METRIC_FIELDS), method_version='1.0', created_at='2030-01-01',
            rows=[
                dict(Tile_Name='Alpha', Object_ID=6, status='ok', reason='', area_px2=15,
                     circularity=0.5, touches_source_edge=False, intensity_min=0, intensity_mean=4.123456789),
                dict(Tile_Name='Beta', Object_ID=6, status='geometry_only', reason=_SOURCE, area_px2=20,
                     circularity=0.8, touches_source_edge=True, intensity_mean=None),
                dict(Tile_Name='Alpha', Object_ID=23, status='rejected', reason=_MASK),
            ])

    def panel(self, language='en'):
        set_language(language)
        panel = MeasurementPanel()
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.close)
        panel.set_report(self.report)
        return panel

    def test_selection_dialog_preserves_metric_keys_and_disallows_empty_acceptance(self):
        for language in ('en', 'ru', 'he'):
            with self.subTest(language=language):
                set_language(language)
                dialog = _FieldDialog(None, 3, None)
                self.addCleanup(dialog.deleteLater)
                self.assertEqual(dialog.fields(), METRIC_FIELDS)
                dialog._select(False)
                self.assertFalse(dialog.measure.isEnabled())
                dialog.boxes['feret_max_um'].click()
                dialog.boxes['area_px2'].click()
                self.assertTrue(dialog.measure.isEnabled())
                self.assertEqual(dialog.fields(), ('area_px2', 'feret_max_um'))
                dialog._select(True)
                self.assertEqual(dialog.fields(), METRIC_FIELDS)
                dialog.close()
        QtCore.QTimer.singleShot(0, lambda: self.app.activeModalWidget().accept())
        self.assertEqual(choose_fields(None, count=3, initial=['area_px2']), ('area_px2',))
        QtCore.QTimer.singleShot(0, lambda: self.app.activeModalWidget().reject())
        self.assertIsNone(choose_fields(None, count=3))

    def test_search_and_limits_preserve_visible_rows_values_and_source_report(self):
        original = copy.deepcopy(self.report)
        panel = self.panel()
        panel.search.setText('bEtA')
        self.assertEqual(panel.visible_rows(), self.report['rows'][1:2])
        panel.search.setText('23')
        self.assertEqual(panel.visible_rows(), self.report['rows'][2:])
        panel.search.setText('original pixels')
        self.assertEqual(panel.visible_rows(), self.report['rows'][1:2])
        hebrew = self.panel('he')
        hebrew.set_filter_state(panel.filter_state())
        self.assertEqual(hebrew.visible_rows(), panel.visible_rows())
        set_language('en')
        panel.search.clear()
        panel.limits['circularity_min'].setText('0,5')
        panel.limits['circularity_max'].setText('0.8')
        panel.limits['area_min'].setText('15')
        panel.limits['area_max'].setText('20')
        self.assertEqual(panel.visible_rows(), self.report['rows'][:2])
        panel.edge.setCurrentIndex(panel.edge.findData(False))
        self.assertEqual(panel.visible_rows(), self.report['rows'][:1])
        state = json.loads(json.dumps(panel.filter_state(), allow_nan=False))
        other = self.panel('ru')
        other.set_filter_state(state)
        self.assertEqual(other.filter_state(), state)
        self.assertEqual(other.visible_rows(), panel.visible_rows())
        other.reset.click()
        self.assertEqual(other.visible_rows(), self.report['rows'])
        other.status.setCurrentIndex(other.status.findData('rejected'))
        self.assertEqual(other.visible_rows(), self.report['rows'][2:])
        self.assertEqual(self.report, original)

    def test_invalid_or_empty_filter_result_never_enables_export(self):
        panel = self.panel()
        for draft in (dict(area_min=50, area_max=20), dict(area_min='1.2'), dict(area_max=-1),
                      dict(circularity_min='NaN'), dict(circularity_max=1.2), dict(circularity_min='-0.1'),
                      dict(circularity_min=0.81), dict(search='unknown')):
            with self.subTest(draft=draft):
                panel.set_filter_state(draft)
                self.assertFalse(panel.visible_rows())
                self.assertFalse(panel.export_button.isEnabled())
                json.dumps(panel.filter_state(), allow_nan=False)
        panel.reset.click()
        self.assertTrue(panel.export_button.isEnabled())

    def test_open_uses_filtered_tile_and_id_and_stale_data_cannot_trigger_actions(self):
        panel = self.panel()
        opened, exports, runs = [], [], []
        panel.object_requested.connect(lambda tile, ident: opened.append((tile, ident)))
        panel.export_requested.connect(lambda: exports.append(panel.visible_rows()))
        panel.run_all.connect(lambda: runs.append(True))
        panel.set_filter_state(dict(touches_source_edge=True))
        panel.table.selectRow(0)
        panel.table.doubleClicked.emit(panel.table.model().index(0, 1))
        self.assertEqual(opened, [('Beta', 6)])
        panel.export_button.click()
        self.assertEqual(exports, [self.report['rows'][1:2]])
        panel.set_busy(True)
        panel.run_button.click()
        panel.open_button.click()
        panel.export_button.click()
        self.assertFalse(runs)
        panel.set_busy(False)
        panel.set_report(self.report, stale=True)
        panel.table.selectRow(0)
        panel.table.doubleClicked.emit(panel.table.model().index(0, 1))
        self.assertFalse(panel.open_button.isEnabled())
        self.assertFalse(panel.export_button.isEnabled())
        panel.run_button.setEnabled(False)
        panel.set_filter_state(dict(search='Alpha'))
        self.assertFalse(panel.run_button.isEnabled())
        panel.run_button.setEnabled(True)
        self.assertEqual(len(opened), 1)
        self.assertEqual(len(exports), 1)
        panel.run_button.click()
        self.assertTrue(runs)
        panel.set_report(None)
        self.assertEqual(panel.visible_rows(), [])
        self.assertFalse(panel.open_button.isEnabled())
        self.assertFalse(panel.export_button.isEnabled())

    def test_translated_headers_and_reasons_preserve_nulls_zeros_and_full_precision(self):
        for language, action, reason in [('en', 'Measure all…', 'Original pixels'),
                                         ('ru', 'Измерить все…', 'Исходные пиксели'),
                                         ('he', 'מדידת הכול…', 'פיקסלי המקור')]:
            with self.subTest(language=language):
                panel = self.panel(language)
                model = panel.table.model()
                self.assertEqual(panel.run_button.text(), action)
                self.assertIn(reason, model.index(1, model.keys.index('reason')).data())
                self.assertEqual(model.index(0, model.keys.index('intensity_min')).data(), '0')
                mean = model.keys.index('intensity_mean')
                self.assertEqual(model.index(1, mean).data(), '—')
                self.assertEqual(model.index(0, mean).data(QtCore.Qt.ItemDataRole.ToolTipRole), '4.123456789')
                for i in range(model.columnCount()):
                    title = model.headerData(i, QtCore.Qt.Orientation.Horizontal)
                    self.assertTrue(title)
                    if language != 'en':
                        self.assertTrue(any(ord(c) > 1000 for c in title), title)

    def test_large_report_uses_a_lazy_table_and_filters_even_if_fields_are_hidden(self):
        self.report['fields'] = ['intensity_min']
        self.report['rows'] = [dict(self.report['rows'][0], Object_ID=i+1, area_px2=i+1) for i in range(25000)]
        panel = self.panel()
        self.assertNotIsInstance(panel.table, QtWidgets.QTableWidget)
        model = panel.table.model()
        self.assertEqual(model.rowCount(), 25000)
        self.assertNotIn('area_px2', model.keys)
        self.assertTrue(panel.table.isColumnHidden(model.keys.index('reason')))
        panel.set_filter_state(dict(area_min=25000))
        self.assertEqual(model.rowCount(), 1)
        self.assertIs(panel.visible_rows()[0], self.report['rows'][-1])
