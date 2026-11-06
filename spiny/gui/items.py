import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui
from spiny.core import cursor, player, selection


###############################################################################
# Classes
###############################################################################
class SelectablePlotItem(pg.PlotItem):
    """PlotItem using a SelectableViewBox instead of a standard pg.ViewBox"""

    def __init__(self, lock_y_axis=False, **kwargs):
        """
        Parameters
        ----------

        kwargs : keyword arguments
            Used to transmit values to pg.plotItem. *The keyword viewBox is ignored*

        """
        vb = SelectableViewBox(lock_y_axis=lock_y_axis)
        kwargs["viewBox"] = vb
        super().__init__(**kwargs)
        vb.setParentItem(self)
        # No auto-range ("A") button: the panes are linked in time, a per-pane reset would be confusing
        self.hideButtons()


class LinkedInfiniteLine(pg.InfiniteLine):
    def __init__(
        self,
        linked_line=None,
        pos=None,
        angle=90,
        pen=None,
        movable=False,
        bounds=None,
        hoverPen=None,
        label=None,
        labelOpts=None,
        span=(0, 1),
        markers=None,
        name=None,
    ):
        super().__init__(pos, angle, pen, movable, bounds, hoverPen, label, labelOpts, span, markers, name)

        self._linked_line = linked_line
        if linked_line is not None:
            linked_line._linked_line = self


class SegmentItem(pg.LinearRegionItem):
    """A segment item which is a specific pg.LinearRegionItem

    Attributes
    ----------
    start : float
        The start position (in seconds)

    end : float
        The end position (in seconds)

    movable : bool
        Indicate if the segment can be moved (start and end are changing)

    """

    def __init__(
        self,
        segment,
        movable=True,
        related=[],
        span=(0, 1),
        swapMode="sort",
        clipItem=None,
        pen=None,
        hoverPen=None,
        bounds=None,
    ):
        """
        Parameters
        ----------

        movable : bool
            Indicate if the segment can be moved (start and end are changing).
            (default: False)

        related : list
            List of related segments (instances of SegmentItem). (default: [])
        """

        pg.GraphicsObject.__init__(self)

        self._segment = segment
        self._related = related
        self._is_zoomed_in = False

        self.orientation = "vertical"
        self.blockLineSignal = False
        self.moving = False
        self.mouseHovering = False
        self.span = span
        self.swapMode = swapMode
        self.clipItem = clipItem

        self._boundingRectCache = None
        self._clipItemBoundsCache = None

        # note RedefinedLinearRegionItem.Horizontal and RedefinedLinearRegionItem.Vertical
        # are kept for backward compatibility.
        lineKwds = dict(
            movable=movable,
            bounds=bounds,
            span=span,
            pen=pen,
            hoverPen=hoverPen,
        )

        self.lines = [
            LinkedInfiniteLine(pos=QtCore.QPointF(self._segment.start_time, 0), angle=90, **lineKwds),
            LinkedInfiniteLine(pos=QtCore.QPointF(self._segment.end_time, 0), angle=90, **lineKwds),
        ]

        brush = QtGui.QBrush(QtGui.QColor(0, 0, 255, 50))
        self.setBrush(brush)
        hover_brush = QtGui.QBrush(QtGui.QColor(255, 0, 0, 50))
        self.setHoverBrush(hover_brush)

        self.setMovable(movable)

        # Set the bounds

        for line in self.lines:
            line.setParentItem(self)
            line.sigPositionChangeFinished.connect(self.lineMoveFinished)
        self.lines[0].sigPositionChanged.connect(self._line0Moved)
        self.lines[1].sigPositionChanged.connect(self._line1Moved)
        self.sigRegionChangeFinished.connect(self._update_bounds)

    def setRegion(self, bounds):
        """Set the values for the edges of the region. If related items have been specified, they are
        updated with the same bound values.

        Parameters
        ----------
        bounds : (float, float)
            the new (start, end) values

        """
        # Get segment informations
        if bounds[1] < bounds[0]:
            self._segment.start_time = bounds[1]
            self._segment.end_time = bounds[0]
        else:
            self._segment.start_time = bounds[0]
            self._segment.end_time = bounds[1]
        bounds = (self._segment.start_time, self._segment.end_time)

        super().setRegion(bounds)

        for s in self._related:
            s.setRegion(bounds)

    def mouseClickEvent(self, ev):
        """The click event handler.


        Parameters
        ----------
        ev : pg.QMouseEvent

        """
        super().mouseClickEvent(ev)

        # Check which key is pressed
        modifier_pressed = ev.modifiers()

        if (ev.buttons() == QtCore.Qt.MouseButton.LeftButton) and ev.double():
            if modifier_pressed == QtCore.Qt.KeyboardModifier.ControlModifier:
                player.play(start=self._segment.start_time, end=self._segment.end_time)
            elif modifier_pressed == QtCore.Qt.KeyboardModifier.ShiftModifier:
                self.parentWidget().removeSegment()
            elif (modifier_pressed == QtCore.Qt.KeyboardModifier.NoModifier) and self._is_zoomed_in:
                self.parentWidget().setXRange(0, self.parentWidget().state["limits"]["xLimits"][1])
                self._is_zoomed_in = not self._is_zoomed_in
            elif modifier_pressed == QtCore.Qt.KeyboardModifier.NoModifier:
                self.parentWidget().setXRange(self._segment.start_time, self._segment.end_time)
                self._is_zoomed_in = not self._is_zoomed_in

    def _update_bounds(self, ev):
        self._segment.start_time = self.lines[0].getXPos()
        self._segment.end_time = self.lines[1].getXPos()


