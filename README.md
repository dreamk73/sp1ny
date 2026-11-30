# Sp1NY

<p align="center">
**THIS TOOL IS (for now) A PROTOTYPE AND IN ITS REALLY EARLY STAGE OF DEVELOPMENT**
</p>

You should expect limited performances as well as unstable use.
We released this prototype for the Show and Tell of INTERSPEECH 2023 in order to collect the need of the community and define the directions to take to reach a useful tool.
We are making all the effort we can to improve this prototype to obtain a stable version of Sp1NY.

![A screenshot of Sp1NY](/sp1ny.png)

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
```

### Searching a TextGrid dataset

```sh
spiny-search path/to/textgrids -p '^the$' -i            # GUI; double-click/Enter opens the match in SpINY
spiny-search path/to/textgrids -p 'of the' --phrase --no-gui > matches.tsv
```

- the regex is applied to the tiers whose name matches `-t` (default `^words?$`); `--phrase` matches across consecutive words
- matching is case-sensitive unless `-i`; in the GUI, `-i`/`--no-ignore-case` and `--phrase`/`--no-phrase` override the last settings used
- the wav is looked up next to the TextGrid, then at the same relative path in `-a AUDIO_DIR`, then by basename in `-a AUDIO_DIR` (default: the dataset directory) if only one wav has that name; matches without a wav are greyed out
- the results (and the TSV) include the tier of each match
- `spiny -s START END` opens SpINY with that interval selected and zoomed in

### With raw coefficients

```sh
spiny -w examples/arctic_as.wav -c examples/arctic_as.neur -d -50 -f 6.4
```

- the option `-d` indicates the dimension of the raw data; "-50" indicates a shape of (-1, 50)
- the option `-f` indicates the frameshift in milliseconds
