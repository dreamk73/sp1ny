from pyqtgraph.Qt import QtWidgets


class PaneHeightsDialog(QtWidgets.QDialog):
    """Dialog to set the height (in pixels) of each visualisation pane."""

    def __init__(self, area, parent=None):
        """
        Parameters
        ----------
        area : spiny.ui.VisualisationArea
            The area whose panes are configured
        """
        super().__init__(parent)
        self.setWindowTitle("Pane heights")
        self._area = area

        form = QtWidgets.QFormLayout()
        self._spinboxes = {}
        heights = area.paneHeights()
        for name in area.panes:
            sb = QtWidgets.QSpinBox()
            sb.setRange(area.MIN_PANE_HEIGHT, 5000)
            sb.setSingleStep(10)
            sb.setSuffix(" px")
            sb.setValue(heights[name])
            if not area.isPaneVisible(name):
                sb.setToolTip("This pane is hidden; the height is used when it is shown again")
            form.addRow(name if area.isPaneVisible(name) else f"{name} (hidden)", sb)
            self._spinboxes[name] = sb

        self._fit = QtWidgets.QCheckBox("Scale to fit window")
        self._fit.setToolTip(
            "Checked: panes keep these relative proportions and fill the window.\n"
            "Unchecked: panes get exactly these heights; scroll if they exceed the window."
        )
        self._fit.setChecked(area.fitToWindow())
        form.addRow(self._fit)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Apply
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Apply).clicked.connect(self.apply)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def apply(self):
        self._area.setPaneHeights({n: sb.value() for n, sb in self._spinboxes.items()}, self._fit.isChecked())

    def accept(self):
        self.apply()
        super().accept()
