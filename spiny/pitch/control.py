from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from .extractor import METHODS


class PitchControlLayout(QtWidgets.QVBoxLayout):
    """Settings panel for the pitch pane (method, F0 range, time step)."""

    def __init__(self, extractor, dock):
        super().__init__()
        self._extractor = extractor
        self._dock = dock

        layout = QtWidgets.QFormLayout()

        self._wMethod = QtWidgets.QComboBox()
        self._wMethod.addItems(METHODS)
        self._wMethod.setCurrentText(extractor.method)
        layout.addRow("Method", self._wMethod)

        self._wMinF0 = self._spinbox(extractor.min_f0, " Hz")
        layout.addRow("Min F0", self._wMinF0)
        self._wMaxF0 = self._spinbox(extractor.max_f0, " Hz")
        layout.addRow("Max F0", self._wMaxF0)
        self._wTimeStep = self._spinbox(extractor.time_step * 1000, " ms", minimum=1, maximum=100)
        layout.addRow("Time step", self._wTimeStep)

        bExtract = QtWidgets.QPushButton("Extract")
        bExtract.setAutoDefault(False)
        bExtract.clicked.connect(self.extract)
        layout.addRow(bExtract)

        self._status = QtWidgets.QLabel("")
        self._status.setWordWrap(True)
        layout.addRow(self._status)

        box = QtWidgets.QGroupBox("Pitch (F0) configuration")
        box.setLayout(layout)
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        self.addWidget(box)

    @staticmethod
    def _spinbox(value, suffix, minimum=10, maximum=2000):
        w = QtWidgets.QDoubleSpinBox()
        w.setRange(minimum, maximum)
        w.setDecimals(0)
        w.setSuffix(suffix)
        w.setValue(value)
        return w

    def extract(self):
        self._extractor.method = self._wMethod.currentText()
        self._extractor.min_f0 = self._wMinF0.value()
        self._extractor.max_f0 = self._wMaxF0.value()
        self._extractor.time_step = self._wTimeStep.value() / 1000

        QtWidgets.QApplication.setOverrideCursor(QtGui.QCursor(QtCore.Qt.CursorShape.WaitCursor))
        try:
            self._extractor.extract()
            self._dock.refresh()
            n_voiced = int((self._extractor.f0 == self._extractor.f0).sum())  # NaN != NaN
            self._status.setText(f"{n_voiced} voiced frames out of {self._extractor.f0.size}")
        except Exception as ex:
            self._status.setText(f"Extraction failed: {ex}")
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
