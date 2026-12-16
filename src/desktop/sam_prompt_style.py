"""Stateful icons and accents for the manual and SAM annotation tools."""
from src.default_settings import APPEARANCE_DEFAULTS
from .button_colors import DARK, LIGHT, NEUTRAL_DARK, NEUTRAL_LIGHT
from .qt import QtCore, QtGui, QtWidgets


_ROLES = {'select': None, 'paint': 'draw', 'erase': 'clear',
          'positive': 'add', 'negative': 'remove', 'box': 'save'}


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


class AnnotationToolStyle(QtCore.QObject):
    """Follow the host palette even when the prompt strip is initially hidden."""

    def __init__(self, strip):
        super().__init__(strip)
        self._theme = None
        self._buttons = {}
        for button in strip.findChildren(QtWidgets.QToolButton):
            action = button.defaultAction()
            if action is not None and action.data() in _ROLES:
                self._buttons[action.data()] = button, action.icon().pixmap(48, 48)
        strip.ensurePolished()
        strip.installEventFilter(self)
        self.refresh()

    def eventFilter(self, watched, event):
        if event.type() in (QtCore.QEvent.Type.PaletteChange, QtCore.QEvent.Type.Show):
            self.refresh()
        return False

    def refresh(self):
        strip = self.parent()
        host = strip
        while host is not None and host.property('buttonColors') is None:
            host = host.parentWidget()
        colors = APPEARANCE_DEFAULTS['button_colors'] if host is None else host.property('buttonColors')
        dark = strip.palette().color(QtGui.QPalette.ColorRole.Window).lightness() < 128
        if (dark, colors) == self._theme:
            return
        self._theme = dark, colors
        palette = DARK if dark else LIGHT
        neutral = NEUTRAL_DARK if dark else NEUTRAL_LIGHT
        checked, focus = ('#101e2b', '#f7fafc') if dark else ('#ffffff', '#10203b')
        muted, fill, edge = (('#99a9bf', '#27313f', '#445164') if dark else
                             ('#637387', '#ebf0f5', '#cdd6e2'))
        for key, (button, glyph) in self._buttons.items():
            text, base, outline, hover, active, pressed = palette.get(_ROLES[key], neutral) if colors else neutral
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
