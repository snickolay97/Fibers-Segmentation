"""Contextual guidance for mask annotation. Navigation never executes an editing action."""
from .help import attach_help
from .i18n import register_translations, tr
from .image_controls import tool_icon
from .qt import QtCore, QtWidgets
from .training_publication import measurement_ready


_TEXT = {
    'Select a dataset with active tiles.': (
        'Выберите набор с активными тайлами.', 'בחרו מערך נתונים עם אריחים פעילים.'),
    'More editing options': ('Дополнительные действия', 'פעולות עריכה נוספות'),
    'Manual drawing': ('Ручная разметка', 'ציור ידני'),
    'One object with SAM': ('Один объект с SAM', 'עצם אחד עם SAM'),
    'Automatic masks': ('Автоматическая разметка', 'מסכות אוטומטיות'),
    'Correct a mask': ('Исправление маски', 'תיקון מסכה'),
    'Review masks': ('Проверка масок', 'בדיקת מסכות'),
    'Annotation task': ('Задача разметки', 'משימת התיוג'),
    'Steps': ('Шаги', 'שלבים'),
    'Show me': ('Показать', 'הצגה'),
    'Step {n} of 4': ('Шаг {n} из 4', 'שלב {n} מתוך 4'),
    'Highlight the suggested control without running it.': (
        'Подсветить нужный элемент без выполнения действия.', 'סימון הפקד המתאים בלי להפעיל אותו.'),
    'Check the draft recovery message below before editing.': (
        'Перед правкой проверьте сообщение о восстановлении черновика внизу.',
        'לפני עריכה בדקו את הודעת שחזור הטיוטה למטה.'),
    'First add an image in Data or open a prepared tile.': (
        'Сначала добавьте изображение в разделе «Данные» или откройте подготовленный тайл.',
        'תחילה הוסיפו תמונה בנתונים או פתחו אריח מוכן.'),
    'Wait for the tile to open. If it fails, check the message below.': (
        'Дождитесь открытия тайла. При ошибке прочтите сообщение внизу.',
        'המתינו לפתיחת האריח. במקרה שגיאה בדקו את ההודעה למטה.'),
    'Check the channel, plane and area, then apply the region.': (
        'Проверьте канал, плоскость и границы. Нажмите «Открыть область».',
        'בדקו את הערוץ, המישור והגבולות ופתחו את האזור.'),
    'Draw a contour around one object, or choose New object to paint with the brush.': (
        'Нажмите «Нарисовать контур». Чтобы рисовать кистью, выберите «Новый объект».',
        'בחרו בציור קו מתאר סביב עצם אחד או בעצם חדש לצביעה במברשת.'),
    'Click along the edge. Close with Enter or a double-click. Esc cancels.': (
        'Ставьте точки по краю объекта. Замкните контур двойным щелчком или Enter. Esc отменяет ввод.',
        'לחצו לאורך הגבול. סגרו בלחיצה כפולה או ב־Enter. לביטול לחצו Esc.'),
    'Check the outline, then use it to create the mask.': (
        'Проверьте границу и нажмите «Применить контур», чтобы создать маску.',
        'בדקו את הגבול והחילו את המתאר ליצירת מסכה.'),
    'Paint inside the object with Brush (B). Eraser (E) removes excess pixels.': (
        'Закрасьте объект кистью (B). Лишние пиксели уберите ластиком (E).',
        'צבעו את העצם במברשת (B). הסירו פיקסלים מיותרים במחק (E).'),
    'Select a mask in the list. On a measured tile you can also import existing masks.': (
        'Выберите маску в списке. Для измеренного тайла можно импортировать маски из измерений.',
        'בחרו מסכה ברשימה. באריח שנמדד אפשר גם לייבא מסכות מהמדידות.'),
    'There are no masks here yet. Draw one or choose another region.': (
        'Здесь ещё нет масок. Нарисуйте первую или выберите другую область.',
        'עדיין אין מסכות. ציירו אחת או בחרו אזור אחר.'),
    'Select the object in the list. Add pixels with Brush (B) or remove them with Eraser (E).': (
        'Выберите объект в списке. Кисть (B) добавляет пиксели, ластик (E) убирает.',
        'בחרו עצם ברשימה. הוסיפו פיקסלים במברשת (B) או הסירו אותם במחק (E).'),
    'Choose interactive prompts in SAM mode for a single object.': (
        'Для одного объекта выберите интерактивный режим SAM.',
        'לעצם בודד בחרו במצב הנחיות אינטראקטיביות של SAM.'),
    'Choose a SAM1 model for automatic masks, then select AMG or AIS if available.': (
        'Выберите модель SAM1. В поле «Режим SAM» выберите AMG или доступный AIS.',
        'בחרו מודל SAM1 ובמצב SAM בחרו AMG או AIS אם זמין.'),
    'Choose a model and use its installed weights. For setup, open the Model tab.': (
        'Выберите модель и нажмите «Выбрать установленные веса». Настройки находятся на вкладке «Модель».',
        'בחרו מודל ואת המשקולות המותקנות שלו. להגדרות פתחו את לשונית המודל.'),
    'Choose SAM + and click inside one object, or drag a SAM box around it.': (
        'Выберите SAM + и щёлкните внутри объекта или обведите его рамкой SAM.',
        'בחרו SAM + ולחצו בתוך עצם אחד או גררו סביבו מלבן SAM.'),
    'Generate masks for the region, then check each proposal separately.': (
        'Нажмите «Построить маску» для всей области. Затем проверьте каждое предложение отдельно.',
        'הפיקו מסכות לאזור ובדקו כל הצעה בנפרד.'),
    'Generate a mask from your points or box. For errors, see the message below.': (
        'Нажмите «Построить маску» для выбранных точек или рамки. При ошибке прочтите сообщение внизу.',
        'הפיקו מסכה מהנקודות או מהמלבן. במקרה שגיאה בדקו את ההודעה למטה.'),
    'Wait for SAM. To stop, use Cancel SAM on the Model tab.': (
        'Дождитесь расчёта. Остановить его можно кнопкой «Отменить SAM» на вкладке «Модель».',
        'המתינו ל־SAM. לעצירה בחרו בביטול SAM בלשונית המודל.'),
    'Check the cyan mask. Use SAM − on excess areas or add the proposal to the draft.': (
        'Проверьте голубую маску. Отметьте лишнее точкой SAM − или нажмите «Добавить в черновик».',
        'בדקו את המסכה בתכלת. סמנו שטח מיותר בעזרת SAM − או הוסיפו את ההצעה לטיוטה.'),
    'Check this proposal. Add it to the draft or reject it before continuing.': (
        'Проверьте предложение. Добавьте его в черновик или отклоните.',
        'בדקו את ההצעה. הוסיפו אותה לטיוטה או דחו אותה.'),
    'The proposal is hidden. Show the SAM mask to inspect its edges.': (
        'Предложение скрыто. Нажмите «Показать маску SAM», чтобы проверить края.',
        'ההצעה מוסתרת. הציגו את מסכת SAM כדי לבדוק את גבולותיה.'),
    'This shape is excluded. Resolve the crossing before confirming the mask.': (
        'Маска исключена. Разберитесь с пересечением перед подтверждением.',
        'המסכה מוחרגת. פתרו את ההצטלבות לפני האישור.'),
    'Check the edges. Confirm mask for shape alone, or choose a class for measurements.': (
        'Проверьте края. Для обучения по форме нажмите «Подтвердить маску». Для измерений выберите класс.',
        'בדקו את הגבול. לאימון על הצורה בלבד אשרו מסכה. למדידות בחרו מחלקה.'),
    'Check the outline and selected class, then confirm both.': (
        'Проверьте контур и выбранный класс. Нажмите «Подтвердить маску и класс».',
        'בדקו את המתאר ואת המחלקה שנבחרה ואשרו את שניהם.'),
    'Shape confirmed. To include the class, select it and confirm both.': (
        'Форма подтверждена. Чтобы учесть класс, выберите его и подтвердите вместе с маской.',
        'הצורה אושרה. כדי לכלול מחלקה בחרו בה ואשרו את שתיהן.'),
    'Choose a task above the image. Draw by hand or select a SAM task to use a model.': (
        'Выберите задачу над изображением. Рисуйте вручную или выберите разметку с SAM, чтобы использовать модель.',
        'בחרו משימה מעל התמונה. ציירו ביד או בחרו משימה עם SAM לשימוש במודל.'),
    'How to start': ('С чего начать', 'איך מתחילים'),
    'Choose a region containing one object. X and Y locate the top left corner. Width and height are in image pixels.': (
        'Выберите участок с одним объектом. X и Y задают левый верхний угол. Ширина и высота указаны в пикселях снимка.',
        'בחרו אזור עם עצם אחד. X ו־Y קובעים את הפינה השמאלית העליונה. הרוחב והגובה נמדדים בפיקסלים של התמונה.'),
    'Outline an object': ('Обвести объект', 'הקפת עצם'),
    'Click around its edge and press Enter. Check the outline and apply it.': (
        'Поставьте точки вдоль края и нажмите Enter. Проверьте границу и примените контур.',
        'לחצו לאורך הגבול ולחצו Enter. בדקו את המתאר והחילו אותו.'),
    'Paint a mask': ('Закрасить кистью', 'צביעת מסכה'),
    'Choose New object for each separate mask. Brush adds pixels and Eraser removes them.': (
        'Для каждой маски нажимайте «Новый объект». Кисть добавляет пиксели, ластик убирает.',
        'בחרו עצם חדש לכל מסכה. המברשת מוסיפה פיקסלים והמחק מסיר אותם.'),
    'SAM + marks the object. SAM − marks what to leave out. For nearby objects try a tight box around just one.': (
        'SAM + отмечает сам объект. SAM − исключает лишнее. Если объекты рядом, обведите один из них тесной рамкой.',
        'סמנו את העצם בעזרת SAM + ואת מה שיש להסיר בעזרת SAM −. לעצמים סמוכים נסו מלבן צמוד סביב עצם אחד.'),
    'AMG samples points across the region. AIS needs a compatible decoder. Check each proposed mask before accepting it.': (
        'AMG ищет объекты по сетке точек. Для AIS нужен совместимый декодер. Проверьте каждое предложение перед добавлением.',
        'AMG דוגם נקודות ברחבי האזור. AIS דורש מפענח תואם. בדקו כל הצעה לפני הוספה.'),
    'Choose a saved region or import measurement masks from Dataset. Editing a draft does not change the original image.': (
        'Откройте сохранённую область или импортируйте маски измерений на вкладке «Датасет». Правки черновика сохраняют исходный снимок.',
        'פתחו אזור שמור או ייבאו מסכות ממדידות בלשונית ״מערך נתונים״. עריכת הטיוטה אינה משנה את התמונה המקורית.'),
    'Save the draft (Ctrl+S). Publishing to measurements is a separate action.': (
        'Сохраните черновик (Ctrl+S). Перенос в измерения выполняется отдельно.',
        'שמרו טיוטה (Ctrl+S). פרסום למדידות הוא פעולה נפרדת.'),
    'Review the next object or publish reviewed objects from Dataset when ready.': (
        'Проверьте следующий объект. Для переноса проверенных объектов в измерения откройте «Датасет».',
        'בדקו את העצם הבא. כשתהיו מוכנים פרסמו עצמים שנבדקו למדידות בלשונית ״מערך נתונים״.'),
    'Review the next object or export TIFF annotations from Dataset.': (
        'Проверьте следующий объект или экспортируйте разметку TIFF на вкладке «Датасет».',
        'בדקו את העצם הבא או ייצאו תיוגי TIFF מלשונית ״מערך נתונים״.'),
}
register_translations({k: v[0] for k, v in _TEXT.items()}, hebrew={k: v[1] for k, v in _TEXT.items()})