class TimeNavigationViewBox(pg.ViewBox):
    """ViewBox where wheel/trackpad gestures navigate along the time axis

    - a swipe (in any direction) or the mouse wheel scrolls in time
    - Cmd (macOS) / Ctrl (other platforms) + swipe or wheel zooms in time
    """

    # Fraction of the visible duration scrolled per mouse-wheel notch
    WHEEL_STEP_FRACTION = 0.1

    def wheelEvent(self, ev, axis=None):
        if not self.state["mouseEnabled"][0]:
            ev.ignore()
            return

        # NOTE: on macOS, Qt maps the Cmd key to ControlModifier
        if ev.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
            super().wheelEvent(ev, axis=0)
            return

        pixel_delta = ev.pixelDelta()
        if not pixel_delta.isNull():
            # Trackpad: follow the fingers. Both directions scroll in time: swiping towards the
            # left or the top moves forward in time (Qt already applies the "natural scrolling" setting)
            shift = -(pixel_delta.x() + pixel_delta.y()) * self.viewPixelSize()[0]
        else:
            # Mouse wheel: 120 units per notch, scrolling down moves forward in time
            (x_min, x_max), _ = self.viewRange()
            shift = -ev.delta() / 120 * self.WHEEL_STEP_FRACTION * (x_max - x_min)

        self.translateBy(x=shift)
        ev.accept()
        self.sigRangeChangedManually.emit([True, False])


class SelectableViewBox(TimeNavigationViewBox):
    """Viewbox driving the shared time selection (spiny.core.selection)

    - drag: select a time interval (the cursor goes to its start)
    - click: place the cursor and clear the selection
    - shift + drag: pan
    """

    def __init__(self, lock_y_axis=False, *args, **kwargs):
        """
        Parameters
        ----------
        lock_y_axis : bool
            If True, zooming never affects the y axis

        args, kwargs :
            Transmitted to pg.ViewBox
        """

        super().__init__(*args, **kwargs)

        self.setMouseEnabled(x=True, y=lock_y_axis)
        self._lock_y_axis = lock_y_axis

    def mouseDragEvent(self, ev):
        """Dragging selects a time interval; shift + dragging pans

        Parameters
        ----------
        ev : pg.MouseDragEvent
        """
        if ev.button() != QtCore.Qt.MouseButton.LeftButton:
            super().mouseDragEvent(ev)
            return

        if ev.modifiers() == QtCore.Qt.KeyboardModifier.ShiftModifier:
            super().mouseDragEvent(ev)
            return

        start = self.mapToView(ev.buttonDownPos()).x()
        end = self.mapToView(ev.pos()).x()
        selection.set(start, end)
        cursor.set(min(start, end))
        ev.accept()

    def mouseClickEvent(self, ev):
        """A simple left click places the cursor and clears the selection (right click opens the context menu)"""
        if ev.button() == QtCore.Qt.MouseButton.LeftButton and not ev.double():
            selection.clear()
            cursor.set(self.mapToView(ev.pos()).x())
            ev.accept()
            return
        super().mouseClickEvent(ev)

    def scaleBy(self, s=None, center=None, x=None, y=None):
        """
        Scale by *s* around given center point (or center of view).
        *s* may be a pg.Point or tuple (x, y).

        Optionally, x or y may be specified individually. This allows the other
        axis to be left unaffected (note that using a scale factor of 1.0 may
        cause slight changes due to floating-point error).
        """

        if s is not None:
            x, y = s[0], s[1]

        if self._lock_y_axis:
            y = None

        affect = [x is not None, y is not None]
        if not any(affect):
            return

        scale = pg.Point([1.0 if x is None else x, 1.0 if y is None else y])

        if self.state["aspectLocked"] is not False:
            scale[0] = scale[1]

        vr = self.targetRect()
        if center is None:
            center = pg.Point(vr.center())
        else:
            center = pg.Point(center)

        tl = center + (vr.topLeft() - center) * scale
        br = center + (vr.bottomRight() - center) * scale

        if not affect[0]:
            self.setYRange(tl.y(), br.y(), padding=0)
        elif not affect[1]:
            self.setXRange(tl.x(), br.x(), padding=0)
        else:
            self.setRange(QtCore.QRectF(tl, br), padding=0)


