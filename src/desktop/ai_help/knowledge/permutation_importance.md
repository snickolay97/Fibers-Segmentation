# SoLoData · v1 · permutation_importance

## en · Interpret negative feature importance for a random forest

Permutation importance requires a fitted random forest and a test set. Each bar is the average drop in test macro-F1 over five shuffles of one feature. The forest stays fixed. Whiskers show one standard deviation. A negative value means shuffling improved the average score, possibly by chance on a small test. Check stability on independent sources. Area is required when training an object classifier. The area selector switches between Area in pixels and Area_um2 in calibrated µm².

## ru · Почему важность признака у случайного леса бывает отрицательной

Для перестановочной важности нужны обученный случайный лес и тестовая выборка. Полоса показывает среднее снижение тестового macro-F1 за пять перемешиваний одного признака без переобучения. Отметки показывают одно стандартное отклонение. Отрицательное значение означает рост оценки в среднем после перемешивания. На малом тесте это возможно случайно. Проверьте устойчивость на независимых источниках. Площадь обязательна для классификатора объектов. Выбрать можно только единицы площади — Area в пикселях или Area_um2 в мкм² при наличии калибровки у всех наборов.

## he · כיצד לפרש חשיבות שלילית של מאפיין ביער אקראי

לחישוב חשיבות בערבוב דרושים יער אקראי מאומן וקבוצת בדיקה. כל עמודה מציגה את הירידה הממוצעת בציון macro-F1 בבדיקה בחמישה ערבובים של מאפיין אחד בלי אימון מחדש. סימוני הפיזור מציינים סטיית תקן אחת. ערך שלילי פירושו שהציון עלה בממוצע לאחר הערבוב. במדגם קטן זה עשוי לקרות במקרה. בדקו יציבות במקורות עצמאיים. השטח הוא מאפיין חובה במסווג עצמים. בורר היחידות מאפשר לבחור בין Area בפיקסלים לבין Area_um2 במיקרומטרים רבועים לאחר כיול.
