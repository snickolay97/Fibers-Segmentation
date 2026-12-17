# SoLoData · v1 · model_evaluation

## en · Check whether an object classifier generalizes to new sources

In Models → Object classes select one current measurement dataset per TIFF. Only manually classified objects enter training. Double-click Group and give TIFFs from one experiment the same group. Choose Whole TIFFs / experiments and click Preview 80/20 split. Check class coverage on both sides. Whole groups can shift the test fraction away from 20%. Splitting objects from one source cannot test transfer to new sources. Compare test macro-F1 with the majority-class baseline and inspect the confusion matrix.

## ru · Независимая проверка классификатора на новых источниках

В «Модели → Классы объектов» выберите один актуальный набор измерений на TIFF. Для обучения нужны объекты с ручным классом. Дважды щёлкните ячейку «Группа» и задайте общую группу для TIFF одного эксперимента. Выберите «Целые TIFF / эксперименты» и нажмите «Проверить разбиение 80/20». Проверьте классы в обеих частях. Из-за целых групп доля теста может отличаться от 20%. Разбиение по объектам одного снимка не проверяет перенос на новые источники. Сравните тестовый macro-F1 с прогнозом самого частого класса обучения и изучите матрицу ошибок.

## he · בדיקת הכללה של מסווג עצמים למקורות חדשים

במודלים ← מחלקות עצמים בחרו מערך מדידות עדכני אחד לכל TIFF. רק עצמים שסווגו ידנית נכללים באימון. לחצו פעמיים על תא הקבוצה ושייכו קובצי TIFF מאותו ניסוי לאותה קבוצה. בחרו קובצי TIFF או ניסויים שלמים ולחצו על תצוגה מקדימה לחלוקת 80/20. בדקו את כיסוי המחלקות בשני החלקים. שמירה על קבוצות שלמות עשויה לשנות את שיעור הבדיקה מ־20%. חלוקת עצמים ממקור יחיד אינה בודקת הכללה למקורות חדשים. השוו את ציון macro-F1 בבדיקה לתחזית הבסיס של המחלקה השכיחה באימון ובדקו את מטריצת הבלבול.
