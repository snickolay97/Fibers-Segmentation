"""Modeless local training controls for the current annotation project."""
import json
from pathlib import Path
import sys

from src.default_settings import SEGMENTATION_TRAINING_DEFAULTS as DEFAULTS
# Register training and deployment controls.
from . import segmentation_runs as runs, segmentation_ui_text as segmentation_ui_text
from .help import image_help_button, install_image_help
from .i18n import get_language, register_translations, tr
from .image_controls import tool_icon
from .qt import QtCore, QtWidgets
from .sam_backend import SAM_PROFILES
from .segmentation_messages import operator_error
from .storage_names import filesystem_path
from .training_controls import _ActionButton, action_help


TOPIC = 'segmentation_feedback_training'
_TEXT = [
    ('Current project', 'Текущий проект', 'הפרויקט הנוכחי'),
    ('Training and validation', 'Обучение и валидация', 'אימון ואימות'),
    ('Comparison report', 'Отчёт сравнения', 'דוח השוואה'),
    ('Metric', 'Метрика', 'מדד'), ('Baseline', 'Исходная модель', 'מודל ייחוס'),
    ('Candidate', 'Кандидат', 'מועמד'), ('Difference', 'Разница', 'הפרש'),
    ('Details', 'Подробности', 'פרטים'),
    ('Groups and samples', 'Группы и примеры', 'קבוצות ודוגמאות'),
    ('Final test', 'Итоговый тест', 'מבחן סופי'),
    ('Paired samples {samples} · groups {groups} · boundary tolerance {pixels} native px',
     'Парных примеров {samples} · групп {groups} · допуск границы {pixels} исходных пикс.',
     'דוגמאות מזווגות {samples} · קבוצות {groups} · סבילות הגבול {pixels} פיקסלים מקוריים'),
    ('Insufficient supervision', 'Недостаточно проверенных данных', 'אין די נתונים מאומתים'),
    ('Within-source demonstration', 'Демонстрация внутри источника', 'הדגמה בתוך מקור'),
    ('Independent source groups', 'Независимые группы источников', 'קבוצות מקורות בלתי תלויות'),
    ('Independent validation only', 'Независимая валидация без итогового теста', 'אימות עצמאי בלבד'),
    ('Train {train} · validation {val} · test {test}', 'Обучение {train} · валидация {val} · тест {test}',
     'אימון {train} · אימות {val} · מבחן {test}'),
    ('Unique objects {objects} · complete regions {complete} · partial regions {partial}',
     'Уникальных объектов {objects} · полных областей {complete} · частичных {partial}',
     'עצמים ייחודיים {objects} · אזורים מלאים {complete} · אזורים חלקיים {partial}'),
    ('Region pixels: known {known} · unknown {unknown}', 'Пиксели областей: проверены {known} · неизвестны {unknown}',
     'פיקסלים באזורים: ידועים {known} · לא ידועים {unknown}'),
    ('Sample pixels: positive {positive} · negative {negative}',
     'Пиксели обучающих примеров: положительные {positive} · отрицательные {negative}',
     'פיקסלים בדוגמאות: חיוביים {positive} · שליליים {negative}'),
    ('Complete the current SAM request or cancel it in the editor first.',
     'Дождитесь ответа SAM или отмените запрос в редакторе.', 'יש להמתין לתשובת SAM או לבטל את הבקשה בעורך.'),
    ('Run {run} · {state}', '{run} · {state}', '{run} · {state}'),
    ('Epoch {epoch}/{epochs} · {phase} {step}/{total} · loss {loss}',
     'Эпоха {epoch}/{epochs} · {phase} {step}/{total} · ошибка {loss}',
     'מחזור {epoch}/{epochs} · {phase} {step}/{total} · הפסד {loss}'),
    ('Prepared', 'Подготовлен', 'מוכן'), ('Starting', 'Запускается', 'מתחיל'),
    ('Running', 'Выполняется', 'פועל'), ('Completed', 'Завершён', 'הושלם'),
    ('Cancelled', 'Отменён', 'בוטל'), ('Failed', 'Ошибка', 'נכשל'),
    ('Interrupted', 'Прерван', 'הופסק'), ('Training', 'Обучение', 'אימון'),
    ('Validation', 'Валидация', 'אימות'),
    ('Cancellation requested.', 'Запрошена отмена.', 'נשלחה בקשת ביטול.'),
    ('Comparison saved.', 'Отчёт сравнения сохранён.', 'דוח ההשוואה נשמר.'),
    ('The validation comparison qualifies for expert review before activation.',
     'По результатам валидации кандидат допущен к экспертной проверке перед активацией.',
     'לפי תוצאות האימות המועמד כשיר לבדיקה מקצועית לפני הפעלה.'),
    ('This comparison does not qualify the candidate for standard activation.',
     'Это сравнение не даёт основания для обычной активации кандидата.',
     'השוואה זו אינה מכשירה את המועמד להפעלה רגילה.'),
    ('Working model updated.', 'Рабочая модель обновлена.', 'המודל הפעיל עודכן.'),
    ('The selected command returned no result.', 'Команда не вернула результат.', 'הפקודה לא החזירה תוצאה.'),
    ('No saved training snapshot', 'Нет сохранённых снимков данных', 'אין תמונת מצב שמורה'),
    ('No candidate runs', 'Пока нет запусков', 'אין ריצות מועמד'),
    ('Synthetic data for a new snapshot (training only)',
     'Синтетика для нового снимка (только обучение)', 'נתונים סינתטיים לתמונת מצב חדשה (לאימון בלבד)'),
    ('No synthetic data', 'Без синтетики', 'ללא נתונים סינתטיים'),
    ('All eligible tiles', 'Все подходящие тайлы', 'כל האריחים המתאימים'),
    ('Up to {percent}% of train', 'До {percent}% обучающих примеров', 'עד {percent}% מדוגמאות האימון'),
    ('Maximum synthetic share', 'Предельная доля синтетики', 'שיעור מרבי של נתונים סינתטיים'),
    ('Outside train or unverified source', 'Источник вне обучения или не подтверждён', 'מקור מחוץ לאימון או לא מאומת'),
    ('No separate signal', 'Нет отдельного сигнала', 'אין אות נפרד'),
    ('Too large for SAM', 'Превышен размер для SAM', 'גדול מדי עבור SAM'),
    ('No clear prompts', 'Нет однозначных подсказок', 'אין הנחיות חד־משמעיות'),
    ('Synthetic share limit', 'Предел доли синтетики', 'מגבלת שיעור הנתונים הסינתטיים'),
    ('{batch} · synthetic training samples {samples} · tiles {tiles} · skipped tiles {skipped} · skipped layers {layers}',
     '{batch} · синтетических обучающих примеров {samples} · тайлов {tiles} · пропущено тайлов {skipped} · пропущено слоёв {layers}',
     '{batch} · דוגמאות אימון סינתטיות {samples} · אריחים {tiles} · אריחים שדולגו {skipped} · שכבות שדולגו {layers}'),
]
register_translations({en: ru for en,ru,he in _TEXT}, hebrew={en: he for en,ru,he in _TEXT})
_MODES = dict(insufficient='Insufficient supervision', within_source_demo='Within-source demonstration',
              source_holdout='Independent source groups', source_validation_only='Independent validation only')
