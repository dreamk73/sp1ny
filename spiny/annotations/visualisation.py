"""Rendering and interactive editing of the annotation tiers.

Mouse (in a tier):
  - click: select the interval (or the boundary when clicking close to it) and place the cursor
  - double click: edit the label of the interval
  - drag a boundary: move it (the two adjacent intervals are updated)
  - shift + drag a boundary: also move the boundaries of the other tiers at the same time
  - drag elsewhere: select a time range; shift + drag elsewhere: pan

Keyboard (see AnnotationDock.handleKey, also available from the other panes):
  - Enter: insert a boundary at the cursor on the selected tier
  - Delete / Backspace: remove the selected boundary (the two intervals are merged)
  - typing: edit the label of the selected interval (Enter/Tab validates, Escape cancels)
  - Ctrl-l / Ctrl-r: move the closest boundary on the left / right of the cursor onto the cursor
"""

import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets
from pyqtgraph.dockarea import Dock

from spiny.core import cursor, selection
from spiny.gui.items import CursorLine, SelectionRegion, TimeNavigationViewBox, ViewSpanningItem
from .editing import EPS, editor

# Modifiers considered as "Ctrl" for the WaveSurfer-like Ctrl-l/Ctrl-r: on macOS, Qt maps the Ctrl key
# to MetaModifier and the Cmd key to ControlModifier, both are accepted
CTRL_MODIFIERS = QtCore.Qt.KeyboardModifier.ControlModifier | QtCore.Qt.KeyboardModifier.MetaModifier


class AnnotationDock(Dock):
    """Dock containing one plot per (visible) annotation tier"""

    TIER_HEIGHT = 60  # in pixels
    sigTiersChanged = QtCore.Signal()

    def __init__(self, name, size, wav_plot):
        """
        Parameters
        ----------
        name : str
            The name of the dock

        size : tuple
            The initial size of the dock

        wav_plot : pg.PlotWidget
            The waveform plot, the tiers are linked to its time axis
        """
        Dock.__init__(self, name=name, size=size)

        self._wav_plot = wav_plot

        # Prepare scrolling support
        self.scroll = QtWidgets.QScrollArea()
        self.widget = QtWidgets.QWidget()
        self.vbox = QtWidgets.QVBoxLayout()
        self.vbox.setContentsMargins(0, 0, 0, 0)
        # Stack the (fixed height) tiers at the top when the pane has spare room
        self.vbox.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)

        self.widget.setLayout(self.vbox)
        self.addWidget(self.scroll)

        # NOTE: as needed, so that the tiers keep the same width (hence time scale) as the other panes
        self.scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidgetResizable(True)
        # NOTE: no frame, so that the tiers have exactly the same position/width as the other panes
        self.scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.scroll.setWidget(self.widget)

        self._tiers_dict = dict()
        self._model = None

        editor.sigSelectionChanged.connect(self._updateSelectedTier)

    def setModel(self, model):
        self._model = model
        self.plotAnnotation()

    def plotAnnotation(self):
        """Helper to render the annotations"""
        if self._model is None:
            return

        self._tiers_dict = dict()
        duration = editor.duration()
        for name in self._model.annotations:
            if name in self._model.ignored:
                continue

            tier_plot = TierPlot(name="%s_%s" % (self.name(), name), tier_name=name, key_handler=self.handleKey)
            tier_plot.setMouseEnabled(x=True, y=False)
            tier_plot.hideAxis("bottom")
            tier_plot.setLimits(xMin=0, xMax=duration, yMin=0, yMax=1)
            tier_plot.setYRange(0, 1, padding=0)
            tier_plot.setXLink(self._wav_plot)
            tier_plot.getAxis("left").setTicks([])
            tier_plot.getAxis("left").setWidth(50)  # FIXME: hardcoded
            tier_plot.setFixedHeight(self.TIER_HEIGHT)

            self.vbox.addWidget(tier_plot)
            self._tiers_dict[name] = tier_plot

        self._updateSelectedTier()
        self.sigTiersChanged.emit()

    def requiredHeight(self):
        """Height needed to show all the tiers without scrolling"""
        n_tiers = self.vbox.count()
        if n_tiers == 0:
            return 0
        margins = self.vbox.contentsMargins()
        content = n_tiers * self.TIER_HEIGHT + (n_tiers - 1) * self.vbox.spacing() + margins.top() + margins.bottom()
        return content + 2 * self.scroll.frameWidth()

    @property
    def tiers_dict(self):
        return self._tiers_dict

    def clear(self):
        for i in reversed(range(self.vbox.count())):
            self.vbox.itemAt(i).widget().setParent(None)

    def _updateSelectedTier(self):
        for name, tier_plot in self._tiers_dict.items():
            tier_plot.setTierSelected(name == editor.selected_tier)

    def handleKey(self, ev) -> bool:
        """Editing keys; returns True if the event has been handled

        This is used by the tiers and by the other panes, so that the keys work wherever the focus is.
        """
        if editor.model is None or editor.selected_tier not in editor.model.annotations:
            return False

        key = ev.key()
        ctrl = bool(ev.modifiers() & CTRL_MODIFIERS)
        tier_name = editor.selected_tier

        # Insert a boundary at the cursor (Praat: Enter)
        if key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter) and not ctrl:
            if cursor.time is not None:
                new_interval = editor.insertBoundary(tier_name, cursor.time)
                if new_interval is not None:
                    editor.selectInterval(tier_name, new_interval)
            return True

        # Remove the selected boundary
        if key in (QtCore.Qt.Key.Key_Delete, QtCore.Qt.Key.Key_Backspace) and not ctrl:
            if editor.selected_boundary is not None:
                merged = editor.removeBoundary(tier_name, editor.selected_boundary)
                if merged is not None:
                    editor.selectInterval(tier_name, merged)
            return True

        # WaveSurfer: Ctrl-l / Ctrl-r justify the closest boundary to the cursor
        if ctrl and key in (QtCore.Qt.Key.Key_L, QtCore.Qt.Key.Key_R):
            editor.justifyBoundary(tier_name, -1 if key == QtCore.Qt.Key.Key_L else 1)
            return True

        # Typing edits the label of the selected interval
        text = ev.text()
        if text and text.isprintable() and not ctrl and editor.selected_interval is not None:
            tier_plot = self._tiers_dict.get(tier_name)
            if tier_plot is not None:
                tier_plot.editLabel(editor.selected_interval, initial_text=text)
                return True

        return False


