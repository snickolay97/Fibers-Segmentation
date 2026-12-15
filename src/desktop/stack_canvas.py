"""Bounded image preview and native-value profile chart for the stack dialog."""
import math

import numpy as np

from src.stack_settings import STACK_DEFAULTS as D
from .qt import QtCore, QtWidgets as Q, Signal


class StackCanvas(Q.QWidget):
    picked = Signal(int, int)
    sample = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure

        self.setLayoutDirection(QtCore.Qt.LayoutDirection.LeftToRight)
        self.figure = Figure(layout='constrained')
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.axes = self.figure.subplots()
        layout = Q.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)
        self.canvas.mpl_connect('button_press_event', self._click)
        self.canvas.mpl_connect('motion_notify_event', self._hover)
        self.canvas.mpl_connect('scroll_event', self._zoom)
        self.clear()

    def clear(self):
        self.result = self.marker = None
        self.axes.clear()
        self.axes.set_axis_off()
        self.figure.set_facecolor(self.palette().window().color().name())
        self.canvas.draw_idle()
        self.sample.emit('')

    def display(self, result):
        from matplotlib.ticker import MaxNLocator

        self.result = result
        self.marker = None
        data = result.values
        ax = self.axes
        ax.clear()
        ax.set_axis_on()
        color = self.palette().windowText().color().name()
        ax.set_facecolor(self.palette().base().color().name())
        for spine in ax.spines.values():
            spine.set_color(color)
        ax.tick_params(colors=color)
        ax.xaxis.get_offset_text().set_color(color)
        ax.yaxis.get_offset_text().set_color(color)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=6))
        ax.set_xlabel(result.axes[-1], color=color)
        self.offset = result.indices.start if result.axes.startswith('Z') else 0
        if data.ndim == 1:
            # Matplotlib retains imshow's square-pixel aspect across Axes.clear().
            ax.set_aspect('auto')
            ax.set_ylabel('DN', color=color)
            ax.grid(alpha=.3)
            ax.plot(result.indices, data, color=self.palette().highlight().color().name(),
                    marker='o' if len(data) < 50 else None)
            ax.set_xlim(result.indices.start - .5, result.indices[-1] + .5)
        else:
            ax.set_ylabel(result.axes[0], color=color)
            ax.yaxis.set_major_locator(MaxNLocator(integer=True, nbins=6))
            # Each preview sample represents its true index, not a normalized 8-bit value.
            step = math.ceil(max(data.shape) / D['max_preview_side'])
            preview = data[::step, ::step].astype('float64')
            height, width = preview.shape
            extent = (-step / 2, step * (width - .5), self.offset + step * (height - .5),
                      self.offset - step / 2)
            self.bounds = (float(data.min()), float(data.max()))
            low, high = self.bounds
            if high == low:
                low, high = low - 1., high + 1.
            ax.imshow(preview, cmap='gray', vmin=low, vmax=high, interpolation='nearest',
                      extent=extent, origin='upper', aspect='equal' if result.axes == 'YX' else 'auto')
            ax.set_xlim(-.5, data.shape[1] - .5)
            ax.set_ylim(self.offset + data.shape[0] - .5, self.offset - .5)
        self.limits = (ax.get_xlim(), ax.get_ylim())
        self.canvas.draw_idle()

    def mark(self, s):
        from matplotlib.patches import Rectangle

        if self.marker is not None:
            self.marker.remove()
            self.marker = None
        if self.result is None or self.result.axes != 'YX':
            return
        if s.method == 'xz':
            self.marker = self.axes.axhline(s.y, color='#00c5cd')
        elif s.method == 'yz':
            self.marker = self.axes.axvline(s.x, color='#00c5cd')
        elif s.method.startswith('profile_'):
            if s.width == s.height == 1:
                self.marker, = self.axes.plot([s.x], [s.y], marker='+', markersize=14,
                                              markeredgewidth=2, color='#00c5cd')
            else:
                self.marker = self.axes.add_patch(Rectangle(
                    (s.x - .5, s.y - .5), s.width, s.height, fill=False, edgecolor='#00c5cd', linewidth=1.5))
        self.canvas.draw_idle()

    def _point(self, event):
        if event.inaxes is self.axes and self.result is not None:
            x, y = int(round(event.xdata)), int(round(event.ydata)) - self.offset
            if self.result.values.ndim == 1:
                if x in self.result.indices:
                    return x, 0
            elif 0 <= y < self.result.values.shape[0] and 0 <= x < self.result.values.shape[1]:
                return x, y
        return None

    def _hover(self, event):
        point = self._point(event)
        if point is None:
            self.sample.emit('')
            return
        x, y = point
        result = self.result
        if result.values.ndim == 1:
            self.sample.emit(f'{result.axes} {x}   ·   {result.values[x-result.indices.start]} DN')
        else:
            self.sample.emit(f'{result.axes[1]} {x}    {result.axes[0]} {y+self.offset}   ·   '
                             f'{result.values[y, x]} DN')

    def _click(self, event):
        if self.result is None:
            return
        if event.button == 3:
            self.axes.set_xlim(self.limits[0])
            self.axes.set_ylim(self.limits[1])
            self.canvas.draw_idle()
        elif event.button == 1 and self.result.axes == 'YX':
            point = self._point(event)
            if point is not None:
                self.picked.emit(*point)

    def _zoom(self, event):
        if self.result is None or event.inaxes is not self.axes or self.result.values.ndim == 1:
            return
        for center, original, current, setter in (
                (event.xdata, self.limits[0], self.axes.get_xlim(), self.axes.set_xlim),
                (event.ydata, self.limits[1], self.axes.get_ylim(), self.axes.set_ylim)):
            lo, hi = sorted(original)
            size = abs(current[1] - current[0])
            target = min(hi - lo, max(1., size * (.8 if event.step > 0 else 1.25)))
            start = min(hi - target, max(lo, center + (min(current) - center)*target/size))
            setter((start, start + target) if current[0] < current[1] else (start + target, start))
        self.canvas.draw_idle()
