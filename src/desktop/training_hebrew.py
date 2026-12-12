"""Dependency-free Hebrew text shared by startup and lazy training widgets."""

HEBREW = {
    'SAM mode': 'מצב SAM',
    'Comparison key': 'מזהה להשוואה',
    'Use the same comparison key for separate attempts on the same object.':
        'השתמשו באותו מזהה להשוואה בניסיונות נפרדים על אותו עצם.',
    'CSV files (*.csv)': 'קובצי CSV (*.csv)',
    'Exporting annotation effort…': 'מייצא פעולות תיוג…',
    'Exported {rows} annotation attempts to {path}. Skipped versions: {skipped_versions}.':
        'יוצאו {rows} ניסיונות תיוג אל {path}. מספר הגרסאות שדולגו: {skipped_versions}.',
    'Loading SAM1 checkpoint': 'טעינת משקולות SAM1',
    'Computing SAM1 image embedding': 'חישוב ייצוג תמונה של SAM1',
    'Predicting SAM1 mask': 'חיזוי מסכת SAM1',
    'Computing SAM1 automatic proposals': 'חישוב הצעות אוטומטיות של SAM1',
    'The selected μSAM checkpoint has no compatible instance decoder.': 'למשקולות μSAM שנבחרו אין מפענח מופעים תואם.',
    'AIS smoothing must be between 0 and 64 pixels.': 'רוחב ההחלקה של AIS חייב להיות בין 0 ל־64 פיקסלים.',
    'Select a tensor-only checkpoint matching the SAM1 profile.': 'בחרו קובץ משקולות שמכיל טנזורים בלבד ותואם לפרופיל SAM1.',
    'Split and merge must preserve the exact original pixels.':
        'בפיצול ובאיחוד יש לשמור בדיוק על פיקסלי המסכה המקורית.',
    'Select a manually drawn object.': 'בחרו עצם שסומן ידנית.',
    'Saved annotations restored for this region.': 'התיוג של האזור שוחזר מהגרסה השמורה.',
    '{w} × {h} px': '{w} × {h} פיקסלים',
    'Drag across the object to draw a SAM box.': 'גררו מלבן סביב העצם.',
    'Object {number}': 'עצם {number}',
    'EfficientSAM supports up to six points. A box uses two of them.':
        'EfficientSAM מקבל עד שש נקודות. מלבן תופס שתיים מהן.',
    'Loading EfficientSAM checkpoint': 'טעינת משקולות EfficientSAM',
    'Predicting EfficientSAM mask': 'חישוב המסכה ב־EfficientSAM',
    'Select the official EfficientSAM ViT-Tiny TorchScript checkpoint.':
        'בחרו את קובץ המשקולות הרשמי של EfficientSAM ViT-Tiny בפורמט TorchScript.',
    'Tile pixels': 'פיקסלי האריח',
    'Processed / active tile': 'אריח מעובד / פעיל',
    'Original (no filters)': 'מקור (ללא מסננים)',
    'The selected tile opens automatically. Original pixels use the saved boundaries and active validity mask.':
        'האריח שנבחר נפתח אוטומטית. פיקסלי המקור מוצגים לפי הגבולות השמורים ומסכת התקפות הפעילה.',
    'Choose processed or original tile pixels.': 'בחרו פיקסלים מעובדים או מקוריים של האריח.',
    'Original tiles do not match the saved partition.': 'אריחי המקור אינם תואמים לחלוקה השמורה.',
    'Original pixels are unavailable. Restore the project source TIFF or its saved raw tiles.':
        'פיקסלי המקור אינם זמינים. שחזרו את קובץ TIFF המקורי של הפרויקט או את אריחי המקור שנשמרו.',
    'The source TIFF changed since preparation. Restore the matching source or prepare a new dataset.':
        'קובץ TIFF המקורי השתנה מאז ההכנה. שחזרו את המקור המתאים או הכינו מערך חדש.',
    'SAM worker failed: a request is already running.': 'בקשת SAM כבר פועלת. המתינו לתוצאה או לחצו על ביטול SAM.',
    'SAM worker failed: session ended unexpectedly.': 'תהליך העיבוד של SAM הסתיים במפתיע. בקשו הצעה נוספת.',
    'Use GPU environment': 'שימוש בסביבת GPU',
    'SAM 3 setup…': 'התקנת SAM 3…',
    'Select SAM 3 model folder': 'בחירת תיקיית המודל של SAM 3',
    'SAM 3 environment not found. Run tools/install_sam3.ps1 or choose its Worker Python.':
        'סביבת SAM 3 לא נמצאה. הפעילו את tools/install_sam3.ps1 או בחרו את מפרש ה־Python של סביבת SAM 3.',
    'SAM 3 weights were not found. Choose the downloaded folder with … or open SAM 3 setup….':
        'משקולות SAM 3 לא נמצאו. בחרו את התיקייה שהורדתם באמצעות הלחצן … או פתחו את הוראות ההתקנה של SAM 3.',
    'Loading SAM 3 checkpoint': 'טעינת משקולות SAM 3',
    'SAM 3 dependencies are unavailable. Run tools/install_sam3.ps1 and choose the SAM 3 worker.':
        'התלויות של SAM 3 אינן זמינות. הפעילו את tools/install_sam3.ps1 ובחרו את סביבת העיבוד של SAM 3.',
    'Predicting SAM 3 mask': 'חישוב מסכה באמצעות SAM 3',
    'Select the SAM 3 folder containing model.safetensors, config.json and processor_config.json.':
        'בחרו את תיקיית SAM 3 המכילה את הקבצים model.safetensors, config.json ו־processor_config.json.',
    'Download SAM 3 with tools/sam3_weights.py after obtaining access to facebook/sam3.':
        'לאחר קבלת הרשאת גישה ל־facebook/sam3, הורידו את SAM 3 באמצעות tools/sam3_weights.py.',
    'SAM 3 checkpoint is missing required tracker parameters.':
        'בקובץ המשקולות של SAM 3 חסרים פרמטרים הדרושים לרכיב המעקב.',
    'GPU environment not found. Run tools/install_sam.ps1 with -Device cuda, or select a CUDA-enabled Worker Python.':
        'סביבת GPU לא נמצאה. הפעילו tools/install_sam.ps1 עם -Device cuda, או בחרו Python של סביבת העיבוד עם תמיכה ב־CUDA.',
    'GPU environment selected. Choose a model and request a proposal to verify CUDA execution.':
        'נבחרה סביבת GPU. בחרו מודל ובקשו הצעה כדי לבדוק חישוב ב־CUDA.',
    'SAM model did not run on the selected device.': 'מודל SAM לא ביצע את החישוב בהתקן שנבחר.',
    'Use installed weights': 'בחירת משקולות מותקנות',
    'No installed weights for this profile. Select a local checkpoint with … or use Download official weights….':
        'לא נמצאו משקולות מותקנות לפרופיל זה. בחרו קובץ מקומי באמצעות … או בחרו הורדת משקולות רשמיות….',
    'Installed weights selected: {path}. Open a region and request a proposal.':
        'נבחרו משקולות מותקנות: {path}. פתחו אזור ובקשו הצעה.',
    'SAM request has an invalid structure.': 'מבנה בקשת SAM אינו תקין.',
    'SAM returned an invalid response.': 'SAM החזיר תשובה לא תקינה.',
    'This TIFF needs a full decode larger than 64 MiB. Use an uncompressed TIFF or a prepared native tile.':
        'קובץ TIFF זה דורש פענוח מלא של יותר מ־64 MiB. השתמשו ב־TIFF לא דחוס או באריח מקור מוכן.',
    'Training annotation editor': 'עורך תיוג לאימון',
    'Training annotation editor…': 'עורך תיוג לאימון…',
    'Channel': 'ערוץ', 'Plane': 'מישור', 'Width': 'רוחב', 'Height': 'גובה',
    'Open native region': 'פתיחת אזור מקור',
    'Select object / Pan': 'בחירת עצם / הזזה',
    'Select / Pan': 'בחירה / הזזה',
    'More tools': 'כלים נוספים',
    'Annotation tools': 'כלי תיוג',
    'Exclude pixels from training': 'החרגת פיקסלים מהאימון',
    'Clear pixel exclusion': 'ביטול החרגת פיקסלים',
    'SAM positive point': 'SAM: נקודה חיובית', 'SAM negative point': 'SAM: נקודה שלילית',
    'SAM box': 'SAM: מלבן', 'Width (native px)': 'רוחב (פיקסלי מקור)',
    'Draw contour': 'ציור מתאר', 'Create from contour': 'יצירה ממתאר',
    'Redo': 'ביצוע מחדש', 'Unclassified': 'ללא מחלקה',
    'Confirm reviewed object': 'אישור עצם שנבדק',
    'Entire valid region reviewed (background is known)': 'כל האזור התקף נבדק (הרקע ידוע)',
    'Save draft / reviewed annotations': 'שמירת טיוטה / תיוג שנבדק',
    'Reopen annotations…': 'פתיחת תיוג שמור…', 'Export reviewed set…': 'ייצוא הסט שנבדק…',
    'Publish reviewed masks to measurements': 'פרסום מסכות שנבדקו למדידות',
    'Choose a TIFF or native tile and open a bounded region.':
        'בחרו TIFF או אריח מקור ופתחו אזור מוגבל.',
    'Choose a native region with each side at most 4096 pixels.': 'בחרו אזור מקור שכל צלע בו עד 4096 פיקסלים.',
    'Restore the excluded tile before annotating it.': 'שחזרו את האריח שהוחרג לפני תיוגו.',
    'This native PNG exceeds 32 MP. Annotate a TIFF region instead.':
        'קובץ מקור PNG זה גדול מ־32 MP. תייגו אזור TIFF במקום זאת.',
    'The region is outside the image.': 'האזור מחוץ לתמונה.',
    'Native pixels and validity mask must have matching dimensions.':
        'מידות פיקסלי המקור ומסכת התקפות חייבות להתאים.',
    'The image changed. Reopen the region.': 'התמונה השתנתה. פתחו מחדש את האזור.',
    'Reading native region…': 'קריאת אזור מקור…',
    'Native region · {w} × {h} px · {dtype}': 'אזור מקור · {w} × {h} פיקסלים · {dtype}',
    'Manual draft. Create a contour or paint a new object. Model confidence never marks it reviewed.':
        'טיוטה ידנית. צרו מתאר או ציירו עצם חדש. ביטחון המודל לעולם אינו מסמן אותו כנבדק.',
    'Close a simple contour with Enter or a double-click first.':
        'תחילה סגרו מתאר פשוט באמצעות Enter או לחיצה כפולה.',
    'Annotations saved: {path}': 'התיוג נשמר: {path}',
    'Open the matching image region first.': 'פתחו תחילה את אזור התמונה התואם.',
    'Choose export parent folder': 'בחירת תיקיית אב לייצוא',
    'Reviewed training set exported: {path}': 'סט האימון שנבדק יוצא: {path}',
    'Measurement publication requires an active native tile. TIFF annotations can be saved and exported directly.':
        'פרסום מדידות דורש אריח מקור פעיל. תיוג TIFF ניתן לשמירה ולייצוא ישירים.',
    'Exact masks published as a new measurement version.': 'מסכות מדויקות פורסמו כגרסת מדידה חדשה.',
    'Local SAM proposals (optional)': 'הצעות SAM מקומיות (אופציונלי)',
    'Worker Python': 'Python של סביבת העיבוד', 'Checkpoint': 'משקולות מודל',
    'Instance decoder (optional)': 'מפענח מופעים (אופציונלי)',
    'Interactive prompts': 'הנחיות אינטראקטיביות', 'Get / refine proposal': 'קבלת / שיפור הצעה',
    'Cancel SAM': 'ביטול SAM', 'Clear prompts': 'ניקוי הנחיות', 'Accept as draft': 'קבלה לטיוטה',
    'Reject proposal': 'דחיית הצעה', 'Download official weights…': 'הורדת משקולות רשמיות…',
    'Select local model file': 'בחירת קובץ מודל מקומי',
    'SAM runs locally. The proposed mask remains unreviewed.':
        'SAM פועל מקומית. המסכה המוצעת נשארת ללא אישור בדיקה.',
    'SAM: {progress}': 'SAM: התקדמות {progress}',
    'Pink is a model proposal. Review, edit, then accept it as a draft.':
        'ורוד מציין הצעת מודל. בדקו, ערכו ואז קבלו אותה כטיוטה.',
    'Proposal {n}': 'הצעה {n}', 'Choose model storage folder': 'בחירת תיקיית אחסון מודלים',
    'Downloading official weights. No image is transmitted.':
        'הורדת משקולות רשמיות. תמונות אינן נשלחות.',
    'Official weights saved: {path}': 'המשקולות הרשמיות נשמרו: {path}',
    'Select a training object first.': 'בחרו תחילה עצם לאימון.',
    'Training masks must use the native region grid.': 'מסכות האימון חייבות להשתמש ברשת אזור המקור.',
    'The training object is empty or outside valid pixels.': 'עצם האימון ריק או מחוץ לפיקסלים התקפים.',
    'Choose one of the six classes before confirming the object.': 'בחרו אחת משש המחלקות לפני אישור העצם.',
    'The annotation image or active version changed. Open a matching draft or start a new one.':
        'תמונת התיוג או הגרסה הפעילה השתנו. פתחו טיוטה תואמת או התחילו חדשה.',
    'Training export requires non-overlapping reviewed objects.': 'ייצוא לאימון דורש עצמים שנבדקו ללא חפיפה.',
    'This region still contains unreviewed objects.': 'האזור עדיין מכיל עצמים שלא נבדקו.',
    'Invalid training annotation format.': 'פורמט תיוג האימון אינו תקין.',
    'Training annotations are limited to bounded native regions.': 'תיוג לאימון מוגבל לאזורי מקור תחומים.',
    'The export destination already exists. Choose a new folder.': 'יעד הייצוא כבר קיים. בחרו תיקייה חדשה.',
    'Publish training masks from an active native tile. Source TIFF annotations can be exported for training.':
        'פרסמו מסכות אימון מאריח מקור פעיל. תיוגי מקור TIFF ניתנים לייצוא לאימון.',
    'Confirm at least one training object before publication.': 'אשרו לפחות עצם אימון אחד לפני פרסום.',
    'Mask {name} must be a single connected region inside the valid area and outside ignored pixels.':
        'המסכה {name} חייבת להיות אזור רציף אחד בתוך התחום התקין ומחוץ לפיקסלים שהוחרגו.',
    'Mask {name} touches or overlaps another object. Leave at least one pixel between objects, including diagonally.':
        'המסכה {name} נוגעת בעצם אחר או חופפת לו. השאירו רווח של פיקסל אחד לפחות בין העצמים, גם באלכסון.',
    'The training region no longer matches active native pixels. Save the draft and reopen the active version.':
        'אזור האימון כבר אינו תואם לפיקסלי המקור הפעילים. שמרו את הטיוטה ופתחו מחדש את הגרסה הפעילה.',
    'Existing measurements are stale. Recalculate or restore the matching active tile version before publication.':
        'המדידות הקיימות אינן עדכניות. חשבו מחדש או שחזרו את גרסת האריח הפעילה התואמת לפני פרסום.',
    'Measurement publication is limited to 32 MP native tiles. Region training export remains available.':
        'פרסום מדידות מוגבל לאריחי מקור עד 32 MP. ייצוא אזור לאימון נשאר זמין.',
    'SAM checkpoint is missing. Select a local file or download official weights explicitly.':
        'משקולות SAM חסרות. בחרו קובץ מקומי או הורידו במפורש משקולות רשמיות.',
    'SAM requires a selected uint8 or uint16 grayscale region.': 'SAM דורש אזור אפור נבחר מסוג uint8 או uint16.',
    'SAM prompt is outside the selected native region.': 'הנחיית SAM מחוץ לאזור המקור שנבחר.',
    'The positive prompt is outside valid pixels.': 'ההנחיה החיובית מחוץ לפיקסלים התקפים.',
    'SAM validity does not match the selected image.': 'מסכת התקפות של SAM אינה תואמת לתמונה שנבחרה.',
    'SAM request exceeds the bounded region limit (4 MP). Open a smaller region.':
        'בקשת SAM חורגת ממגבלת האזור (4 MP). פתחו אזור קטן יותר.',
    'SAM returned an unexpected mask size.': 'SAM החזיר מסכה בגודל לא צפוי.',
    'SAM returned a stale result. Run the request again.': 'SAM החזיר תוצאה שאינה עדכנית. הפעילו שוב את הבקשה.',
    'SAM was cancelled; the draft is unchanged.': 'SAM בוטל; הטיוטה לא השתנתה.',
    'Choose the optional SAM Python environment. Manual annotation remains available.':
        'בחרו את סביבת Python האופציונלית של SAM. תיוג ידני נשאר זמין.',
    'This model does not support the selected automatic mode or its instance decoder is missing.':
        'המודל אינו תומך במצב האוטומטי שנבחר או שמפענח המופעים שלו חסר.',
    'Add a positive point or a rectangle before requesting SAM.': 'הוסיפו נקודה חיובית או מלבן לפני בקשת SAM.',
    'Unsupported SAM model profile.': 'פרופיל מודל SAM אינו נתמך.',
    'SAM device must be cpu or cuda.': 'התקן SAM חייב להיות cpu או cuda.',
    'SAM job directory already contains a request.': 'תיקיית משימת SAM כבר מכילה בקשה.',
    'New object (brush)': 'עצם חדש (מברשת)',
    'AMG grid per side': 'מספר נקודות AMG בכל צלע', 'AMG batch size': 'גודל אצוות AMG',
    'Open help': 'פתיחת עזרה',
    'Returned: {count} · Omitted by memory limit: {omitted}':
        'הוחזרו: {count} · הושמטו עקב מגבלת הזיכרון: {omitted}',
    'Draft': 'טיוטה',
    'Delete selected training object': 'מחיקת עצם האימון שנבחר',
    'Open a saved annotation inside the selected project.': 'פתחו תיוג שמור בתוך הפרויקט שנבחר.',
    'Download official decoder…': 'הורדת מפענח רשמי…',
    'Brush': 'מברשת', 'Eraser': 'מחק', 'Undo': 'ביטול',
    'Install the optional SAM environment before verifying μSAM weights.':
        'התקינו את סביבת SAM האופציונלית לפני אימות משקולות μSAM.',
    'Official SAM checkpoint checksum does not match. Download it again.':
        'סכום הביקורת של משקולות SAM הרשמיות אינו תואם. הורידו אותן שוב.',
    'SAM checkpoint changed while being read.': 'משקולות SAM השתנו במהלך הקריאה.',
    'SAM download was cancelled.': 'הורדת SAM בוטלה.',
    'Weights already exist. Select another destination; existing weights are preserved.':
        'המשקולות כבר קיימות. בחרו יעד אחר; המשקולות הקיימות נשמרות.',
    'AMG grid and batch size must be between 1 and 64.': 'הרשת וגודל האצווה של AMG חייבים להיות בין 1 ל־64.',
    'CUDA is unavailable in the optional SAM environment. Select CPU or install a compatible CUDA build.':
        'CUDA אינה זמינה בסביבת SAM האופציונלית. בחרו CPU או התקינו חבילת CUDA תואמת.',
    'Computing SAM 2.1 image embedding': 'חישוב ייצוג תמונה של SAM 2.1',
    'Computing μSAM automatic proposals': 'חישוב הצעות אוטומטיות של μSAM',
    'Computing μSAM image embedding': 'חישוב ייצוג תמונה של μSAM',
    'Computing μSAM 2D image embedding': 'חישוב ייצוג תמונה דו־ממדית של μSAM',
    'Loading SAM 2.1 checkpoint': 'טעינת משקולות SAM 2.1',
    'Loading optional local SAM dependencies': 'טעינת תלויות SAM מקומיות אופציונליות',
    'Loading μSAM checkpoint': 'טעינת משקולות μSAM',
    'Local SAM proposal ready for review': 'הצעת SAM מקומית מוכנה לבדיקה',
    'Predicting SAM 2.1 mask': 'חיזוי מסכת SAM 2.1', 'Predicting μSAM mask': 'חיזוי מסכת μSAM',
    'SAM checkpoint changed during the request.': 'משקולות SAM השתנו במהלך הבקשה.',
    'SAM request pixels or parameters changed.': 'הפיקסלים או הפרמטרים של בקשת SAM השתנו.',
    'The selected checkpoint does not have the required vit_b architecture.':
        'למשקולות שנבחרו אין ארכיטקטורת vit_b הנדרשת.',
    'The selected μSAM checkpoint has no instance decoder.': 'למשקולות μSAM שנבחרו אין מפענח מופעים.',
    'Unsupported or excessive automatic segmentation parameters.':
        'פרמטרי פילוח אוטומטי אינם נתמכים או גדולים מדי.',
    'Unsupported μSAM automatic mode.': 'המצב האוטומטי של μSAM אינו נתמך.',
    'Optional SAM dependencies are unavailable. Run tools/install_sam.ps1; manual annotation remains available.':
        'תלויות SAM האופציונליות אינן זמינות. הפעילו tools/install_sam.ps1; תיוג ידני נשאר זמין.',
    'SAM ran out of memory. The draft is retained. Use a smaller region, CPU, or a smaller AMG batch.':
        'ל־SAM נגמר הזיכרון. הטיוטה נשמרת בעורך. השתמשו באזור קטן יותר, ב־CPU או באצוות AMG קטנה יותר.',
}
