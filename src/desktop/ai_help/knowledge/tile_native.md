# SoLoData · v1 · tile_native

## en · Why a Native tile is rectangular and Model looks smaller

In Tiles compare the same ID on the map, Source scale (Native) and Model grid (Model). Native retains the crop on the source grid. Model uses a square canvas. A fitting crop gets padding, and an oversized crop is padded to a square and reduced. Changing the canvas size does not set the physical scale. Open Valid pixels to check ownership before counting pixels near a shared boundary. White pixels belong to the tile. For a small object inspect Native because inverse coordinate mapping cannot recover detail lost in resizing.

## ru · Почему тайл Native прямоугольный, а в Model объект мельче

В «Тайлах» сравните один номер тайла на карте и на вкладках «Исходный масштаб» (Native) и «Сетка модели» (Model). Native сохраняет фрагмент в сетке исходника. Model использует квадратный холст. Если фрагмент помещается, добавляются поля. Если он слишком велик, его дополняют до квадрата и уменьшают. Размер холста не задаёт физический масштаб. Перед подсчётом пикселей у общей границы откройте вкладку «Допустимые пиксели». Белый цвет показывает принадлежность пикселя тайлу. Мелкий объект рассмотрите в Native, поскольку обратный пересчёт координат не восстановит детали, потерянные при уменьшении.

## he · מדוע אריח Native מלבני והעצם קטן יותר בתצוגת Model

באריחים השוו את אותו מספר אריח במפה ובלשוניות ״קנה מידה מקורי״ (Native) ו״רשת המודל״ (Model). Native שומר את החיתוך ברשת המקור. Model משתמש במשטח ריבועי. לחיתוך שנכנס למשטח מוסיפים שוליים. חיתוך גדול מדי מושלם לריבוע ואז מוקטן. גודל המשטח אינו קובע את קנה המידה הפיזי. לפני ספירת פיקסלים ליד גבול משותף פתחו את הלשונית ״פיקסלים תקפים״. פיקסלים השייכים לאריח מסומנים בלבן. בדקו עצם קטן ב־Native כי מיפוי הקואורדינטות חזרה אינו משחזר פרטים שאבדו בהקטנה.
