# SoLoData · v1 · segmentation_feedback_training

## en · Check SAM training readiness and eligibility for standard activation

Confirm each draft shape with Confirm mask and save with Ctrl+S. Review again after pixel edits. In Models → SAM masks → Training and validation… click Check readiness. Training starts separately. Many masks from one TIFF share a source. Standard activation requires at least two independent validation groups and a comparison with the fixed SAM1 base on identical simulated points that passes Dice and boundary F1 thresholds. With insufficient evidence only experimental activation is available. Reserve test groups for one planned final comparison.

## ru · Готовность к дообучению SAM и условия обычной активации

Для каждой проверенной формы в черновике нажмите «Подтвердить маску» и сохраните через Ctrl+S. После правок пикселей повторите проверку. В «Модели → Маски с SAM → Обучение и проверка…» нажмите «Проверить готовность». Обучение запускается отдельно. Много масок одного TIFF дают один источник. Для обычной активации нужны минимум две независимые валидационные группы и прохождение порогов Dice и F1 границы при сравнении с исходной моделью SAM1 на одинаковых имитированных точках. При нехватке данных доступна только экспериментальная активация. Оставьте тест для одного заранее запланированного итогового сравнения.

## he · מוכנות לכוונון SAM ותנאי הפעלה רגילה

לכל צורה שבדקתם בטיוטה לחצו על אישור מסכה ושמרו עם Ctrl+S. לאחר שינוי פיקסלים בדקו שוב. במודלים ← מסכות עם SAM ← אימון ואימות… לחצו על בדיקת מוכנות. האימון מתחיל בנפרד. מסכות רבות מאותו TIFF מגיעות ממקור אחד. להפעלה רגילה נדרשות לפחות שתי קבוצות אימות עצמאיות ועמידה בספי Dice ו־F1 של הגבול בהשוואה למודל הבסיס הקבוע SAM1 עם אותן נקודות מדומות. כשאין די נתונים אפשר לבחור רק בהפעלה ניסיונית. שמרו את המבחן להשוואה סופית אחת שתוכננה מראש.
