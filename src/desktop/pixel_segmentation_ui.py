"""Choose reviewed mask classes and use saved pixel models on a native tile."""

from html import escape
from pathlib import Path

from src.default_settings import MODEL_DEFAULTS, PIXEL_SEGMENTATION_DEFAULTS
from src.object_classes import OBJECT_CLASS_CATALOG
from .i18n import register_translations, tr
from .input_safety import install_parameter_wheel_guard
from .model_evaluation import FOREST_TREE_COUNT_RANGE
from .model_evaluation_ui import _class_name
from .project_display import dataset_display_name
from .qt import QtCore, QtGui, QtWidgets


_TEXT = {
    'Pixel class map…': ('Карта классов пикселей…', 'מפת מחלקות פיקסלים…'),
    'Train pixel model': ('Обучить модель пикселей', 'אימון מודל פיקסלים'),
    'Apply pixel model': ('Применить модель пикселей', 'החלת מודל פיקסלים'),
    'Apply to selected tile': ('Применить к выбранному тайлу', 'החלה על האריח שנבחר'),
    'Number of trees': ('Число деревьев', 'מספר עצים'),
    'This experimental model learns from native masks with reviewed classes. Its pixel layer creates no measured objects.': (
        'Для обучения нужны маски исходного разрешения с проверенными классами. Экспериментальная карта пикселей не создаёт измеренных объектов.',
        'המודל הניסיוני לומד ממסכות ברזולוציית המקור עם מחלקות שנבדקו. מפת הפיקסלים אינה יוצרת עצמים מדודים.'),
    'Choose measurement datasets and foreground classes': (
        'Выберите наборы измерений и классы переднего плана',
        'בחרו מערכי מדידות ומחלקות קדמה'),
    'Current tile: {tile}': ('Текущий тайл: {tile}', 'אריח נוכחי: {tile}'),
    'In Objects → Masks, select an active tile with source pixels and a validity mask (up to 32 MP).': (
        'В разделе «Объекты → Маски» выберите активный тайл с исходными пикселями и маской допустимых пикселей (до 32 Мп).',
        'בדף עצמים, בכרטיסיית המסכות, בחרו אריח פעיל עם פיקסלי מקור ומסכת תקפות (עד 32 מגה־פיקסל).'),
    'No saved pixel model in this project. Open the training tab to create one.': (
        'В проекте нет сохранённой модели пикселей. Создайте её на вкладке обучения.',
        'אין מודל פיקסלים שמור בפרויקט הזה. עברו לכרטיסיית האימון כדי ליצור מודל.'),
    'Measure objects and confirm their classes before training a pixel model.': (
        'Для обучения модели пикселей измерьте объекты и подтвердите их классы.',
        'לפני אימון מודל הפיקסלים מדדו עצמים ואשרו את המחלקות שלהם.'),
    'Select a saved pixel model': ('Выберите сохранённую модель пикселей', 'בחרו מודל פיקסלים שמור'),
    'Pixel model saved: {path}': ('Модель пикселей сохранена: {path}', 'מודל הפיקסלים נשמר: {path}'),
    'Pixel class map saved: {path}': ('Карта классов пикселей сохранена: {path}', 'מפת מחלקות הפיקסלים נשמרה: {path}'),
    'Pixel segmentation overlay': ('Наложение классов пикселей', 'שכבת פילוח פיקסלים'),
}
register_translations({key: value[0] for key, value in _TEXT.items()},
                      hebrew={key: value[1] for key, value in _TEXT.items()})


def overlay_legend(colors, parent):
    parts = []
    for label, rgb in colors.items():
        color = QtGui.QColor(*rgb).name()
        parts.append(f'<span style="color:{color}">■</span> {escape(_class_name(label))}')
    legend = QtWidgets.QLabel(' &nbsp; '.join(parts), parent)
    legend.setTextFormat(QtCore.Qt.TextFormat.RichText)
    legend.setWordWrap(True)
    return legend


def _eligible_tile(record):
    """Check manifest fields only. The worker verifies actual pixels and ownership."""
    if (not record or record.get('id') is None or record.get('excluded')
            or not record.get('native_filename') or not record.get('valid_mask')):
        return False
    shape = (record.get('transform') or {}).get('native_crop_shape')
    return (isinstance(shape, (tuple, list)) and len(shape) == 2
            and all(type(value) is int and value > 0 for value in shape)
            and shape[0] * shape[1] <= PIXEL_SEGMENTATION_DEFAULTS['max_tile_pixels'])


