import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui


def define_dark_palette(app):
    palette = QtGui.QPalette()

    palette.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor(53, 53, 53))
    palette.setColor(QtGui.QPalette.ColorRole.WindowText, QtCore.Qt.GlobalColor.white)
    palette.setColor(QtGui.QPalette.ColorRole.Base, QtGui.QColor(25, 25, 25))
    palette.setColor(QtGui.QPalette.ColorRole.AlternateBase, QtGui.QColor(53, 53, 53))
    palette.setColor(QtGui.QPalette.ColorRole.ToolTipBase, QtCore.Qt.GlobalColor.white)
    palette.setColor(QtGui.QPalette.ColorRole.ToolTipText, QtCore.Qt.GlobalColor.white)
    palette.setColor(QtGui.QPalette.ColorRole.Text, QtCore.Qt.GlobalColor.white)
    palette.setColor(QtGui.QPalette.ColorRole.Button, QtGui.QColor(53, 53, 53))
    palette.setColor(QtGui.QPalette.ColorRole.ButtonText, QtCore.Qt.GlobalColor.white)
    palette.setColor(QtGui.QPalette.ColorRole.BrightText, QtCore.Qt.GlobalColor.red)
    palette.setColor(QtGui.QPalette.ColorRole.Link, QtGui.QColor(42, 130, 218))
    palette.setColor(QtGui.QPalette.ColorRole.Highlight, QtGui.QColor(42, 130, 218))
    palette.setColor(QtGui.QPalette.ColorRole.HighlightedText, QtCore.Qt.GlobalColor.black)

    return palette


def define_light_palette(app):
    pg.setConfigOption("background", "w")
    pg.setConfigOption("foreground", "k")

    palette = QtGui.QPalette()
    palette.setColor(QtGui.QPalette.ColorRole.Text, QtCore.Qt.GlobalColor.black)

    return palette


def define_palette(app, dark_activated=False):
    app.setStyle("Fusion")

    if dark_activated:
        palette = define_dark_palette(app)
    else:
        palette = define_light_palette(app)

    app.setPalette(palette)
    app.setStyleSheet(
        """
        QToolTip { color: #ffffff; background-color: #2a82da; border: 1px solid white; }
        # QLabel{font-size: 18pt;}
        # QLineEdit{font-size: 18pt;}
        # QButton{font-size: 18pt;}
        # QPushButton{font-size: 18pt;}
        # QGroupBox{font-size: 18pt;}
        # QComboBox{font-size: 18pt;}
        # QTabWidget{font-size: 18pt;}
        # QToolButton{font-size: 18pt;}
        """
    )
