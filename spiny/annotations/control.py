from typing import Optional, Set
import pathlib
from pyqtgraph import QtCore, QtGui, QtWidgets
from ipapy import IPA_CHARS
from ipapy.ipachar import IPAConsonant, IPASuprasegmental, IPADiacritic, IPAVowel
from collections import OrderedDict

from ..gui.widgets import CollapsibleBox
from .editing import editor
from .model import Annotation, AnnotationSet
from .visualisation import AnnotationDock
from .io.htk_lab import HTKLabelSerialiser
from .io.textgrid import TextGridSerialiser
from .io.json import JSONSerialiser

# from . import HTKAnnotation, TGTAnnotation


class QListWidgetItemHideable(QtWidgets.QListWidgetItem):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._hidden = False

    def toggleHidden(self):
        self._hidden = not self._hidden

    def isHidden(self):
        return self._hidden


class QLabelClickable(QtWidgets.QLabel):
    """Clickable label used for IPA labels

    Source:
    https://stackoverflow.com/questions/74852195/pictures-in-pyqt5-gridlayout-look-stretched-when-window-is-maximized
    """

    clicked = QtCore.Signal(str)

    def __init__(self, parent=None):
        super(QLabelClickable, self).__init__(parent)

    def mousePressEvent(self, event):
        self.ultimo = "Clic"

    def mouseReleaseEvent(self, event):
        if self.ultimo == "Clic":
            QtCore.QTimer.singleShot(
                QtWidgets.QApplication.instance().doubleClickInterval(), self.performSingleClickAction
            )
        else:
            # Realizar acción de doble clic.
            self.clicked.emit(self.text())

    # def mouseDoubleClickEvent(self, event):
    #     self.ultimo = "Doble Clic"

    def performSingleClickAction(self):
        if self.ultimo == "Clic":
            self.clicked.emit(self.text())