class SelectionRegion(pg.LinearRegionItem):
    """Overlay rendering the shared selection in a pane

    In interactive panes, the edges of the selection can be dragged to adjust it. In non-interactive
    panes (e.g. the annotation tiers), the overlay ignores the mouse so the items below stay clickable.
    """

    BRUSH = (255, 170, 0, 80)
    PEN = (230, 130, 0, 255)

    def __init__(self, interactive=True):
        super().__init__(
            values=(0, 0),
            brush=pg.mkBrush(self.BRUSH),
            hoverBrush=pg.mkBrush(self.BRUSH),
            pen=pg.mkPen(self.PEN, width=1),
            hoverPen=pg.mkPen(self.PEN, width=3),
            movable=interactive,
        )
        # Drawn over the other items (the annotations have an opaque background)
        self.setZValue(1000)

        if interactive:
            # Only the edges can be dragged: dragging inside the selection starts a new one
            self.movable = False
            self.sigRegionChanged.connect(self._onUserChange)
        else:
            for item in [self] + self.lines:
                item.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
                item.setAcceptHoverEvents(False)

        selection.sigChanged.connect(self._onSelectionChanged)
        self._onSelectionChanged(selection.range)

    def _onSelectionChanged(self, time_range):
        if time_range is None:
            self.hide()
            return
        self.blockSignals(True)
        self.setRegion(time_range)
        self.blockSignals(False)
        self.show()

    def _onUserChange(self):
        selection.set(*self.getRegion())


class CursorLine(pg.InfiniteLine):
    """Dashed vertical line rendering the shared time cursor (spiny.core.cursor) in a pane"""

    PEN = (0, 120, 255, 220)

    def __init__(self):
        super().__init__(
            pos=0, angle=90, movable=False, pen=pg.mkPen(self.PEN, width=1, style=QtCore.Qt.PenStyle.DashLine)
        )
        self.setZValue(900)
        self.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)
        cursor.sigChanged.connect(self._onCursorChanged)
        self._onCursorChanged(cursor.time)

    def _onCursorChanged(self, time):
        if time is None:
            self.hide()
        else:
            self.setValue(time)
            self.show()


class ViewSpanningItem(pg.GraphicsObject):
    """Base class of the items painting in device coordinates over the whole visible part of a view box"""

    def boundingRect(self):
        vb = self.getViewBox()
        return QtCore.QRectF() if vb is None else vb.viewRect()

    def viewRangeChanged(self):
        self.prepareGeometryChange()
        self.update()


class BoundaryOverlay(ViewSpanningItem):
    """Thin vertical lines showing the boundaries of the selected annotation tier in a (signal) pane"""

    SELECTED_PEN = (220, 0, 0, 255)

    def __init__(self, color=(70, 70, 70, 150)):
        super().__init__()
        # NOTE: lazy import (spiny.annotations depends on this module)
        from spiny.annotations.editing import editor

        self._editor = editor
        self._pen = pg.mkPen(color, width=1)
        self._selected_pen = pg.mkPen(self.SELECTED_PEN, width=2)
        self.setZValue(800)
        self.setAcceptedMouseButtons(QtCore.Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)
        editor.sigChanged.connect(self.update)
        editor.sigSelectionChanged.connect(self.update)

    def paint(self, painter, *args):
        vb = self.getViewBox()
        editor = self._editor
        if vb is None or not self.isVisible() or editor.model is None or editor.selected_tier is None:
            return
        if editor.selected_tier not in editor.model.annotations or editor.selected_tier in editor.model.ignored:
            return

        (x_min, x_max), (y_min, y_max) = vb.viewRange()
        times = editor.boundariesIn(editor.selected_tier, x_min, x_max)
        transform = painter.transform()
        top = transform.map(QtCore.QPointF(x_min, y_max)).y()
        bottom = transform.map(QtCore.QPointF(x_min, y_min)).y()
        top, bottom = min(top, bottom), max(top, bottom)

        painter.save()
        painter.resetTransform()
        painter.setPen(self._pen)
        selected = editor.selected_boundary
        for t in times:
            x = transform.map(QtCore.QPointF(t, 0)).x()
            if selected is not None and abs(t - selected) < 1e-6:
                painter.setPen(self._selected_pen)
                painter.drawLine(QtCore.QLineF(x, top, x, bottom))
                painter.setPen(self._pen)
            else:
                painter.drawLine(QtCore.QLineF(x, top, x, bottom))
        painter.restore()


def addPaneOverlays(view_box, boundary_color=(70, 70, 70, 150)):
    """Add the overlays shared by the signal panes: selection, cursor and annotation boundaries"""
    view_box.addItem(SelectionRegion(), ignoreBounds=True)
    view_box.addItem(CursorLine(), ignoreBounds=True)
    view_box.addItem(BoundaryOverlay(boundary_color), ignoreBounds=True)
