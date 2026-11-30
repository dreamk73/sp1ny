import sys

# Logging
import logging

# Plotting
import matplotlib as mpl
from pyqtgraph.dockarea import DockArea
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

# GUI
import importlib
import pkgutil

# spiny internal packages
from .gui.utils import cmapToColormap
from .gui.helpers.widgets import ExtendedComboBox
from .core.wav.visualisation import WavDock
from .core.wav import controller as audio_controller
from .annotations.visualisation import AnnotationDock
from .core import DataDock
from .core import player
from .core import selection
from .core.wav import PlayerControllerWidget
from .core import plugin_entry_dict
from .annotations import controller as annotation_controller
from .annotations.editing import editor
from .gui.panes import PaneHeightsDialog
from .pitch import PitchControlLayout, PitchDock, PitchExtractor

import spiny.plugins  # NOTE: we can't use relative import as the prefix is used to validate the plugins

#####################################################################################################
# Classes
#####################################################################################################


class VisualisationArea(DockArea):
    """DockArea filled with a plot containing a waveform and a give data (matrix only for now) as well
    as optional annotations.

    Attributes
    ----------

    ticks : TODO
        The color map ticks
    """

    def __init__(self, frameshift):
        """
        Parameters
        ----------
        frameshift : float
           The frameshift used to extract the coefficients from the waveform
        """
        # Superclass initialisation
        DockArea.__init__(self)

        self.logger = logging.getLogger("VisualisationArea")
        self.frameshift = frameshift

        # - Generate color map
        self.__fill()

    def updateColorMap(self, cmap_name):
        self.logger.debug("Generate ticks for data plotting")
        cmap_cls = mpl.colormaps[cmap_name]
        pos, rgba_colors = zip(*cmapToColormap(cmap_cls))
        cmap = pg.ColorMap(pos, rgba_colors)
        lut = cmap.getLookupTable(0.0, 1.0, 10)
        ticks = list(enumerate(lut))
        self.ticks = [(ticks[i][0] / ticks[-1][0], ticks[i][1]) for i in range(len(ticks))]
        if self._dock_coef._data_plot is not None:
            self._dock_coef._data_plot.setTicks(self.ticks)

    def __fill(self):
        """Helper to fill the dock area"""
        # Generate wav part
        self.logger.debug("Plot waveform part")
        self._dock_wav = WavDock("Signal", (950, 20))

        # Generate data part
        self.logger.debug("Plot coefficient part")
        self._dock_coef = DataDock(
            (950, 200),
        )

        # Generate annotation part
        self.logger.debug("Plot annotation part")
        self._dock_annotation = AnnotationDock(
            "Annotations", (950, 20), self._dock_wav.wav_plot
        )  # Size doesn't seem to affect anything

        # Generate pitch part (hidden by default, extracted when first shown)
        self.logger.debug("Plot pitch part")
        self.pitch_extractor = PitchExtractor()
        self._dock_pitch = PitchDock("Pitch", (950, 100), self.pitch_extractor, self._dock_wav.wav_plot)

        # Define the label on wav plots
        # Time ruler on top of the waveform, which is the top pane
        self._dock_wav.wav_plot.setLabel("top", "Time", units="s")
        self._dock_wav.wav_plot.hideAxis("bottom")

        # - Add docks (top to bottom: waveform, data, pitch, annotations)
        self.logger.debug("Add docks to the area")
        self.addDock(self._dock_wav, "left")
        self.addDock(self._dock_coef, "bottom", self._dock_wav)
        self.addDock(self._dock_pitch, "bottom", self._dock_coef)
        self.addDock(self._dock_annotation, "bottom", self._dock_pitch)

        # Pane management
        self.panes = {
            "Waveform": self._dock_wav,
            "Spectrogram": self._dock_coef,
            "Pitch": self._dock_pitch,
            "Annotations": self._dock_annotation,
        }
        self._pane_heights = dict(self.DEFAULT_PANE_HEIGHTS)
        self._fit_to_window = True
        self._dock_pitch.hide()

        # Loading/adding/removing tiers changes the height the annotation pane needs
        self._dock_annotation.sigTiersChanged.connect(self.applyPaneHeights)

    ##########################################
    # Pane visibility and heights
    ##########################################
    MIN_PANE_HEIGHT = 40
    DEFAULT_PANE_HEIGHTS = {"Waveform": 200, "Spectrogram": 150, "Pitch": 150, "Annotations": 120}

    def isPaneVisible(self, name):
        # NOTE: isHidden() reflects the explicit flag, even before the window is shown
        return not self.panes[name].isHidden()

    def setPaneVisible(self, name, visible):
        if visible == self.isPaneVisible(name):
            return
        if not visible:
            self._pane_heights.update(self._currentPaneHeights())
            self.panes[name].hide()
        else:
            self.panes[name].show()
        self.applyPaneHeights()

    def paneHeights(self):
        """Heights of all panes: the current one for visible panes, the last known one for hidden panes"""
        heights = dict(self._pane_heights)
        heights.update(self._currentPaneHeights())
        return heights

    def fitToWindow(self):
        return self._fit_to_window

    def setPaneHeights(self, heights, fit_to_window):
        self._pane_heights.update({n: max(int(h), self.MIN_PANE_HEIGHT) for n, h in heights.items()})
        self._fit_to_window = fit_to_window
        self.applyPaneHeights()

    def paneMinimumHeight(self, name):
        """The annotation pane must always be tall enough to show all the tiers"""
        if name == "Annotations":
            return max(self._dock_annotation.requiredHeight(), self.MIN_PANE_HEIGHT)
        return self.MIN_PANE_HEIGHT

    def _effectivePaneHeight(self, name):
        return max(self._pane_heights[name], self.paneMinimumHeight(name))

    def applyPaneHeights(self):
        """Apply the stored heights to the visible panes.

        In "fit to window" mode, the heights are used as proportions. Otherwise, the area gets
        exactly the height required by the panes (the enclosing scroll area takes care of overflow).
        In both modes, a pane never gets less than its minimum height (see paneMinimumHeight).
        """
        splitter = self._paneSplitter()
        visible = [n for n in self.panes if self.isPaneVisible(n)]
        if splitter is None or not visible:
            return

        if self._fit_to_window:
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)  # QWIDGETSIZE_MAX (not exported by PySide6)
        else:
            margin = max(self.height() - splitter.height(), 0)
            total = sum(self._effectivePaneHeight(n) for n in visible)
            self.setFixedHeight(total + splitter.handleWidth() * (len(visible) - 1) + margin)

        # Let the new geometry propagate before distributing the space between panes
        QtCore.QTimer.singleShot(0, self._applySplitterSizes)

    def _fitPaneHeights(self, names, available):
        """Scale the stored heights to the available space, without going below the minimum heights"""
        heights = {}
        remaining = list(names)
        while remaining:
            total = sum(self._pane_heights[n] for n in remaining)
            scaled = {n: available * self._pane_heights[n] / total for n in remaining}
            too_small = [n for n in remaining if scaled[n] < self.paneMinimumHeight(n)]
            if not too_small:
                heights.update({n: int(h) for n, h in scaled.items()})
                break
            for n in too_small:
                heights[n] = self.paneMinimumHeight(n)
                available -= heights[n]
                remaining.remove(n)

        # Give the rounding leftovers to the largest pane which is not at its minimum
        flexible = [n for n in names if heights[n] > self.paneMinimumHeight(n)]
        if flexible:
            heights[max(flexible, key=heights.get)] += max(available - sum(heights[n] for n in remaining), 0)
        return heights

    def _applySplitterSizes(self):
        splitter = self._paneSplitter()
        if splitter is None:
            return
        visible = [n for n in self.panes if self.isPaneVisible(n)]
        if self._fit_to_window:
            available = splitter.height() - splitter.handleWidth() * (len(visible) - 1)
            heights = self._fitPaneHeights(visible, available)
        else:
            heights = {n: self._effectivePaneHeight(n) for n in visible}

        sizes = splitter.sizes()
        for name in visible:
            index = splitter.indexOf(self.panes[name])
            sizes[index] = heights[name]
            # When the window is resized, only the panes other than the annotations grow/shrink
            splitter.setStretchFactor(index, 0 if name == "Annotations" else 1)
        splitter.setSizes(sizes)

    def _paneSplitter(self):
        """The vertical splitter containing the panes (None if the user re-arranged the docks)"""
        container = self._dock_wav.container()
        if isinstance(container, QtWidgets.QSplitter) and all(d.container() is container for d in self.panes.values()):
            return container
        return None

    def _currentPaneHeights(self):
        return {n: d.height() for n, d in self.panes.items() if self.isPaneVisible(n) and d.height() > 0}

    def selectPlugin(self, controller):
        controller.setWavPlot(self._dock_wav.wav_plot)
        controller.extract()
        self._dock_coef.setWidget(controller._widget, controller._name)


