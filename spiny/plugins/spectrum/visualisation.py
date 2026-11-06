# PyQTGraph
from pyqtgraph.Qt import QtGui, QtWidgets

# SpINY
from spiny.gui.widgets import DataWidget


class SpectrogramPlotWidget(DataWidget):
    """Image plot widget allowing to highlight some regions

    Attributes
    ----------
    _data : np.array
        matrix containing the data rendered

    plotItem : spiny.gui.items.SelectablePlotItem
        The plot item contained in the widget

    hist : pg.HistogramLUTWidget
        The histogram widget to control the image colorimetrie
    """

    def __init__(self, spectrum_extractor, parent=None, **kwargs):
        """
        Parameters
        ----------
        data: np.array
            matrix containing the data to render

        parent: pg.GraphicsObject
            the parent object

        kwargs: kwargs
            arguments passed to pg.PlotWidget

        """
        super().__init__(parent)
        color = QtWidgets.QApplication.instance().palette().color(QtGui.QPalette.ColorRole.Base)
        self.setBackground(color)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        self.enableMouse(False)

        # NOTE: needed to conserve the colormap
        self._ticks = None

        self._spectrum_extractor = spectrum_extractor

    def refresh(self):

        # 1. translate to the minimal frequency
        tr = QtGui.QTransform()
        min_y = self._spectrum_extractor._cutoff[0]
        tr.translate(0, min_y)

        # 2. scale
        y_scale = self._spectrum_extractor._cutoff[1] - self._spectrum_extractor._cutoff[0]
        y_scale /= self._spectrum_extractor._spectrum.shape[1]
        tr.scale(self._spectrum_extractor._frameshift * 0.001, y_scale)

        # Generate image item
        self._imageItem.setImage(self._spectrum_extractor._spectrum)
        self._imageItem.setTransform(tr)

        # Set the limits to focus the rendering (the image spans [min freq, max freq])
        min_freq, max_freq = self._spectrum_extractor._cutoff
        self._plotItem.setLimits(
            minYRange=0,
            maxYRange=max_freq - min_freq,
            yMin=min_freq,
            yMax=max_freq,
            xMin=0,
            xMax=self._spectrum_extractor._frameshift * 0.001 * self._spectrum_extractor._spectrum.shape[0],
        )

        # NOTE: set explicitly, as the range derived from the image transform suffers from rounding
        #       errors (e.g. 5.7e-14 instead of 0) which hides the extreme tick labels
        self._plotItem.setYRange(min_freq, max_freq, padding=0)

        # Re-apply the colormap
        if self._ticks is not None:
            self.setTicks(self._ticks)
