# Sp1NY (fork)

> This is a fork of [sigmedia/sp1ny](https://github.com/sigmedia/sp1ny), the speech visualisation tool presented at the INTERSPEECH 2023 Show and Tell.
> It updates the code to Python 3.12 and PySide6, and adds a pitch pane, transcription editing, a time selection shared by all the panes and a tool to search a TextGrid dataset.
> See [Changes in this fork](#changes-in-this-fork) for the full list.

![The Sp1NY window: waveform, spectrogram, pitch and annotation panes](screenshots/sp1ny-main.png)

## Changes in this fork

### Python 3.12 and up-to-date dependencies

- requires Python 3.12 or newer; runs with NumPy 2, recent matplotlib and librosa, and PySide6 (no system Qt needed)
- `pyproject.toml` uses standard (PEP 621) metadata; the unused `pyaudio` dependency is dropped
- the old Linux-only conda lock file is replaced by a minimal, cross-platform `environment.yml`

### Display

- a **pitch pane** (F0 from Praat via parselmouth when installed, librosa pYIN otherwise), with its own settings tab (method, F0 range, time step); hidden by default and computed when first shown
- **View menu**: show or hide each pane, set pane heights (exact pixel heights or scaled to fit the window), reset the layout; the layout is remembered between sessions
- panes are ordered waveform, spectrogram, pitch, annotations, with the time ruler at the top
- the annotation pane always shows every tier, and only the signal panes change size when the window is resized
- the "Data" pane is renamed **Spectrogram**; its colour bar is removed and its frequency axis labels are fixed
- a triangle button in the toolbar hides or shows the side panel

### Navigation, selection and playback

- trackpad swipe or mouse wheel scrolls in time; Cmd/Ctrl + swipe or wheel zooms
- a single **time selection shared by all panes**: drag in any signal pane to select, drag its edges to adjust, click a word or phone to select its interval
- **Play** (or Space) plays the selection, or the whole file when nothing is selected; the status bar shows the start, end and duration of the selection

### Transcription editing

Annotations can now be edited in the annotation pane:

- insert, move, remove and merge boundaries, including moving aligned boundaries on several tiers at once
- edit labels in place, moving to the next or previous interval with Tab / Shift+Tab
- undo and redo, and a prompt before closing or loading with unsaved changes
- save TextGrid and HTK label files (Cmd/Ctrl+S, Save As with Cmd/Ctrl+Shift+S)

The full list of mouse actions and keys is under **Help → Shortcuts** in the application.

### Searching a TextGrid dataset

A new `spiny-search` command searches the word tiers of a folder of TextGrids with a regular expression and opens each match in Sp1NY, zoomed in on it (see [below](#searching-a-textgrid-dataset-1)).
`spiny` also has a new `-s START END` option to open a file with that time interval selected.

### Bug fixes

- Python 3.12 / NumPy 2 errors in the colour map code, and Qt5-only calls that no longer work with PySide6
- the dark theme palette, and grey axis labels in the plugin panes
- new annotations were not kept in time order
- TextGrid reading and writing (empty intervals, end time, hovering errors)
- intervals ending slightly after the end of the audio could not be selected for editing

### New example

`examples/LJ001-0001.wav` with a word and phone TextGrid (`examples/LJ001-0001.TextGrid`).

## Pre-requisites

- Python 3.12 or newer
- On Linux, PortAudio must be installed (e.g. `sudo apt install libportaudio2`). On macOS and Windows it ships with the `sounddevice` wheel.

Qt is provided by the `PySide6` wheel, so no system Qt is needed.

## Installation

Clone the repository, create a virtual environment and install with pip (or [uv](https://docs.astral.sh/uv/)):

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .              # core
pip install -e ".[plugins]"   # + Praat spectrogram and wavelet plugins
pip install -e ".[dev]"       # + pre-commit, black, flake8
```

A conda alternative is provided: `conda env create -f environment.yml`.

## Running examples

### Basic

```sh
spiny -w examples/arctic_a0002.wav
```

### With annotations

```sh
spiny -w examples/arctic_a0002.wav -a examples/arctic_a0002.lab
spiny -w examples/LJ001-0001.wav -a examples/LJ001-0001.TextGrid
```

Click a tier to select it, then edit the annotations as described in [Transcription editing](#transcription-editing).

### Searching a TextGrid dataset

```sh
spiny-search path/to/textgrids -p '^the$' -i            # GUI; double-click/Enter opens the match in Sp1NY
spiny-search path/to/textgrids -p 'of the' --phrase --no-gui > matches.tsv
```

![The spiny-search window with a list of matches](screenshots/sp1ny-search.png)

- the regex is applied to the tiers whose name matches `-t` (default `^words?$`); `--phrase` matches across consecutive words
- matching is case-sensitive unless `-i`; in the GUI, `-i`/`--no-ignore-case` and `--phrase`/`--no-phrase` override the last settings used
- the wav is looked up next to the TextGrid, then at the same relative path in `-a AUDIO_DIR`, then by basename in `-a AUDIO_DIR` (default: the dataset directory) if only one wav has that name; matches without a wav are greyed out
- the results (and the TSV) include the tier of each match
- `spiny -s START END` opens Sp1NY with that interval selected and zoomed in

### With raw coefficients

```sh
spiny -w examples/arctic_as.wav -c examples/arctic_as.neur -d -50 -f 6.4
```

- the option `-d` indicates the dimension of the raw data; "-50" indicates a shape of (-1, 50)
- the option `-f` indicates the frameshift in milliseconds

## About the original project

Sp1NY was released by its authors as an early prototype for the Show and Tell of INTERSPEECH 2023, to collect the needs of the community. Their notice still applies to this fork: expect limited performance and some instability.
The original code is at [sigmedia/sp1ny](https://github.com/sigmedia/sp1ny). Sp1NY is released under the MIT licence.
