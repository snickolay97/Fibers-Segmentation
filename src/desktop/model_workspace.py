"""Task-specific model controls. Model runtimes stay in their own workers."""
from pathlib import Path

from .help import attach_help, help_label
from .i18n import register_translations, tr
from .model_catalog import TASKS, models_for
from .qt import QtCore, QtWidgets
from .table_style import configure_table


_TEXT = {
    'Synthetic tiles…': ('Синтетические тайлы…', 'אריחים סינתטיים…'),
    'Model task': ('Задача модели', 'משימת המודל'),
    'Classifiers': ('Классификаторы', 'מסווגים'),
    'Select a classifier.': ('Выберите классификатор.', 'בחרו מסווג.'),
    'Select a dataset or open a training table.': (
        'Выберите набор или откройте обучающую таблицу.', 'בחרו מערך נתונים או פתחו טבלת אימון.'),
    'Select at least two classes.': ('Выберите хотя бы два класса.', 'בחרו לפחות שתי מחלקות.'),
    'A majority-class baseline is included when a test split is available.': (
        'При наличии тестовой выборки добавляется сравнение с самым частым классом.',
        'כשקיימת קבוצת בדיקה נוספת השוואה לחיזוי המחלקה השכיחה.'),
    'Saved evaluation. Preview a new plan to train again.': (
        'Открыт отчёт. Для нового обучения проверьте план.', 'דוח שמור פתוח. בדקו תוכנית חדשה לפני אימון נוסף.'),
    'Input': ('Входные данные', 'קלט'),
    'Evaluation': ('Оценка', 'הערכה'),
    'Output': ('Результат', 'פלט'),
    'Fine-tune the mask decoder': ('Дообучение декодера масок', 'כוונון מפענח המסכות'),
    'Reviewed masks and prompts from the project. Object classes are optional.': (
        'Проверенные маски и подсказки из проекта. Класс объекта необязателен.',
        'מסכות והנחיות שנבדקו בפרויקט. מחלקת העצם אינה חובה.'),
    'Compare the candidate and base model on validation data using Dice, IoU and boundary F1. Reserve the single final test for the selected candidate.': (
        'Сравните кандидата с исходной моделью на валидации по Dice, IoU и F1 границы. Однократный итоговый тест оставьте для выбранного кандидата.',
        'השוו את המועמד למודל הבסיס בנתוני אימות לפי Dice, IoU ו־F1 של הגבול. שמרו את הבדיקה הסופית החד־פעמית למועמד שנבחר.'),
    'A decoder checkpoint. Review it before activation. You can roll back to the previous deployment.': (
        'Веса декодера. После проверки можно активировать кандидата и при необходимости вернуть предыдущую версию.',
        'משקולות המפענח. לאחר בדיקה אפשר להפעיל את המועמד ולחזור לגרסה הקודמת.'),
    'Training and validation…': ('Обучение и проверка…', 'אימון ואימות…'),
    'Use the mask editor to prepare or correct annotations before creating a training snapshot.': (
        'В редакторе масок можно подготовить или исправить разметку перед созданием обучающего снимка.',
        'בעורך המסכות אפשר להכין או לתקן תיוגים לפני יצירת תמונת מצב לאימון.'),
    'Pixel classification · experimental': ('Классификация пикселей · эксперимент', 'סיווג פיקסלים · ניסיוני'),
    'Native pixels and measured masks with reviewed classes. Select the training datasets in the next window.': (
        'Пиксели исходного разрешения и измеренные маски с проверенными классами. Наборы для обучения выбираются в следующем окне.',
        'פיקסלים ברזולוציית המקור ומסכות מדודות עם מחלקות שנבדקו. בחרו את מערכי האימון בחלון הבא.'),
    'No independent test is available for this experimental model.': (
        'Для этой экспериментальной модели нет независимой оценки.', 'למודל הניסיוני הזה אין בדיקה בלתי תלויה.'),
    'A separate pixel layer on one tile. It does not create object IDs or change measurements.': (
        'Отдельная карта на одном тайле. Номера объектов не создаются, измерения остаются прежними.',
        'שכבת פיקסלים נפרדת על אריח אחד. היא אינה יוצרת מזהי עצמים ואינה משנה מדידות.'),
    'Tile for prediction': ('Тайл для прогноза', 'אריח לחיזוי'),
    'Choose a dataset with active tiles.': (
        'Выберите набор с активными тайлами.', 'בחרו מערך נתונים עם אריחים פעילים.'),
    'External runs': ('Внешние эксперименты', 'הרצות חיצוניות'),
    'Train and run these networks in SoLoData-Segmentation-Benchmarks. Open metrics.json or result.json from each evaluation folder. Only reports are read.': (
        'Обучение и запуск этих сетей выполняются в SoLoData-Segmentation-Benchmarks. Откройте metrics.json или result.json из папки каждого запуска. Загружаются только отчёты.',
        'המודלים מאומנים ומופעלים ב־SoLoData-Segmentation-Benchmarks. פתחו metrics.json או result.json מתיקיית כל הערכה. ייקראו דוחות בלבד.'),
    'Add report…': ('Добавить отчёт…', 'הוספת דוח…'),
    'Remove from comparison': ('Убрать из сравнения', 'הסרה מההשוואה'),
    'Clear comparison': ('Очистить сравнение', 'ניקוי ההשוואה'),
    'Evaluation reports (metrics.json result.json)': ('Отчёты оценки (metrics.json result.json)', 'דוחות הערכה (metrics.json result.json)'),
    'Compare mask AP on the same model grid, dataset, split and evaluation protocol.': (
        'Сравнивайте AP масок на одинаковой сетке модели, выборке, разбиении и по одному протоколу.',
        'השוו AP של מסכות על אותה רשת מודל, עם אותם נתונים, חלוקה ופרוטוקול הערכה.'),
    'Different evaluation conditions ({fields}). Clear the comparison to start a separate group.': (
        'Различаются условия оценки ({fields}). Очистите сравнение, чтобы начать другую группу.',
        'תנאי ההערכה שונים ({fields}). נקו את ההשוואה כדי להתחיל קבוצה אחרת.'),
    'run type': ('тип запуска', 'סוג ההרצה'),
    'data origin': ('источник данных', 'מקור הנתונים'),
    'dataset identity': ('набор данных', 'זהות מערך הנתונים'),
    'evaluation split': ('выборка', 'חלוקת ההערכה'),
    'image list or order': ('состав или порядок изображений', 'רשימת התמונות או סדרן'),
    'grid size': ('размер сетки', 'גודל הרשת'),
    'reference count': ('число эталонных масок', 'מספר מסכות הייחוס'),
    'score threshold': ('порог уверенности', 'סף ביטחון'),
    'boundary tolerance': ('допуск для границ', 'סובלנות הגבול'),
    'metric protocol': ('методика расчёта метрик', 'שיטת חישוב המדדים'),
    'This run is already in the comparison.': (
        'Этот запуск уже добавлен.', 'הרצה זו כבר נוספה להשוואה.'),
    'Unable to read both JSON reports in this folder.': (
        'Не удалось прочитать оба JSON-отчёта в этой папке.', 'לא ניתן לקרוא את שני דוחות ה־JSON בתיקייה.'),
    'Synthetic data': ('Синтетические данные', 'נתונים סינתטיים'),
    'Model grid {n} × {n}': ('Сетка модели {n} × {n}', 'רשת מודל {n} × {n}'),
    'Images: {n}': ('Изображений: {n}', 'תמונות: {n}'),
    'Score threshold: {v}': ('Порог уверенности: {v}', 'סף ביטחון: {v}'),
    'Run folder': ('Папка запуска', 'תיקיית הרצה'),
    'Reference masks: {n}': ('Эталонных масок: {n}', 'מסכות ייחוס: {n}'),
    'Matched: {n}': ('Найдено: {n}', 'התאמות: {n}'),
    'Missed: {n}': ('Пропущено: {n}', 'החמצות: {n}'),
    'False positives: {n}': ('Ложных срабатываний: {n}', 'זיהויי שווא: {n}'),
    'Boundary F1 ({n} px): {score}': ('F1 границ (допуск {n} пикс.): {score}', 'F1 גבולות ({n} פיקסלים): {score}'),
    'Network': ('Сеть', 'רשת'),
    'Scores are fractions. AP covers IoU 0.50–0.95. IoU and Dice use matched masks. A dash means the metric is undefined.': (
        'Оценки даны в долях. AP охватывает IoU от 0,50 до 0,95. IoU и Dice рассчитаны для сопоставленных масок. Прочерк означает, что метрика не определена.',
        'המדדים מוצגים כשברים. AP מכסה IoU בין 0.50 ל־0.95. IoU ו־Dice מחושבים למסכות מותאמות. מקף מציין מדד לא מוגדר.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})

_CONDITIONS = dict(command='run type', fixture_only='data origin', dataset_hash='dataset identity',
                   split='evaluation split', sample_ids='image list or order', size='grid size',
                   gt='reference count', threshold='score threshold', boundary_tolerance='boundary tolerance',
                   protocol='metric protocol')


def _label(text='', style=''):
    widget = QtWidgets.QLabel(text)
    widget.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    if style:
        widget.setObjectName(style)
    return widget


def _action(text, callback, key, primary=False):
    button = QtWidgets.QPushButton(tr(text))
    button.clicked.connect(callback)
    if primary:
        button.setProperty('primary', True)
    return attach_help(button, key)


class InstanceComparison(QtWidgets.QWidget):
    """Compare compatible model-grid evaluations without opening any checkpoints."""

    def __init__(self):
        super().__init__()
        self.reports = []
        self.networks = {m.key: m.title for m in models_for('instances', 'read_report')}
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_label('   ·   '.join(self.networks.values()), 'sectionTitle'))
        layout.addWidget(_label(tr('Train and run these networks in SoLoData-Segmentation-Benchmarks. Open metrics.json or result.json from each evaluation folder. Only reports are read.')))
        actions = QtWidgets.QHBoxLayout()
        self.add_button = _action('Add report…', self.browse, 'models_workspace', True)
        self.add_button.setProperty('buttonRole', 'add')
        self.remove = _action('Remove from comparison', self.remove_selected, 'models_workspace')
        self.remove.setProperty('buttonRole', 'remove')
        self.clear_button = _action('Clear comparison', self.clear, 'models_workspace')
        self.clear_button.setProperty('buttonRole', 'clear')
        for button in (self.add_button, self.remove, self.clear_button):
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        self.context = _label()
        layout.addWidget(self.context)
        self.table = QtWidgets.QTableWidget()
        configure_table(self.table)
        self.table.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAccessibleName(tr('External runs'))
        self.table.setColumnCount(8)
        self.table.setHorizontalHeaderLabels([tr('Network'), tr('Run folder'), 'Mask AP', 'AP50', 'AP75', 'F1', 'IoU', 'Dice'])
        layout.addWidget(self.table, 1)
        self.detail = _label()
        layout.addWidget(self.detail)
        self.table.itemSelectionChanged.connect(self.selection_changed)
        self.message = _label()
        layout.addWidget(self.message)
        layout.addWidget(_label(tr('Scores are fractions. AP covers IoU 0.50–0.95. IoU and Dice use matched masks. A dash means the metric is undefined.'), 'muted'))
        self.clear()

    def browse(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, tr('Add report…'), '', tr('Evaluation reports (metrics.json result.json)'))
        if path:
            self.add_report(path)

    def add_report(self, path):
        from .instance_reports import read_report
        try:
            report = read_report(path)
            if any(report.path == existing.path for existing in self.reports):
                raise ValueError(tr('This run is already in the comparison.'))
            if self.reports and (differences := self.reports[0].differences(report)):
                raise ValueError(tr('Different evaluation conditions ({fields}). Clear the comparison to start a separate group.',
                                    fields=', '.join(tr(_CONDITIONS.get(key, key)) for key in differences)))
        except (OSError, ValueError) as exc:
            self.message.setText(str(exc) if isinstance(exc, ValueError) else tr('Unable to read both JSON reports in this folder.'))
            self.message.show()
            return False
        self.reports.append(report)
        self.render()
        return True

    def selection_changed(self):
        rows = self.table.selectionModel().selectedRows()
        selected = bool(rows) and rows[0].row() < len(self.reports)
        self.remove.setEnabled(selected)
        self.detail.setVisible(selected)
        if not selected:
            self.detail.clear()
            return
        report = self.reports[rows[0].row()]
        score = '—' if report.boundary_f1 is None else f'{report.boundary_f1:.4f}'
        self.detail.setText(' · '.join([
            self.networks[report.backend], tr('Matched: {n}', n=report.tp), tr('Missed: {n}', n=report.fn),
            tr('False positives: {n}', n=report.fp),
            tr('Boundary F1 ({n} px): {score}', n=report.boundary_tolerance, score=score)]))

    def remove_selected(self):
        rows = self.table.selectionModel().selectedRows()
        if rows and rows[0].row() < len(self.reports):
            self.reports.pop(rows[0].row())
            self.render()

    def clear(self):
        self.reports.clear()
        self.render()

    def render(self):
        self.clear_button.setEnabled(bool(self.reports))
        self.remove.setEnabled(False)
        self.message.clear()
        self.message.hide()
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.reports))
        self.selection_changed()
        if not self.reports:
            self.context.setText(tr('Compare mask AP on the same model grid, dataset, split and evaluation protocol.'))
            self.context.setToolTip('')
            return
        report = self.reports[0]
        parts = [report.command, report.split, tr('Images: {n}', n=len(report.sample_ids)), tr('Reference masks: {n}', n=report.gt),
                 tr('Model grid {n} × {n}', n=report.size), tr('Score threshold: {v}', v=report.threshold),
                 report.dataset_hash[:12]]
        if report.fixture_only:
            parts.insert(0, tr('Synthetic data'))
        self.context.setText(' · '.join(parts))
        self.context.setToolTip(report.dataset_hash)
        for row, report in enumerate(self.reports):
            values = (report.mask_ap, report.ap50, report.ap75, report.f1, report.iou, report.dice)
            cells = [self.networks[report.backend], Path(report.path).name]
            cells.extend('—' if v is None else f'{v:.4f}' for v in values)
            for column, value in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(value)
                item.setToolTip(str(report.path) if column < 2 else
                                '—' if values[column - 2] is None else str(values[column - 2]))
                self.table.setItem(row, column, item)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(1, min(225, self.table.columnWidth(1)))
        self.table.selectRow(len(self.reports) - 1)


