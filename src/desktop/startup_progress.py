"""Report completed startup milestones; percentages are stages, not elapsed time."""
import json
import os
from pathlib import Path

_window = None


def report(percent, message, *, done=False):
    status = os.environ.get('SOLODATA_STARTUP_STATUS')
    if status:
        try:
            Path(status).write_text(json.dumps(dict(percent=percent,message=message,done=done),ensure_ascii=False),encoding='utf-8')
        except OSError:
            pass  # An unavailable launch indicator must never prevent startup.
    if _window is not None:
        from .qt import QtWidgets
        _window.label.setText(message)
        _window.progress.setValue(percent)
        if done:
            _window.close()
        QtWidgets.QApplication.processEvents()


def show_if_needed():
    global _window
    if os.environ.get('SOLODATA_STARTUP_STATUS'):
        return
    from .qt import QtWidgets, QtCore
    from .i18n import tr
    _window = QtWidgets.QWidget(None, QtCore.Qt.WindowType.SplashScreen)
    _window.setWindowTitle('SoLoData')
    _window.setFixedSize(420,140)
    layout = QtWidgets.QVBoxLayout(_window)
    title = QtWidgets.QLabel('SoLoData')
    title.setStyleSheet('font-size:24px;font-weight:bold;color:#147d71')
    layout.addWidget(title)
    _window.label = QtWidgets.QLabel(tr('Starting SoLoData…'))
    layout.addWidget(_window.label)
    _window.progress = QtWidgets.QProgressBar()
    layout.addWidget(_window.progress)
    _window.show()
    report(45,tr('Starting SoLoData…'))