class TierItem(ViewSpanningItem):
    """Paints the intervals (boundaries + labels) of a tier and handles the mouse interactions"""

    BOUNDARY_TOLERANCE_PX = 5
    BACKGROUND = (255, 255, 255)
    BOUNDARY_PEN = (90, 90, 90)
    HOVER_PEN = (0, 120, 255)
    SELECTED_PEN = (220, 0, 0)

    # Emitted with the interval whose label has to be edited
    sigEditRequested = QtCore.Signal(object)

    def __init__(self, tier_name):
        super().__init__()
        self._tier_name = tier_name
        self._hover_boundary = None
        self._drag_mode = None
        self.setAcceptHoverEvents(True)

        self._background = QtGui.QBrush(QtGui.QColor(*self.BACKGROUND))
        self._pen = pg.mkPen(self.BOUNDARY_PEN, width=1)
        self._hover_pen = pg.mkPen(self.HOVER_PEN, width=2)
        self._selected_pen = pg.mkPen(self.SELECTED_PEN, width=2)
        self._text_color = QtWidgets.QApplication.instance().palette().color(QtGui.QPalette.ColorRole.Text)

        editor.sigChanged.connect(self.update)
        editor.sigSelectionChanged.connect(self.update)

    @property
    def tier(self):
        return editor.tier(self._tier_name)

    def _tolerance(self):
        return self.getViewBox().viewPixelSize()[0] * self.BOUNDARY_TOLERANCE_PX

    ##########################################
    # Rendering
    ##########################################
    def paint(self, painter, *args):
        vb = self.getViewBox()
        if vb is None or editor.model is None or self._tier_name not in editor.model.annotations:
            return

        tier = self.tier
        (x_min, x_max), _ = vb.viewRange()
        transform = painter.transform()
        top = transform.map(QtCore.QPointF(0, 1)).y()
        bottom = transform.map(QtCore.QPointF(0, 0)).y()
        top, bottom = min(top, bottom), max(top, bottom)

        painter.save()
        painter.resetTransform()
        metrics = painter.fontMetrics()
        painter.setPen(self._text_color)

        boundaries = []
        for i in editor.visibleRange(tier, x_min, x_max):
            interval = tier[i]
            x_start = transform.map(QtCore.QPointF(interval.start_time, 0)).x()
            x_end = transform.map(QtCore.QPointF(interval.end_time, 0)).x()
            rect = QtCore.QRectF(x_start, top, x_end - x_start, bottom - top)
            painter.fillRect(rect, self._background)

            if interval.label and rect.width() > 6:
                text = metrics.elidedText(interval.label, QtCore.Qt.TextElideMode.ElideRight, int(rect.width() - 4))
                painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, text)

            boundaries.append((interval.start_time, x_start))
            boundaries.append((interval.end_time, x_end))

        # Boundaries on top of the intervals
        is_selected_tier = editor.selected_tier == self._tier_name
        for time, x in boundaries:
            pen = self._pen
            if (
                is_selected_tier
                and editor.selected_boundary is not None
                and abs(time - editor.selected_boundary) <= EPS
            ):
                pen = self._selected_pen
            elif self._hover_boundary is not None and abs(time - self._hover_boundary) <= EPS:
                pen = self._hover_pen
            painter.setPen(pen)
            painter.drawLine(QtCore.QLineF(x, top, x, bottom))

        painter.restore()

    ##########################################
    # Mouse interactions
    ##########################################
    def hoverEvent(self, ev):
        boundary = None
        if not ev.isExit():
            boundary = editor.nearestBoundary(self._tier_name, ev.pos().x(), self._tolerance())
            if boundary is not None:
                ev.acceptDrags(QtCore.Qt.MouseButton.LeftButton)

        if boundary is not None:
            self.setCursor(QtCore.Qt.CursorShape.SizeHorCursor)
        else:
            self.unsetCursor()
        previous = self._hover_boundary
        changed = (boundary is None) != (previous is None) or (boundary is not None and abs(boundary - previous) > EPS)
        if changed:
            self._hover_boundary = boundary
            self.update()

    def mouseClickEvent(self, ev):
        if ev.button() != QtCore.Qt.MouseButton.LeftButton:
            ev.ignore()
            return
        ev.accept()

        time = ev.pos().x()
        interval = editor.intervalAt(self._tier_name, time)
        if ev.double():
            if interval is not None:
                editor.selectInterval(self._tier_name, interval)
                self.sigEditRequested.emit(interval)
            return

        boundary = editor.nearestBoundary(self._tier_name, time, self._tolerance())
        if boundary is not None:
            editor.selectBoundary(self._tier_name, boundary)
            return

        editor.selectTier(self._tier_name)
        if interval is not None:
            editor.selectInterval(self._tier_name, interval)
        else:
            editor.clearSelection()
            selection.clear()
        cursor.set(time)

    def mouseDragEvent(self, ev):
        if ev.button() != QtCore.Qt.MouseButton.LeftButton:
            ev.ignore()
            return

        shift = bool(ev.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier)
        if ev.isStart():
            start = ev.buttonDownPos().x()
            boundary = editor.nearestBoundary(self._tier_name, start, self._tolerance())
            if boundary is not None and editor.beginBoundaryDrag(self._tier_name, boundary, aligned=shift):
                editor.selectBoundary(self._tier_name, boundary)
                self._drag_mode = "boundary"
            elif shift:
                # Let the view box pan
                self._drag_mode = None
                ev.ignore()
                return
            else:
                editor.selectTier(self._tier_name)
                self._drag_mode = "select"

        if self._drag_mode == "boundary":
            editor.dragBoundaryTo(ev.pos().x())
            if ev.isFinish():
                editor.endBoundaryDrag()
                self._drag_mode = None
        elif self._drag_mode == "select":
            start, end = ev.buttonDownPos().x(), ev.pos().x()
            selection.set(start, end)
            cursor.set(min(start, end))
            if ev.isFinish():
                self._drag_mode = None
        else:
            ev.ignore()
            return
        ev.accept()


