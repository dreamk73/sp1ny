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

    @staticmethod
    def clamped(start: float, end: float) -> Optional[Tuple[float, float]]:
        """The range that set(start, end) would store: ordered and kept within the signal, or None if empty"""
        start, end = sorted((float(start), float(end)))
        if getattr(player, "_wav", None) is not None:
            duration = player._wav.shape[0] / player._sampling_rate
            start, end = max(start, 0.0), min(end, duration)
        return (start, end) if end > start else None

    def set(self, start: float, end: float) -> None:
        clamped = self.clamped(start, end)
        if clamped is None:
            self.clear()
            return
        start, end = clamped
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


class Cursor(QtCore.QObject):
    """The time cursor (in seconds): where a click happened, where a boundary gets inserted"""

    # Emitted with the new time or None when the cursor is cleared
    sigChanged = QtCore.Signal(object)

    def __init__(self):
        super().__init__()
        self._time: Optional[float] = None

    @property
    def time(self) -> Optional[float]:
        return self._time

    def set(self, time: float) -> None:
        time = max(float(time), 0.0)
        if getattr(player, "_wav", None) is not None:
            time = min(time, player._wav.shape[0] / player._sampling_rate)
        if time == self._time:
            return
        self._time = time
        self.sigChanged.emit(time)

    def clear(self) -> None:
        if self._time is None:
            return
        self._time = None
        self.sigChanged.emit(None)


cursor = Cursor()
