import pyqtgraph as pg
from pyqtgraph.Qt import QtGui, QtWidgets
from pyqtgraph.dockarea import Dock

from spiny.core import player
from spiny.gui.items import SelectablePlotItem, SelectionRegion


class PitchPlotWidget(pg.PlotWidget):
    """Plot of the F0 contour, time-aligned with the other panes."""

    def __init__(self, parent=None):
        super().__init__(parent=parent, plotItem=SelectablePlotItem(lock_y_axis=True, default_padding=0))

        color = QtWidgets.QApplication.instance().palette().color(QtGui.QPalette.ColorRole.Text)
        self._curve = self.plotItem.plot(pen=pg.mkPen(color, width=2))

        cursor = pg.InfiniteLine(pos=0, movable=False, angle=90, pen=pg.mkPen({"color": "#F00", "width": 2}))
        player.add_position_handler(cursor.setValue)
        self.plotItem.addItem(cursor)
        self.plotItem.getViewBox().addItem(SelectionRegion(), ignoreBounds=True)  # shared selection

    def setPitch(self, times, f0, min_f0, max_f0):
        # connect="finite" breaks the line at NaN (unvoiced) frames
        self._curve.setData(times, f0, connect="finite")

        duration = player._wav.shape[0] / player._sampling_rate
        self.plotItem.setLimits(xMin=0, xMax=duration, yMin=0, yMax=max_f0 * 1.2)
        self.plotItem.setYRange(min_f0, max_f0, padding=0.05)


class PitchDock(Dock):
    """Dock hosting the pitch plot; extraction is deferred until the dock is first shown."""

    def __init__(self, name, size, extractor, wav_plot):
        super().__init__(name=name, size=size)
        self._extractor = extractor

        self.pitch_plot = PitchPlotWidget()
        self.pitch_plot.hideAxis("bottom")
        self.pitch_plot.getAxis("left").setWidth(50)  # FIXME: hardcoded, but matches the other panes
        self.pitch_plot.setXLink(wav_plot)
        self.addWidget(self.pitch_plot)

    def refresh(self):
        self.pitch_plot.setPitch(
            self._extractor.times, self._extractor.f0, self._extractor.min_f0, self._extractor.max_f0
        )

    def showEvent(self, ev):
        super().showEvent(ev)
        if not self._extractor.is_extracted:
            try:
                self._extractor.extract()
                self.refresh()
            except Exception as ex:
                self._extractor.logger.error(f"Pitch extraction failed: {ex}")
