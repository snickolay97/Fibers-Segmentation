"""Bind the measurements tab to the active project, worker and shared tile selection."""
from pathlib import Path

from . import mask_measurements as service
from .i18n import register_translations, tr
from .mask_measurement_ui import MeasurementPanel, choose_fields
from .object_workspace import FEATURES, RESULTS, row_key
from .qt import QtCore, QtWidgets


_TEXT = {
    'Measurements': ('Измерения', 'מדידות'),
    'Measurement report': ('Версия измерений', 'גרסת מדידות'),
    'Measure selected…': ('Измерить выбранные…', 'מדידת העצמים שנבחרו…'),
    'Report {number} · {count} objects': ('Расчёт {number} · объектов {count}', 'דוח {number} · {count} עצמים'),
    'Select an object with a current measurement first.': (
        'Сначала выберите объект с актуальными измерениями.', 'תחילה יש לבחור עצם עם מדידות עדכניות.'),
    'Export visible measurements to a new folder': (
        'Экспорт видимых измерений в новую папку', 'ייצוא המדידות המוצגות לתיקייה חדשה'),
    'Measurements exported to {path}': ('Измерения сохранены в {path}', 'המדידות נשמרו בנתיב {path}'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})


class MeasurementTab(QtWidgets.QWidget):
    """Load immutable reports on demand. Never redirect an old ID to a different mask."""

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.report = None
        self.versions = QtWidgets.QComboBox()
        self.versions.setAccessibleName(tr('Measurement report'))
        self.versions.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.versions.setMinimumContentsLength(20)
        self.panel = MeasurementPanel()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.versions)
        layout.addWidget(self.panel, 1)
        self.versions.currentIndexChanged.connect(self._load)
        self.panel.run_all.connect(self.measure)
        self.panel.export_requested.connect(self._export)
        self.panel.object_requested.connect(self._open)
        self.panel.feret_requested.connect(self._feret)
        self.host.objects_page.features.measure_button.clicked.connect(self._selected)
        page = self.host.analytics
        page.tabs.addTab(self, tr('Measurements'))
        page.tabs.currentChanged.connect(self._tab_changed)
        self._context = None

    def _tab_changed(self, *_):
        page = self.host.analytics
        active = page.tabs.currentWidget() is self
        page.summary.setVisible(not active)
        for index in range(page.actions.count()):
            page.actions.itemAt(index).widget().setVisible(not active)

    def showEvent(self, event):
        super().showEvent(event)
        self.sync()

    def capture(self):
        return self.versions.currentData(), self.panel.filter_state()

    def restore(self, state):
        report_id, filters = state
        self.sync(report_id)
        self.panel.set_filter_state(filters)

    def sync(self, preferred=None):
        dataset = self.host.selected_dataset() or {}
        context = (self.host.project.path, dataset.get('id'))
        wanted = preferred or (self.versions.currentData() if self._context == context else None)
        self._context = context
        versions = dataset.get('mask_measurements')
        with QtCore.QSignalBlocker(self.versions):
            self.versions.clear()
            if isinstance(versions, list):
                for i, item in reversed(list(enumerate(versions, 1))):
                    if isinstance(item, dict) and isinstance(item.get('id'), str):
                        self.versions.addItem(tr('Report {number} · {count} objects',
                                                 number=i, count=item.get('count', '?')), item['id'])
            if self.versions.count():
                self.versions.setCurrentIndex(max(0, self.versions.findData(wanted)))
        self.versions.setVisible(self.versions.count() > 1)
        if self.isVisible() or preferred:
            self._load()
        elif not self.report or self.report['id'] != self.versions.currentData():
            self.report = None
            self.panel.set_report(None)

    def _load(self, *_):
        dataset = self.host.selected_dataset()
        report_id = self.versions.currentData()
        filters = self.panel.filter_state() if self.report and report_id == self.report['id'] else None
        self.report = None
        try:
            if dataset and report_id:
                self.report = service.read_report(self.host.project, dataset, report_id)
            self.panel.set_report(self.report, stale=bool(self.report and not self._current()))
            if filters is not None:
                self.panel.set_filter_state(filters)
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.report = None
            self.panel.set_report(None)
            self.panel.method.setText(str(error))
        self.set_busy(self.host._busy)

    def _current(self):
        dataset = self.host.selected_dataset()
        return bool(dataset and self.host.results_table.source_path and self.report and
                    self.report['id'] == self.versions.currentData()
                    and service.current(self.host.project, dataset, self.report))

    def set_busy(self, busy):
        self.versions.setEnabled(not busy)
        self.panel.set_busy(busy)
        self.panel.run_button.setEnabled(not busy and bool(self.host.results_table.source_path)
                                         and bool(self.host.results_table.rows))

    def _selected(self):
        workspace = self.host.objects_page
        key = row_key(workspace.current_row())
        if not key:
            self.host._error(tr('Select an object with a current measurement first.'))
            return
        tile, ident = key
        self.measure([[tile, i] for i in workspace.queue or [ident]])

    def measure(self, keys=None):
        dataset = self.host.selected_dataset()
        if self.host._busy or not dataset or not self.host.results_table.source_path:
            return
        signature = dataset.get('measurement_signature')
        count = len(keys) if keys else len(self.host.results_table.rows)
        fields = choose_fields(self.host, count=count, initial=(self.report or {}).get('fields'))
        if fields:
            self.host.start_job('measure_masks', dataset_id=dataset['id'], expected_signature=signature,
                                object_keys=keys, fields=list(fields))

    def _open(self, tile, ident):
        if self.host._busy:
            return
        if not self._current():
            self._load()
            return
        self.host._open_objects(FEATURES)
        self.host.objects_page.show_key(tile, ident)

    def _feret(self, row):
        from .mask_measurement_feret import FeretPreview
        from .mask_measurement_inputs import feret_preview_mask

        if self.host._busy:
            return
        if not self._current():
            self._load()
            return
        try:
            mask = feret_preview_mask(self.host.project, self.host.selected_dataset(), row)
            dialog = FeretPreview(self, mask, row)
        except (ValueError, KeyError, TypeError, OverflowError):
            self.host._error(tr(service._BAD_REPORT))
            return
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _export(self):
        if self.host._busy:
            return
        if not self._current():
            self._load()
            return
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self.host, tr('Export visible measurements to a new folder'), str(Path(self.host.project.workspace)))
        if folder:
            self.host.start_job('export_mask_measurements', dataset_id=self.report['dataset_id'],
                                report_id=self.report['id'], destination=folder,
                                object_keys=[list(row_key(row)) for row in self.panel.visible_rows()],
                                filters=self.panel.filter_state())

    def finished(self, summary):
        if 'report_id' in summary:
            # Only the secondary index and history changed. Keep the existing
            # canvas, selection, manual label cache and unsaved settings draft.
            host = self.host
            saved = host.Project.load(host.project.path, recover_labels=False)
            dataset = host.project.get_dataset(summary['dataset_id'])
            dataset['mask_measurements'] = saved.get_dataset(dataset['id'])['mask_measurements']
            host.project.history = saved.history
            if host.selected_dataset() is dataset:
                self.sync(summary['report_id'])
                host.analytics.tabs.setCurrentWidget(self)
                host.sidebar.setCurrentRow(RESULTS)
        else:
            message = tr('Measurements exported to {path}', path=summary['path'])
            self.host._log(message)
            self.host.statusBar().showMessage(message, 12000)
