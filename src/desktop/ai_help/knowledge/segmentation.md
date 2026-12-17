# SoLoData · v1 · segmentation

## en · Run automatic object search on a dataset without a neural network

In Objects → Masks → Automatic select a prepared dataset, check Search settings and click Find and measure objects. This searches active tiles without annotations automatically. Saved YOLO annotations supply candidate regions. An empty TXT explicitly means zero objects. Tiles that had no TXT at import are searched automatically, while Measure from TXT skips them. Files are checked with SHA-256. If a previously imported TXT goes missing or fails verification, restore the original files or import the folder again.

## ru · Обычный поиск объектов без нейросети на готовых тайлах

Откройте «Объекты → Маски → Автоматический», выберите подготовленный набор, проверьте «Настройки поиска» и нажмите «Найти и измерить объекты». На активных тайлах без разметки контуры определяются автоматически. Разметка YOLO задаёт области поиска. Пустой TXT означает ноль объектов. Если TXT изначально не было, сработает автопоиск. Команда «Измерить по TXT» такие тайлы пропускает. Программа сверяет SHA-256 файлов. Если импортированный TXT пропал или не прошёл проверку, восстановите оригиналы либо заново импортируйте папку.

## he · חיפוש עצמים אוטומטי במערך ללא רשת עצבית

בעצמים ← מסכות ← אוטומטי בחרו מערך מוכן, בדקו את הגדרות החיפוש ולחצו על ״חיפוש ומדידת עצמים״. באריחים פעילים ללא תיוג החיפוש אוטומטי. תיוגי YOLO מגדירים אזורי חיפוש. קובץ TXT ריק מציין אפס עצמים. אריחים שלא היה להם קובץ בזמן הייבוא נכללים בחיפוש האוטומטי. ״מדידה לפי TXT״ מדלגת עליהם. הקבצים נבדקים באמצעות SHA-256. אם קובץ שיובא אבד או נכשל באימות, שחזרו את המקור או ייבאו שוב את התיקייה.
