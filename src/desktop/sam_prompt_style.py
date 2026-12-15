"""Stateful accents for the three interactive SAM prompt tools."""
from .qt import QtCore, QtGui, QtWidgets


# Text/icon, resting fill, outline, hover fill, checked fill, checked hover.
_LIGHT = {
    'positive': ('#146338', '#e9f8ee', '#81bd96', '#cff0db', '#147043', '#0d5d36'),
    'negative': ('#a42638', '#fff0f1', '#e49ba5', '#ffdade', '#b3243d', '#981b31'),
    'box':      ('#2254a4', '#edf4ff', '#93b8ed', '#d5e6ff', '#285db2', '#204b91'),
}
_DARK = {
    'positive': ('#8de9b1', '#17372d', '#397e5c', '#214e3b', '#70d99d', '#92edba'),
    'negative': ('#ffabb4', '#41242e', '#a3586b', '#592f3e', '#fc939f', '#ffb2ba'),
    'box':      ('#a3caff', '#203552', '#4b75ae', '#294873', '#91bfff', '#b0d2ff'),
}


def _prompt_icon(glyph, foreground, checked, disabled):
    """Keep the original +, − and box shapes in every Qt icon mode."""
    icon = QtGui.QIcon()
    modes, states = QtGui.QIcon.Mode, QtGui.QIcon.State
    for state, color in ((states.Off, foreground), (states.On, checked)):
        for mode in (modes.Normal, modes.Active, modes.Disabled):
            pixmap = glyph.copy()
            painter = QtGui.QPainter(pixmap)
            painter.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceIn)
            painter.fillRect(pixmap.rect(), QtGui.QColor(disabled if mode == modes.Disabled else color))
            painter.end()
            icon.addPixmap(pixmap, mode, state)
    return icon


class SamPromptStyle(QtCore.QObject):
    """Follow the host palette even when the prompt strip is initially hidden."""

    def __init__(self, strip):
        super().__init__(strip)
        self._dark = None
        self._buttons = {}
        for button in strip.findChildren(QtWidgets.QToolButton):
            action = button.defaultAction()
            if action is not None and action.data() in _LIGHT:
                self._buttons[action.data()] = button, action.icon().pixmap(48, 48)
        strip.ensurePolished()
        strip.installEventFilter(self)
        self._update(strip)

    def eventFilter(self, watched, event):
        if event.type() in (QtCore.QEvent.Type.PaletteChange, QtCore.QEvent.Type.Show):
            self._update(watched)
        return False

    def _update(self, strip):
        dark = strip.palette().color(QtGui.QPalette.ColorRole.Window).lightness() < 128
        if dark == self._dark:
            return
        self._dark = dark
        palette = _DARK if dark else _LIGHT
        checked, focus = ('#101e2b', '#f7fafc') if dark else ('#ffffff', '#10203b')
        muted, fill, edge = (('#99a9bf', '#27313f', '#445164') if dark else
                             ('#637387', '#ebf0f5', '#cdd6e2'))
        for key, (button, glyph) in self._buttons.items():
            text, base, outline, hover, active, pressed = palette[key]
            button.defaultAction().setIcon(_prompt_icon(glyph, text, checked, muted))
            # Inherit the host's scaled padding, type and corner radius.
            button.setStyleSheet(f"""
                QToolButton {{ color: {text}; background: {base}; border-color: {outline}; }}
                QToolButton:enabled:hover {{ background: {hover}; border-color: {text}; }}
                QToolButton:enabled:checked {{ color: {checked}; background: {active}; border-color: {active}; }}
                QToolButton:enabled:checked:hover {{ background: {pressed}; border-color: {pressed}; }}
                QToolButton:enabled:pressed {{ border-color: {focus}; }}
                QToolButton:enabled:focus {{ border: 2px solid {focus}; }}
                QToolButton:disabled {{ color: {muted}; background: {fill}; border-color: {edge}; }}
            """)
