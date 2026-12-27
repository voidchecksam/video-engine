"""Which sounds are in short clips: laughter, a sigh, a cough. Runs only inside the Chatterbox venv.

    python listen.py --model <folder> --clips clips.json --out heard.json

`clips.json` is a list of WAV paths; `heard.json` gets {path: {AudioSet label: score}} for scores over 0.01. The clip has to be
the gap where the sound is, cut out of its line: over a whole sentence the classifier hears speech and little else.
A clip shorter than three seconds is repeated, because the model expects ten.
"""
import argparse
import json
import os
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
SR, BATCH = 16000, 16


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--clips", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    import librosa
    import numpy as np
    import torch
    from transformers import ASTFeatureExtractor, ASTForAudioClassification

    features = ASTFeatureExtractor.from_pretrained(a.model)
    model = ASTForAudioClassification.from_pretrained(a.model).to("cuda").eval()
    with open(a.clips, encoding="utf-8") as f:
        clips = json.load(f)

    def load(path: str):
        x = librosa.load(path, sr=SR)[0]
        return np.tile(x, max(1, int(np.ceil(3 * SR / max(1, len(x))))))

    heard = {}
    for i in range(0, len(clips), BATCH):
        part = clips[i:i + BATCH]
        batch = features([load(p) for p in part], sampling_rate=SR, return_tensors="pt")
        with torch.no_grad():
            scores = torch.sigmoid(model(**{k: v.to("cuda") for k, v in batch.items()}).logits).cpu()
        for path, row in zip(part, scores):
            heard[path] = {model.config.id2label[k]: round(float(row[k]), 4) for k in range(len(row)) if row[k] > 0.01}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(heard, f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
