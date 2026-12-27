"""Chatterbox Turbo worker. Runs only inside the Chatterbox venv, called by `tools/pilot/perform.py`.

    python worker.py --ckpt <model folder> --jobs jobs.jsonl [--device cuda]

Loads the model once from local weights (`from_local`, never `from_pretrained`), then for each JSONL job
{text, out, audio_prompt, seed[, temperature]} writes a mono 16-bit WAV and prints one JSON result line on stdout. All
library output is sent to stderr so stdout carries only results. Turbo copies the delivery of `audio_prompt` (longer than
five seconds) and has no energy or pace setting.
"""
import argparse
import json
import os
import random
import sys
import time

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

# -2 dBFS sample peak leaves room for inter-sample overs under the -1 dBTP target; loudness itself is set later, in the mix.
PEAK_CEILING_DB = -2.0

# Torch keeps the memory of every long take for the next one. Several copies of the voice grow until the card is full, and
# the recording then slows to a crawl.
KEEP_MB = 3000


def give_back(torch) -> bool:
    """Hand spare card memory back once this copy holds more than its share."""
    if not torch.cuda.is_available() or torch.cuda.memory_reserved() < KEEP_MB * 2**20:
        return False
    torch.cuda.empty_cache()
    return True


def limit_peak(audio, np):
    """Scale a float take down so its sample peak sits at the ceiling; quieter takes are returned untouched."""
    peak = float(np.abs(audio).max()) if audio.size else 0.0
    ceiling = 10 ** (PEAK_CEILING_DB / 20)
    return audio * (ceiling / peak) if peak > ceiling else audio


def use_voice(model, clip: str | None, seen: dict) -> None:
    """Point the model at a reference clip. Each clip is read once: a film's lines go back and forth between three."""
    if clip not in seen:
        if clip:
            model.prepare_conditionals(clip)
        seen[clip] = model.conds
    model.conds = seen[clip]


def run_job(model, job: dict, np, sf, torch, seen: dict) -> dict:
    seed = int(job.get("seed") or 0)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    t0 = time.time()
    use_voice(model, job.get("audio_prompt") or None, seen)
    wav = model.generate(job["text"], temperature=float(job.get("temperature", 0.8)))
    raw = wav.squeeze(0).detach().cpu().numpy()
    audio = limit_peak(raw, np)
    part = job["out"] + ".part"                  # a power cut must not leave half a take under its real name
    sf.write(part, audio, model.sr, subtype="PCM_16", format="WAV")
    os.replace(part, job["out"])
    return {"out": job["out"], "ok": True, "seconds": round(len(audio) / model.sr, 3),
            "elapsed": round(time.time() - t0, 3), "peak": round(float(np.abs(audio).max()), 4)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--jobs", required=True)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--limit-mb", type=int, default=0, help="the most card memory this copy may hold; 0 for no limit")
    args = ap.parse_args()

    results = sys.stdout
    sys.stdout = sys.stderr                      # anything the libraries print stays off the results channel

    import numpy as np
    import soundfile as sf
    import torch
    from chatterbox.tts_turbo import ChatterboxTurboTTS

    if args.limit_mb and torch.cuda.is_available():     # at the limit torch clears its spare memory before it gives up
        torch.cuda.set_per_process_memory_fraction(min(1.0, args.limit_mb * 2**20 / torch.cuda.get_device_properties(0).total_memory))

    t0 = time.time()
    model = ChatterboxTurboTTS.from_local(args.ckpt, args.device)
    print(f"model loaded in {time.time() - t0:.1f}s", file=sys.stderr, flush=True)

    with open(args.jobs, encoding="utf-8") as f:
        jobs = [json.loads(line) for line in f if line.strip()]
    seen: dict = {None: model.conds}             # the voice the weights come with
    for job in jobs:
        try:
            row = run_job(model, job, np, sf, torch, seen)
        except Exception as exc:  # noqa: BLE001 - one bad line must not lose the rest of the batch
            row = {"out": job.get("out"), "ok": False, "error": f"{type(exc).__name__}: {exc}"[:500]}
        results.write(json.dumps(row) + "\n")
        results.flush()
        give_back(torch)
    return 0


if __name__ == "__main__":
    sys.exit(main())
