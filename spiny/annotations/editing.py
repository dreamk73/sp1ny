"""Editing of the annotations: boundaries, labels, undo/redo and the "unsaved changes" state.

A tier is a list of intervals (spiny.annotations.model.Annotation) sorted by time. Two consecutive
intervals sharing a time (the end of the first one is the start of the second one) define a
*boundary*: every boundary operation keeps both intervals consistent.

The editor also keeps track of what is selected for editing (a tier, an interval or a boundary).
Intervals are referenced by identity (the dataclasses compare by value).
"""

import bisect
import copy
from typing import List, Optional, Tuple

from pyqtgraph.Qt import QtCore

from spiny.core import cursor, player, selection
from .model import Annotation, AnnotationSet

# Two times closer than EPS are considered equal (seconds)
EPS = 1e-6

# Minimal duration of an interval (seconds)
MIN_INTERVAL_DURATION = 0.001

# Maximal number of undo steps kept in memory
MAX_UNDO = 200


def merge_labels(left: str, right: str) -> str:
    """Label of two merged intervals (same behaviour as Praat: texts are concatenated, or kept if equal)"""
    if left == right:
        return left
    return left + right


class AnnotationEditor(QtCore.QObject):
    # The content of the tiers (boundaries, labels) changed: views have to be repainted
    sigChanged = QtCore.Signal()

    # The list/order of the tiers changed (e.g. undo of a tier removal): views have to be rebuilt
    sigStructureChanged = QtCore.Signal()

    # The selected tier, interval or boundary changed
    sigSelectionChanged = QtCore.Signal()

    # The "unsaved changes" state changed
    sigDirtyChanged = QtCore.Signal(bool)

    def __init__(self):
        super().__init__()
        self._model: Optional[AnnotationSet] = None
        self._undo: List = []
        self._redo: List = []
        self._dirty = False
        self._drag = None

        self.selected_tier: Optional[str] = None
        self.selected_interval: Optional[Annotation] = None
        self.selected_boundary: Optional[float] = None

        selection.sigChanged.connect(self._onSelectionChanged)
        cursor.sigChanged.connect(self._onCursorChanged)

    ##########################################
    # Model
    ##########################################
    @property
    def model(self) -> Optional[AnnotationSet]:
        return self._model

    def setModel(self, model: AnnotationSet) -> None:
        self._model = model
        self._undo.clear()
        self._redo.clear()
        self._drag = None
        self.selected_tier = next(iter(model.annotations), None)
        self.selected_interval = None
        self.selected_boundary = None
        self.setDirty(False)
        self.sigSelectionChanged.emit()

    def tier(self, name: str) -> List[Annotation]:
        return self._model.annotations[name]

    def duration(self) -> float:
        """Duration covered by the annotations (at least the duration of the signal)"""
        duration = 0.0
        if getattr(player, "_wav", None) is not None:
            duration = player._wav.shape[0] / player._sampling_rate
        if self._model is not None:
            for tier in self._model.annotations.values():
                if tier:
                    duration = max(duration, tier[-1].end_time)
        return duration

    ##########################################
    # Queries
    ##########################################
    @staticmethod
    def indexAt(tier: List[Annotation], time: float) -> Optional[int]:
        """Index of the interval containing time (None if time is in a gap or outside the tier)"""
        i = bisect.bisect_right(tier, time, key=lambda a: a.start_time) - 1
        if i >= 0 and time <= tier[i].end_time:
            return i
        return None

    def intervalAt(self, tier_name: str, time: float) -> Optional[Annotation]:
        tier = self.tier(tier_name)
        i = self.indexAt(tier, time)
        return None if i is None else tier[i]

    @staticmethod
    def visibleRange(tier: List[Annotation], start: float, end: float) -> range:
        """Indexes of the intervals overlapping [start, end]"""
        first = max(bisect.bisect_right(tier, start, key=lambda a: a.start_time) - 1, 0)
        last = bisect.bisect_right(tier, end, key=lambda a: a.start_time)
        return range(first, last)

    def boundariesIn(self, tier_name: str, start: float, end: float) -> List[float]:
        """Sorted boundary times of a tier within [start, end]"""
        tier = self.tier(tier_name)
        times = []
        for i in self.visibleRange(tier, start, end):
            for t in (tier[i].start_time, tier[i].end_time):
                if start <= t <= end and (not times or abs(times[-1] - t) > EPS):
                    times.append(t)
        return times

    def _sides(self, tier: List[Annotation], time: float) -> Tuple[Optional[int], Optional[int]]:
        """Indexes of the intervals ending (left) and starting (right) at time"""
        left = right = None
        i = bisect.bisect_left(tier, time - EPS, key=lambda a: a.start_time)
        for j in (i - 1, i):
            if 0 <= j < len(tier):
                if abs(tier[j].end_time - time) <= EPS:
                    left = j
                if abs(tier[j].start_time - time) <= EPS:
                    right = j
        return left, right

    def nearestBoundary(self, tier_name: str, time: float, tolerance: float) -> Optional[float]:
        """The boundary of the tier closest to time, if it is closer than tolerance"""
        candidates = self.boundariesIn(tier_name, time - tolerance, time + tolerance)
        if not candidates:
            return None
        return min(candidates, key=lambda t: abs(t - time))

    def alignedTiers(self, time: float) -> List[str]:
        """Names of the tiers having a boundary at time"""
        return [n for n, tier in self._model.annotations.items() if any(i is not None for i in self._sides(tier, time))]

    ##########################################
    # Selection for editing
    ##########################################
    def selectTier(self, tier_name: str) -> None:
        if tier_name != self.selected_tier:
            self.selected_tier = tier_name
            self.sigSelectionChanged.emit()

    def selectInterval(self, tier_name: str, interval: Annotation) -> None:
        self.selected_tier = tier_name
        self.selected_interval = interval
        self.selected_boundary = None
        selection.set(interval.start_time, interval.end_time)
        self.sigSelectionChanged.emit()

    def selectBoundary(self, tier_name: str, time: float) -> None:
        self.selected_tier = tier_name
        self.selected_interval = None
        self.selected_boundary = time
        selection.clear()
        cursor.set(time)
        self.sigSelectionChanged.emit()

    def clearSelection(self) -> None:
        if self.selected_interval is None and self.selected_boundary is None:
            return
        self.selected_interval = None
        self.selected_boundary = None
        self.sigSelectionChanged.emit()

    def _onSelectionChanged(self, time_range):
        # The interval is not selected anymore if the time selection changed (e.g. drag in the waveform)
        # Compare with the interval as the selection stores it (kept within the signal), otherwise an
        # interval ending after the end of the wav would be deselected as soon as it is selected
        ann = self.selected_interval
        if ann is None:
            return
        expected = selection.clamped(ann.start_time, ann.end_time)
        if expected is None or time_range is None:
            same = expected is None and time_range is None
        else:
            same = abs(time_range[0] - expected[0]) <= EPS and abs(time_range[1] - expected[1]) <= EPS
        if not same:
            self.selected_interval = None
            self.sigSelectionChanged.emit()

    def _onCursorChanged(self, time):
        # The boundary is not selected anymore if the cursor moved away from it
        if self.selected_boundary is not None and (time is None or abs(time - self.selected_boundary) > EPS):
            if self._drag is None:
                self.selected_boundary = None
                self.sigSelectionChanged.emit()

    ##########################################
    # Undo / redo / dirty state
    ##########################################
    @property
    def dirty(self) -> bool:
        return self._dirty

    def setDirty(self, dirty: bool) -> None:
        if dirty != self._dirty:
            self._dirty = dirty
            self.sigDirtyChanged.emit(dirty)

    def canUndo(self) -> bool:
        return bool(self._undo)

    def canRedo(self) -> bool:
        return bool(self._redo)

    def _snapshot(self):
        # NOTE: the hidden tiers (model.ignored) are a view setting, not part of the undo history
        return copy.deepcopy(self._model.annotations)

    def checkpoint(self) -> None:
        """Save the current state for undo; to be called before any modification of the model"""
        if self._model is None:
            return
        self._undo.append(self._snapshot())
        del self._undo[:-MAX_UNDO]
        self._redo.clear()
        self.setDirty(True)

    def undo(self) -> None:
        if self._undo:
            self._redo.append(self._snapshot())
            self._restore(self._undo.pop())

    def redo(self) -> None:
        if self._redo:
            self._undo.append(self._snapshot())
            self._restore(self._redo.pop())

    def _restore(self, annotations) -> None:
        structure_changed = list(annotations) != list(self._model.annotations)
        self._model.annotations = annotations
        self._model.ignored &= set(annotations)

        # The selected interval/boundary don't exist anymore (new objects)
        if self.selected_tier not in annotations:
            self.selected_tier = next(iter(annotations), None)
        self.selected_interval = None
        self.selected_boundary = None
        self._drag = None
        self.setDirty(True)

        if structure_changed:
            self.sigStructureChanged.emit()
        self.sigChanged.emit()
        self.sigSelectionChanged.emit()

    ##########################################
    # Edits
    ##########################################
    def insertBoundary(self, tier_name: str, time: float) -> Optional[Annotation]:
        """Split the interval containing time; returns the new (right) interval or None if not possible"""
        tier = self.tier(tier_name)
        if not tier:
            duration = self.duration()
            if not MIN_INTERVAL_DURATION <= time <= duration - MIN_INTERVAL_DURATION:
                return None
            self.checkpoint()
            tier.extend([Annotation(0.0, time, ""), Annotation(time, duration, "")])
            self.sigChanged.emit()
            return tier[1]

        i = self.indexAt(tier, time)
        if i is None:
            return None
        interval = tier[i]
        if not (interval.start_time + MIN_INTERVAL_DURATION <= time <= interval.end_time - MIN_INTERVAL_DURATION):
            return None

        self.checkpoint()
        new_interval = Annotation(time, interval.end_time, "")
        interval.end_time = time
        tier.insert(i + 1, new_interval)
        self.sigChanged.emit()
        return new_interval

    def removeBoundary(self, tier_name: str, time: float) -> Optional[Annotation]:
        """Remove a boundary shared by two intervals, merging them; returns the merged interval"""
        tier = self.tier(tier_name)
        left, right = self._sides(tier, time)
        if left is None or right is None:
            return None

        self.checkpoint()
        merged = tier[left]
        merged.end_time = tier[right].end_time
        merged.label = merge_labels(merged.label, tier[right].label)
        del tier[right]
        if self.selected_boundary is not None and abs(self.selected_boundary - time) <= EPS:
            self.selected_boundary = None
        self.sigChanged.emit()
        return merged

    def setLabel(self, interval: Annotation, label: str) -> None:
        if interval.label == label:
            return
        self.checkpoint()
        interval.label = label
        self.sigChanged.emit()
        self.sigSelectionChanged.emit()  # the information panel shows the label

    def beginBoundaryDrag(self, tier_name: str, time: float, aligned: bool = False) -> bool:
        """Start moving a boundary; with aligned=True, the boundaries of the other tiers at the same time move too"""
        # The edges of the annotation (start/end of the file) stay where they are
        if time <= EPS or time >= self.duration() - EPS:
            return False

        names = self.alignedTiers(time) if aligned else [tier_name]
        if tier_name not in names:
            names.insert(0, tier_name)

        sides = []
        low, high = 0.0, self.duration()
        for name in names:
            tier = self.tier(name)
            left, right = self._sides(tier, time)
            if left is None and right is None:
                continue
            if left is not None:
                low = max(low, tier[left].start_time + MIN_INTERVAL_DURATION)
            if right is not None:
                high = min(high, tier[right].end_time - MIN_INTERVAL_DURATION)
            sides.append((None if left is None else tier[left], None if right is None else tier[right]))

        if not sides or low > high:
            return False

        self._drag = {"sides": sides, "low": low, "high": high, "time": time, "moved": False}
        return True

    def dragBoundaryTo(self, time: float) -> None:
        drag = self._drag
        if drag is None:
            return
        time = min(max(time, drag["low"]), drag["high"])
        if abs(time - drag["time"]) <= EPS / 10:
            return
        if not drag["moved"]:
            self.checkpoint()
            drag["moved"] = True

        for left, right in drag["sides"]:
            if left is not None:
                left.end_time = time
            if right is not None:
                right.start_time = time
        drag["time"] = time
        self.selected_boundary = time
        cursor.set(time)

        # Keep the time selection in sync if it is one of the modified intervals
        for left, right in drag["sides"]:
            for ann in (left, right):
                if ann is not None and ann is self.selected_interval:
                    selection.set(ann.start_time, ann.end_time)
        self.sigChanged.emit()

    def endBoundaryDrag(self) -> None:
        self._drag = None

    def moveBoundary(self, tier_name: str, time: float, new_time: float, aligned: bool = False) -> bool:
        if not self.beginBoundaryDrag(tier_name, time, aligned):
            return False
        self.dragBoundaryTo(new_time)
        self.endBoundaryDrag()
        return True

    def justifyBoundary(self, tier_name: str, direction: int) -> bool:
        """Move the closest boundary on the left (direction < 0) or right (direction > 0) of the cursor onto it

        Same behaviour as Ctrl-l / Ctrl-r in WaveSurfer.
        """
        if cursor.time is None or tier_name is None:
            return False
        time = cursor.time
        boundaries = self.boundariesIn(tier_name, 0, self.duration())
        if direction < 0:
            candidates = [b for b in boundaries if b < time - EPS]
            boundary = candidates[-1] if candidates else None
        else:
            candidates = [b for b in boundaries if b > time + EPS]
            boundary = candidates[0] if candidates else None
        if boundary is None:
            return False
        return self.moveBoundary(tier_name, boundary, time)


editor = AnnotationEditor()
