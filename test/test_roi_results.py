"""Offscreen checks of the read-only ROI table and source-sample profile cursor."""
from functools import partial
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.desktop.i18n import get_language, set_language
from src.desktop.mask_measurement_ui import _title
from src.desktop.qt import QtCore, QtGui, QtWidgets
from src.desktop.roi_results import RoiResults


def _row(channel=0, **changes):
    data = dict(roi_id='l', kind='line', name='α <β>', channel=channel, plane=1, creation_channel=0,
                alignment='user_confirmed', intensity_mean=41.234567895, length_px=2., length_um=None)
    data.update(changes)
    return data


def _samples(row, values, distances=None):
    return [dict(row, distance_px=float(i), distance_um=distances[i] if distances else None,
                 x=i+.25, y=4., intensity=float(v), count=1) for i, v in enumerate(values)]


class RoiResultsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.addCleanup(set_language, get_language())
        set_language('en')

    def widget(self):
        view = RoiResults()
        self.addCleanup(view.deleteLater)
        self.addCleanup(view.close)
        view.resize(510, 350)
        view.show()
        self.app.processEvents()
        return view

    def test_localized_read_only_table_and_export(self):
        for language, button in [('en', 'Export CSV…'), ('ru', 'Экспорт CSV…'), ('he', 'ייצוא CSV…')]:
            with self.subTest(language=language):
                set_language(language)
                view = self.widget()
                self.assertFalse(view.export_button.isEnabled())
                view.set_results([_row(kind='rectangle', length_px=None, area_px2=4, area_um2=.5)], [])
                model = view.model
                self.assertLessEqual(view.minimumSizeHint().width(), 510)
                self.assertEqual(view.export_button.text(), button)
                self.assertNotIn('length_px', model.fields)
                self.assertEqual(model.index(0, 0).data(), 'α <β>')
                self.assertFalse(model.index(0, 0).flags() & QtCore.Qt.ItemFlag.ItemIsEditable)
                for field in ('area_px2', 'area_um2', 'intensity_mean'):
                    header = model.headerData(model.fields.index(field), QtCore.Qt.Orientation.Horizontal)
                    self.assertEqual(header, _title(field))
                mean = model.index(0, model.fields.index('intensity_mean'))
                self.assertEqual(mean.data(QtCore.Qt.ItemDataRole.ToolTipRole), '41.234567895')
                events = []
                view.export_requested.connect(partial(events.append, 'export'))
                view.export_button.click()
                self.assertEqual(events, ['export'])

    def test_profiles_follow_selected_region_and_channel_and_refresh(self):
        view = self.widget()
        a, b = _row(), _row(1, kind='polyline')
        rows = [_row(kind='point', roi_id='p', length_px=None), a, b]
        view.set_results(rows, _samples(b, [50, 60, 70]) + _samples(a, [1, 2, 3]))
        self.assertTrue(view.plot.isHidden())
        view.table.selectRow(1)
        self.assertFalse(view.plot.isHidden())
        self.assertFalse(view.plot.physical)
        self.assertEqual(view.plot.values.tolist(), [1, 2, 3])
        view.toggle.click()
        self.assertTrue(view.plot.isHidden())
        view.table.selectRow(2)
        self.assertTrue(view.plot.isHidden())
        view.toggle.click()
        self.assertEqual(view.plot.values.tolist(), [50, 60, 70])
        view.set_results([a], _samples(a, [1, 2, 3]))
        view.set_results([a], _samples(a, [9, 9, 9]))
        self.assertEqual(view.plot.values.tolist(), [9, 9, 9])
        self.assertFalse(view.plot.grab().isNull())
        view.set_results([], [])
        self.assertEqual(view.model.rowCount(), 0)
        self.assertFalse(view.export_button.isEnabled())
        self.assertTrue(view.plot.isHidden())
        self.assertFalse(view.plot.samples)

    def test_initial_profile_visible_on_right_to_left_table(self):
        set_language('he')
        view = self.widget()
        view.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft)
        row = _row()
        view.set_results([row], _samples(row, [0, 16, 32]))
        self.assertEqual(view.table.currentIndex().row(), 0)
        self.assertFalse(view.plot.isHidden())
        self.assertEqual(view.plot.layoutDirection(), QtCore.Qt.LayoutDirection.LeftToRight)

    def test_cursor_uses_physical_distance_and_returns_source_coordinates(self):
        view = self.widget()
        row = _row(kind='polyline', length_um=1.)
        view.set_results([row], _samples(row, [0, 65535, 0], [0., .2, 1.]))
        self.app.processEvents()
        plot = view.plot
        self.assertTrue(plot.physical)
        events = []
        view.sample_hovered.connect(lambda x, y: events.append((x, y)))
        rect = plot.plot_rect()
        # The same fraction in pixels would pick the first sample.
        point = QtCore.QPointF(rect.left()+.18*rect.width(), rect.center().y())
        none = QtCore.Qt.KeyboardModifier.NoModifier
        button = QtCore.Qt.MouseButton.NoButton
        plot.mouseMoveEvent(QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, point, point, button, button, none))
        self.assertEqual(events[-1], (1.25, 4.))
        self.assertEqual(plot.cursor_index, 1)
        self.assertFalse(plot.grab().isNull())
        for key, x in [(QtCore.Qt.Key.Key_Right, 2.25), (QtCore.Qt.Key.Key_Home, .25)]:
            plot.keyPressEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, none))
            self.assertEqual(events[-1], (x, 4.))
        view.toggle.click()
        self.assertEqual(events[-1], (-1., -1.))

    def test_large_profile_preserves_local_extrema_and_all_source_samples(self):
        view = self.widget()
        row = _row(length_px=19999.)
        values = [30000] * 20000
        values[7000:7002] = [65535, 0]
        view.set_results([row], _samples(row, values))
        self.app.processEvents()
        plot = view.plot
        rect = plot.plot_rect()
        curve = plot._line(rect)
        self.assertIs(curve, plot._line(rect))
        self.assertLessEqual(len(curve), 2*rect.width()+4)
        self.assertGreater(curve.boundingRect().height(), .9*rect.height())
        self.assertEqual(plot.values.tolist(), values)


if __name__ == '__main__':
    unittest.main()
