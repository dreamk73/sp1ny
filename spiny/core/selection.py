"""The current time selection, shared by all the panes (and the player)."""

from typing import Optional, Tuple

from pyqtgraph.Qt import QtCore

from .wav import player


class Selection(QtCore.QObject):
    """A time interval (in seconds) selected by the user, or None"""

    # Emitted with (start, end) or None when the selection is cleared
    sigChanged = QtCore.Signal(object)

    def __init__(self):
        super().__init__()
        self._range: Optional[Tuple[float, float]] = None

    @property
    def range(self) -> Optional[Tuple[float, float]]:
        return self._range

    def set(self, start: float, end: float) -> None:
        start, end = sorted((float(start), float(end)))

        # Keep the selection within the signal
        if getattr(player, "_wav", None) is not None:
            duration = player._wav.shape[0] / player._sampling_rate
            start, end = max(start, 0.0), min(end, duration)

        if end <= start:
            self.clear()
            return
        if self._range == (start, end):
            return

        self._range = (start, end)
        self.sigChanged.emit(self._range)

    def clear(self) -> None:
        if self._range is None:
            return
        self._range = None
        self.sigChanged.emit(None)


selection = Selection()
