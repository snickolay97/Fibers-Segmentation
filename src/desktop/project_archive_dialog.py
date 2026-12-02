"""Run archive work off the UI thread while holding the desktop project lock."""
from src.app_settings import PipelineCancelled
from .i18n import tr
from .qt import QtCore, QtWidgets, Signal


class _ArchiveTask(QtCore.QThread):
    progress = Signal(str, int, int)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation
        self.result = self.error = None

    def run(self):
        try:
            self.result = self.operation(progress=self.progress.emit, cancelled=self.isInterruptionRequested)
        except Exception as error:
            self.error = error


class ArchiveProgress(QtWidgets.QDialog):
    def __init__(self, title, operation, parent):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowModality(QtCore.Qt.WindowModality.ApplicationModal)
        self.resize(460, 145)
        layout = QtWidgets.QVBoxLayout(self)
        self.label = QtWidgets.QLabel(tr('Preparing project archive…'))
        layout.addWidget(self.label)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 0)
        layout.addWidget(self.bar)
        self.cancel_button = QtWidgets.QPushButton(tr('Cancel'))
        self.cancel_button.clicked.connect(self.reject)
        layout.addWidget(self.cancel_button, alignment=QtCore.Qt.AlignmentFlag.AlignRight)
        self.task = _ArchiveTask(operation, self)
        self.task.progress.connect(self._progress)
        self.task.finished.connect(self.accept)

    def _progress(self, message, done, total):
        if not self.task.isInterruptionRequested():
            self.label.setText(message)
        self.bar.setRange(0, total)
        if total:
            self.bar.setValue(done)

    def reject(self):
        if self.task.isRunning():
            self.task.requestInterruption()
            self.cancel_button.setEnabled(False)
            self.label.setText(tr('Cancelling…'))
        else:
            super().reject()

    def closeEvent(self, event):
        if self.task.isRunning():
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)

    def run(self):
        self.task.start()
        self.exec()
        self.task.wait()
        if isinstance(self.task.error, PipelineCancelled):
            return None
        if self.task.error is not None:
            raise self.task.error
        return self.task.result