# Discover plugins
def iter_namespace(ns_pkg):
    # Specifying the second argument (prefix) to iter_modules makes the
    # returned name an absolute name instead of a relative one. This allows
    # import_module to work without having to do additional modification to
    # the name.
    return pkgutil.iter_modules(ns_pkg.__path__, ns_pkg.__name__ + ".")


discovered_plugins = {name: importlib.import_module(name) for finder, name, ispkg in iter_namespace(spiny.plugins)}

# Interpret image data as row-major instead of col-major
pg.setConfigOptions(imageAxisOrder="row-major")


class GUIVisu(QtWidgets.QMainWindow):
    def __init__(self, frameshift):
        super().__init__()

        ##########################################
        # Setup the Menubar
        ##########################################
        menuBar = self.menuBar()
        file_menu = QtWidgets.QMenu("&File", self)

        # Add open shortcut
        self.openAction = QtGui.QAction("&Open wav...", self)
        self.openAction.triggered.connect(self.openFile)
        self.openAction.setShortcut("Ctrl+o")
        file_menu.addAction(self.openAction)

        file_menu.addSeparator()
        self.saveAnnotationAction = QtGui.QAction("&Save annotations", self)
        self.saveAnnotationAction.setShortcut(QtGui.QKeySequence.StandardKey.Save)
        self.saveAnnotationAction.triggered.connect(lambda: annotation_controller.save(self))
        file_menu.addAction(self.saveAnnotationAction)

        self.saveAnnotationAsAction = QtGui.QAction("Save annotations &as...", self)
        self.saveAnnotationAsAction.setShortcut(QtGui.QKeySequence("Ctrl+Shift+S"))
        self.saveAnnotationAsAction.triggered.connect(lambda: annotation_controller.saveAs(self))
        file_menu.addAction(self.saveAnnotationAsAction)
        file_menu.addSeparator()

        # Add exit shortcut!
        self.exitAction = QtGui.QAction(("E&xit"), self)
        self.exitAction.setShortcut(QtGui.QKeySequence("Ctrl+Q"))
        self.addAction(self.exitAction)
        self.exitAction.triggered.connect(self.close)
        file_menu.addAction(self.exitAction)
        menuBar.addMenu(file_menu)

        # Edit menu: undo/redo of the annotation edits
        edit_menu = menuBar.addMenu("&Edit")
        self.undoAction = QtGui.QAction("&Undo", self)
        self.undoAction.setShortcut(QtGui.QKeySequence.StandardKey.Undo)
        self.undoAction.triggered.connect(editor.undo)
        edit_menu.addAction(self.undoAction)
        self.redoAction = QtGui.QAction("&Redo", self)
        self.redoAction.setShortcuts([QtGui.QKeySequence("Ctrl+Y"), QtGui.QKeySequence("Ctrl+Shift+Z")])
        self.redoAction.triggered.connect(editor.redo)
        edit_menu.addAction(self.redoAction)
        for signal in (editor.sigChanged, editor.sigStructureChanged, editor.sigDirtyChanged):
            signal.connect(self._updateUndoActions)
        self._updateUndoActions()

        # Unsaved changes are shown in the title bar
        editor.sigDirtyChanged.connect(self.setWindowModified)

        # View menu is populated once the visualisation area exists
        self._view_menu = menuBar.addMenu("&View")

        help_menu = menuBar.addMenu("&Help")
        shortcuts_action = QtGui.QAction("&Keyboard and mouse shortcuts", self)
        shortcuts_action.triggered.connect(self.showShortcuts)
        help_menu.addAction(shortcuts_action)

        ##########################################
        # Setup the toolbar
        ##########################################
        player_toolbar = self.addToolBar("Player")
        # NOTE: not movable, so that the side panel toggle stays in the top right corner
        player_toolbar.setMovable(False)
        self._player_widget = PlayerControllerWidget()
        player_toolbar.addWidget(self._player_widget)

        # Triangle button (right end of the toolbar) to hide/show the side panel
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        player_toolbar.addWidget(spacer)
        self._side_panel_button = QtWidgets.QToolButton()
        self._side_panel_button.setAutoRaise(True)
        self._side_panel_button.clicked.connect(
            lambda: self.setSidePanelVisible(not self._side_panel.isVisibleTo(self))
        )
        player_toolbar.addWidget(self._side_panel_button)

        # Space: play (the selection if any) / stop
        # NOTE: text fields keep receiving the space character, Qt gives them priority over shortcuts
        play_shortcut = QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key.Key_Space), self)
        play_shortcut.activated.connect(self._player_widget.togglePlayStop)

        ##########################################
        # Setup the status bar
        ##########################################
        self.statusbar = self.statusBar()
        self._selection_label = QtWidgets.QLabel("")
        self.statusbar.addWidget(self._selection_label)
        selection.sigChanged.connect(self._updateSelectionLabel)
        self._filename_label = QtWidgets.QLabel(player._filename)
        self.statusbar.addPermanentWidget(self._filename_label)

        ##########################################
        # Define the left part of the window
        ##########################################
        self._visualisation_area = VisualisationArea(frameshift)
        # NOTE: the scroll area only matters when panes have fixed heights exceeding the window
        self._visualisation_scroll = QtWidgets.QScrollArea()
        self._visualisation_scroll.setWidgetResizable(True)
        self._visualisation_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self._visualisation_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._visualisation_scroll.setWidget(self._visualisation_area)
        left_layout = QtWidgets.QVBoxLayout()
        left_layout.addWidget(self._visualisation_scroll)
        self._populateViewMenu()

        ##########################################
        # Define the right part of the window
        ##########################################
        right_layout = QtWidgets.QVBoxLayout()

        # Initialize tab screen
        tabs = QtWidgets.QTabWidget()
        tab1 = QtWidgets.QWidget()
        tabs.addTab(tab1, "Data/Visualization")
        self._control_layout = QtWidgets.QVBoxLayout()

        # Populate the list of plugins
        self._plugin_list = ExtendedComboBox(self)
        for elt in plugin_entry_dict:
            self._plugin_list.addItem(elt)

        # NOTE: Raw DATA is a joker
        if "Raw DATA" in plugin_entry_dict:
            self._plugin_list.setCurrentText("Raw DATA")

        self._plugin_list.currentTextChanged.connect(self.selectPlugin)

        # Populate the list of plugins
        self._cmap_list = ExtendedComboBox(self)
        cmaps = [
            # Uniform
            "viridis",
            "plasma",
            "inferno",
            "magma",
            "cividis",
            # Sequential
            "binary",
            "gray",
            "bone",
            "hot",
            "copper",
        ]
        for elt in cmaps:
            self._cmap_list.addItem(elt)
        self._cmap_list.currentTextChanged.connect(self.selectColorMap)

        general_box_layout = QtWidgets.QGridLayout()
        general_box_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        l1 = QtWidgets.QLabel("Plugin")
        l2 = QtWidgets.QLabel("Colormap")
        general_box_layout.addWidget(l1, 0, 0)
        general_box_layout.addWidget(l2, 1, 0)
        general_box_layout.addWidget(self._plugin_list, 0, 1)
        general_box_layout.addWidget(self._cmap_list, 1, 1)

        general_box = QtWidgets.QGroupBox("General Data Visualization")
        general_box.setLayout(general_box_layout)
        self._control_layout.addWidget(general_box)

        place_holder = QtWidgets.QVBoxLayout()
        self._control_layout.addLayout(place_holder)
        tab1.setLayout(self._control_layout)

        # self._annotation_layout.setParent(self)
        tab2 = QtWidgets.QWidget()
        tabs.addTab(tab2, "Annotations")
        self._annotation_layout = annotation_controller
        self._annotation_layout.setView(self._visualisation_area._dock_annotation)
        self._annotation_layout.resetView()
        tab2.setLayout(self._annotation_layout)

        tab3 = QtWidgets.QWidget()
        tabs.addTab(tab3, "Audio")
        self._audio_layout = audio_controller
        tab3.setLayout(self._audio_layout)

        tab4 = QtWidgets.QWidget()
        tabs.addTab(tab4, "Pitch")
        self._pitch_layout = PitchControlLayout(
            self._visualisation_area.pitch_extractor, self._visualisation_area._dock_pitch
        )
        tab4.setLayout(self._pitch_layout)

        right_layout.addWidget(tabs)

        ##########################################
        # Finalize the main part layout
        ##########################################
        main_layout = QtWidgets.QHBoxLayout()
        main_layout.addLayout(left_layout, 9)
        self._side_panel = QtWidgets.QWidget()
        right_layout.setContentsMargins(0, 0, 0, 0)
        self._side_panel.setLayout(right_layout)
        main_layout.addWidget(self._side_panel, 3)
        self.setSidePanelVisible(True)

        ##########################################
        # Set the window layout
        ##########################################
        cent_widget = QtWidgets.QWidget()
        cent_widget.setLayout(main_layout)
        self.setCentralWidget(cent_widget)

        # Show the default plugin and the default colormap
        # NOTE: think about a configuration bit?
        self.selectPlugin(self._plugin_list.currentText())
        self.selectColorMap(self._cmap_list.currentText())

    ##########################################
    # Panes (View menu + persistence)
    ##########################################
    def _populateViewMenu(self):
        area = self._visualisation_area
        self._pane_actions = {}
        for name in area.panes:
            action = QtGui.QAction(name, self, checkable=True)
            action.setChecked(area.isPaneVisible(name))
            action.toggled.connect(lambda checked, n=name: area.setPaneVisible(n, checked))
            self._view_menu.addAction(action)
            self._pane_actions[name] = action

        self._view_menu.addSeparator()
        self._side_panel_action = QtGui.QAction("Side &panel", self, checkable=True)
        self._side_panel_action.setChecked(True)
        self._side_panel_action.toggled.connect(self.setSidePanelVisible)
        self._view_menu.addAction(self._side_panel_action)

        self._view_menu.addSeparator()
        heights_action = QtGui.QAction("Pane &heights...", self)
        heights_action.triggered.connect(lambda: PaneHeightsDialog(area, self).exec())
        self._view_menu.addAction(heights_action)

        reset_action = QtGui.QAction("&Reset pane layout", self)
        reset_action.triggered.connect(self.resetPanes)
        self._view_menu.addAction(reset_action)

        # Zoom (Praat shortcuts)
        self._view_menu.addSeparator()
        for text, shortcut, slot in [
            ("Zoom &in", "Ctrl+I", lambda: self.zoom(0.5)),
            ("Zoom &out", "Ctrl+O", lambda: self.zoom(2.0)),
            ("Zoom to &selection", "Ctrl+N", self.zoomToSelection),
            ("Show &all", "Ctrl+A", self.zoomAll),
        ]:
            action = QtGui.QAction(text, self)
            action.setShortcut(QtGui.QKeySequence(shortcut))
            action.triggered.connect(slot)
            self._view_menu.addAction(action)

        # NOTE: Ctrl+O was "Open wav...": the zoom (Praat) takes precedence
        self.openAction.setShortcut(QtGui.QKeySequence())

    def setSidePanelVisible(self, visible):
        self._side_panel.setVisible(visible)
        # The triangle points to where the panel goes
        self._side_panel_button.setArrowType(
            QtCore.Qt.ArrowType.RightArrow if visible else QtCore.Qt.ArrowType.LeftArrow
        )
        self._side_panel_button.setToolTip("Hide the side panel" if visible else "Show the side panel")
        if self._side_panel_action.isChecked() != visible:
            self._side_panel_action.setChecked(visible)

    def resetPanes(self):
        area = self._visualisation_area
        for name, action in self._pane_actions.items():
            action.setChecked(name != "Pitch")
        area.setPaneHeights(area.DEFAULT_PANE_HEIGHTS, fit_to_window=True)

    def restorePaneSettings(self):
        area = self._visualisation_area
        settings = QtCore.QSettings()
        for name, action in self._pane_actions.items():
            visible = settings.value(f"panes/{name}/visible", area.isPaneVisible(name), type=bool)
            action.setChecked(visible)
        heights = {name: settings.value(f"panes/{name}/height", h, type=int) for name, h in area.paneHeights().items()}
        area.setPaneHeights(heights, settings.value("panes/fit_to_window", True, type=bool))
        self.setSidePanelVisible(settings.value("window/side_panel_visible", True, type=bool))

    def savePaneSettings(self):
        area = self._visualisation_area
        settings = QtCore.QSettings()
        for name, height in area.paneHeights().items():
            settings.setValue(f"panes/{name}/visible", area.isPaneVisible(name))
            settings.setValue(f"panes/{name}/height", height)
        settings.setValue("panes/fit_to_window", area.fitToWindow())
        settings.setValue("window/side_panel_visible", self._side_panel.isVisibleTo(self))

    def showEvent(self, ev):
        super().showEvent(ev)
        if not getattr(self, "_pane_settings_restored", False):
            self._pane_settings_restored = True
            QtCore.QTimer.singleShot(0, self.restorePaneSettings)

    def closeEvent(self, ev):
        if not annotation_controller.confirmDiscardChanges(self):
            ev.ignore()
            return
        self.savePaneSettings()
        super().closeEvent(ev)

    def eventFilter(self, obj, ev):
        """Give the focus to the signal panes when clicked, and forward their keys to the annotation editing"""
        area = self._visualisation_area
        if ev.type() == QtCore.QEvent.Type.MouseButtonPress:
            view = obj.parent() if isinstance(obj.parent(), QtWidgets.QGraphicsView) else None
            if view is not None and area.isAncestorOf(view):
                view.setFocus()
        elif ev.type() == QtCore.QEvent.Type.KeyPress and isinstance(obj, QtWidgets.QGraphicsView):
            # NOTE: the tiers handle their keys themselves
            if area.isAncestorOf(obj) and not area._dock_annotation.isAncestorOf(obj):
                if area._dock_annotation.handleKey(ev):
                    return True
        return super().eventFilter(obj, ev)

    def _updateUndoActions(self, *_):
        self.undoAction.setEnabled(editor.canUndo())
        self.redoAction.setEnabled(editor.canRedo())

    ##########################################
    # Zoom
    ##########################################
    def _timeViewBox(self):
        return self._visualisation_area._dock_wav.wav_plot.plotItem.getViewBox()

    def zoom(self, factor):
        vb = self._timeViewBox()
        (x_min, x_max), _ = vb.viewRange()
        center = (x_min + x_max) / 2
        half_width = (x_max - x_min) * factor / 2
        vb.setXRange(center - half_width, center + half_width, padding=0)

    def zoomToSelection(self):
        if selection.range is not None:
            self._timeViewBox().setXRange(*selection.range, padding=0)

    def zoomAll(self):
        self._timeViewBox().setXRange(0, editor.duration(), padding=0)

    def selectAndShow(self, start, end, context=0.5):
        """Select [start, end] and zoom to it with some context (in seconds) on both sides

        NOTE: delayed so that it happens after the pane settings are restored (see showEvent)
        """

        def apply():
            duration = editor.duration()
            lo, hi = sorted((start, end))
            lo, hi = max(lo, 0.0), min(hi, duration)
            if hi <= lo:
                # Nothing of the requested interval is in the signal (e.g. a match on a shorter wav)
                logging.getLogger("GUIVisu").warning(
                    "The selection %s-%s s is outside the signal (0-%.3f s)", start, end, duration
                )
                self.zoomAll()
                return
            selection.set(lo, hi)
            self._timeViewBox().setXRange(max(lo - context, 0.0), min(hi + context, duration), padding=0)

        QtCore.QTimer.singleShot(0, lambda: QtCore.QTimer.singleShot(0, apply))

    def showShortcuts(self):
        rows = [
            ("<b>Selection & playback</b>", ""),
            ("Drag in waveform / spectrogram / pitch / tier", "Select a time range"),
            ("Click", "Place the cursor (and select the interval or boundary in a tier)"),
            ("Drag the edges of the selection", "Adjust the selection"),
            ("Space", "Play the selection (or everything) / stop"),
            ("<b>Navigation</b>", ""),
            ("Swipe / mouse wheel", "Scroll in time"),
            ("Cmd/Ctrl + swipe / wheel", "Zoom in time"),
            ("Shift + drag", "Pan"),
            ("Cmd/Ctrl+I, Cmd/Ctrl+O", "Zoom in, zoom out"),
            ("Cmd/Ctrl+N, Cmd/Ctrl+A", "Zoom to selection, show all"),
            ("<b>Transcription</b>", ""),
            ("Enter", "Insert a boundary at the cursor on the selected tier"),
            ("Type", "Edit the label of the selected interval (Enter/Tab validates, Esc cancels)"),
            ("Double click", "Edit the label of the interval"),
            ("Tab / Shift+Tab while editing", "Validate and edit the next / previous interval"),
            ("Drag a boundary", "Move it"),
            ("Shift + drag a boundary", "Also move the boundaries at the same time on the other tiers"),
            ("Click a boundary, then Delete", "Remove it (merge the two intervals)"),
            ("Ctrl+L / Ctrl+R", "Move the closest boundary left / right of the cursor onto the cursor"),
            ("Cmd/Ctrl+Z, Cmd/Ctrl+Y", "Undo, redo"),
            ("Cmd/Ctrl+S, Cmd/Ctrl+Shift+S", "Save annotations, save as"),
        ]
        html = "<table cellspacing='4'>" + "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in rows) + "</table>"
        QtWidgets.QMessageBox.information(self, "Keyboard and mouse shortcuts", html)

    def _updateSelectionLabel(self, time_range):
        if time_range is None:
            self._selection_label.setText("")
        else:
            start, end = time_range
            self._selection_label.setText(f"Selection: {start:.3f} - {end:.3f} s  (duration {end - start:.3f} s)")

    def openFile(self):
        options = QtWidgets.QFileDialog.Option.DontUseNativeDialog
        # NOTE: how to concatente filters: "All Files (*);;Wav Files (*.wav)"
        filename, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Loading wav file", "", "Wav Files (*.wav)", options=options
        )
        if filename:
            self._filename_label.setText(filename)

    def selectPlugin(self, current):
        # NOTE: this is here because we lack a better way to avoid issues during completion
        if current not in plugin_entry_dict:
            return

        controller = plugin_entry_dict[current]
        i = self._control_layout.count() - 1
        cur_widget = self._control_layout.itemAt(i).widget()
        if cur_widget is not None:
            cur_widget.setParent(None)

        controller.setControlPanel(self._control_layout)
        self._visualisation_area.selectPlugin(controller)
        self.selectColorMap(self._cmap_list.currentText())

    def selectColorMap(self, cmap_name):
        self._visualisation_area.updateColorMap(cmap_name)


def build_gui(app, frameshift, initial_selection=None):

    # Generate application (NOTE: the palette is defined in spiny.main, before any widget creation)
    win = GUIVisu(frameshift)
    win.setWindowTitle("SpINY[*]")
    app.installEventFilter(win)
    if initial_selection is not None:
        win.selectAndShow(*initial_selection)

    # Start the application
    win.show()
    if (sys.flags.interactive != 1) or not hasattr(QtCore, "PYQT_VERSION"):
        app.exec()