def disclosure(title, topic):
    button = QtWidgets.QToolButton()
    button.setText(title)
    button.setCheckable(True)
    button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    arrows = QtCore.Qt.ArrowType
    button.setArrowType(arrows.DownArrow)
    button.toggled.connect(lambda opened: button.setArrowType(arrows.UpArrow if opened else arrows.DownArrow))
    return attach_help(button, topic)


class MaskGuide(QtWidgets.QWidget):
    """Follow the current editing state and reveal the relevant control on request."""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.ready = False
        self.empty_mask = False
        self.correction = None
        self.task = QtWidgets.QComboBox()
        self.task.setAccessibleName(tr('Annotation task'))
        self.task.setToolTip(tr('Choose a task above the image. Draw by hand or select a SAM task to use a model.'))
        for key, icon, label in (
                ('manual', 'contour', 'Manual drawing'), ('sam', 'positive', 'One object with SAM'),
                ('auto', 'run', 'Automatic masks'), ('correct', 'edit', 'Correct a mask'),
                ('review', 'apply', 'Review masks')):
            self.task.addItem(tool_icon(editor, icon), tr(label), key)
        self.toggle = disclosure(tr('Steps'), 'mask_start')
        self.toggle.setChecked(True)
        self.step = QtWidgets.QLabel()
        self.step.setObjectName('sectionTitle')
        self.hint = QtWidgets.QLabel()
        self.hint.setWordWrap(True)
        self.hint.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.show_button = QtWidgets.QPushButton(tr('Show me'))
        self.show_button.setAutoDefault(False)
        self.show_button.setProperty('buttonIcon', 'pointer')
        self.show_button.setIcon(tool_icon(editor, 'pointer'))
        self.show_button.setToolTip(tr('Highlight the suggested control without running it.'))
        if editor.embedded:
            # The workspace chooses manual or SAM. The SAM mode field then
            # chooses between interactive and automatic proposals.
            self.task.setParent(self)
            self.task.hide()
            column = QtWidgets.QVBoxLayout(self)
            column.setContentsMargins(0, 4, 0, 0)
            row = QtWidgets.QHBoxLayout()
            column.addLayout(row)
            row.addWidget(self.toggle)
            row.addWidget(self.step, 1)
            row.addWidget(self.show_button)
            column.addWidget(self.hint)
        else:
            row = QtWidgets.QHBoxLayout(self)
            for widget in (self.task, self.toggle, self.step, self.hint, self.show_button):
                row.addWidget(widget, int(widget is self.hint))
        row.setContentsMargins(0, 2, 0, 2)
        self.toggle.toggled.connect(self.refresh)
        self.show_button.clicked.connect(self.reveal)
        self.highlight = QtWidgets.QFrame(self)
        self.highlight.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.highlight.setStyleSheet('border: 3px solid #ee911b; border-radius: 5px; background: transparent;')
        self.highlight.hide()
        self.timeout = QtCore.QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.highlight.hide)
        self.reveal_timer = QtCore.QTimer(self)
        self.reveal_timer.setSingleShot(True)
        self.reveal_timer.timeout.connect(self._highlight_target)

    def connect_editor(self):
        e = self.editor
        self.ready = True
        self.tools = {b.defaultAction().data(): b for b in e._draft_tools.findChildren(QtWidgets.QToolButton)
                      if b.defaultAction()}
        self.task.currentIndexChanged.connect(self.choose_task)
        self.task.activated.connect(self.activate_task)
        if not e.embedded:
            e.sam_heading.toggled.connect(e.model_options.setVisible)
            e.sam_heading.setToolTip(tr('SAM mode'))
            e.sam_heading.setChecked(e.sam_mode.currentData() != 'interactive')
            e.model_options.setVisible(e.sam_heading.isChecked())
            e.sam_profile.currentIndexChanged.connect(lambda: e.sam_heading.setChecked(True))
        e.tabs.currentChanged.connect(self.tab_changed)
        e.sam_mode.currentIndexChanged.connect(self.follow_mode)
        self.refresh()

    def add_intro(self, layout):
        self.intro = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(self.intro)
        box.setContentsMargins(0, 6, 0, 6)
        self.tips = []
        for icon in ('contour', 'edit'):
            heading = QtWidgets.QLabel()
            heading.setObjectName('sectionTitle')
            glyph = QtWidgets.QLabel()
            glyph.setPixmap(tool_icon(self.editor, icon).pixmap(20, 20))
            line = QtWidgets.QHBoxLayout()
            line.addWidget(glyph)
            line.addWidget(heading, 1)
            box.addLayout(line)
            detail = QtWidgets.QLabel()
            detail.setWordWrap(True)
            detail.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
            box.addWidget(detail)
            self.tips.append((glyph, heading, detail))
        layout.addWidget(self.intro)

    def update_intro(self, task):
        e = self.editor
        visible = self.toggle.isChecked() and not e.objects.count() and not e._proposals and not e.recovery_pending
        self.intro.setVisible(visible)
        if not visible:
            return
        rows = [('How to start', 'Choose a region containing one object. X and Y locate the top left corner. Width and height are in image pixels.')]
        if e.session:
            if task == 'manual':
                rows = [('Outline an object', 'Click around its edge and press Enter. Check the outline and apply it.'),
                        ('Paint a mask', 'Choose New object for each separate mask. Brush adds pixels and Eraser removes them.')]
            else:
                details = {
                    'sam': 'SAM + marks the object. SAM − marks what to leave out. For nearby objects try a tight box around just one.',
                    'auto': 'AMG samples points across the region. AIS needs a compatible decoder. Check each proposed mask before accepting it.',
                }
                rows = [('How to start', details.get(task, 'Choose a saved region or import measurement masks from Dataset. Editing a draft does not change the original image.'))]
        for index, (glyph, heading, detail) in enumerate(self.tips):
            for widget in (glyph, heading, detail):
                widget.setVisible(index < len(rows))
            if index < len(rows):
                heading.setText(tr(rows[index][0]))
                detail.setText(tr(rows[index][1]))

    def tab_changed(self, index):
        if index == 1:
            self.editor.sam_heading.setChecked(True)
        self.refresh()

    def select(self, key):
        self.task.setCurrentIndex(self.task.findData(key))

    def follow_tool(self, tool):
        if tool in ('positive', 'negative', 'box'):
            self.select('sam')
            self.editor.sam_heading.setChecked(True)
        elif tool in ('paint', 'erase') and self.editor._proposal is None:
            if self.editor.objects.count():
                self.select('correct')
            elif self.editor.annotation_mode != 'deep':
                self.select('manual')

    def follow_mode(self):
        if self.editor.annotation_mode == 'manual':
            return
        if (self.editor.embedded and self.editor.sam_mode.currentData() != 'interactive'
                and self.editor.tools.currentData() in ('positive', 'negative', 'box')):
            self.editor._set_tool('select')
        self.select('sam' if self.editor.sam_mode.currentData() == 'interactive' else 'auto')
        self.refresh()

    def choose_task(self):
        e = self.editor
        e.tabs.setCurrentIndex(0)
        e.sam_heading.setChecked(self.task.currentData() in ('sam', 'auto'))
        self.correction = None
        if e.session and self.task.currentData() == 'correct':
            self.update_object(e.session.objects.get(e.session.selected_id))
        self.refresh()

    def activate_task(self):
        """Leave an unrelated drawing tool only on an explicit user selection."""
        e = self.editor
        if e.viewer.measurement_active or e._split_preview is not None:
            return
        if e.tools.currentData() != 'select':
            e._set_tool('select')
        self.choose_task()

    def update_object(self, obj):
        # Only inspect pixels on a draft refresh, never on a pointer move or SAM redraw.
        self.empty_mask = obj is not None and not obj['mask'].any()
        if self.task.currentData() == 'correct' and obj:
            if self.correction and self.correction[0] == obj['id'] and self.correction[1] != obj.get('revision_id'):
                self.select('review')
            else:
                self.correction = (obj['id'], obj.get('revision_id'))

    def refresh(self):
        if not self.ready:
            return
        e = self.editor
        task = self.task.currentData()
        if not e.embedded:
            self.update_intro(task)
        manual = (e.annotation_mode == 'manual' if e.embedded else task not in ('sam', 'auto'))
        manual = manual or e.viewer.polygon.active
        for button in (e.new_button, e.draw_button):
            button.setVisible(manual and e.session is not None)
        prompts = e.tools.currentData() in ('positive', 'negative', 'box')
        automatic = task in ('sam', 'auto') and e.sam_mode.currentData() != 'interactive'
        if e.embedded:
            deep = e.annotation_mode == 'deep'
            interactive = e.sam_mode.currentData() == 'interactive'
            e._draft_tools.show_prompts(deep and interactive)
            e.auto_preview.setVisible(interactive)
            e.clear_prompts_button.setVisible(interactive)
            e.sam_panel.setTitle('SAM' if interactive else tr('Automatic masks'))
            e.sam_panel.setVisible(deep)
        else:
            e.sam_panel.setVisible(bool(e._proposals) or prompts or automatic or bool(e.points or e.box))
        self.task.setEnabled(not e.recovery_pending)
        for widget in (self.step, self.hint, self.show_button):
            widget.setVisible(self.toggle.isChecked())
        number, text, target = self.suggestion(task)
        if not self.toggle.isChecked() or target is not getattr(self, 'target', None):
            self.highlight.hide()
        self.target = target
        self.step.setText(tr('Step {n} of 4', n=number))
        self.hint.setText(tr(text))
        self.show_button.setEnabled(target is not None)

    def suggestion(self, task):
        e = self.editor
        if e.recovery_pending:
            return 1, 'Check the draft recovery message below before editing.', e.retry_button
        if not e.session:
            target = e.targets.currentData()
            if not target:
                if e.embedded:
                    return 1, 'Select a dataset with active tiles.', None
                return 1, 'First add an image in Data or open a prepared tile.', None
            if target['kind'] == 'tile':
                return 1, 'Wait for the tile to open. If it fails, check the message below.', e.targets
            return 1, 'Check the channel, plane and area, then apply the region.', e.load_button
        if e.viewer.polygon.closed:
            return 2, 'Check the outline, then use it to create the mask.', e.contour_button
        if e.viewer.polygon.active:
            return 2, 'Click along the edge. Close with Enter or a double-click. Esc cancels.', e.viewer.view
        if e._job is not None or e._preview_queued:
            return 2, 'Wait for SAM. To stop, use Cancel SAM on the Model tab.', e.cancel_button
        if e.annotation_mode != 'manual' and not e.sam_run.isEnabled() and (e._proposal is None or not e.accept_button.isEnabled()):
            return 2, 'Too many points for EfficientSAM. Right-click the extra points or switch models.', e.viewer.view
        if e._proposal is not None:
            if e.sam_mask_visibility.isChecked():
                return 2, 'The proposal is hidden. Show the SAM mask to inspect its edges.', e.sam_mask_visibility
            if (e._proposal_provenance.get('mode', e.sam_mode.currentData()) == 'interactive'
                    and not e._proposal_provenance.get('manually_modified')):
                return 2, 'Check the cyan mask. Use SAM − on excess areas or add the proposal to the draft.', e.accept_button
            return 2, 'Check this proposal. Add it to the draft or reject it before continuing.', e.accept_button

        obj = e.session.objects.get(e.session.selected_id)
        if task in ('sam', 'auto'):
            automatic = e.sam_mode.currentData() != 'interactive'
            if task == 'auto' and not automatic:
                target = e.sam_profile if e.sam_mode.count() == 1 else e.sam_mode
                return 2, 'Choose a SAM1 model for automatic masks, then select AMG or AIS if available.', target
            if task == 'sam' and automatic:
                return 2, 'Choose interactive prompts in SAM mode for a single object.', e.sam_mode
            if not e.sam_checkpoint.text().strip():
                return 2, 'Choose a model and use its installed weights. For setup, open the Model tab.', e.use_installed_weights
            if automatic:
                return 2, 'Generate masks for the region, then check each proposal separately.', e.sam_run
            if not (any(p[2] for p in e.points) or e.box):
                return 2, 'Choose SAM + and click inside one object, or drag a SAM box around it.', self.tools['positive']
            return 2, 'Generate a mask from your points or box. For errors, see the message below.', e.sam_run
        if not obj:
            if task in ('correct', 'review'):
                if e.session.objects or e.session.context.get('dataset_id'):
                    return 2, 'Select a mask in the list. On a measured tile you can also import existing masks.', (
                        e.objects if e.session.objects else e.import_button)
                return 2, 'There are no masks here yet. Draw one or choose another region.', e.draw_button
            return 2, 'Draw a contour around one object, or choose New object to paint with the brush.', e.draw_button
        if obj.get('ambiguous_crossing'):
            return 3, 'This shape is excluded. Resolve the crossing before confirming the mask.', e.ambiguous
        if self.empty_mask:
            return 2, 'Paint inside the object with Brush (B). Eraser (E) removes excess pixels.', self.tools['paint']
        if task == 'correct':
            return 2, 'Select the object in the list. Add pixels with Brush (B) or remove them with Eraser (E).', self.tools['paint']
        if measurement_ready(obj):
            if e._dirty:
                return 4, 'Save the draft (Ctrl+S). Publishing to measurements is a separate action.', e.save_button
            if e.session.context.get('dataset_id'):
                return 4, 'Review the next object or publish reviewed objects from Dataset when ready.', e.publish_button
            return 4, 'Review the next object or export TIFF annotations from Dataset.', e.dataset_export_button
        if obj['class_id'] is not None:
            return 3, 'Check the outline and selected class, then confirm both.', e.confirm_button
        if obj['shape_reviewed']:
            return 4, 'Shape confirmed. To include the class, select it and confirm both.', e.classes
        return 3, 'Check the edges. Confirm mask for shape alone, or choose a class for measurements.', e.shape_button

    def reveal(self):
        e = self.editor
        target = self.target
        if target is None:
            return
        if target is e.load_button:
            e.region_toggle.setChecked(True)
        if target is e.ambiguous:
            e.extra_toggle.setChecked(True)
        if e.model_options.isAncestorOf(target):
            e.sam_heading.setChecked(True)
        for index in range(e.tabs.count()):
            scroll = e.tabs.widget(index)
            if scroll.isAncestorOf(target):
                e.tabs.setCurrentIndex(index)
                break
        # Wait until the newly exposed tab has its final geometry.
        self.reveal_timer.start(0)

    def _highlight_target(self):
        target = self.target
        if target is None or not target.isVisible():
            return
        e = self.editor
        scroll = e.tabs.currentWidget()
        if scroll.isAncestorOf(target):
            scroll.ensureWidgetVisible(target, 8, 12)
        self.highlight.setParent(target)
        self.highlight.setGeometry(target.rect())
        self.highlight.show()
        self.highlight.raise_()
        self.timeout.start(2800)