_STATES = {s.lower(): s for s in ('Prepared', 'Starting', 'Running', 'Completed', 'Cancelled', 'Failed', 'Interrupted')}
_SKIPS = dict(source_not_train='Outside train or unverified source', no_exclusive_signal='No separate signal',
              sam_size='Too large for SAM', no_unambiguous_prompts='No clear prompts', share_limit='Synthetic share limit')


def _versions(directory, prefix):
    return sorted((p for p in directory.glob(prefix + '_*')
                   if p.is_dir() and p.name[len(prefix)+1:].isdecimal()),
                  key=lambda p:int(p.name[len(prefix)+1:]), reverse=True)


def _choices(combo, paths, selected=None):
    keep = str(selected) if selected else combo.currentData()
    with QtCore.QSignalBlocker(combo):
        combo.clear()
        for folder in paths:
            combo.addItem(folder.name, str(folder))
        index = combo.findData(keep) if keep else -1
        combo.setCurrentIndex(index if index >= 0 else (0 if paths else -1))


class _GenerationPicker(QtWidgets.QComboBox):
    """A new generation may finish while this modeless training panel stays open."""
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel

    def showPopup(self):
        self.panel._refresh_synthetic()
        super().showPopup()


class SegmentationPanel(QtWidgets.QDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.workspace = Path(editor.project.workspace).resolve()
        self.catalog = runs.model_root(self.workspace)
        self.process = None
        self.deployment_pending = False
        self.command = ''
        self.snapshot_mode = None
        self.can_test = self.can_rollback = False
        self.active_run = self.parent_profile = None
        self.first_scan = True
        self.setWindowTitle(tr('Segmentation training'))
        self.setWindowFlag(QtCore.Qt.WindowType.WindowMaximizeButtonHint, True)
        ui_scale = max(1.0, getattr(editor, '_interface_scale', 1.0))
        size = QtCore.QSize(round(790*ui_scale), round(810*ui_scale))
        if self.screen() is not None:
            size = size.boundedTo(self.screen().availableGeometry().size() - QtCore.QSize(32,64))
        self.resize(size)
        outer = QtWidgets.QVBoxLayout(self)
        header = QtWidgets.QHBoxLayout()
        project = QtWidgets.QLabel(tr('Current project') + ' · ' + editor.project.name)
        project.setToolTip(str(self.workspace))
        header.addWidget(project, 1)
        header.addWidget(image_help_button(self, TOPIC, get_language()))
        outer.addLayout(header)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        content = QtWidgets.QWidget()
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        body = QtWidgets.QVBoxLayout(content)

        def group(title):
            box = QtWidgets.QGroupBox(tr(title))
            body.addWidget(box)
            return QtWidgets.QVBoxLayout(box)

        data = group('Training snapshot')
        self.snapshots = QtWidgets.QComboBox()
        self.snapshots.setPlaceholderText(tr('No saved training snapshot'))
        data.addWidget(self.snapshots)
        self.demo = QtWidgets.QCheckBox(tr('Allow within-source demonstration'))
        data.addWidget(self.demo)
        self.synthetic = _GenerationPicker(self)
        self.synthetic_share = QtWidgets.QComboBox()
        self.synthetic_share.addItem(tr('All eligible tiles'), None)
        for percent in (20,50):
            self.synthetic_share.addItem(tr('Up to {percent}% of train', percent=percent), percent)
        self.synthetic_share.setAccessibleName(tr('Maximum synthetic share'))
        self.synthetic_share.setToolTip(tr('Maximum synthetic share'))
        batch_label = self._label(data)
        batch_label.setText(tr('Synthetic data for a new snapshot (training only)'))
        batch_label.setBuddy(self.synthetic)
        self._row(data, self.synthetic, self.synthetic_share)
        self.readiness = self._button('Check readiness', 'pick', lambda:self._data('readiness'))
        self.groups = self._button('Experiment groups…', 'merge', self._groups)
        action_help(self.groups, TOPIC, 'Assign sources from one experiment to the same group before splitting.')
        self.snapshot = self._button('Create snapshot', 'new', lambda:self._data('snapshot'))
        self.snapshot.setProperty('buttonRole', 'add')
        self._row(data, self.groups, self.readiness, self.snapshot)
        self.counts = self._label(data)
        self.snapshot_info = self._label(data)

        training = group('Training and validation')
        form = QtWidgets.QFormLayout()
        training.addLayout(form)
        self.profile = QtWidgets.QComboBox()
        for profile in runs.SAM1:
            self.profile.addItem(SAM_PROFILES[profile]['label'], profile)
        form.addRow(tr('Base checkpoint'), self.profile)
        self.device = QtWidgets.QComboBox()
        self.device.addItems(['cpu', 'cuda'])
        self.device.setCurrentText(DEFAULTS['device'])
        self.epochs = QtWidgets.QSpinBox()
        self.epochs.setRange(1, 100000)
        self.epochs.setValue(DEFAULTS['epochs'])
        form.addRow(tr('Training device'), self.device)
        form.addRow(tr('Epochs'), self.epochs)
        self.runs = QtWidgets.QComboBox()
        self.runs.setPlaceholderText(tr('No candidate runs'))
        form.addRow(tr('Candidate run'), self.runs)
        self.replay = QtWidgets.QCheckBox(tr('Continue selected candidate with replay'))
        training.addWidget(self.replay)
        self.start = self._button('Start batch', 'run', self._start)
        self.resume = self._button('Resume run', 'redo', self._resume)
        self.cancel = self._button('Cancel training', 'close', lambda:self._run_command('cancel'))
        self._row(training, self.start, self.resume, self.cancel)
        self.run_state = self._label(training)
        self.progress = QtWidgets.QProgressBar()
        training.addWidget(self.progress)

        compare = group('Comparison report')
        self.reference = QtWidgets.QComboBox()
        self.reference.addItem(tr('Fixed pretrained base'), '')
        for profile in (*runs.SAM1, 'sam2.1_hiera_small'):
            self.reference.addItem(SAM_PROFILES[profile]['label'], profile)
        self._reference_profiles = self.reference.count()
        form = QtWidgets.QFormLayout()
        compare.addLayout(form)
        form.addRow(tr('Comparison baseline'), self.reference)
        self.validation = self._button('Validation comparison', 'run', lambda:self._compare('validation'))
        self.final_test = self._button('Open final test once', 'open', lambda:self._compare('test'))
        self._row(compare, self.validation, self.final_test)
        self.reports = QtWidgets.QComboBox()
        self.open_report = self._button('Open report', 'open', self._view_report)
        self._row(compare, self.reports, self.open_report)
        self.reviewed = QtWidgets.QCheckBox(tr('I checked the comparison and difficult objects.'))
        self.experimental = QtWidgets.QCheckBox(tr('Experimental activation'))
        compare.addWidget(self.reviewed)
        compare.addWidget(self.experimental)
        self.activate = self._button('Activate reviewed candidate', 'apply', self._activate)
        self.activate.setProperty('buttonRole', 'add')
        self.rollback = self._button('Roll back deployment', 'back', self._rollback)
        self._row(compare, self.activate, self.rollback)
        self.active = self._label(compare)
        body.addStretch()
        self.message = self._label(outer)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(750)
        self.timer.timeout.connect(self._poll)
        self.deployment_timer = QtCore.QTimer(self)
        self.deployment_timer.setInterval(250)
        self.deployment_timer.timeout.connect(self._finish_deployment)
        self.snapshots.currentIndexChanged.connect(self._snapshot_changed)
        self.runs.currentIndexChanged.connect(self._run_changed)
        self.demo.toggled.connect(self._poll)
        self.synthetic.currentIndexChanged.connect(self._synthetic_changed)
        self.synthetic_share.currentIndexChanged.connect(self.counts.clear)
        self.reviewed.toggled.connect(self._poll)
        self.replay.toggled.connect(self._poll)
        self._shortcut = install_image_help(self, TOPIC, get_language())

    def _button(self, text, icon, callback):
        button = _ActionButton(tr(text))
        button.setAutoDefault(False)
        button.setAccessibleName(tr(text))
        button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        button.setProperty('buttonIcon', icon)
        button.setIcon(tool_icon(button, icon))
        action_help(button, TOPIC, text)
        button.clicked.connect(callback)
        return button

    @staticmethod
    def _row(layout, *widgets):
        row = QtWidgets.QHBoxLayout()
        for widget in widgets:
            row.addWidget(widget)
        layout.addLayout(row)

    @staticmethod
    def _label(layout):
        label = QtWidgets.QLabel()
        label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(label)
        return label

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_synthetic()
        self.timer.start()
        if self.first_scan:
            self.first_scan = False
            if not self.snapshots.count() and self.process is None:
                self._data('readiness')

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def refresh(self, *, snapshot=None, run=None):
        self._refresh_synthetic()
        old_run = self.runs.currentData()
        _choices(self.snapshots, _versions(self.catalog/'Snapshots', 'Snapshot'), snapshot)
        _choices(self.runs, _versions(self.catalog/'Runs', 'Run'), run)
        self._snapshot_changed()
        self._run_changed(clear_review=old_run != self.runs.currentData())
        try:
            choices = runs.selections(self.workspace)
            last = runs.read_json(choices[-1]) if choices else {}
            selection = last.get('selected') or {}
            self.can_rollback = bool(last.get('previous'))
            self.active_run = selection.get('run')
            active = tr('Working model settings')
            if selection.get('kind') == 'candidate':
                active = tr('Active: {run} · snapshot {snapshot}', run=selection['run'],
                            snapshot=selection['snapshot_sha256'][:12])
            self.active.setText(active)
        except (OSError, ValueError, KeyError) as error:
            self.message.setText(operator_error(error))
        self._poll()

    def _refresh_synthetic(self):
        previous = self.synthetic.currentData()
        with QtCore.QSignalBlocker(self.synthetic):
            self.synthetic.clear()
            self.synthetic.addItem(tr('No synthetic data'), None)
            for path in _versions(filesystem_path(self.workspace)/'synthetic', 'Generation'):
                if (path/'manifest.json').is_file():
                    self.synthetic.addItem(path.name, path.name)
            if previous:
                self.synthetic.setCurrentIndex(max(0,self.synthetic.findData(previous)))
        if previous != self.synthetic.currentData():
            self.counts.clear()
        self._poll()

    def _synthetic_changed(self, *_):
        self.counts.clear()
        self._poll()

    def _count_text(self, result):
        counts = result.get('counts', {})
        lines = [
            tr('Samples: {samples} · sources: {sources} · groups: {groups}', samples=counts.get('eligible_samples',0),
               sources=counts.get('sources',0), groups=counts.get('groups',0)),
            tr('Recorded experiments: {count} · sources with unknown experiment: {unknown}',
               count=counts.get('experiments',0), unknown=counts.get('unknown_experiment_sources',0)),
            tr('Train {train} · validation {val} · test {test}', train=counts.get('split_train',0),
               val=counts.get('split_validation',0), test=counts.get('split_test',0)) + ' · ' +
               tr(_MODES.get(result.get('split_mode'), 'Insufficient supervision')),
            tr('Unique objects {objects} · complete regions {complete} · partial regions {partial}',
               objects=counts.get('distinct_objects',0),complete=counts.get('complete_regions',0),
               partial=counts.get('partial_regions',0)),
            tr('Region pixels: known {known} · unknown {unknown}', known=counts.get('known_pixels',0),
               unknown=counts.get('unknown_pixels',0)),
            tr('Sample pixels: positive {positive} · negative {negative}', positive=counts.get('positive_sample_pixels',0),
               negative=counts.get('negative_sample_pixels',0)),
        ]
        if 'synthetic' in result:
            lines.append(tr('{batch} · synthetic training samples {samples} · tiles {tiles} · skipped tiles {skipped} · skipped layers {layers}',
                            batch=result['synthetic']['generation'], samples=counts['synthetic_samples'],
                            tiles=counts['synthetic_tiles'], skipped=counts['synthetic_skipped_tiles'],
                            layers=counts['synthetic_skipped_layers']))
            skipped = result['synthetic'].get('skipped', {})
            if skipped:
                lines.append(' · '.join(f'{tr(_SKIPS[key])} {skipped[key]}' for key in _SKIPS if skipped.get(key)))
        return '\n'.join(lines)

    def _snapshot_changed(self, *_):
        self.snapshot_mode = None
        path = self.snapshots.currentData()
        self.snapshot_info.clear()
        if path:
            try:
                data = runs.read_json(Path(path)/'manifest.json')
                self.snapshot_mode = data['split_mode']
                self.snapshot_info.setText(self._count_text(data))
            except (OSError, ValueError, KeyError) as error:
                self.snapshot_info.setText(operator_error(error))
        self._poll()

    def _run_changed(self, *_, clear_review=True):
        if clear_review:
            self.reviewed.setChecked(False)
            self.experimental.setChecked(False)
            self.replay.setChecked(False)
        path = self.runs.currentData()
        reports = _versions(Path(path)/'Comparisons', 'Comparison') if path else []
        _choices(self.reports, [r for r in reports if (r/'report.json').is_file()])
        reference = self.reference.currentData()
        with QtCore.QSignalBlocker(self.reference):
            while self.reference.count() > self._reference_profiles:
                self.reference.removeItem(self.reference.count()-1)
            for index in range(self.runs.count()):
                other = Path(self.runs.itemData(index))
                if str(other) != path and (other/'candidate.json').is_file():
                    self.reference.addItem(tr('Candidate') + ' · ' + other.name, 'run:' + other.name)
            self.reference.setCurrentIndex(max(0,self.reference.findData(reference)))
        self.can_test = False
        self.parent_profile = None
        if path:
            try:
                spec = runs.read_json(Path(path)/'run.json')
                self.parent_profile = spec['profile']
                doc = runs.read_json(self.workspace/spec['snapshot']/'manifest.json')
                groups = set(doc.get('test_lockbox', {}).get('groups', ()))
                used = self.catalog/'Lockbox'
                self.can_test = (doc.get('split_mode') == 'source_holdout' and bool(groups)
                                 and not any(groups.intersection(runs.read_json(p)['groups'])
                                             for p in used.glob('Final_*/consumed.json')))
            except (OSError, ValueError, TypeError, KeyError) as error:
                self.message.setText(operator_error(error))
        self._poll()

    def _poll(self, *_):
        path = self.runs.currentData()
        info = {}
        if path:
            try:
                info = runs.status(Path(path))
            except (OSError, ValueError, KeyError) as error:
                info = dict(state='failed', detail=str(error))
        state = info.get('state')
        status = tr('Run {run} · {state}', run=Path(path).name, state=tr(_STATES.get(state,state or ''))) if path else ''
        progress = info.get('progress') or {}
        if isinstance(progress, dict) and {'phase','epoch','epochs','step','total','loss'} <= progress.keys():
            phase = tr('Training' if progress.get('phase') == 'train' else 'Validation')
            status += '\n' + tr('Epoch {epoch}/{epochs} · {phase} {step}/{total} · loss {loss}',
                                  **{**progress, 'phase':phase, 'loss':format(progress['loss'], '.5g')})
            self.progress.setRange(0, progress['total'])
            self.progress.setValue(progress['step'])
        else:
            self.progress.setRange(0, 0)
        self.progress.setVisible(state in ('running','starting'))
        if info.get('detail'):
            status += '\n' + operator_error(info['detail'])
        resumable = state in ('prepared','failed','cancelled','interrupted') and (Path(path)/'restart.pt').is_file()
        if state in ('failed','cancelled','interrupted') and not resumable:
            status += '\n' + operator_error('Cannot resume without restart.pt. Start a new run.')
        self.run_state.setText(status)
        idle = self.process is None and not self.deployment_pending
        complete = state == 'completed'
        ready = self.snapshot_mode in ('source_holdout','source_validation_only') or (
            self.snapshot_mode == 'within_source_demo' and self.demo.isChecked())
        for widget in (self.runs, self.snapshots, self.groups, self.readiness, self.snapshot, self.demo, self.epochs,
                       self.profile, self.device, self.reference, self.synthetic):
            widget.setEnabled(idle)
        self.synthetic_share.setEnabled(idle and bool(self.synthetic.currentData()))
        self.replay.setEnabled(idle and complete)
        if self.replay.isChecked() and self.parent_profile:
            self.profile.setCurrentIndex(self.profile.findData(self.parent_profile))
            self.profile.setEnabled(False)
        self.start.setEnabled(idle and ready and (not self.replay.isChecked() or complete))
        self.resume.setEnabled(idle and resumable)
        self.cancel.setEnabled(idle and state in ('running','starting'))
        self.validation.setEnabled(idle and complete)
        self.final_test.setEnabled(idle and complete and self.can_test)
        self.activate.setEnabled(idle and complete and self.reviewed.isChecked() and Path(path).name != self.active_run)
        self.open_report.setEnabled(self.reports.count()>0)
        self.rollback.setEnabled(idle and self.can_rollback)

    def _groups(self):
        from .segmentation_groups import edit_groups
        try:
            if edit_groups(self, self.editor.project):
                self._data('readiness')
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            self.message.setText(operator_error(error))

    def _data(self, command):
        if getattr(self.editor, '_dirty', False) and self.editor.save_annotations() is None:
            self.message.setText(self.editor.status.text())
            return
        args = ['--within-source-demo'] if self.demo.isChecked() else []
        if self.synthetic.currentData():
            args.extend(['--synthetic-generation', self.synthetic.currentData()])
            if self.synthetic_share.currentData():
                args.extend(['--synthetic-percent', str(self.synthetic_share.currentData())])
        self._command(command, args)

    def _sam_pending(self):
        preview = getattr(self.editor, '_preview_timer', None)
        return self.editor._job is not None or self.editor._preview_queued or (preview and preview.isActive())

    def _release_idle(self):
        if self._sam_pending():
            self.message.setText(tr('Complete the current SAM request or cancel it in the editor first.'))
            return False
        self.editor._release_sam_worker()
        return True

    def _start(self):
        args = ['--snapshot', self.snapshots.currentData(), '--profile', self.profile.currentData(),
                '--epochs', str(self.epochs.value()), '--device', self.device.currentText()]
        if self.replay.isChecked():
            args.extend(['--parent-run', Path(self.runs.currentData()).name])
        if self.device.currentText() != 'cuda' or self._release_idle():
            self._command('start', args)

    def _resume(self):
        try:
            device = runs.read_json(Path(self.runs.currentData())/'run.json')['config']['device']
            if device != 'cuda' or self._release_idle():
                self._run_command('resume')
        except (KeyError, OSError, ValueError) as error:
            self.message.setText(operator_error(error))

    def _compare(self, split):
        if split == 'test':
            buttons = QtWidgets.QMessageBox.StandardButton
            if QtWidgets.QMessageBox.question(self, tr('Open final test once'),
                    tr('Opening the final test consumes its independent groups. Continue?'),
                    buttons.Yes | buttons.No, buttons.No) != buttons.Yes:
                return
        if self.device.currentText() == 'cuda' and not self._release_idle():
            return
        args = ['--device', self.device.currentText(), '--split', split]
        reference = self.reference.currentData()
        if reference.startswith('run:'):
            args.extend(['--reference-run', reference.removeprefix('run:')])
        elif reference:
            args.extend(['--reference', reference])
        self._run_command('compare', args)

    def _activate(self):
        if not self.reviewed.isChecked() or not self._release_idle():
            return
        args = ['--reviewed', '--previous-settings', json.dumps(self.editor._current_model_settings())]
        if self.experimental.isChecked():
            args.append('--experimental')
        self._run_command('activate', args)

    def _rollback(self):
        if self._release_idle():
            self._command('rollback', [])

    def _run_command(self, name, args=()):
        self._command(name, ['--run', Path(self.runs.currentData()).name, *args])

    def _command(self, name, args):
        if self.process is not None or self.deployment_pending:
            return
        try:
            executable = str(runs.training_python()) if name == 'compare' else sys.executable
        except OSError as error:
            self.message.setText(operator_error(error))
            return
        proc = QtCore.QProcess(QtWidgets.QApplication.instance())
        proc.setWorkingDirectory(str(runs.APP))
        proc.setProgram(executable)
        proc.setArguments(['-B','-u','-m','tools.segmentation_training',name,'--project',str(self.editor.project.path), *args])
        proc.finished.connect(self._finished)
        proc.finished.connect(proc.deleteLater)
        proc.errorOccurred.connect(self._process_error)
        self.process, self.command = proc, name
        self.message.setText(tr('Command in progress…'))
        self._poll()
        proc.start()

    def _process_error(self, error):
        if self.process and error == QtCore.QProcess.ProcessError.FailedToStart:
            self.message.setText(operator_error(self.process.errorString()))
            self.process.deleteLater()
            self.process = None
            self._poll()

    def _finished(self, code, _status):
        proc = self.process
        if proc is None:
            return
        command, self.process = self.command, None
        output = bytes(proc.readAllStandardOutput()).decode('utf-8', errors='replace').strip()
        errors = bytes(proc.readAllStandardError()).decode('utf-8', errors='replace').strip()
        try:
            if code != 0:
                detail = (errors or output or proc.errorString()).splitlines()[-1]
                try:
                    detail = json.loads(detail)['error']
                except (ValueError, KeyError, TypeError):
                    pass
                raise ValueError(str(detail))
            if not output:
                raise ValueError(tr('The selected command returned no result.'))
            result = json.loads(output.splitlines()[-1])
            self.message.clear()
            if command == 'readiness':
                self.counts.setText(tr('Current project') + ' · ' + self._count_text(result))
            elif command == 'snapshot':
                self.refresh(snapshot=result['path'])
            elif command in ('start','resume'):
                self.refresh(run=self.catalog/'Runs'/result['run'])
            elif command == 'cancel':
                self.message.setText(tr('Cancellation requested.'))
            elif command == 'compare':
                self._run_changed()
                self.reports.setCurrentIndex(self.reports.findData(str(Path(result['report']).parent)))
                self.message.setText(tr('Comparison saved.'))
            elif command in ('activate','rollback'):
                self.deployment_pending = True
                self._finish_deployment()
        except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError) as error:
            if command == 'compare':
                self._run_changed(clear_review=False)
            self.message.setText(operator_error(error))
        self._poll()

    def _finish_deployment(self):
        # A new editor prompt may arrive while the other process authenticates a
        # checkpoint. Changing model settings would cancel that pending request.
        if self._sam_pending():
            self.message.setText(tr('Complete the current SAM request or cancel it in the editor first.'))
            self.deployment_timer.start()
            self._poll()
            return
        self.deployment_timer.stop()
        self.deployment_pending = False
        try:
            self.editor._apply_deployment()
            self.refresh()
            self.message.setText(tr('Working model updated.'))
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
            self.refresh()
            self.message.setText(operator_error(error))

    def _view_report(self):
        try:
            report = runs.read_json(Path(self.reports.currentData())/'report.json')
            dialog = QtWidgets.QDialog(self)
            dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.setWindowTitle(tr('Comparison report') + ' · ' + self.reports.currentText())
            layout = QtWidgets.QVBoxLayout(dialog)
            context = self._label(layout)
            context.setText(tr('Final test' if report.get('split')=='test' else 'Validation') + ' · ' +
                            tr('Paired samples {samples} · groups {groups} · boundary tolerance {pixels} native px',
                               samples=report['paired_samples'], groups=report['independent_groups'],
                               pixels=report['boundary_tolerance_native_px']))
            if report.get('split') == 'validation' and 'eligible_for_review' in report:
                decision = ('The validation comparison qualifies for expert review before activation.'
                            if report['eligible_for_review'] else
                            'This comparison does not qualify the candidate for standard activation.')
                context.setText(context.text() + '\n' + tr(decision))
            tabs = QtWidgets.QTabWidget()
            layout.addWidget(tabs)
            metrics = report.get('macro', {})
            table = QtWidgets.QTableWidget(len(metrics), 4)
            table.setHorizontalHeaderLabels([tr(k) for k in ('Metric','Baseline','Candidate','Difference')])
            table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
            for row, (key, values) in enumerate(metrics.items()):
                for col, value in enumerate([key]+[format(values[k], '.5g') for k in ('baseline','candidate','delta')]):
                    table.setItem(row, col, QtWidgets.QTableWidgetItem(value))
            table.resizeColumnsToContents()
            tabs.addTab(table, tr('Comparison report'))
            details = QtWidgets.QPlainTextEdit()
            details.setReadOnly(True)
            details.setPlainText(json.dumps(report, ensure_ascii=False, indent=2))
            tabs.addTab(details, tr('Groups and samples'))
            dialog.resize(740, 520)
            dialog.show()
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.message.setText(operator_error(error))
