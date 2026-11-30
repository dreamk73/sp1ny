#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DESCRIPTION

    Search the word tiers of the TextGrids of a dataset with a regular expression, list the matches
    and open the corresponding wav/TextGrid pair in SpINY (zoomed on the match) by double-clicking a result.

    Usage:
        spiny-search [DATASET_DIR] [-p PATTERN] [-t TIER_REGEX] [-a AUDIO_DIR] [--phrase] [--no-gui]

LICENSE
    This script is in the public domain, free from copyrights or restrictions.
"""

import argparse
import csv
import pathlib
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, Iterator, List, Optional

import tgt

DEFAULT_TIER_PATTERN = r"^words?$"


###############################################################################
# Search (no Qt dependency)
###############################################################################
@dataclass
class Match:
    basename: str
    tier: str
    words: str
    start: float
    end: float
    textgrid: pathlib.Path
    wav: Optional[pathlib.Path]


class Cancelled(Exception):
    """The search was stopped while the directories were being scanned"""


def _files(root: pathlib.Path, suffix: str, cancelled: Optional[Callable[[], bool]]) -> List[pathlib.Path]:
    """Sorted files of the tree with the given (case-insensitive) suffix

    `cancelled` is polled during the walk, which can take long on large or network datasets
    """
    found = []
    for p in root.rglob("*"):
        if cancelled is not None and cancelled():
            raise Cancelled()
        if p.suffix.lower() == suffix and p.is_file():
            found.append(p)
    return sorted(found)


def find_textgrids(root: pathlib.Path, cancelled: Optional[Callable[[], bool]] = None) -> List[pathlib.Path]:
    return _files(root, ".textgrid", cancelled)


WavIndex = Dict[str, List[pathlib.Path]]


def index_wavs(root: pathlib.Path, cancelled: Optional[Callable[[], bool]] = None) -> WavIndex:
    """basename (without extension) -> all the wav files with that basename"""
    index: WavIndex = {}
    for p in _files(root, ".wav", cancelled):
        index.setdefault(p.stem, []).append(p)
    return index


def find_wav(
    textgrid: pathlib.Path,
    wav_index: WavIndex,
    dataset: Optional[pathlib.Path] = None,
    audio_dir: Optional[pathlib.Path] = None,
) -> Optional[pathlib.Path]:
    """The wav of a TextGrid, in order of preference:

    1. next to the TextGrid
    2. at the same relative path in the audio directory (e.g. dataset/spk2/0001.TextGrid -> audio/spk2/0001.wav)
    3. the wav with the same basename anywhere in the index, only if it is unique: several speakers or
       sessions often reuse the same file names and a wrong pairing would go unnoticed
    """
    candidates = [textgrid]
    if dataset is not None and audio_dir is not None:
        try:
            candidates.append(audio_dir / textgrid.relative_to(dataset))
        except ValueError:
            pass
    for base in candidates:
        for suffix in (".wav", ".WAV"):
            path = base.with_suffix(suffix)
            if path.is_file():
                return path
    same_name = wav_index.get(textgrid.stem, [])
    return same_name[0] if len(same_name) == 1 else None


def read_textgrid(path: pathlib.Path) -> tgt.core.TextGrid:
    for encoding in ("utf-8", "utf-16"):
        try:
            return tgt.io3.read_textgrid(path, encoding=encoding, include_empty_intervals=False)
        except UnicodeError:
            continue
    raise UnicodeError(f"Cannot decode {path} as UTF-8 or UTF-16")


def search_tier(intervals: List[tgt.core.Interval], pattern: re.Pattern, phrase: bool) -> Iterator[List]:
    """Yield the list of intervals of each match

    - word mode: the pattern is applied to each word label separately
    - phrase mode: the pattern is applied to the words joined by single spaces, so it can span several words
    """
    intervals = [iv for iv in intervals if iv.text.strip()]
    if not phrase:
        for iv in intervals:
            if pattern.search(iv.text):
                yield [iv]
        return

    # Character offset of each word in the joined transcript
    offsets = []
    pos = 0
    for iv in intervals:
        offsets.append((pos, pos + len(iv.text)))
        pos += len(iv.text) + 1
    transcript = " ".join(iv.text for iv in intervals)

    for m in pattern.finditer(transcript):
        if m.end() == m.start():
            continue  # zero-width matches have no words
        hit = [iv for iv, (s, e) in zip(intervals, offsets) if s < m.end() and m.start() < e]
        if hit:
            yield hit


def search_textgrid(
    path: pathlib.Path,
    pattern: re.Pattern,
    tier_pattern: re.Pattern,
    phrase: bool,
    wav: Optional[pathlib.Path],
) -> Iterator[Match]:
    textgrid = read_textgrid(path)
    for tier in textgrid.tiers:
        if not isinstance(tier, tgt.core.IntervalTier) or not tier_pattern.search(tier.name):
            continue
        for hit in search_tier(tier.annotations, pattern, phrase):
            yield Match(
                basename=path.stem,
                tier=tier.name,
                words=" ".join(iv.text for iv in hit),
                start=float(hit[0].start_time),
                end=float(hit[-1].end_time),
                textgrid=path,
                wav=wav,
            )


def search_dataset(
    textgrids: Iterable[pathlib.Path],
    pattern: re.Pattern,
    tier_pattern: re.Pattern,
    phrase: bool,
    wav_index: WavIndex,
    errors: Optional[List[str]] = None,
    dataset: Optional[pathlib.Path] = None,
    audio_dir: Optional[pathlib.Path] = None,
) -> Iterator[Match]:
    for path in textgrids:
        try:
            wav = find_wav(path, wav_index, dataset, audio_dir)
            yield from search_textgrid(path, pattern, tier_pattern, phrase, wav)
        except Exception as ex:
            if errors is not None:
                errors.append(f"{path}: {ex}")


def write_csv(matches: Iterable[Match], output) -> None:
    writer = csv.writer(output, delimiter="\t")
    writer.writerow(["basename", "tier", "words", "start", "end", "textgrid", "wav"])
    for m in matches:
        writer.writerow([m.basename, m.tier, m.words, f"{m.start:.3f}", f"{m.end:.3f}", m.textgrid, m.wav or ""])


def open_in_spiny(match: Match) -> subprocess.Popen:
    """Open the match in a new SpINY window (SpINY loads a single wav per process)"""
    if match.wav is None:
        raise FileNotFoundError(f"No wav file found for {match.textgrid}")
    cmd = [sys.executable, "-m", "spiny.main", "-w", str(match.wav), "-a", str(match.textgrid)]
    cmd += ["-s", f"{match.start}", f"{match.end}"]
    return subprocess.Popen(cmd)


###############################################################################
# GUI
###############################################################################
def run_gui(args) -> None:
    from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["SpINY search"])
    app.setOrganizationName("SpINY")
    app.setApplicationName("SpINY")

    from spiny.gui.theme import define_palette

    define_palette(app)

    COLUMNS = ["File", "Tier", "Matched word(s)", "Start", "End"]
    WORDS_COLUMN = COLUMNS.index("Matched word(s)")

    class ResultModel(QtCore.QAbstractTableModel):
        def __init__(self):
            super().__init__()
            self.matches: List[Match] = []

        def rowCount(self, parent=QtCore.QModelIndex()):
            return 0 if parent.isValid() else len(self.matches)

        def columnCount(self, parent=QtCore.QModelIndex()):
            return len(COLUMNS)

        def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
            if role == QtCore.Qt.ItemDataRole.DisplayRole and orientation == QtCore.Qt.Orientation.Horizontal:
                return COLUMNS[section]
            return None

        def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
            m = self.matches[index.row()]
            col = index.column()
            if role == QtCore.Qt.ItemDataRole.DisplayRole:
                return [m.basename, m.tier, m.words, f"{m.start:.3f}", f"{m.end:.3f}"][col]
            if role == QtCore.Qt.ItemDataRole.UserRole:  # sort key
                return [m.basename, m.tier, m.words.lower(), m.start, m.end][col]
            if role == QtCore.Qt.ItemDataRole.ToolTipRole:
                return f"{m.textgrid}\n{m.wav or 'no wav file found (or several with this name)'}"
            if role == QtCore.Qt.ItemDataRole.ForegroundRole and m.wav is None:
                return QtGui.QColor("gray")
            return None

        def clear(self):
            self.beginResetModel()
            self.matches = []
            self.endResetModel()

        def append(self, matches: List[Match]):
            if not matches:
                return
            n = len(self.matches)
            self.beginInsertRows(QtCore.QModelIndex(), n, n + len(matches) - 1)
            self.matches.extend(matches)
            self.endInsertRows()

    class SearchWorker(QtCore.QThread):
        sigResults = QtCore.Signal(list)
        sigProgress = QtCore.Signal(int, int)

        def __init__(self, dataset, audio_dir, pattern, tier_pattern, phrase):
            super().__init__()
            self.dataset, self.audio_dir = dataset, audio_dir
            self.pattern, self.tier_pattern, self.phrase = pattern, tier_pattern, phrase
            self.errors: List[str] = []
            self._cancelled = False

        def cancel(self):
            self._cancelled = True

        def isCancelled(self) -> bool:
            return self._cancelled

        def run(self):
            try:
                textgrids = find_textgrids(self.dataset, self.isCancelled)
                wav_index = index_wavs(self.audio_dir or self.dataset, self.isCancelled)
            except Cancelled:
                return
            batch: List[Match] = []
            for i, path in enumerate(textgrids, 1):
                if self._cancelled:
                    break
                batch.extend(
                    search_dataset(
                        [path],
                        self.pattern,
                        self.tier_pattern,
                        self.phrase,
                        wav_index,
                        self.errors,
                        self.dataset,
                        self.audio_dir,
                    )
                )
                if len(batch) >= 200 or i == len(textgrids) or i % 50 == 0:
                    self.sigResults.emit(batch)
                    batch = []
                    self.sigProgress.emit(i, len(textgrids))
            if batch:
                self.sigResults.emit(batch)
            self.sigProgress.emit(len(textgrids), len(textgrids))

    class SearchWindow(QtWidgets.QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("SpINY – TextGrid search")
            self._worker: Optional[SearchWorker] = None
            self._processes: List[subprocess.Popen] = []
            settings = QtCore.QSettings()

            # Inputs
            self.wDataset = QtWidgets.QLineEdit(args.dataset or settings.value("search/dataset", "", type=str))
            self.wAudio = QtWidgets.QLineEdit(args.audio_dir or settings.value("search/audio_dir", "", type=str))
            self.wAudio.setPlaceholderText("(same as the TextGrid directory)")
            self.wPattern = QtWidgets.QLineEdit(args.pattern or settings.value("search/pattern", "", type=str))
            self.wPattern.setPlaceholderText(r"e.g. ^(the|a)$  or  \bof the\b with phrase search")
            self.wTier = QtWidgets.QLineEdit(args.tier or settings.value("search/tier", DEFAULT_TIER_PATTERN, type=str))
            self.wIgnoreCase = QtWidgets.QCheckBox("Ignore case")
            # The command line options (on or off) override the saved settings; same defaults as --no-gui
            self.wIgnoreCase.setChecked(
                args.ignore_case if args.ignore_case is not None else settings.value("search/ignore_case", False, type=bool)
            )
            self.wPhrase = QtWidgets.QCheckBox("Phrase search (match across consecutive words)")
            self.wPhrase.setChecked(
                args.phrase if args.phrase is not None else settings.value("search/phrase", False, type=bool)
            )

            def browse(line_edit, title):
                d = QtWidgets.QFileDialog.getExistingDirectory(self, title, line_edit.text())
                if d:
                    line_edit.setText(d)

            bDataset = QtWidgets.QPushButton("Browse…")
            bDataset.clicked.connect(lambda: browse(self.wDataset, "TextGrid directory"))
            bAudio = QtWidgets.QPushButton("Browse…")
            bAudio.clicked.connect(lambda: browse(self.wAudio, "Wav directory"))
            self.bSearch = QtWidgets.QPushButton("Search")
            self.bSearch.setDefault(True)
            self.bSearch.clicked.connect(self.toggleSearch)
            self.wPattern.returnPressed.connect(self.toggleSearch)

            form = QtWidgets.QGridLayout()
            form.addWidget(QtWidgets.QLabel("TextGrid directory"), 0, 0)
            form.addWidget(self.wDataset, 0, 1)
            form.addWidget(bDataset, 0, 2)
            form.addWidget(QtWidgets.QLabel("Wav directory"), 1, 0)
            form.addWidget(self.wAudio, 1, 1)
            form.addWidget(bAudio, 1, 2)
            form.addWidget(QtWidgets.QLabel("Tier name (regex)"), 2, 0)
            form.addWidget(self.wTier, 2, 1, 1, 2)
            form.addWidget(QtWidgets.QLabel("Pattern (regex)"), 3, 0)
            form.addWidget(self.wPattern, 3, 1)
            form.addWidget(self.bSearch, 3, 2)
            options = QtWidgets.QHBoxLayout()
            options.addWidget(self.wIgnoreCase)
            options.addWidget(self.wPhrase)
            options.addStretch()
            form.addLayout(options, 4, 1, 1, 2)

            # Results
            self.model = ResultModel()
            self.proxy = QtCore.QSortFilterProxyModel()
            self.proxy.setSourceModel(self.model)
            self.proxy.setSortRole(QtCore.Qt.ItemDataRole.UserRole)
            self.table = QtWidgets.QTableView()
            self.table.setModel(self.proxy)
            self.table.setSortingEnabled(True)
            self.table.sortByColumn(-1, QtCore.Qt.SortOrder.AscendingOrder)  # keep the search order initially
            self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
            self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.verticalHeader().setVisible(False)
            self.table.horizontalHeader().setStretchLastSection(False)
            self.table.horizontalHeader().setSectionResizeMode(WORDS_COLUMN, QtWidgets.QHeaderView.ResizeMode.Stretch)
            self.table.doubleClicked.connect(self.openIndex)
            # Only when the table has the focus: Return in the pattern field starts a search
            for key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), self.table, self.openCurrent)
                shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetShortcut)

            self.bOpen = QtWidgets.QPushButton("Open in SpINY")
            self.bOpen.clicked.connect(self.openCurrent)
            self.bExport = QtWidgets.QPushButton("Export TSV…")
            self.bExport.clicked.connect(self.export)
            self.wStatus = QtWidgets.QLabel("")
            bottom = QtWidgets.QHBoxLayout()
            bottom.addWidget(self.wStatus, 1)
            bottom.addWidget(self.bExport)
            bottom.addWidget(self.bOpen)

            layout = QtWidgets.QVBoxLayout()
            layout.addLayout(form)
            layout.addWidget(self.table, 1)
            layout.addLayout(bottom)
            central = QtWidgets.QWidget()
            central.setLayout(layout)
            self.setCentralWidget(central)
            self.resize(900, 600)

        # Search
        def toggleSearch(self):
            if self._worker is not None and self._worker.isRunning():
                self._worker.cancel()
                return

            dataset = pathlib.Path(self.wDataset.text()).expanduser()
            audio_dir = pathlib.Path(self.wAudio.text()).expanduser() if self.wAudio.text().strip() else None
            if not dataset.is_dir():
                QtWidgets.QMessageBox.warning(self, "Search", f"'{dataset}' is not a directory")
                return
            if audio_dir is not None and not audio_dir.is_dir():
                QtWidgets.QMessageBox.warning(self, "Search", f"'{audio_dir}' is not a directory")
                return
            if not self.wTier.text().strip():
                self.wTier.setText(DEFAULT_TIER_PATTERN)  # as with -t: an empty pattern would match every tier
            flags = re.IGNORECASE if self.wIgnoreCase.isChecked() else 0
            try:
                pattern = re.compile(self.wPattern.text(), flags)
                tier_pattern = re.compile(self.wTier.text(), re.IGNORECASE)
            except re.error as ex:
                QtWidgets.QMessageBox.warning(self, "Search", f"Invalid regular expression: {ex}")
                return

            self.saveSettings()
            self.model.clear()
            self._worker = SearchWorker(dataset, audio_dir, pattern, tier_pattern, self.wPhrase.isChecked())
            self._worker.sigResults.connect(self._results)
            self._worker.sigProgress.connect(self._progress)
            self._worker.finished.connect(self._finished)
            self.bSearch.setText("Stop")
            self.wStatus.setText("Searching…")
            self._worker.start()

        # The worker signals are queued: after Stop, a stopped worker's last results and its finished
        # signal can arrive once a new search has started, so anything not from the current worker is ignored
        def _isCurrent(self) -> bool:
            return self.sender() is self._worker

        def _results(self, matches):
            if self._isCurrent():
                self.model.append(matches)

        def _progress(self, done, total):
            if self._isCurrent():
                self.wStatus.setText(f"{self.model.rowCount()} matches — {done}/{total} TextGrids")

        def _finished(self):
            if not self._isCurrent():
                return
            self.bSearch.setText("Search")
            files = len({m.textgrid for m in self.model.matches})
            no_wav = sum(1 for m in self.model.matches if m.wav is None)
            msg = f"{self.model.rowCount()} matches in {files} files"
            if self._worker.isCancelled():
                msg = "Stopped — " + msg
            if no_wav:
                msg += f" ({no_wav} without wav, greyed out)"
            errors = self._worker.errors
            if errors:
                msg += f" — {len(errors)} unreadable TextGrids"
                self.wStatus.setToolTip("\n".join(errors[:50]))
            self.wStatus.setText(msg)

        # Opening
        def openIndex(self, index):
            if not index.isValid():
                return
            match = self.model.matches[self.proxy.mapToSource(index).row()]
            try:
                self._processes.append(open_in_spiny(match))
            except Exception as ex:
                QtWidgets.QMessageBox.warning(self, "Open in SpINY", str(ex))
            self._processes = [p for p in self._processes if p.poll() is None]

        def openCurrent(self):
            self.openIndex(self.table.currentIndex())

        def export(self):
            filename, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export results", "matches.tsv", "TSV (*.tsv)")
            if filename:
                with open(filename, "w", newline="", encoding="utf-8") as f:
                    write_csv(self.model.matches, f)

        def saveSettings(self):
            settings = QtCore.QSettings()
            settings.setValue("search/dataset", self.wDataset.text())
            settings.setValue("search/audio_dir", self.wAudio.text())
            settings.setValue("search/pattern", self.wPattern.text())
            settings.setValue("search/tier", self.wTier.text())
            settings.setValue("search/ignore_case", self.wIgnoreCase.isChecked())
            settings.setValue("search/phrase", self.wPhrase.isChecked())

        def closeEvent(self, ev):
            if self._worker is not None:
                self._worker.cancel()
                self._worker.wait()
            self.saveSettings()
            super().closeEvent(ev)

    win = SearchWindow()
    win.show()
    if args.dataset and args.pattern:
        win.toggleSearch()
    app.exec()


###############################################################################
# Entry point
###############################################################################
def define_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Search the word tiers of a TextGrid dataset with a regex")
    parser.add_argument("dataset", nargs="?", default="", help="Directory containing the TextGrids (recursive)")
    parser.add_argument("-p", "--pattern", default="", help="Regular expression to search for")
    parser.add_argument("-t", "--tier", default="", help=f"Regex on the tier names (default: {DEFAULT_TIER_PATTERN})")
    parser.add_argument("-a", "--audio-dir", default="", help="Directory of the wav files (default: dataset dir)")
    # None = not given: the GUI then uses the saved settings, --no-gui uses False
    parser.add_argument(
        "-i",
        "--ignore-case",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Case-insensitive pattern (default: off, or the last setting in the GUI)",
    )
    parser.add_argument(
        "--phrase",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Match across consecutive words (default: off, or the last setting in the GUI)",
    )
    parser.add_argument("--no-gui", action="store_true", help="Print the matches as TSV instead of opening a window")
    return parser


def main():
    args = define_argument_parser().parse_args()
    if not args.no_gui:
        run_gui(args)
        return

    if not args.dataset or not args.pattern:
        sys.exit("--no-gui requires a dataset directory and a pattern (-p)")
    dataset = pathlib.Path(args.dataset).expanduser()
    audio_dir = pathlib.Path(args.audio_dir).expanduser() if args.audio_dir else None
    for directory in (dataset, audio_dir):
        if directory is not None and not directory.is_dir():
            sys.exit(f"'{directory}' is not a directory")
    try:
        pattern = re.compile(args.pattern, re.IGNORECASE if args.ignore_case else 0)
        tier_pattern = re.compile(args.tier or DEFAULT_TIER_PATTERN, re.IGNORECASE)
    except re.error as ex:
        sys.exit(f"Invalid regular expression: {ex}")
    wav_index = index_wavs(audio_dir or dataset)
    errors: List[str] = []
    matches = search_dataset(
        find_textgrids(dataset), pattern, tier_pattern, bool(args.phrase), wav_index, errors, dataset, audio_dir
    )
    write_csv(matches, sys.stdout)
    for e in errors:
        print(e, file=sys.stderr)


if __name__ == "__main__":
    main()