class PixelSegmentationDialog(QtWidgets.QDialog):
    """Return a worker action for a training run or a prediction."""

    def __init__(self, project, dataset, record, parent=None, *, initial_tab='train'):
        super().__init__(parent)
        if initial_tab not in ('train', 'apply'):
            raise ValueError("initial_tab must be 'train' or 'apply'")
        self.request = None
        self.setWindowTitle(tr('Pixel class map…'))
        self.resize(640, 510)
        layout = QtWidgets.QVBoxLayout(self)
        hint = QtWidgets.QLabel(tr('This experimental model learns from native masks with reviewed classes. Its pixel layer creates no measured objects.'))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.tabs = QtWidgets.QTabWidget()
        layout.addWidget(self.tabs, 1)
        train_page = QtWidgets.QWidget()
        self.tabs.addTab(train_page, tr('Train pixel model'))
        train_layout = QtWidgets.QVBoxLayout(train_page)
        train_layout.addWidget(QtWidgets.QLabel(tr('Choose measurement datasets and foreground classes')))
        self.datasets = QtWidgets.QListWidget()
        train_layout.addWidget(self.datasets, 1)
        current_id = dataset['id'] if dataset else None
        target = None
        for number, candidate in enumerate(project.datasets, 1):
            name = dataset_display_name(candidate, number)
            selected = candidate['id'] == current_id
            if selected:
                target = name
            if not candidate.get('results_current'):
                continue
            item = QtWidgets.QListWidgetItem(name)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, candidate['id'])
            item.setCheckState(QtCore.Qt.CheckState.Checked if selected
                               else QtCore.Qt.CheckState.Unchecked)
            self.datasets.addItem(item)
        if not self.datasets.count():
            self.datasets.hide()
            note = QtWidgets.QLabel(tr('Measure objects and confirm their classes before training a pixel model.'))
            note.setWordWrap(True)
            train_layout.addWidget(note)
        classes = QtWidgets.QGridLayout()
        self.classes = {}
        for index, entry in enumerate(OBJECT_CLASS_CATALOG):
            label = entry['id']
            check = QtWidgets.QCheckBox(_class_name(label))
            check.setChecked(label in (0, 1))
            classes.addWidget(check, index // 2, index % 2)
            self.classes[label] = check
        train_layout.addLayout(classes)
        self.trees = QtWidgets.QSpinBox()
        self.trees.setRange(*FOREST_TREE_COUNT_RANGE)
        self.trees.setValue(MODEL_DEFAULTS['forest_tree_count'])
        controls = QtWidgets.QFormLayout()
        controls.addRow(tr('Number of trees'), self.trees)
        train_layout.addLayout(controls)
        self.train = QtWidgets.QPushButton(tr('Train pixel model'))
        self.train.clicked.connect(self._train)
        train_layout.addWidget(self.train)
        self.datasets.itemChanged.connect(self._validate)
        for check in self.classes.values():
            check.toggled.connect(self._validate)
        self._validate()

        apply_page = QtWidgets.QWidget()
        self.tabs.addTab(apply_page, tr('Apply pixel model'))
        apply_layout = QtWidgets.QVBoxLayout(apply_page)
        self.model = QtWidgets.QComboBox()
        root = Path(project.workspace) / 'pixel_segmentation'
        for artifact in sorted(root.glob('Model_*/model.joblib'), reverse=True):
            if artifact.is_file() and artifact.with_name('metadata.json').is_file():
                self.model.addItem(artifact.parent.name, str(artifact))
        model_hint = QtWidgets.QLabel(tr('Select a saved pixel model') if self.model.count() else
                                       tr('No saved pixel model in this project. Open the training tab to create one.'))
        model_hint.setWordWrap(True)
        apply_layout.addWidget(model_hint)
        apply_layout.addWidget(self.model)
        self.model.setVisible(bool(self.model.count()))
        self.tile = record if target and _eligible_tile(record) else None
        tile_hint = QtWidgets.QLabel(target + ' · ' + tr('Current tile: {tile}', tile=self.tile['id']) if self.tile else
                                    tr('In Objects → Masks, select an active tile with source pixels and a validity mask (up to 32 MP).'))
        tile_hint.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        tile_hint.setWordWrap(True)
        apply_layout.addWidget(tile_hint)
        self.apply_button = QtWidgets.QPushButton(tr('Apply to selected tile'))
        self.apply_button.setEnabled(bool(self.tile and self.model.count()))
        self.apply_button.clicked.connect(lambda: self._submit('apply_pixel_segmentation', dataset_id=current_id,
                                                              tile_id=self.tile['id'], model_path=self.model.currentData()))
        apply_layout.addWidget(self.apply_button)
        apply_layout.addStretch()
        self.tabs.setCurrentWidget(apply_page if initial_tab == 'apply' else train_page)
        actions = QtWidgets.QHBoxLayout()
        guide = QtWidgets.QPushButton('?')
        guide.setAccessibleName(tr('Pixel class map…'))
        guide.clicked.connect(self._show_help)
        actions.addWidget(guide)
        actions.addStretch()
        cancel = QtWidgets.QPushButton(tr('Close'))
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        layout.addLayout(actions)
        help_shortcut = QtGui.QShortcut(QtGui.QKeySequence('F1'), self)
        help_shortcut.activated.connect(self._show_help)
        self._help_center = None
        install_parameter_wheel_guard(self)

    def _selected_datasets(self):
        return [item.data(QtCore.Qt.ItemDataRole.UserRole)
                for index in range(self.datasets.count()) if
                (item := self.datasets.item(index)).checkState() == QtCore.Qt.CheckState.Checked]

    def _validate(self, *_):
        self.train.setEnabled(bool(self._selected_datasets()) and any(check.isChecked() for check in self.classes.values()))

    def _train(self):
        self._submit('train_pixel_segmentation', dataset_ids=self._selected_datasets(),
                     class_ids=[label for label, check in self.classes.items() if check.isChecked()],
                     forest_tree_count=self.trees.value(), seed=PIXEL_SEGMENTATION_DEFAULTS['seed'])

    def _submit(self, action, **options):
        self.request = action, options
        self.accept()

    def _show_help(self):
        from .help_center import HelpCenter
        if self._help_center is None:
            self._help_center = HelpCenter(parent=self)
        self._help_center.open_topic('pixel_segmentation')
