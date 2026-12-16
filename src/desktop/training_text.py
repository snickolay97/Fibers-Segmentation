"""Localized controls for native training annotations and local segmentation."""
from .i18n import register_translations

register_translations({
    'Comparison key': 'Метка сравнения',
    'Use the same comparison key for separate attempts on the same object.':
        'Укажите одинаковую метку сравнения для отдельных попыток на одном объекте.',
    'CSV files (*.csv)': 'Файлы CSV (*.csv)',
    'Exporting annotation effort…': 'Экспорт действий разметки…',
    'Exported {rows} annotation attempts to {path}. Skipped versions: {skipped_versions}.':
        'Сохранено попыток разметки: {rows}. Файл: {path}. Пропущено версий: {skipped_versions}.',
    'Loading SAM1 checkpoint': 'Загрузка весов SAM1',
    'Computing SAM1 image embedding': 'Расчёт эмбеддинга изображения SAM1',
    'Predicting SAM1 mask': 'Расчёт маски SAM1',
    'Computing SAM1 automatic proposals': 'Расчёт автоматических предложений SAM1',
    'The selected μSAM checkpoint has no compatible instance decoder.': 'Подходящий декодер экземпляров для выбранных весов μSAM отсутствует.',
    'AIS smoothing must be between 0 and 64 pixels.': 'Сглаживание AIS должно быть в пределах от 0 до 64 пикселей.',
    'Select a tensor-only checkpoint matching the SAM1 profile.': 'Выберите соответствующий профилю SAM1 файл весов, содержащий только тензоры.',
    'Saved annotations restored for this region.': 'Разметка этой области восстановлена из сохранённой версии.',
    '{w} × {h} px': '{w} × {h} пикс.',
    'Drag across the object to draw a SAM box.': 'Протяните рамку вокруг объекта.',
    'EfficientSAM supports up to six points. A box uses two of them.':
        'EfficientSAM принимает до шести точек. Прямоугольник занимает две из них.',
    'Loading EfficientSAM checkpoint': 'Загрузка весов EfficientSAM',
    'Predicting EfficientSAM mask': 'Расчёт маски EfficientSAM',
    'Select the official EfficientSAM ViT-Tiny TorchScript checkpoint.':
        'Выберите официальный файл весов EfficientSAM ViT-Tiny в формате TorchScript.',
    'Tile pixels': 'Пиксели тайла',
    'Processed / active tile': 'Обработанный / активный тайл',
    'Original (no filters)': 'Оригинал (без фильтров)',
    'The selected tile opens automatically. Original pixels use the saved boundaries and active validity mask.':
        'Выбранный тайл открывается автоматически. Для исходных пикселей используются сохранённые границы и активная маска допустимых пикселей.',
    'Choose processed or original tile pixels.': 'Выберите обработанные или исходные пиксели тайла.',
    'Original tiles do not match the saved partition.': 'Исходные тайлы не соответствуют сохранённой нарезке.',
    'Original pixels are unavailable. Restore the project source image or its saved raw tiles.':
        'Исходные пиксели недоступны. Восстановите исходный снимок проекта или сохранённые raw-тайлы.',
    'The source image changed since preparation. Restore the matching source or prepare a new dataset.':
        'Исходный снимок изменился после подготовки. Восстановите соответствующий исходник или подготовьте новый набор.',
    'SAM worker failed: a request is already running.': 'SAM уже выполняет запрос. Дождитесь результата или нажмите «Отменить SAM».',
    'SAM worker failed: session ended unexpectedly.': 'Обработчик SAM неожиданно завершился. Запросите предложение ещё раз.',
    'Use GPU environment': 'Использовать GPU-окружение',
    'SAM mode': 'Режим SAM',
    'SAM 3 setup…': 'Установка SAM 3…',
    'Select SAM 3 model folder': 'Выберите папку модели SAM 3',
    'SAM 3 environment not found. Run tools/install_sam3.ps1 or choose its Worker Python.':
        'Окружение SAM 3 не найдено. Выполните tools/install_sam3.ps1 или выберите Python окружения SAM 3.',
    'SAM 3 weights were not found. Choose the downloaded folder with … or open SAM 3 setup….':
        'Веса SAM 3 не найдены. Выберите папку с весами кнопкой «…» или откройте «Установка SAM 3…».',
    'Loading SAM 3 checkpoint': 'Загрузка весов SAM 3',
    'SAM 3 dependencies are unavailable. Run tools/install_sam3.ps1 and choose the SAM 3 worker.':
        'Зависимости SAM 3 недоступны. Выполните tools/install_sam3.ps1 и выберите окружение SAM 3.',
    'Predicting SAM 3 mask': 'Расчёт маски SAM 3',
    'Select the SAM 3 folder containing model.safetensors, config.json and processor_config.json.':
        'Выберите папку SAM 3 с файлами model.safetensors, config.json и processor_config.json.',
    'Download SAM 3 with tools/sam3_weights.py after obtaining access to facebook/sam3.':
        'После получения доступа к facebook/sam3 загрузите SAM 3 с помощью tools/sam3_weights.py.',
    'SAM 3 checkpoint is missing required tracker parameters.':
        'В выбранных весах SAM 3 отсутствуют обязательные параметры трекера.',
    'GPU environment not found. Run tools/install_sam.ps1 with -Device cuda, or select a CUDA-enabled Worker Python.':
        'GPU-окружение не найдено. Выполните tools/install_sam.ps1 с -Device cuda или выберите Python обработчика с поддержкой CUDA.',
    'GPU environment selected. Choose a model and request a proposal to verify CUDA execution.':
        'GPU-окружение выбрано. Выберите модель и запросите предложение для проверки расчёта на CUDA.',
    'SAM model did not run on the selected device.': 'SAM не выполнил расчёт на выбранном устройстве.',
    'This image needs a full decode larger than 64 MiB. Use an uncompressed TIFF or a prepared native tile.':
        'Этот снимок требует полной распаковки более 64 MiB. Используйте несжатый TIFF или подготовленный native-тайл.',
    'Training annotation editor': 'Редактор обучающей разметки',
    'Training annotation editor…': 'Редактор обучающей разметки…',
    'Channel': 'Канал', 'Plane': 'Плоскость', 'Width': 'Ширина', 'Height': 'Высота',
    'Open native region': 'Открыть область в исходном разрешении',
    'Select object / Pan': 'Выбор объекта / Перемещение',
    'Select / Pan': 'Выбор / Перемещение',
    'More tools': 'Другие инструменты',
    'Annotation tools': 'Инструменты разметки',
    'Exclude pixels from training': 'Исключить пиксели из обучения',
    'Clear pixel exclusion': 'Снять исключение пикселей',
    'SAM positive point': 'SAM: положительная точка', 'SAM negative point': 'SAM: отрицательная точка',
    'SAM box': 'SAM: прямоугольник', 'Width (native px)': 'Толщина (native px)',
    'Draw contour': 'Нарисовать контур', 'Create from contour': 'Создать из контура',
    'Redo': 'Повторить', 'Unclassified': 'Без класса',
    'Confirm reviewed object': 'Подтвердить проверку объекта',
    'Entire valid region reviewed (background is known)': 'Вся допустимая область проверена (фон известен)',
    'Save draft / reviewed annotations': 'Сохранить разметку / черновик',
    'Reopen annotations…': 'Открыть сохранённую разметку…', 'Export reviewed set…': 'Экспорт проверенного набора…',
    'Publish reviewed masks to measurements': 'Передать проверенные маски в измерения',
    'Choose an image or native tile and open a bounded region.':
        'Выберите снимок или native-тайл и откройте ограниченную область.',
    'Choose a native region with each side at most 4096 pixels.': 'Выберите область в исходном разрешении со сторонами до 4096 пикселей.',
    'Restore the excluded tile before annotating it.': 'Верните исключённый тайл перед разметкой.',
    'This native PNG exceeds 32 MP. Annotate a TIFF region instead.': 'Native PNG превышает 32 MP. Размечайте область исходного TIFF.',
    'The region is outside the image.': 'Область выходит за границы изображения.',
    'Native pixels and validity mask must have matching dimensions.': 'Размеры native-пикселей и маски validity должны совпадать.',
    'The image changed. Reopen the region.': 'Изображение изменилось. Откройте область заново.',
    'Reading native region…': 'Чтение области в исходном разрешении…',
    'Native region · {w} × {h} px · {dtype}': 'Область в исходном разрешении · {w} × {h} px · {dtype}',
    'Manual draft. Create a contour or paint a new object. Model confidence never marks it reviewed.':
        'Черновик. Создайте контур или нарисуйте объект кистью. Уверенность модели не означает экспертную проверку.',
    'Close a simple contour with Enter or a double-click first.': 'Сначала замкните простой контур клавишей Enter или двойным щелчком.',
    'Annotations saved: {path}': 'Разметка сохранена: {path}',
    'Open the matching image region first.': 'Сначала откройте соответствующую область изображения.',
    'Choose export parent folder': 'Выберите родительскую папку экспорта',
    'Reviewed training set exported: {path}': 'Проверенный набор экспортирован: {path}',
    'Measurement publication requires an active native tile. TIFF annotations can be saved and exported directly.':
        'Для передачи в измерения откройте активный native-тайл. Разметку TIFF можно сохранять и экспортировать напрямую.',
    'Exact masks published as a new measurement version.': 'Точные маски сохранены в новой версии измерений.',
    'Local SAM proposals (optional)': 'Локальные предложения SAM (необязательно)',
    'Use installed weights': 'Выбрать установленные веса',
    'No installed weights for this profile. Select a local checkpoint with … or use Download official weights….':
        'Для этой модели установленные веса не найдены. Выберите локальный файл кнопкой … или нажмите «Загрузить официальные веса…».',
    'Installed weights selected: {path}. Open a region and request a proposal.':
        'Выбраны установленные веса: {path}. Откройте область и запросите предложение.',
    'Worker Python': 'Python обработчика', 'Checkpoint': 'Веса модели', 'Instance decoder (optional)': 'Instance decoder (необязательно)',
    'Interactive prompts': 'Интерактивные подсказки', 'Get / refine proposal': 'Получить / уточнить предложение',
    'Cancel SAM': 'Отменить SAM', 'Clear prompts': 'Очистить подсказки', 'Accept as draft': 'Принять в черновик',
    'Reject proposal': 'Отклонить предложение', 'Download official weights…': 'Загрузить официальные веса…',
    'Select local model file': 'Выберите локальный файл модели',
    'SAM runs locally. The proposed mask remains unreviewed.': 'SAM работает локально. Предложенная маска остаётся непроверенной.',
    'SAM: {progress}': 'SAM: {progress}',
    'Pink is a model proposal. Review, edit, then accept it as a draft.': 'Розовым показано предложение модели. Проверьте, исправьте и примите его в черновик.',
    'Proposal {n}': 'Предложение {n}', 'Choose model storage folder': 'Выберите папку хранения моделей',
    'Downloading official weights. No image is transmitted.': 'Загрузка официальных весов. Изображения не отправляются.',
    'Official weights saved: {path}': 'Официальные веса сохранены: {path}',
})


