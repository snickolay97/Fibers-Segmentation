"""Image tools and a searchable directory of existing desktop actions."""

from dataclasses import dataclass
from pathlib import Path
import unicodedata

from .help import attach_help, help_label
from .i18n import register_translations, tr
from .image_controls import tool_icon
from .object_workspace import MASKS, OBJECTS, RESULTS, MODELS, row_key
from .parameter_inputs import ParameterSpinBox
from .project_display import source_display_name
from .qt import QtCore, QtWidgets as Q
from .table_style import configure_table


_TEXT = {
    'Image tools': ('Инструменты изображения', 'כלים לתמונה'),
    'Source image': ('Исходный снимок', 'תמונת מקור'),
    'Slice / frame': ('Срез / кадр', 'פרוסה / מסגרת'),
    'Find a command…': ('Найти команду…', 'חיפוש פקודה…'),
    'Find a command · Ctrl+Shift+P': ('Поиск команд · Ctrl+Shift+P', 'חיפוש פקודה · Ctrl+Shift+P'),
    'Open tool': ('Открыть инструмент', 'פתיחת כלי'),
    'Command': ('Команда', 'פקודה'),
    'Workspace': ('Раздел', 'סביבת עבודה'),
    'Command description': ('Описание команды', 'תיאור הפקודה'),
    'Drag the header divider to resize. Double-click it to fit.': (
        'Перетащите границу заголовка для изменения ширины. Двойной щелчок подберёт ширину.',
        'גררו את הגבול בין הכותרות לשינוי הרוחב. לחיצה כפולה תתאים את הרוחב לתוכן.'),
    'No commands found. Try another term.': (
        'Команд не найдено. Измените запрос.', 'לא נמצאו פקודות. נסו מונח אחר.'),
    'Add a source image on the Data page.': (
        'Добавьте снимок в разделе «Данные».', 'הוסיפו תמונה בדף הנתונים.'),
    'This source file is unavailable.': ('Файл исходного снимка недоступен.', 'קובץ המקור אינו זמין.'),
    'Wait for the current operation to finish.': (
        'Дождитесь завершения текущей операции.', 'המתינו לסיום הפעולה הנוכחית.'),
    'Select an active native tile in Objects.': (
        'В разделе «Объекты» выберите активный тайл в исходном разрешении.',
        'בחרו אריח פעיל ברזולוציית המקור בדף העצמים.'),
    'Select one measured mask in Objects → Features.': (
        'Выберите одну измеренную маску в «Объекты → Признаки».',
        'בחרו מסכה מדודה אחת בעצמים ← מאפיינים.'),
    'Select measured objects in Objects → Features.': (
        'Выберите измеренные объекты в «Объекты → Признаки».',
        'בחרו עצמים מדודים בעצמים ← מאפיינים.'),
    'Selected in Objects · {tile}': ('В «Объектах» выбран тайл {tile}', 'האריח שנבחר בעצמים · {tile}'),
    'Layers…': ('Слои…', 'שכבות…'),
    'Source layers': ('Слои снимка', 'שכבות תמונת המקור'),
    'Tile layers': ('Слои тайла', 'שכבות האריח'),
    'TIFF stacks': ('Стеки TIFF', 'ערימות TIFF'),
    'Recipes…': ('Рецепты…', 'מתכונים…'),
    'Open TIFF from disk': ('Открыть TIFF с диска', 'פתיחת TIFF מהדיסק'),
    'Compare filters, background and threshold on a copy.': (
        'Сравнить фильтры, фон и порог на копии.', 'השוואת מסננים, רקע וסף על עותק.'),
    'Inspect series, C/Z/T, projections and profiles.': (
        'Просмотреть серии, C/Z/T, проекции и профили.', 'הצגת סדרות, C/Z/T, היטלים ופרופילים.'),
    'Check a sequence and run it on project images.': (
        'Проверить шаги и обработать снимки проекта.', 'בדיקת רצף צעדים והפעלתו על תמונות הפרויקט.'),
    'View a stack without importing it into the project.': (
        'Просмотреть стек без импорта в проект.', 'צפייה בערימה ללא ייבוא לפרויקט.'),
    'Measure multiple channels, lines and areas.': (
        'Измерить несколько каналов, линии и области.', 'מדידת כמה ערוצים, קווים ושטחים.'),
    'Inspect a draft mask on the active tile.': (
        'Проверить черновик маски на активном тайле.', 'בדיקת טיוטת מסכה באריח הפעיל.'),
    'Open the manual editor and its split tools.': (
        'Перейти к ручной разметке и разделению масок.', 'מעבר לסימון ידני ולפיצול מסכות.'),
    'Repeat measurements on exact masks.': (
        'Повторить измерения по точным маскам.', 'מדידה חוזרת של מסכות מדויקות.'),
    'Check the axis, widths and skeleton graph.': (
        'Проверить ось, ширину и граф скелета.', 'בדיקת הציר, הרוחב וגרף השלד.'),
    'View versions, filter rows or export a table.': (
        'Посмотреть версии, отобрать строки или выгрузить таблицу.', 'הצגת גרסאות, סינון שורות או ייצוא טבלה.'),
    'Select images for processing.': ('Выбрать снимки для обработки.', 'בחירת תמונות לעיבוד.'),
    'Set the channel, scale and tiling parameters.': (
        'Задать канал, масштаб и параметры нарезки.', 'הגדרת ערוץ, קנה מידה וחלוקה לאריחים.'),
    'Review the map and edit native pixels.': (
        'Проверить карту и править исходные пиксели.', 'בדיקת המפה ועריכת פיקסלים ברזולוציית המקור.'),
    'Select measured masks or find objects.': (
        'Выбрать измеренные маски или найти объекты.', 'בחירת מסכות מדודות או חיפוש עצמים.'),
    'Review predictions, classes and model quality.': (
        'Проверить прогнозы, классы и качество моделей.', 'בדיקת חיזויים, מחלקות ואיכות מודלים.'),
    'Open the searchable application guide.': (
        'Открыть руководство с поиском.', 'פתיחת מדריך היישום עם חיפוש.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})


@dataclass(frozen=True)
class Command:
    key: str
    name: str
    section: str
    purpose: str
    help_key: str
    aliases: str

    def matches(self, query):
        words = [tr(label, lang) for label in (self.name, self.section, self.purpose)
                 for lang in ('en', 'ru', 'he')]
        index = _normalize(' '.join([self.aliases, *words]))
        return all(token in index for token in _normalize(query).split())


def _normalize(text):
    text = unicodedata.normalize('NFKC', text).casefold().replace('ё', 'е')
    return ''.join(ch if ch.isalnum() else ' ' for ch in text)


_FILTERS = ('otsu li triangle yen rolling ball gaussian top hat filter threshold binary particle morphology '
            'порог маска морфология частицы гаусс медиана отверстия фон компоненты סף מורפולוגיה סינון חלקיקים')
COMMANDS = (
    Command('source', 'Source layers', 'SoLoImage', 'Compare filters, background and threshold on a copy.',
            'classic_layers', _FILTERS),
    Command('stack', 'TIFF stacks', 'SoLoImage', 'Inspect series, C/Z/T, projections and profiles.',
            'stack_viewer', 'hyperstack z project depth time series срез глубина время проекция стек זמן עומק היטל'),
    Command('recipes', 'Recipes…', 'SoLoImage', 'Check a sequence and run it on project images.',
            'recipes', 'batch macro recorder repeat recipe запись сценарий серия рецепт макрос пакет הקלטה אצווה'),
    Command('disk', 'Open TIFF from disk', 'SoLoImage', 'View a stack without importing it into the project.',
            'stack_viewer', 'external series tiff внешний файл стек קובץ חיצוני'),
    Command('regions', 'Regions…', 'Подготовка', 'Measure multiple channels, lines and areas.',
            'roi_manager', 'roi manager imagej zip scale bar profile histogram область профиль гистограмма масштаб אזור סרגל היסטוגרמה'),
    Command('tile', 'Tile layers', 'Objects', 'Inspect a draft mask on the active tile.', 'classic_layers', _FILTERS),
    Command('manual', 'Masks', 'Objects', 'Open the manual editor and its split tools.',
            'mask_start', 'draw split by markers watershed brush more tools другие инструменты '
            'разделить по маркерам маркеры водораздел кисть פיצול לפי סמנים כלים נוספים'),
    Command('auto', 'Find and measure objects', 'Objects', 'Select measured masks or find objects.',
            'object_workspace', 'automatic yolo segmentation авто поиск сегментация אוטומטי'),
    Command('measure', 'Measure selected…', 'Objects', 'Repeat measurements on exact masks.',
            'mask_measurements', 'feret area circularity intensity фере площадь яркость круглость שטח עוצמה'),
    Command('fiber', 'Fiber…', 'Objects', 'Check the axis, widths and skeleton graph.',
            'fiber_analysis', 'skeleton straighten width length волокно длина ширина развертка скелет סיב אורך רוחב'),
    Command('reports', 'Measurements', 'Результаты', 'View versions, filter rows or export a table.',
            'mask_measurements', 'feret csv excel xlsx reports фере экспорт отчеты результаты דוחות ייצוא'),
    Command('data', 'Data', 'SoLoData', 'Select images for processing.', 'sources',
            'import add sources импорт добавить исходник ייבוא'),
    Command('prepare', 'Подготовка', 'SoLoData', 'Set the channel, scale and tiling parameters.', 'preparation',
            'preview calibration routing protection калибровка нарезка защита предпросмотр כיול תצוגה'),
    Command('tiles', 'Тайлы', 'SoLoData', 'Review the map and edit native pixels.', 'tiles',
            'exclude tile edit map исключить править карта עריכה מפה'),
    Command('models', 'Models', 'SoLoData', 'Review predictions, classes and model quality.', 'models_workspace',
            'train classifier forest sam training обучение классификатор обучение אימון סיווג'),
    Command('help', 'Help', 'SoLoData', 'Open the searchable application guide.', 'soloimage',
            'manual shortcuts f1 руководство клавиши עזרה'),
)


def current_tile(host):
    review = host.segmentation_review
    record, dataset = review.record, host.selected_dataset()
    if (dataset and review.dataset and review.dataset.get('id') == dataset.get('id')
            and not host._dataset_error and record and not record.get('excluded') and record.get('native_filename')):
        return dataset, record
    return None, None


def open_layers(host, *, source=None, channel=0, plane=0, settings=None):
    if host._busy or host._archiving or host._reload_required or not host._project_selected:
        return
    from .classic_dialog import open_source_layers, open_tile_layers
    if source is not None:
        open_source_layers(host, source, channel, plane, settings=settings)
        return
    dataset, record = current_tile(host)
    if record:
        open_tile_layers(host, host.project, dataset, record)
    else:
        host.statusBar().showMessage(tr('Select an active native tile in Objects.'), 8000)


class SoLoImage(Q.QWidget):
    """Select a plane locally. Existing project settings and checked batches stay intact."""

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setProperty('helpKey', 'soloimage')
        body = Q.QVBoxLayout(self)
        body.setContentsMargins(0, 8, 0, 0)
        context = Q.QHBoxLayout()
        self.source = Q.QComboBox()
        self.source.setMinimumContentsLength(12)
        self.source.setSizeAdjustPolicy(Q.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.channel, self.plane = ParameterSpinBox(), ParameterSpinBox()
        for widget, label in ((self.source, 'Source image'), (self.channel, 'Source channel'), (self.plane, 'Slice / frame')):
            caption = Q.QLabel(tr(label))
            caption.setBuddy(widget)
            widget.setAccessibleName(caption.text())
            widget.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
            context.addWidget(caption)
            context.addWidget(widget, int(widget is self.source))
        context.addWidget(help_label('soloimage'))
        body.addLayout(context)
        self.metadata = host._note('')
        self.metadata.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        body.addWidget(self.metadata)
        self.query = Q.QLineEdit()
        self.query.setPlaceholderText(tr('Find a command · Ctrl+Shift+P'))
        self.query.setAccessibleName(tr('Find a command…'))
        self.query.setClearButtonEnabled(True)
        body.addWidget(attach_help(self.query, 'soloimage'))
        self.table = configure_table(Q.QTableWidget(0, 3))
        self.table.setAccessibleName(tr('Image tools'))
        self.table.setHorizontalHeaderLabels([tr(key) for key in ('Command', 'Workspace', 'Command description')])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(Q.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(Q.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(Q.QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(Q.QHeaderView.ResizeMode.Interactive)
        header.setMinimumSectionSize(72)
        header.resizeSection(2, 240)
        header.setStretchLastSection(True)
        for column in (0, 1):
            self.table.horizontalHeaderItem(column).setToolTip(
                tr('Drag the header divider to resize. Double-click it to fit.'))
        self._widths = {}
        self._fitting = False
        header.sectionResized.connect(self._remember_width)
        self.table.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.table.verticalScrollBar().setAccessibleName(tr('Image tools'))
        self.query.installEventFilter(self)
        self.table.installEventFilter(self)
        self._scroll_style = None
        body.addWidget(self.table, 1)
        footer = Q.QHBoxLayout()
        self.status = host._note('')
        self.status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        footer.addWidget(self.status, 1)
        self.guide = Q.QPushButton(tr('Help'))
        self.go = Q.QPushButton(tr('Open tool'))
        self.go.setProperty('primary', True)
        footer.addWidget(self.guide)
        footer.addWidget(self.go)
        body.addLayout(footer)
        self.source.currentIndexChanged.connect(self._plane_limits)
        self.query.textChanged.connect(self._search)
        self.query.returnPressed.connect(self.run)
        self.table.currentCellChanged.connect(self._selection)
        self.table.itemActivated.connect(self.run)
        self.go.clicked.connect(self.run)
        self.guide.clicked.connect(lambda: host.show_help(self.table.property('helpKey')))
        self.matches = []
        self._context = None
        self._pending_scroll = None
        self._search()

    def _remember_width(self, column, old, width):
        if column < 2 and not self._fitting and old > 0:
            self._widths[column] = width

    def _fit_columns(self):
        # Ignore the filtered subset when deciding initial sizes. Manual widths
        # remain in effect across project refreshes and language rebuilds.
        self._fitting = True
        try:
            for column in (0, 1):
                if column in self._widths:
                    self.table.setColumnWidth(column, self._widths[column])
                elif not self.query.text():
                    self.table.resizeColumnToContents(column)
        finally:
            self._fitting = False

    def _style_scrollbar(self):
        dark = self.host._dark
        if dark == self._scroll_style:
            return
        self._scroll_style = dark
        track, grip, hover = (('#20323e', '#89b2ce', '#77d6c5') if dark else
                              ('#e4ecf2', '#526f86', '#116c62'))
        self.table.verticalScrollBar().setStyleSheet(f"""
            QScrollBar:vertical {{ background: {track}; width: 18px; margin: 0; }}
            QScrollBar::handle:vertical {{ background: {grip}; min-height: 28px;
                border-radius: 6px; margin: 3px; }}
            QScrollBar::handle:vertical:hover {{ background: {hover}; }}
            QScrollBar::handle:vertical:disabled {{ background: transparent; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Type.KeyPress and self.matches:
            key = QtCore.Qt.Key
            modifiers = QtCore.Qt.KeyboardModifier
            plain = event.modifiers() == modifiers.NoModifier
            current = self.table.currentRow()
            target = None
            if watched is self.query and plain:
                step = max(1, self.table.viewport().height() // max(1, self.table.rowHeight(0)))
                delta = {key.Key_Up: -1, key.Key_Down: 1, key.Key_PageUp: -step, key.Key_PageDown: step}
                if event.key() in delta:
                    target = current + delta[event.key()]
            # Keep ordinary Home and End for editing the search text.
            if ((watched is self.table and plain)
                    or (watched is self.query and event.modifiers() == modifiers.ControlModifier)):
                target = {key.Key_Home: 0, key.Key_End: len(self.matches)-1}.get(event.key(), target)
            if target is not None:
                row = max(0, min(target, len(self.matches)-1))
                self.table.setCurrentCell(row, 0)
                self.table.scrollToItem(self.table.item(row, 0))
                return True
        return super().eventFilter(watched, event)

    def _source(self):
        ident = self.source.currentData()
        return next((s for s in self.host.project.sources if s.get('id') == ident), None)

    def capture(self):
        command = self._command()
        return (self.source.currentData(), self.channel.value(), self.plane.value(), self.query.text(),
                dict(self._widths), command.key if command else None, self._pending_scroll or self._scroll_position())

    def restore(self, state):
        source, channel, plane, query, self._widths, key, position = state
        self.refresh()
        if source is not None and self.source.findData(source) >= 0:
            self.source.setCurrentIndex(self.source.findData(source))
            self.channel.setValue(channel)
            self.plane.setValue(plane)
        self.query.setText(query)
        for row, command in enumerate(self.matches):
            if command.key == key:
                self.table.setCurrentCell(row, 0)
                break
        self._pending_scroll = position
        if self.isVisible():
            self._restore_scroll()

    def _scroll_position(self):
        return (self.table.horizontalScrollBar().value(), self.table.verticalScrollBar().value())

    def _restore_scroll(self):
        if self._pending_scroll is not None:
            x, y = self._pending_scroll
            self._pending_scroll = None
            self.table.doItemsLayout()
            self.table.horizontalScrollBar().setValue(x)
            self.table.verticalScrollBar().setValue(y)

    def showEvent(self, event):
        super().showEvent(event)
        self._restore_scroll()

    def refresh(self):
        host = self.host
        fields = host._settings_fields
        context = (host.project.path, host._preview_source_id, fields['channel'].value(), fields['plane'].value())
        restore = context == self._context
        wanted = self.source.currentData() if restore else host._preview_source_id
        channel, plane = (self.channel.value(), self.plane.value()) if restore else context[2:]
        self._context = context
        with QtCore.QSignalBlocker(self.source):
            self.source.clear()
            if host._project_selected:
                for n, source in enumerate(host.project.sources, 1):
                    self.source.addItem(source_display_name(source, n), source['id'])
            self.source.setCurrentIndex(max(0, self.source.findData(wanted)))
        self._plane_limits()
        self.channel.setValue(channel)
        self.plane.setValue(plane)

    def _plane_limits(self, *_):
        source = self._source() or {}
        self.source.setEnabled(bool(source))
        for field, key in ((self.channel, 'channels'), (self.plane, 'plane_count')):
            field.setRange(0, max(0, int(source.get(key) or 1) - 1))
            field.setEnabled(field.maximum() > 0)
        self.source.setToolTip(source.get('path', ''))
        self.metadata.setText('  ·  '.join([source.get('axes', ''), ' × '.join(map(str, source.get('shape', ()))),
                                          source.get('dtype', '')]) if source else tr('Add a source image on the Data page.'))
        self._search()

    def _reason(self, key):
        host = self.host
        if key == 'help':
            return ''
        if host._busy or host._archiving or host.process is not None:
            return tr('Wait for the current operation to finish.')
        if host._reload_required:
            return tr('The project could not be reloaded. Reopen it before making changes.')
        if key == 'disk':
            return ''
        if key in ('source', 'stack', 'regions'):
            source = self._source()
            if not source:
                return tr('Add a source image on the Data page.')
            path = Path(source['path'])
            if not path.is_file():
                return tr('This source file is unavailable.')
            if key == 'stack' and path.suffix.lower() not in ('.tif', '.tiff'):
                return tr('Open TIFF from disk')
        if key == 'recipes' and not self.source.count():
            return tr('Add a source image on the Data page.')
        if key == 'tile' and (not host._project_selected or not current_tile(host)[1]):
            return tr('Select an active native tile in Objects.')
        if key in ('fiber', 'measure'):
            page = host.objects_page
            if key == 'fiber' and (not row_key(page.current_row()) or len(page.queue) > 1):
                return tr('Select one measured mask in Objects → Features.')
            if not row_key(page.current_row()):
                return tr('Select measured objects in Objects → Features.')
        return ''

    def _command(self):
        row = self.table.currentRow()
        return self.matches[row] if 0 <= row < len(self.matches) else None

    def _search(self, *_):
        previous = self._command()
        position = self._scroll_position()
        self._style_scrollbar()
        old = self.matches
        self.matches = [c for c in COMMANDS if c.matches(self.query.text())]
        with QtCore.QSignalBlocker(self.table):
            self.table.setRowCount(len(self.matches))
            for row, command in enumerate(self.matches):
                reason = self._reason(command.key)
                for col, text in enumerate((tr(command.name), tr(command.section), reason or tr(command.purpose))):
                    item = Q.QTableWidgetItem(text)
                    if col == 0:
                        item.setIcon(tool_icon(self.table, 'help' if reason else 'forward'))
                    if reason:
                        item.setForeground(self.status.palette().windowText())
                    tooltip = [text, tr(command.purpose), reason]
                    item.setToolTip('\n'.join(dict.fromkeys(filter(None, tooltip))))
                    self.table.setItem(row, col, item)
            if self.matches:
                self.table.setCurrentCell(self.matches.index(previous) if previous in self.matches else 0, 0)
        self._fit_columns()
        if previous and old == self.matches:
            self.table.horizontalScrollBar().setValue(position[0])
            self.table.verticalScrollBar().setValue(position[1])
        elif self.matches:
            self.table.scrollToItem(self.table.currentItem())
        self._selection()

    def _selection(self, *_):
        command = self._command()
        key = command.help_key if command else 'soloimage'
        for widget in (self.table, self.go, self.guide):
            widget.setProperty('helpKey', key)
        if not command:
            self.status.setText(tr('No commands found. Try another term.'))
            self.go.setEnabled(False)
            return
        reason = self._reason(command.key)
        self.go.setEnabled(not reason)
        hint = tr(command.purpose)
        if not reason and command.key == 'tile':
            hint = tr('Selected in Objects · {tile}', tile=current_tile(self.host)[1]['filename'])
        self.status.setText((hint + ' ' + reason).strip())

    def run(self, *_):
        command = self._command()
        if not command or self._reason(command.key):
            self._selection()
            return
        try:
            self._open(command.key)
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            self.host._error(error)

    def _open(self, key):
        host = self.host
        source, channel, plane = self._source(), self.channel.value(), self.plane.value()
        if key in ('source', 'tile'):
            open_layers(host, source=source if key == 'source' else None, channel=channel, plane=plane)
        elif key in ('stack', 'disk', 'recipes'):
            if key == 'recipes':
                from .recipe_dialog import RecipeDialog
                dialog = RecipeDialog(host, host.project, channel, plane)
            else:
                from .stack_dialog import StackDialog
                dialog = StackDialog(host, path=source['path'] if key == 'stack' else None,
                                     project=host.project, channel=channel, plane=plane)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        elif key == 'regions':
            from .roi_manager import open_regions
            open_regions(host, path=source['path'], channel=channel, plane=plane)
        elif key in ('manual', 'auto'):
            host.sidebar.setCurrentRow(OBJECTS)
            host.object_modes.setCurrentIndex(MASKS)
            host.objects_page.masks.select_mode('manual' if key == 'manual' else 'auto')
        elif key == 'measure':
            host.objects_page.features.measure_button.click()
        elif key == 'fiber':
            host.objects_page.features.fiber_button.click()
        elif key == 'reports':
            host.sidebar.setCurrentRow(RESULTS)
            host.analytics.tabs.setCurrentWidget(host.measurements)
        elif key == 'help':
            host.show_help('soloimage')
        else:
            host.sidebar.setCurrentRow({'data': 0, 'prepare': 1, 'tiles': 2, 'models': MODELS}[key])