class ControlLayout(QtWidgets.QVBoxLayout):

    UNSELECTED_COLOR = QtGui.QColor.fromRgb(234, 167, 153)
    DEFAULT_COLOR = QtGui.QColor.fromRgb(255, 255, 255)

    def __init__(self, parent):
        super().__init__(parent)

        # View and model
        self._model: AnnotationSet = AnnotationSet({}, set())
        self._view: Optional[AnnotationDock] = None
        self._list_registered_modules = set()
        self._annotation_file: Optional[pathlib.Path] = None

        # Create the main layout
        box_layout = QtWidgets.QVBoxLayout()
        box_layout.setContentsMargins(0, 0, 0, 0)
        box_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)

        # Prepare scrollbar
        scroll = QtWidgets.QScrollArea()
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidgetResizable(True)

        # Generate the necessary widgets
        self._file_box = self._generate_file_box()
        self._info_box = self._generate_general_box()
        self._tier_box = self._generate_tier_box()
        self._ipa_box = self._generate_IPA_box()

        # Add the widgets
        box_layout.addWidget(self._file_box)
        box_layout.addWidget(self._tier_box)
        box_layout.addWidget(self._info_box)
        box_layout.addWidget(self._ipa_box)

        # Nothing selected => no info to show
        self._info_box.setVisible(False)

        # Generate Configuration Widget
        configuration_widget = QtWidgets.QWidget()
        configuration_widget.setLayout(box_layout)
        scroll.setWidget(configuration_widget)

        # Finalize the layout
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        self.addWidget(scroll)

        # Keep the information panel and the views in sync with the editor
        editor.sigSelectionChanged.connect(self._refreshInfoBox)
        editor.sigChanged.connect(self._refreshInfoBox)
        editor.sigStructureChanged.connect(self._structureChanged)

    @property
    def list_registered_modules(self) -> Set:
        return self._list_registered_modules

    def setView(self, annotation_dock: AnnotationDock) -> None:
        self._view = annotation_dock

    def _generate_file_box(self):
        file_box_layout = QtWidgets.QGridLayout()
        file_box_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)

        # Start time
        l1 = QtWidgets.QLabel("Current File")
        self._wCurrentFile = QtWidgets.QLineEdit("none")
        self._wCurrentFile.setEnabled(False)
        file_box_layout.addWidget(l1, 1, 0)
        file_box_layout.addWidget(self._wCurrentFile, 1, 1)

        self._bLoadFile = QtWidgets.QPushButton("Load File")
        self._bLoadFile.clicked.connect(self._load_annotation_file)
        self._bLoadFile.setDefault(False)
        self._bLoadFile.setAutoDefault(False)
        file_box_layout.addWidget(self._bLoadFile)

        self._bSaveFile = QtWidgets.QPushButton("Save File")
        self._bSaveFile.clicked.connect(self._save_annotation_file)
        self._bSaveFile.setDefault(False)
        self._bSaveFile.setAutoDefault(False)
        file_box_layout.addWidget(self._bSaveFile)

        file_box = QtWidgets.QGroupBox("Annotation File")
        file_box.setLayout(file_box_layout)

        return file_box

    def _generate_tier_box(self):
        tier_box = QtWidgets.QGroupBox("List of tiers")
        tier_box_layout = QtWidgets.QVBoxLayout()
        tier_box_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)

        # Gerate menu
        buttons_layout = QtWidgets.QHBoxLayout()
        self._add_button = QtWidgets.QPushButton("+", tier_box)
        buttons_layout.addWidget(self._add_button)
        self._add_button.clicked.connect(self._add_tier)

        self._remove_button = QtWidgets.QPushButton("-", tier_box)
        buttons_layout.addWidget(self._remove_button)
        self._remove_button.clicked.connect(self._remove_tiers)

        self._hide_button = QtWidgets.QPushButton("hide/show", tier_box)
        buttons_layout.addWidget(self._hide_button)
        self._hide_button.clicked.connect(self._toggle_tier)
        tier_box_layout.addLayout(buttons_layout)

        # Add the list
        self._list_tiers_widget = QtWidgets.QListWidget(tier_box)
        self._list_tiers_widget.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.MultiSelection)
        self._list_tiers_widget.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)
        self._list_tiers_widget.model().rowsMoved.connect(self._update_order)
        tier_box_layout.addWidget(self._list_tiers_widget)
        tier_box.setLayout(tier_box_layout)
        self._list_tiers_widget.itemSelectionChanged.connect(self._tiers_list_updated)

        return tier_box

    def _toggle_tier(self):
        # NOTE: hiding a tier is a view setting, it is not part of the undo history
        for item in self._list_tiers_widget.selectedItems():
            item.toggleHidden()
            if item.isHidden():
                item.setBackground(QtGui.QBrush(ControlLayout.UNSELECTED_COLOR))
                self._model.ignored.add(item.text())
            else:
                item.setBackground(QtGui.QBrush(ControlLayout.DEFAULT_COLOR))
                self._model.ignored.discard(item.text())
            item.setSelected(False)
        self.resetView()

    def _update_order(self):
        new_order = OrderedDict()
        for item_idx in range(self._list_tiers_widget.count()):
            item = self._list_tiers_widget.item(item_idx)
            new_order[item.text()] = self._model.annotations[item.text()]
            item.setSelected(False)

        if list(new_order) != list(self._model.annotations):
            editor.checkpoint()
            self._model.annotations = new_order
            self.resetView()

    def _remove_tiers(self):
        names = [item.text() for item in self._list_tiers_widget.selectedItems()]
        if not names:
            return

        editor.checkpoint()
        for name in names:
            del self._model.annotations[name]
            self._model.ignored.discard(name)
        if editor.selected_tier not in self._model.annotations:
            editor.selectTier(next(iter(self._model.annotations), None))

        self.updateTierList()
        self.resetView()

    def _add_tier(self):
        tier_name, ok = QtWidgets.QInputDialog.getText(self._tier_box, "New tier", "Enter the name of the tier:")
        tier_name = tier_name.strip()
        if not ok or not tier_name:
            return
        if tier_name in self._model.annotations:
            QtWidgets.QMessageBox.warning(self._tier_box, "New tier", f'A tier named "{tier_name}" already exists.')
            return

        # A new tier is a single empty interval covering the whole signal
        editor.checkpoint()
        self._model.annotations[tier_name] = [Annotation(0.0, editor.duration(), "")]
        editor.selectTier(tier_name)
        self.updateTierList()
        self.resetView()

    # TODO: this is hardcore for nothing
    #       needs to just find the item which changed instead of going through everything
    def _tiers_list_updated(self, *arg):
        if self._view is None:
            return

        for i_item in range(self._list_tiers_widget.count()):
            item = self._list_tiers_widget.item(i_item)
            cur_name = item.text()
            self._view._tiers_dict[cur_name].setVisible(True)

    def _generate_general_box(self):
        annotation_info_box_layout = QtWidgets.QGridLayout()
        annotation_info_box_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)

        # Start time
        l1 = QtWidgets.QLabel("Start Time (s)")
        self._wStartTime = QtWidgets.QLineEdit("-1")
        # self._wStartTime.setEnabled(False)
        self._wStartTime.editingFinished.connect(self.onTimeEdited)
        annotation_info_box_layout.addWidget(l1, 1, 0)
        annotation_info_box_layout.addWidget(self._wStartTime, 1, 1)

        # End time
        l2 = QtWidgets.QLabel("End Time (s)")
        self._wEndTime = QtWidgets.QLineEdit("-1")
        # self._wEndTime.setEnabled(False)
        self._wEndTime.editingFinished.connect(self.onTimeEdited)
        annotation_info_box_layout.addWidget(l2, 2, 0)
        annotation_info_box_layout.addWidget(self._wEndTime, 2, 1)

        # Label
        l3 = QtWidgets.QLabel("Label")
        self._wLabel = QtWidgets.QLineEdit("<unknown>")
        self._wLabel.editingFinished.connect(self.onLabelEdited)
        annotation_info_box_layout.addWidget(l3, 3, 0)
        annotation_info_box_layout.addWidget(self._wLabel, 3, 1)

        annotation_info_box = QtWidgets.QGroupBox("Current Annotation")
        annotation_info_box.setLayout(annotation_info_box_layout)

        return annotation_info_box

    def _generate_IPA_box(self):

        ipa_box_layout = QtWidgets.QVBoxLayout()
        ipa_box_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)

        # ###
        # # Add consonnants
        # ################################################################
        box = CollapsibleBox("Consonnants")
        lay = QtWidgets.QGridLayout()

        for j, cur_unicode in enumerate(IPA_CHARS):
            if type(cur_unicode) is IPAConsonant:
                label = QLabelClickable("{}".format(cur_unicode))
                label.clicked.connect(self.onIPAInsert)
                label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                label.setToolTip(" ".join(cur_unicode.descriptors))

                # setting background color to label when mouse hover over it
                color = QtGui.QColor(134, 125, 125)
                label.setStyleSheet("QLabel:hover {{background-color: {}; color: white;}}".format(color.name()))
                lay.addWidget(label, j // 8, j % 8)

        box.setContentLayout(lay)
        ipa_box_layout.addWidget(box)

        # ###
        # # Add vowels
        # ################################################################
        box = CollapsibleBox("Vowels")
        lay = QtWidgets.QGridLayout()

        j = -1
        for cur_unicode in IPA_CHARS:
            if type(cur_unicode) is IPAVowel:
                j += 1
                label = QLabelClickable("{}".format(cur_unicode))
                label.clicked.connect(self.onIPAInsert)
                label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                label.setToolTip(" ".join(cur_unicode.descriptors))

                # setting background color to label when mouse hover over it
                color = QtGui.QColor(134, 125, 125)
                label.setStyleSheet("QLabel:hover {{background-color: {}; color: white;}}".format(color.name()))
                lay.addWidget(label, j // 8, j % 8)

        box.setContentLayout(lay)
        ipa_box_layout.addWidget(box)

        # ###
        # # Add diacritics
        # ################################################################
        box = CollapsibleBox("Diacritics")
        lay = QtWidgets.QGridLayout()

        j = -1
        for cur_unicode in IPA_CHARS:
            if type(cur_unicode) is IPADiacritic:
                j += 1
                label = QLabelClickable("{}".format(cur_unicode))
                label.clicked.connect(self.onIPAInsert)
                label.setFont(QtGui.QFont("Arial", 16))
                label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                label.setToolTip(" ".join(cur_unicode.descriptors))

                # setting background color to label when mouse hover over it
                color = QtGui.QColor(134, 125, 125)
                label.setStyleSheet("QLabel:hover {{background-color: {}; color: white;}}".format(color.name()))
                lay.addWidget(label, j // 8, j % 8)

        box.setContentLayout(lay)
        ipa_box_layout.addWidget(box)

        # ###
        # # Add supra-segmental markers
        # ################################################################
        box = CollapsibleBox("Suprasegmental")
        lay = QtWidgets.QGridLayout()

        j = -1
        for cur_unicode in IPA_CHARS:
            if type(cur_unicode) is IPASuprasegmental:
                j += 1
                label = QLabelClickable("{}".format(cur_unicode))
                label.clicked.connect(self.onIPAInsert)
                label.setFont(QtGui.QFont("Arial", 16))
                label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
                label.setToolTip(" ".join(cur_unicode.descriptors))

                # setting background color to label when mouse hover over it
                color = QtGui.QColor(134, 125, 125)
                label.setStyleSheet("QLabel:hover {{background-color: {}; color: white;}}".format(color.name()))
                lay.addWidget(label, j // 8, j % 8)

        box.setContentLayout(lay)
        ipa_box_layout.addWidget(box)

        ipa_box = QtWidgets.QGroupBox("IPA Helpers")

        ipa_box.setLayout(ipa_box_layout)

        return ipa_box

    FILE_FILTERS = "TextGrid Files (*.TextGrid);;HTK Label Files (*.lab);;JSON Files (*.json)"
    SERIALISERS = {".textgrid": TextGridSerialiser, ".lab": HTKLabelSerialiser, ".json": JSONSerialiser}

    @classmethod
    def serialiserFor(cls, annotation_file: pathlib.Path):
        serialiser = cls.SERIALISERS.get(annotation_file.suffix.lower())
        if serialiser is None:
            raise ValueError(f"Unknown annotation format: {annotation_file.name} (TextGrid, HTK .lab or JSON)")
        return serialiser()

    def confirmDiscardChanges(self, parent=None) -> bool:
        """Ask the user what to do with unsaved changes; returns False if the current action has to be cancelled"""
        if not editor.dirty:
            return True
        answer = QtWidgets.QMessageBox.question(
            parent or self._file_box,
            "Unsaved annotation changes",
            "The annotations have been modified. Do you want to save the changes?",
            QtWidgets.QMessageBox.StandardButton.Save
            | QtWidgets.QMessageBox.StandardButton.Discard
            | QtWidgets.QMessageBox.StandardButton.Cancel,
            QtWidgets.QMessageBox.StandardButton.Save,
        )
        if answer == QtWidgets.QMessageBox.StandardButton.Save:
            return self.save(parent)
        return answer == QtWidgets.QMessageBox.StandardButton.Discard

    def _load_annotation_file(self):
        if not self.confirmDiscardChanges():
            return
        options = QtWidgets.QFileDialog.Option.DontUseNativeDialog
        annotation_file, _ = QtWidgets.QFileDialog.getOpenFileName(
            self._file_box, "Load annotation file", "", self.FILE_FILTERS, options=options
        )
        if not annotation_file:
            return
        try:
            self.loadAnnotations(pathlib.Path(annotation_file))
        except Exception as ex:
            QtWidgets.QMessageBox.critical(self._file_box, "Load annotation file", str(ex))

    def save(self, parent=None) -> bool:
        """Save to the current file; returns False if the annotations have not been saved

        HTK label files are always saved through "Save As": the loader simplifies the labels (e.g. full context
        labels are reduced to the phone), overwriting the original file would lose information.
        """
        current = self._annotation_file
        if current is None or current.suffix.lower() not in (".textgrid", ".json"):
            return self.saveAs(parent)
        return self._write(current, parent)

    def saveAs(self, parent=None) -> bool:
        parent = parent or self._file_box
        options = QtWidgets.QFileDialog.Option.DontUseNativeDialog
        directory = str(self._annotation_file.with_suffix(".TextGrid")) if self._annotation_file else ""
        annotation_file, selected_filter = QtWidgets.QFileDialog.getSaveFileName(
            parent, "Save annotation file", directory, self.FILE_FILTERS, options=options
        )
        if not annotation_file:
            return False

        annotation_file = pathlib.Path(annotation_file)
        if annotation_file.suffix.lower() not in self.SERIALISERS:
            # Use the extension of the selected filter
            extension = selected_filter[selected_filter.index("*") + 1 : selected_filter.index(")")]
            annotation_file = annotation_file.with_name(annotation_file.name + extension)
        return self._write(annotation_file, parent)

    def _write(self, annotation_file: pathlib.Path, parent=None) -> bool:
        try:
            self.serialiserFor(annotation_file).save(annotation_file, self._model)
        except Exception as ex:
            QtWidgets.QMessageBox.critical(parent or self._file_box, "Save annotation file", str(ex))
            return False
        self._annotation_file = annotation_file
        self._wCurrentFile.setText(str(annotation_file.absolute()))
        editor.setDirty(False)
        return True

    def _save_annotation_file(self):
        self.saveAs()

    def _refreshInfoBox(self):
        interval = editor.selected_interval
        if interval is None:
            self._info_box.setVisible(False)
            return

        # NOTE: don't override what the user is typing
        for widget, value in [
            (self._wStartTime, f"{interval.start_time:.4f}"),
            (self._wEndTime, f"{interval.end_time:.4f}"),
            (self._wLabel, interval.label),
        ]:
            if not widget.hasFocus():
                widget.setText(value)
        self._info_box.setTitle(f"Current Annotation ({editor.selected_tier})")
        self._info_box.setVisible(True)

    def onTimeEdited(self):
        interval = editor.selected_interval
        if interval is None:
            return
        try:
            start, end = float(self._wStartTime.text()), float(self._wEndTime.text())
        except ValueError:
            self._refreshInfoBox()
            return

        tier_name = editor.selected_tier
        if abs(start - interval.start_time) > 1e-6:
            editor.moveBoundary(tier_name, interval.start_time, start)
        if abs(end - interval.end_time) > 1e-6:
            editor.moveBoundary(tier_name, interval.end_time, end)
        if editor.selected_interval is interval:
            editor.selectInterval(tier_name, interval)

        # The boundaries are constrained by the neighbours: show the actual values
        self._wStartTime.setText(f"{interval.start_time:.4f}")
        self._wEndTime.setText(f"{interval.end_time:.4f}")

    def onLabelEdited(self):
        if editor.selected_interval is not None:
            editor.setLabel(editor.selected_interval, self._wLabel.text())

    def onIPAInsert(self, ipa_symbol):
        self._wLabel.insert(ipa_symbol)
        self.onLabelEdited()

    def updateTierList(self):
        # NOTE: rebuilding the list must not be taken as a reordering by the user
        self._list_tiers_widget.blockSignals(True)
        self._list_tiers_widget.model().blockSignals(True)
        self._list_tiers_widget.clear()
        for tier_name in self._model.annotations.keys():
            item = QListWidgetItemHideable(self._list_tiers_widget)
            item.setText(tier_name)
            hidden = tier_name in self._model.ignored
            if hidden:
                item.toggleHidden()
            item.setBackground(QtGui.QBrush(ControlLayout.UNSELECTED_COLOR if hidden else ControlLayout.DEFAULT_COLOR))
            self._list_tiers_widget.addItem(item)
        self._list_tiers_widget.model().blockSignals(False)
        self._list_tiers_widget.blockSignals(False)

    @property
    def model(self):
        return self._model

    @property
    def view(self):
        return self._view

    def setAnnotationModel(self, annotation_model: AnnotationSet) -> None:
        self._model = annotation_model
        editor.setModel(annotation_model)
        self.resetView()
        self.updateTierList()

    def loadAnnotations(self, annotation_file: pathlib.Path) -> None:
        model = self.serialiserFor(annotation_file).load(annotation_file)
        self.setAnnotationModel(model)
        self._annotation_file = annotation_file
        self._wCurrentFile.setText(str(annotation_file.absolute()))

    def _structureChanged(self):
        # e.g. undo of a tier removal
        self.updateTierList()
        self.resetView()

    def resetView(self):
        for module_handler in self.list_registered_modules:
            module_handler()
        if self._view is not None:
            self._view.clear()
            self._view.setModel(self._model)


controller = ControlLayout(None)