class ModelWorkspace(QtWidgets.QWidget):
    """A task selects its own data requirements, operations and report type."""

    def __init__(self, window, classification):
        super().__init__()
        self.host = window
        self.setProperty('helpKey', 'models_workspace')
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        row = QtWidgets.QHBoxLayout()
        self.bar = QtWidgets.QTabBar()
        self.bar.setObjectName('modelTasks')
        self.bar.setAccessibleName(tr('Model task'))
        self.bar.setDocumentMode(True)
        self.bar.setExpanding(False)
        row.addWidget(self.bar, 1)
        row.addWidget(help_label('models_workspace'))
        layout.addLayout(row)
        self.stack = QtWidgets.QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.instances = InstanceComparison()
        self.classification = classification
        panels = {'classes': classification, 'instances': self.instances,
                  'sam': self._sam(), 'pixels': self._pixels()}
        for task in TASKS:
            index = self.bar.addTab(tr(task.title))
            self.bar.setTabData(index, task.key)
            self.bar.setTabToolTip(index, tr(task.title))
            panels[task.key].setProperty('helpKey', task.help_key)
            self.stack.addWidget(panels[task.key])
        self.bar.currentChanged.connect(self.stack.setCurrentIndex)
        self.bar.currentChanged.connect(self._changed)
        self.project_path = None

    @property
    def task(self):
        return self.bar.tabData(self.bar.currentIndex())

    def select(self, key):
        for index in range(self.bar.count()):
            if self.bar.tabData(index) == key:
                self.bar.setCurrentIndex(index)
                return
        raise ValueError('Unknown model task')

    def _changed(self, *_):
        if self.task == 'pixels':
            self.sync_tiles()
        if hasattr(self.host, 'update_model_heading'):
            self.host.update_model_heading()

    def refresh(self, project):
        if self.project_path != project.path:
            self.instances.clear()
            self.project_path = project.path
        self.sync_tiles()

    def set_busy(self, busy):
        self.bar.setEnabled(not busy)
        self.sam_panel.setEnabled(not busy)
        self.pixel_panel.setEnabled(not busy)

    @staticmethod
    def _description(model, title, fields):
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(8, 12, 8, 8)
        layout.setSpacing(12)
        layout.addWidget(_label(tr(model.title) + '   ·   ' + tr(title), 'sectionTitle'))
        form = QtWidgets.QGridLayout()
        form.setColumnStretch(1, 1)
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(12)
        for index, (label, value) in enumerate(fields):
            field = QtWidgets.QLabel(tr(label))
            field.setObjectName('muted')
            form.addWidget(field, index, 0, QtCore.Qt.AlignmentFlag.AlignTop)
            form.addWidget(_label(tr(value)), index, 1)
        layout.addLayout(form)
        return panel, layout

    def _sam(self):
        key = 'segmentation_feedback_training'
        self.sam_panel, layout = self._description(models_for('sam', 'fine_tune')[0], 'Fine-tune the mask decoder', (
            ('Input', 'Reviewed masks and prompts from the project. Object classes are optional.'),
            ('Evaluation', 'Compare the candidate and base model on validation data using Dice, IoU and boundary F1. Reserve the single final test for the selected candidate.'),
            ('Output', 'A decoder checkpoint. Review it before activation. You can roll back to the previous deployment.'),
        ))
        actions = QtWidgets.QHBoxLayout()
        self.sam_data = _action('SAM data and fine-tuning…',
                                lambda: self.host.open_training_editor(initial_tab='dataset'), key)
        self.sam_training = _action('Training and validation…',
                                    lambda: self.host.open_training_editor(initial_tab='dataset', training=True), key, True)
        actions.addWidget(self.sam_data)
        actions.addWidget(self.sam_training)
        actions.addWidget(help_label(key))
        actions.addStretch()
        layout.addLayout(actions)
        layout.addWidget(_label(tr('Use the mask editor to prepare or correct annotations before creating a training snapshot.'), 'muted'))
        synthetic = QtWidgets.QHBoxLayout()
        self.synthetic_tiles = _action('Synthetic tiles…', lambda: self.host.open_synthetic_tiles(), 'synthetic_data')
        synthetic.addWidget(self.synthetic_tiles)
        synthetic.addWidget(help_label('synthetic_data'))
        synthetic.addStretch()
        layout.addLayout(synthetic)
        layout.addStretch()
        return self.sam_panel

    def _pixels(self):
        key = 'pixel_segmentation'
        self.pixel_panel, layout = self._description(models_for('pixels', 'fit')[0], 'Pixel classification · experimental', (
            ('Input', 'Native pixels and measured masks with reviewed classes. Select the training datasets in the next window.'),
            ('Evaluation', 'No independent test is available for this experimental model.'),
            ('Output', 'A separate pixel layer on one tile. It does not create object IDs or change measurements.'),
        ))
        tiles = QtWidgets.QHBoxLayout()
        tiles.addWidget(QtWidgets.QLabel(tr('Tile for prediction')))
        self.pixel_tile = QtWidgets.QComboBox()
        self.pixel_tile.setAccessibleName(tr('Tile for prediction'))
        self.pixel_tile.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.pixel_tile.setPlaceholderText(tr('Choose a dataset with active tiles.'))
        self.pixel_tile.activated.connect(self._select_tile)
        tiles.addWidget(self.pixel_tile, 1)
        layout.addLayout(tiles)
        actions = QtWidgets.QHBoxLayout()
        self.pixel_train = _action('Train pixel model', lambda: self.host.open_pixel_segmentation(initial_tab='train'), key, True)
        self.pixel_apply = _action('Apply pixel model', lambda: self.host.open_pixel_segmentation(initial_tab='apply'), key)
        actions.addWidget(self.pixel_train)
        actions.addWidget(self.pixel_apply)
        actions.addWidget(help_label(key))
        actions.addStretch()
        layout.addLayout(actions)
        layout.addStretch()
        return self.pixel_panel

    def _select_tile(self, index):
        if index >= 0:
            self.host.segmentation_review.select_tile(self.pixel_tile.itemData(index))
            self.sync_tiles()

    def sync_tiles(self, *_):
        if self.task != 'pixels':
            return
        review = self.host.segmentation_review
        with QtCore.QSignalBlocker(self.pixel_tile):
            self.pixel_tile.clear()
            for index in range(review.tiles.count()):
                record = review.tiles.itemData(index)
                if record and not record.get('excluded') and record.get('native_filename'):
                    self.pixel_tile.addItem(review.tiles.itemText(index), record['id'])
            selected = self.pixel_tile.findData(review.record['id']) if review.record else -1
            self.pixel_tile.setCurrentIndex(selected)
            self.pixel_tile.setEnabled(self.pixel_tile.count() > 0)
            self.pixel_apply.setEnabled(selected >= 0)
