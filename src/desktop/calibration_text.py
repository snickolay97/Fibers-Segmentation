"""TIFF processing notices shared across desktop languages."""
from .i18n import register_translations


UINT16_NOTICE = (
    'Processing uses only the high byte of 16-bit TIFFs. Values below 256 become zero. '
    'The original 16-bit data is preserved.'
)

register_translations({
    UINT16_NOTICE: (
        'При обработке 16-битных TIFF используется только старший байт. Значения ниже 256 становятся нулём. '
        'Исходные 16-битные данные сохраняются.'
    ),
}, hebrew={
    UINT16_NOTICE: (
        'בעיבוד קובצי TIFF של 16 סיביות משמש רק הבית העליון. ערכים מתחת ל־256 הופכים לאפס. '
        'נתוני המקור נשמרים במלואם ב־16 סיביות.'
    ),
})