register_translations({
    'New object (brush)': 'Новый объект (кисть)',
    'AMG grid per side': 'Сетка AMG по стороне', 'AMG batch size': 'Размер пакета AMG',
    'Open help': 'Открыть справку',
    'Returned: {count} · Omitted by memory limit: {omitted}':
        'Получено: {count} · Пропущено из-за предела памяти: {omitted}',
    'Draft': 'Черновик',
    'Delete selected training object': 'Удалить выбранный обучающий объект',
    'Open a saved annotation inside the selected project.': 'Откройте сохранённую разметку внутри выбранного проекта.',
    'Download official decoder…': 'Загрузить официальный decoder…',
    'Brush': 'Кисть', 'Eraser': 'Ластик', 'Undo': 'Отменить',
    'SAM device must be cpu or cuda.': 'Устройство SAM должно быть cpu или cuda.',
    'SAM job directory already contains a request.': 'Папка задания SAM уже содержит запрос.',
    'Install the optional SAM environment before verifying μSAM weights.':
        'Перед проверкой весов μSAM установите отдельное окружение SAM.',
    'Official SAM checkpoint checksum does not match. Download it again.':
        'Контрольная сумма официальных весов SAM не совпадает. Загрузите их заново.',
    'SAM checkpoint changed while being read.': 'Веса SAM изменились во время чтения.',
    'SAM download was cancelled.': 'Загрузка SAM отменена.',
    'Weights already exist. Select another destination; existing weights are preserved.':
        'Веса уже существуют. Выберите другую папку; имеющиеся веса сохраняются.',
    'AMG grid and batch size must be between 1 and 64.': 'Сетка и размер пакета AMG должны быть от 1 до 64.',
    'CUDA is unavailable in the optional SAM environment. Select CPU or install a compatible CUDA build.':
        'CUDA недоступна в окружении SAM. Выберите CPU или установите совместимую сборку CUDA.',
    'Computing SAM 2.1 image embedding': 'Расчёт эмбеддинга изображения SAM 2.1',
    'Computing μSAM automatic proposals': 'Расчёт автоматических предложений μSAM',
    'Computing μSAM image embedding': 'Расчёт эмбеддинга изображения μSAM',
    'Computing μSAM 2D image embedding': 'Расчёт 2D-эмбеддинга изображения μSAM',
    'Loading SAM 2.1 checkpoint': 'Загрузка весов SAM 2.1',
    'Loading optional local SAM dependencies': 'Загрузка необязательных локальных зависимостей SAM',
    'Loading μSAM checkpoint': 'Загрузка весов μSAM',
    'Local SAM proposal ready for review': 'Локальное предложение SAM готово к проверке',
    'Predicting SAM 2.1 mask': 'Расчёт маски SAM 2.1', 'Predicting μSAM mask': 'Расчёт маски μSAM',
    'SAM checkpoint changed during the request.': 'Веса SAM изменились во время запроса.',
    'SAM request pixels or parameters changed.': 'Пиксели или параметры запроса SAM изменились.',
    'The selected checkpoint does not have the required vit_b architecture.':
        'Выбранные веса не соответствуют требуемой архитектуре vit_b.',
    'The selected μSAM checkpoint has no instance decoder.': 'В выбранных весах μSAM нет instance decoder.',
    'Unsupported or excessive automatic segmentation parameters.':
        'Неподдерживаемые или чрезмерные параметры автоматической сегментации.',
    'Unsupported μSAM automatic mode.': 'Неподдерживаемый автоматический режим μSAM.',
    'Optional SAM dependencies are unavailable. Run tools/install_sam.ps1; manual annotation remains available.':
        'Необязательные зависимости SAM недоступны. Выполните tools/install_sam.ps1; ручная разметка остаётся доступной.',
    'SAM ran out of memory. The draft is retained. Use a smaller region, CPU, or a smaller AMG batch.':
        'SAM не хватило памяти. Черновик сохранён в редакторе. Используйте меньшую область, CPU или меньший пакет AMG.',
})


# Import shared static data without creating a Hebrew/i18n registration cycle.
from .training_hebrew import HEBREW
register_translations({}, hebrew=HEBREW)
