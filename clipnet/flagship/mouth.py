"""How far open the mascot's mouth is on each video frame, read from the narration's own loudness."""
from __future__ import annotations

import numpy as np

WINDOW_S = 0.05          # about one phoneme, so the mouth follows syllables instead of whole words
GATE = 0.12              # fraction of the loud level below which nobody is talking
LOUD_PERCENTILE = 92.0
SILENCE = 1e-4
MAX_STEP = 0.6           # largest change per frame, so the mouth never snaps


def _limit_step(level: np.ndarray) -> np.ndarray:
    """The same curve with no frame-to-frame change above MAX_STEP."""
    out = [0.0]
    for target in level:
        out.append(float(np.clip(target, out[-1] - MAX_STEP, out[-1] + MAX_STEP)))
    return np.array(out[1:])


def mouth_track(x: np.ndarray, sr: int, fps: int, frames: int) -> str:
    """One digit per frame, 0 (shut) to 9 (wide open)."""
    mono = x.mean(axis=1) if x.ndim == 2 else x
    half = int(WINDOW_S * sr / 2)
    centres = (np.arange(frames) / fps * sr).astype(int)
    rms = np.array([float(np.sqrt(np.mean(w**2))) if len(w := mono[max(0, c - half):c + half]) else 0.0 for c in centres])
    voiced = rms[rms > SILENCE]
    if not len(voiced):
        return "0" * frames
    loud = float(np.percentile(voiced, LOUD_PERCENTILE))
    level = np.clip((rms / loud - GATE) / (1 - GATE), 0, 1) ** 0.8
    return "".join(str(int(round(9 * v))) for v in _limit_step(level))
