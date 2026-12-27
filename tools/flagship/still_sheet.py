"""Near-still check on a sheet of stills one second apart: still_sheet.py <sheet.jpg> <jobs.json> <cols>
Same measure as the gate: 96x54 grey, mean absolute difference from 2 s earlier; under 3 is still (marked *)."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

jobs, cols = json.loads(Path(sys.argv[2]).read_text()), int(sys.argv[3])
frames = next(iter(jobs.values()))
rows = -(-len(frames) // cols)
raw = subprocess.run(["ffmpeg", "-v", "error", "-i", sys.argv[1], "-vf", f"scale={96*cols}:{54*rows}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
big = np.frombuffer(raw, np.uint8).reshape(54 * rows, 96 * cols).astype(float)
g = [big[i // cols * 54:(i // cols + 1) * 54, i % cols * 96:(i % cols + 1) * 96] for i in range(len(frames))]
at = {f: i for i, f in enumerate(frames)}
out = [(f / 30, np.abs(g[i] - g[at[f - 60]]).mean()) for f, i in at.items() if f - 60 in at]
print(" ".join(f"{t:.0f}s:{d:.1f}{'*' if d < 3 else ''}" for t, d in out))
