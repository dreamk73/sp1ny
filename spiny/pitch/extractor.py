"""F0 (pitch) extraction from the currently loaded signal.

Two back-ends are supported:
  - "Praat": Praat's autocorrelation pitch tracker through parselmouth (optional dependency, fast)
  - "pYIN": librosa's probabilistic YIN (always available, slower on long files)
"""

import logging

import librosa
import numpy as np

from spiny.core import player

try:
    import parselmouth
except ImportError:  # parselmouth is part of the optional "plugins" extra
    parselmouth = None


METHODS = (["Praat"] if parselmouth is not None else []) + ["pYIN"]


class PitchExtractor:
    """Extract an F0 contour; unvoiced frames are NaN so they render as gaps."""

    # Removes nearly all spurious frames while only trimming the edges of voiced regions
    # (measured against Praat's voicing decisions on examples/arctic_a0002.wav)
    PYIN_MIN_VOICED_PROB = 0.05

    def __init__(self, min_f0: float = 75.0, max_f0: float = 500.0, time_step: float = 0.005, method: str = METHODS[0]):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.min_f0 = min_f0
        self.max_f0 = max_f0
        self.time_step = time_step  # in seconds
        self.method = method

        self.times = np.zeros(0)
        self.f0 = np.zeros(0)

    @property
    def is_extracted(self) -> bool:
        return self.times.size > 0

    def extract(self):
        if not 0 < self.min_f0 < self.max_f0:
            raise ValueError(f"Invalid F0 range: min ({self.min_f0}) must be positive and below max ({self.max_f0})")
        if self.method not in METHODS:
            raise ValueError(f"Unknown pitch method '{self.method}' (available: {', '.join(METHODS)})")

        signal = player._wav[:, 0]
        sampling_rate = player._sampling_rate
        self.logger.debug(f"Extracting F0 using {self.method} [{self.min_f0}-{self.max_f0} Hz]")
        if self.method == "Praat":
            self._extract_praat(signal, sampling_rate)
        else:
            self._extract_pyin(signal, sampling_rate)

        return self.times, self.f0

    def _extract_praat(self, signal, sampling_rate):
        sound = parselmouth.Sound(signal.astype(np.float64), sampling_frequency=sampling_rate)
        pitch = sound.to_pitch(time_step=self.time_step, pitch_floor=self.min_f0, pitch_ceiling=self.max_f0)
        f0 = pitch.selected_array["frequency"].copy()
        f0[f0 == 0] = np.nan
        self.times = pitch.xs()
        self.f0 = f0

    def _extract_pyin(self, signal, sampling_rate):
        hop_length = max(1, int(round(self.time_step * sampling_rate)))
        # The analysis window must cover at least two periods of the lowest F0
        frame_length = int(2 ** np.ceil(np.log2(2 * sampling_rate / self.min_f0)))
        f0, _, voiced_prob = librosa.pyin(
            signal,
            fmin=self.min_f0,
            fmax=self.max_f0,
            sr=sampling_rate,
            frame_length=frame_length,
            hop_length=hop_length,
        )
        # pYIN's Viterbi decoding can flag near-silent stretches as voiced at fmin with a very
        # low voicing probability; discard those frames
        f0[voiced_prob < self.PYIN_MIN_VOICED_PROB] = np.nan
        self.times = librosa.times_like(f0, sr=sampling_rate, hop_length=hop_length)
        self.f0 = f0