class InlineLabelEditor(QtWidgets.QLineEdit):
    """Line edit placed over an interval to edit its label in place"""

    # Emitted when the user validates with Tab (+1) / Shift-Tab (-1) to continue with the next/previous interval
    sigNavigate = QtCore.Signal(int)
    sigCancelled = QtCore.Signal()

    def event(self, ev):
        # NOTE: Tab has to be intercepted before the focus chain handles it
        if ev.type() == QtCore.QEvent.Type.KeyPress and ev.key() in (QtCore.Qt.Key.Key_Tab, QtCore.Qt.Key.Key_Backtab):
            backwards = ev.key() == QtCore.Qt.Key.Key_Backtab or bool(
                ev.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier
            )
            self.sigNavigate.emit(-1 if backwards else 1)
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):
        if ev.key() == QtCore.Qt.Key.Key_Escape:
            self.sigCancelled.emit()
            return
        super().keyPressEvent(ev)


class TierPlot(pg.PlotWidget):
    """Plot rendering one tier"""

    SELECTED_LABEL_COLOR = "#1f5fbf"

    def __init__(self, *args, tier_name="", key_handler=None, **kwargs):
        # Same wheel/trackpad navigation as the other panes
        kwargs.setdefault("viewBox", TimeNavigationViewBox())
        super().__init__(*args, **kwargs)
        self.getViewBox().setBackgroundColor((0, 0, 0, 25))  # FIXME: harcoded
        self.getPlotItem().hideButtons()  # no auto-range ("A") button, as in the other panes
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

        self._tier_name = tier_name
        self._key_handler = key_handler
        self._inline = None  # (line edit, interval) while editing a label

        self._item = TierItem(tier_name)
        self._item.sigEditRequested.connect(lambda interval: self.editLabel(interval, select_all=True))
        vb = self.getViewBox()
        vb.addItem(self._item, ignoreBounds=True)
        vb.addItem(SelectionRegion(interactive=False), ignoreBounds=True)
        vb.addItem(CursorLine(), ignoreBounds=True)

        # Scrolling/zooming while editing a label validates it (the editor would not be at the right place anymore)
        vb.sigXRangeChanged.connect(lambda *_: self.commitLabel())

        self.setTierSelected(False)

    @property
    def tier_name(self):
        return self._tier_name

    def setTierSelected(self, selected):
        if selected:
            self.getAxis("left").setLabel(self._tier_name, color=self.SELECTED_LABEL_COLOR, **{"font-weight": "bold"})
        else:
            # NOTE: the style has to be given explicitly, pyqtgraph keeps the previous one otherwise
            color = QtWidgets.QApplication.instance().palette().color(QtGui.QPalette.ColorRole.Text).name()
            self.getAxis("left").setLabel(self._tier_name, color=color, **{"font-weight": "normal"})

    def mousePressEvent(self, ev):
        self.setFocus()
        super().mousePressEvent(ev)

    def keyPressEvent(self, ev):
        if self._key_handler is not None and self._key_handler(ev):
            ev.accept()
            return
        super().keyPressEvent(ev)

    ##########################################
    # In-place label editing
    ##########################################
    def _intervalRect(self, interval):
        """Rectangle (in viewport coordinates) of an interval, clipped to the visible part"""
        vb = self.getViewBox()
        top_left = self.mapFromScene(vb.mapViewToScene(QtCore.QPointF(interval.start_time, 1)))
        bottom_right = self.mapFromScene(vb.mapViewToScene(QtCore.QPointF(interval.end_time, 0)))
        rect = QtCore.QRect(top_left, bottom_right).normalized()
        visible = self.mapFromScene(vb.sceneBoundingRect()).boundingRect()
        return rect.intersected(visible)

    def _ensureVisible(self, interval):
        vb = self.getViewBox()
        (x_min, x_max), _ = vb.viewRange()
        if interval.start_time >= x_min and interval.end_time <= x_max:
            return
        width = max(x_max - x_min, (interval.end_time - interval.start_time) * 1.2)
        center = (interval.start_time + interval.end_time) / 2
        vb.setXRange(center - width / 2, center + width / 2, padding=0)

    def editLabel(self, interval, select_all=True, initial_text=None):
        self.commitLabel()
        self._ensureVisible(interval)

        line_edit = InlineLabelEditor(self.viewport())
        line_edit.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        line_edit.setText(interval.label)
        rect = self._intervalRect(interval)
        min_width = 80
        if rect.width() < min_width:
            rect.setLeft(max(rect.center().x() - min_width // 2, 0))
            rect.setWidth(min_width)
        line_edit.setGeometry(rect.adjusted(1, 4, -1, -4))

        self._inline = (line_edit, interval)
        line_edit.returnPressed.connect(self.commitLabel)
        line_edit.editingFinished.connect(self.commitLabel)
        line_edit.sigCancelled.connect(self.cancelLabel)
        line_edit.sigNavigate.connect(self._navigate)

        line_edit.show()
        line_edit.setFocus()
        if initial_text is not None:
            line_edit.end(False)
            line_edit.insert(initial_text)
        elif select_all:
            line_edit.selectAll()

    def _closeInline(self):
        line_edit, interval = self._inline
        self._inline = None
        line_edit.hide()
        line_edit.deleteLater()
        self.setFocus()
        return line_edit, interval

    def commitLabel(self):
        if self._inline is None:
            return
        line_edit, interval = self._closeInline()
        editor.setLabel(interval, line_edit.text())

    def cancelLabel(self):
        if self._inline is not None:
            self._closeInline()

    def _navigate(self, direction):
        if self._inline is None:
            return
        interval = self._inline[1]
        self.commitLabel()
        tier = editor.tier(self._tier_name)
        index = next((i for i, a in enumerate(tier) if a is interval), None)
        if index is None or not 0 <= index + direction < len(tier):
            return
        target = tier[index + direction]
        editor.selectInterval(self._tier_name, target)
        cursor.set(target.start_time)
        self.editLabel(target, select_all=True)
