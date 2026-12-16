# SoLoData · v1 · recovery

## en · Project opens after a move but tiles are missing

Open Help → Project database… → Check project files. In Tiles check the selected dataset path and look for exactly one matching *_tiles_coords.json under its overview folder. Rebuilding the SQLite catalog cannot recreate missing tile data. Keep the incomplete copy. With SoLoData closed, copy the complete original project into a new folder. Open its project.json and check a native tile, a prior measurement and saved labels. A new preparation of the same TIFF can produce different boundaries.

## ru · После переноса проект открывается, но тайлы недоступны

Откройте «Справка → База данных проекта… → Проверить файлы проекта». В «Тайлах» проверьте путь выбранного набора. В его папке overview должен быть ровно один подходящий файл *_tiles_coords.json. Пересоздание каталога SQLite не восстановит потерянные тайлы. Сохраните неполную копию. Закройте SoLoData и скопируйте исходный проект целиком в новую папку. Откройте её project.json и проверьте исходный тайл, старое измерение и сохранённые классы. При новой подготовке того же TIFF границы могут отличаться.

## he · הפרויקט נפתח לאחר העברה אך האריחים חסרים

פתחו עזרה ← מסד הנתונים של הפרויקט ← בדיקת קובצי הפרויקט. באריחים בדקו את נתיב המערך שנבחר. בתיקיית overview שלו צריך להימצא קובץ אחד בדיוק המתאים לתבנית *_tiles_coords.json. בנייה מחדש של קטלוג SQLite אינה משחזרת אריחים שאבדו. שמרו על העותק החלקי. סגרו את SoLoData והעתיקו את כל פרויקט המקור לתיקייה חדשה. פתחו את project.json של העותק החדש ובדקו אריח בקנה מידת המקור, מדידה קודמת וסיווגים שמורים. הכנה חדשה של אותו TIFF עשויה ליצור גבולות שונים.
