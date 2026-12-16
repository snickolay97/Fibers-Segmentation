# SoLoData · v1 · model_evaluation

## en · Train a classifier and check whether it generalizes to new TIFFs

In Models → Object classes choose measured objects with reviewed class labels. Use one current measurement set per TIFF. Group TIFFs from the same experiment together. Preview the split and check class counts on both sides before fitting a decision tree or Random Forest. Splitting individual objects can reuse the same source on both sides. An independent test needs separate source groups. When available, compare macro-F1 with the majority-class baseline and inspect the confusion matrix for classes the model confuses.

## ru · Как обучить классификатор и оценить перенос на новые TIFF

В «Модели → Классы объектов» выберите измеренные объекты с проверенными классами. Возьмите один актуальный набор измерений на каждый TIFF. Объедините снимки одного эксперимента в группу. Перед обучением дерева решений или случайного леса просмотрите разбиение и проверьте численность классов в обеих частях. При разбиении по объектам один источник может попасть в обе части. Для независимого теста нужны отдельные группы источников. При наличии теста сравните macro-F1 с базовым прогнозом самого частого класса обучения и проверьте матрицу ошибок.

## he · אימון מסווג ובדיקת הכללה לקובצי TIFF חדשים

במודלים ← מחלקות עצמים בחרו עצמים שנמדדו ושסיווגם נבדק. השתמשו במערך מדידות עדכני אחד לכל TIFF. קבצו תמונות מאותו ניסוי יחד. לפני אימון עץ החלטה או יער אקראי הציגו את החלוקה ובדקו את מספר העצמים בכל מחלקה בשני החלקים. בחלוקה לפי עצמים אותו מקור עשוי להופיע בשני החלקים. לבדיקה עצמאית דרושות קבוצות מקורות נפרדות. אם יש קבוצת בדיקה השוו את macro-F1 לתחזית הבסיס של המחלקה השכיחה באימון ובדקו את מטריצת הבלבול.
