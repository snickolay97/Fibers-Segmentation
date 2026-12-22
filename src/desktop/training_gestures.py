"""Native-grid gesture feedback for the training annotation editor."""
from time import perf_counter
import numpy as np

from src.default_settings import ANNOTATION_DEFAULTS
from .i18n import tr
from .mask_connection import footprint
from .qt import QtCore, QtGui, QtWidgets


SAM_PROPOSAL_RGB = (0, 205, 255)


# Stable display colors keyed by the persisted annotation class IDs.
ANNOTATION_CLASS_COLORS = {
    0: (69, 164, 255),  # Particle
    1: (112, 223, 81),  # Fiber
    2: (250, 135, 42),  # Self-crossed tube
    3: (230, 220, 86),  # Crossed tubes
    4: (127, 145, 255),  # Agglomeration
    5: (231, 125, 188),  # Adhered objects
}


def annotation_overlay(session, proposal, bounds=None, *, preview_tool=None, hidden=(), shade_invalid=True,
                       proposal_opacity=ANNOTATION_DEFAULTS['sam_mask_opacity']):
    """Compose annotation layers in display order, optionally after a brush passes."""
    if bounds is None:
        h, w = session.image.shape
        bounds = (0, 0, w, h)
    x0, y0, x1, y1 = bounds
    crop = np.s_[y0:y1, x0:x1]
    rgba = np.zeros((y1-y0, x1-x0, 4), np.uint8)
    if shade_invalid:
        rgba[~session.valid[crop]] = (65, 65, 65, 210)
    selected_color = (255, 196, 48, 150)
    for ident, obj in session.objects.items():
        if ident in hidden:
            continue
        selected = ident == session.selected_id
        color = (64, 208, 185, 125) if obj['reviewed'] else (180, 130, 255, 125)
        if selected:
            color = selected_color
        class_color = ANNOTATION_CLASS_COLORS.get(obj['class_id'])
        if class_color is not None:
            color = (*class_color, 180 if selected else 125)
        if selected and proposal is None and preview_tool in ('paint', 'erase'):
            if preview_tool == 'paint':
                rgba[:] = color
        else:
            rgba[obj['mask'][crop]] = color
    if session.selected_id is None and proposal is None and preview_tool == 'paint':
        rgba[:] = selected_color
    if preview_tool == 'ignore':
        rgba[:] = (245, 80, 80, 160)
    elif preview_tool != 'unignore':
        rgba[session.ignore[crop]] = (245, 80, 80, 160)
    if proposal is not None and proposal_opacity:
        color = (*SAM_PROPOSAL_RGB, (255 * proposal_opacity + 50) // 100)
        if preview_tool == 'paint':
            rgba[:] = color
        elif preview_tool != 'erase':
            rgba[proposal[crop]] = color
    return rgba


class TrainingGestures(QtCore.QObject):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.points = []
        self.width = 1
        self.started = None
        self.drag_tool = None
        self.patches = []
        self.box_item = None
        self.box_text = None
        self.cursor = None
        self.line_item = None
        self._prompt_click = False
        editor.viewer.view.viewport().installEventFilter(self)
        editor.viewer.view.installEventFilter(self)

    def _remove(self, item):
        if item is not None:
            try:
                scene = item.scene()
                if scene is not None:
                    scene.removeItem(item)
            except RuntimeError:
                # Clearing a Qt scene also deletes its temporary graphics items.
                pass

    def cancel(self, *, completed=False):
        e = self.editor
        if not completed and self.points and e.session is not None:
            details = dict(points_xy=self.points, width=self.width, tool=self.drag_tool,
                           duration_ms=round((perf_counter() - self.started) * 1000))
            if self.drag_tool == 'box':
                e.record_prompt_effort('box_cancel', **details)
            else:
                index = e.proposal_list.currentIndex()
                proposal = e.session.pending_proposals[index] if e._proposal is not None and index >= 0 else None
                ident = e.session.selected_id if proposal is None and self.drag_tool not in ('ignore', 'unignore') else None
                e.record_mask_effort('gesture_cancel', object_id=ident, proposal=proposal, **details)
        for item in self.patches:
            self._remove(item)
        for item in (self.box_item, self.box_text, self.cursor, self.line_item):
            self._remove(item)
        self.patches.clear()
        self.points.clear()
        self.started = None
        self.drag_tool = None
        self.box_item = self.box_text = self.cursor = None
        self.line_item = None

    def _box(self, end):
        start = self.points[0]
        x0, x1 = sorted((start[0], end[0]))
        y0, y1 = sorted((start[1], end[1]))
        return [x0, y0, x1+1, y1+1]

    def _show_box(self, end):
        x0, y0, x1, y1 = self._box(end)
        scene = self.editor.viewer.scene
        if self.box_item is None:
            pen = QtGui.QPen(QtGui.QColor('#4ec7df'))
            pen.setCosmetic(True)
            self.box_item = scene.addRect(QtCore.QRectF(), pen)
            self.box_item.setScale(self.editor.annotation_scale)
            self.box_item.setZValue(4)
            self.box_text = scene.addSimpleText('')
            self.box_text.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            self.box_text.setBrush(QtGui.QColor('#4ec7df'))
            self.box_text.setZValue(5)
        self.box_item.setRect(x0, y0, x1-x0, y1-y0)
        self.box_text.setText(tr('{w} × {h} px', w=x1-x0, h=y1-y0))
        scale = self.editor.annotation_scale
        self.box_text.setPos(x0*scale, y0*scale)

    def _cursor_at(self, point, width):
        if self.cursor is None:
            pen = QtGui.QPen(QtGui.QColor('#63d9fa'))
            pen.setCosmetic(True)
            self.cursor = self.editor.viewer.scene.addEllipse(QtCore.QRectF(), pen)
            self.cursor.setScale(self.editor.annotation_scale)
            self.cursor.setZValue(5)
        radius = (width-1)//2
        self.cursor.setRect(point[0]-radius, point[1]-radius, width, width)

    def _segment(self, tool, points):
        """Render only the new segment over existing scene data. Commit once at release."""
        e = self.editor
        bounds, covered = footprint(e.session.image.shape, points, self.width)
        x0, y0, x1, y1 = bounds
        covered &= e.session.valid[y0:y1, x0:x1]
        if tool == 'paint' and e._proposal is not None:
            covered &= ~e.session.ignore[y0:y1, x0:x1]
        if not covered.any():
            return
        w, h = x1-x0, y1-y0
        rgba = annotation_overlay(e.session, e._proposal, bounds, preview_tool=tool, hidden=e.pair.edit_masks.hidden,
                                  shade_invalid=e._grid is None,
                                  proposal_opacity=e._sam_mask_opacity())
        layer = QtGui.QImage(rgba.tobytes(), w, h, w*4, QtGui.QImage.Format.Format_RGBA8888).copy()
        scale = e.annotation_scale
        current = (e._tile_frame.copy(x0, y0, w, h) if scale != 1 else
                   e.viewer._pixmap_item.pixmap().copy(x0, y0, w, h).toImage())
        current = current.convertToFormat(QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        painter = QtGui.QPainter(current)
        painter.drawImage(0, 0, layer)
        alpha = QtGui.QImage((covered.astype(np.uint8)*255).tobytes(), w, h, w, QtGui.QImage.Format.Format_Alpha8).copy()
        painter.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.drawImage(0, 0, alpha)
        painter.end()
        item = e.viewer.scene.addPixmap(QtGui.QPixmap.fromImage(current))
        item.setScale(scale)
        item.setPos(x0*scale, y0*scale)
        item.setZValue(2)
        self.patches.append(item)

    def _apply_stroke(self, tool, points, width, elapsed_ms):
        e = self.editor
        if tool not in ('paint', 'erase') or e._proposal is None:
            mask_tool = tool in ('paint', 'erase')
            reviewed = [ident for ident, obj in e.session.objects.items() if obj['shape_reviewed']] if tool == 'ignore' else []
            changed = False
            try:
                changed = e.session.paint(points, width, erase=tool in ('erase', 'unignore'),
                                          target='object' if mask_tool else 'ignore',
                                          create=tool == 'paint', gesture_ms=elapsed_ms)
            finally:
                e.record_mask_effort(tool, object_id=e.session.selected_id if mask_tool else None,
                                     points_xy=points, width=width, duration_ms=elapsed_ms, changed=changed)
            if changed:
                for ident in reviewed:
                    if not e.session.objects[ident]['shape_reviewed']:
                        e.record_mask_effort('coverage_invalidated', object_id=ident, shape_reviewed=False)
                e._changed()
            return
        (x0, y0, x1, y1), pixels = footprint(e._proposal.shape, points, width)
        region = e._proposal[y0:y1, x0:x1]
        if tool == 'paint':
            pixels &= e.session.valid[y0:y1, x0:x1] & ~e.session.ignore[y0:y1, x0:x1]
        i = e.proposal_list.currentIndex()
        changed = bool(np.any(pixels & (region if tool == 'erase' else ~region)))
        e.record_mask_effort(tool, proposal=e.session.pending_proposals[i],
                             points_xy=points, width=width, duration_ms=elapsed_ms, changed=changed)
        if not changed:
            return
        e._proposal_undo.append(e._proposal.copy())
        limit = max(1, min(40, ANNOTATION_DEFAULTS['max_undo_bytes']//e._proposal.nbytes))
        del e._proposal_undo[:-limit]
        e._proposal_redo.clear()
        region[pixels] = tool == 'paint'
        e._proposal_provenance['manually_modified'] = True
        e._proposals[i] = e._proposal.copy()
        e.session.update_proposal(i, e._proposal, e._proposal_provenance,
                                  edit=dict(tool=tool, width=width, points_xy=points, gesture_ms=elapsed_ms))
        e._save_proposal_changes()
        e._draw()

    def _remove_prompt_at(self, viewport_position):
        # Prompt markers keep their screen size while the native image zooms.
        e = self.editor
        transform = e.viewer.view.viewportTransform()
        scale = e.annotation_scale
        nearest = None
        distance_limit = 8**2
        for i, (x, y, _) in enumerate(e.points):
            delta = transform.map(QtCore.QPointF((x+.5)*scale, (y+.5)*scale)) - viewport_position
            distance = delta.x()**2 + delta.y()**2
            # Equidistant markers are drawn in insertion order, newest on top.
            if distance <= distance_limit:
                nearest, distance_limit = i, distance
        if nearest is None:
            click = e.native_point(viewport_position.toPoint())
            e.record_prompt_effort('point_remove_miss', point_xy=click)
            return False
        x, y, label = e.points[nearest]
        e.record_prompt_effort('point_remove', point_xy=(x, y), label=label,
                               click_xy=e.native_point(viewport_position.toPoint()))
        del e.points[nearest]
        e.prompt_changed()
        return True

    def eventFilter(self, watched, event):
        kind = QtCore.QEvent.Type
        action = event.type()
        e = self.editor
        keys = QtCore.Qt.Key
        if e._contour_effort and e.viewer.polygon.active:
            if (action in (kind.MouseButtonPress, kind.MouseButtonDblClick, kind.MouseButtonRelease)
                    and watched is e.viewer.view.viewport()
                    and event.button() == QtCore.Qt.MouseButton.LeftButton):
                operation = {kind.MouseButtonPress: 'contour_click', kind.MouseButtonDblClick: 'contour_click',
                             kind.MouseButtonRelease: 'contour_release'}[action]
                e.record_contour_effort(operation, point_xy=e.native_point(event.position().toPoint()),
                                        double_click=action == kind.MouseButtonDblClick)
            elif action == kind.KeyPress:
                if event.matches(QtGui.QKeySequence.StandardKey.Undo):
                    e.record_contour_effort('contour_undo')
                elif event.key() in (keys.Key_Escape, keys.Key_Backspace, keys.Key_Return, keys.Key_Enter):
                    e.record_contour_effort({
                        keys.Key_Escape: 'contour_clear', keys.Key_Backspace: 'contour_remove',
                        keys.Key_Return: 'contour_close', keys.Key_Enter: 'contour_close'}[event.key()])
            return False
        if action in (kind.Hide, kind.UngrabMouse, kind.FocusOut):
            self.cancel()
            return False
        if action in (kind.ShortcutOverride, kind.KeyPress):
            if (self.points or self.editor._split_preview is not None) and event.key() == QtCore.Qt.Key.Key_Escape:
                event.accept()
                if action == kind.KeyPress:
                    self.cancel()
                    self.editor._discard_split()
                return True
            return False
        if action == kind.Leave:
            self._remove(self.cursor)
            self.cursor = None
            return False
        # On Windows the context-menu event arrives separately after the release.
        # Consume it even if removing the last point changed the active tool.
        if action == kind.ContextMenu and event.reason() == QtGui.QContextMenuEvent.Reason.Mouse:
            if self._prompt_click or (e.session is not None and not e.viewer.measurement_active
                                      and e.tools.currentData() in ('positive', 'negative', 'box')):
                self._prompt_click = False
                event.accept()
                return True
        if action not in (kind.MouseButtonPress, kind.MouseButtonDblClick, kind.MouseMove, kind.MouseButtonRelease):
            return False
        if action == kind.MouseButtonPress:
            self._prompt_click = False
        if (watched is not e.viewer.view.viewport() or e.session is None
                or e.viewer._pixmap_item is None or e.viewer.measurement_active):
            return False
        tool = e.tools.currentData()
        if action != kind.MouseMove and event.button() == QtCore.Qt.MouseButton.RightButton:
            prompt_tool = tool in ('positive', 'negative', 'box')
            if (action == kind.MouseButtonPress and not self.points
                    and (prompt_tool or (tool == 'select' and e.points and e._prompt_items))):
                self._prompt_click = self._remove_prompt_at(event.position()) or prompt_tool
            if self._prompt_click or prompt_tool:
                QtWidgets.QToolTip.hideText()
                event.accept()
                return True
        if action == kind.MouseButtonDblClick:
            return False
        p = e.native_point(event.position().toPoint())
        h, w = e.session.image.shape
        inside = 0 <= p[0] < w and 0 <= p[1] < h
        left = QtCore.Qt.MouseButton.LeftButton
        brush = tool in ('paint', 'erase', 'ignore', 'unignore')
        if action == kind.MouseButtonPress and event.button() == left:
            self.cancel()
            e.viewer.view.setFocus(QtCore.Qt.FocusReason.MouseFocusReason)
            if not inside:
                if tool in ('positive', 'negative', 'box'):
                    e.record_prompt_effort('box_invalid' if tool == 'box' else 'point_invalid',
                                           point_xy=p, reason='outside_image',
                                           label=int(tool == 'positive') if tool != 'box' else None)
                return tool != 'select'
            if tool == 'select':
                for ident, obj in reversed(list(e.session.objects.items())):
                    if ident not in e.pair.edit_masks.hidden and obj['mask'][p[1], p[0]]:
                        e.proposal_list.setCurrentIndex(-1)
                        e.session.select(ident)
                        e._refresh()
                        break
                return False
            if tool == 'split_markers':
                try:
                    e._place_split_marker(p)
                except Exception as error:
                    e._error(error)
                return True
            if tool in ('positive', 'negative'):
                if tool == 'positive' and (not e.session.valid[p[1], p[0]] or e.session.ignore[p[1], p[0]]):
                    e.record_prompt_effort('point_invalid', point_xy=p, label=1, reason='invalid_pixels')
                    e._error(tr('The positive prompt is outside valid pixels.'))
                else:
                    label = int(tool == 'positive')
                    e.record_prompt_effort('point_add', point_xy=p, label=label)
                    e.points.append((*p, label))
                    e.prompt_changed()
                return True
            if brush or tool in ('box', 'split_line', 'trace_fiber'):
                if (tool in ('paint', 'erase', 'split_line', 'trace_fiber') and e._proposal is None
                        and e.session.selected_id in e.pair.edit_masks.hidden):
                    e.pair.edit_masks.show_object(e.session.selected_id)
                self.points = [p]
                self.width = e.brush.value()
                self.drag_tool = tool
                self.started = perf_counter()
                if tool in ('split_line', 'trace_fiber'):
                    e._discard_split()
                    if e.session.selected_id is None or e._proposal is not None:
                        self.cancel()
                        e._error(tr('Select an object before drawing its separator.'))
                        return True
                    color = QtGui.QColor('#ff9d32')
                    if tool == 'trace_fiber':
                        color.setAlpha(150)
                    pen = QtGui.QPen(color, self.width if tool == 'trace_fiber' else 2)
                    pen.setCosmetic(tool == 'split_line')
                    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
                    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
                    path = QtGui.QPainterPath(QtCore.QPointF(p[0]+.5, p[1]+.5))
                    self.line_item = e.viewer.scene.addPath(path, pen)
                    self.line_item.setScale(e.annotation_scale)
                    self.line_item.setZValue(6)
                elif brush:
                    e.cancel_sam()
                    self._segment(tool, [p])
                    self._cursor_at(p, self.width)
                else:
                    self._show_box(p)
                return True
        if not self.points:
            if action == kind.MouseMove and brush:
                if inside:
                    self._cursor_at(p, e.brush.value())
                else:
                    self._remove(self.cursor)
                    self.cursor = None
            return False
        p = (min(max(p[0], 0), w-1), min(max(p[1], 0), h-1))
        if action == kind.MouseMove:
            if p != self.points[-1]:
                if tool == 'box':
                    self._show_box(p)
                elif tool in ('split_line', 'trace_fiber'):
                    path = self.line_item.path()
                    path.lineTo(p[0]+.5,p[1]+.5)
                    self.line_item.setPath(path)
                else:
                    self._segment(tool, [self.points[-1], p])
                    self._cursor_at(p, self.width)
                self.points.append(p)
            return True
        if action == kind.MouseButtonRelease and event.button() == left:
            points = self.points + ([p] if self.points[-1] != p else [])
            box, width = self._box(p), self.width
            elapsed_ms = round((perf_counter() - self.started) * 1000)
            self.cancel(completed=True)
            try:
                if tool in ('split_line', 'trace_fiber'):
                    e.record_mask_effort('split_preview', object_id=e.session.selected_id,
                                         points_xy=points, width=width, duration_ms=elapsed_ms, tool=tool)
                    e._preview_split(points, width if tool == 'trace_fiber' else None, gesture_ms=elapsed_ms)
                elif tool == 'box':
                    if points[0] != p:
                        e.record_prompt_effort('box_set', box_xyxy=box, duration_ms=elapsed_ms)
                        e.box = box
                        e.prompt_changed()
                    else:
                        e.record_prompt_effort('box_invalid', point_xy=p, duration_ms=elapsed_ms,
                                               reason='empty_drag')
                        e.status.setText(tr('Drag across the object to draw a SAM box.'))
                else:
                    self._apply_stroke(tool, points, width, elapsed_ms)
            except Exception as error:
                e._error(error)
            return True
        return False
