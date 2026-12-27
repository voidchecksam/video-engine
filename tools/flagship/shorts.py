"""Render an episode's Shorts: each window's audio comes from the final mix, the picture from its vertical composition.
    shorts.py <episode_dir> <final.mp4> <public_subdir> <composition_prefix> [--sound-only]
--sound-only keeps the pictures already in render/ and replaces their sound (after a new mix, nothing is drawn)."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FPS = 30
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools/flagship"))
from clipnet import settings  # noqa: E402

SR = 48000


def segment_audio(d: Path, sh: dict, out_m4a: Path) -> float:
    """A film Short's audio: its cold line, a breath, its segment, mixed and mastered like the episode."""
    import numpy as np
    from mix_episode import mix, pcm

    from clipnet.flagship.performance import trim_silence
    from clipnet.flagship.short_mix import short_inputs

    plan = json.loads((d / "plan.json").read_text(encoding="utf-8"))
    line, text = None, ""
    if sh["cold_frames"]:        # a set's Short has none: its hook is already in voice.wav
        cold = json.loads((d / "cold.json").read_text(encoding="utf-8"))[sh["segment"]]
        line, text = trim_silence(pcm(d / cold["file"], 1)[:, 0], SR).astype(np.float32), cold["text"]
    s_plan, s_voice = short_inputs(plan, pcm(d / "voice.wav", 1)[:, 0], SR, line, text,
                                   sh["from"] / FPS, sh["to"] / FPS)
    wav = out_m4a.with_suffix(".wav")
    gap = mix(s_plan, s_voice, wav, brand=d.name.split("-")[0])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "256k", str(out_m4a)], check=True)
    wav.unlink()
    return gap


def main() -> int:
    d, final, public, prefix = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3], sys.argv[4]
    sound_only = "--sound-only" in sys.argv[5:]
    from clipnet.flagship.short_mix import short_music_line
    from clipnet.flagship.short_sound import swap_sound

    pub = ROOT / "video/public/episodes" / public
    pub.mkdir(parents=True, exist_ok=True)
    (d / "render").mkdir(exist_ok=True)
    scratch = str(settings.var_dir() / "tmp")
    env = {**os.environ, "TEMP": scratch, "TMP": scratch}
    for sh in json.loads((d / "shorts.json").read_text(encoding="utf-8")):
        a, dur = sh["from"] / FPS, (sh["to"] - sh["from"]) / FPS
        if "segment" in sh:   # the Short is its own mix (cold line + segment)
            gap = segment_audio(d, sh, pub / f"{sh['id']}.m4a")
            dur += sh["cold_frames"] / FPS
            print(short_music_line(sh["id"], gap), flush=True)
        else:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-t", f"{dur:.3f}", "-i", str(final), "-vn",
                            "-af", f"afade=t=in:d=0.08,afade=t=out:st={dur - 0.5:.3f}:d=0.5,loudnorm=I=-14:TP=-2.5:LRA=11,aresample=192000,alimiter=limit=0.62:attack=1:release=60:level=false,aresample=48000", "-c:a", "aac", "-b:a", "256k",
                            str(pub / f"{sh['id']}.m4a")], check=True)
        out = d / "render" / f"{sh['id']}.mp4"
        if sound_only:
            swap_sound(out, pub / f"{sh['id']}.m4a", sh["to"] - sh["from"] + (sh["cold_frames"] if "segment" in sh else 0))
            print(sh["id"], round(dur, 1), "s, new sound ->", out.name, flush=True)
            continue
        subprocess.run(["npx", "remotion", "render", "src/styleframes/index.ts", f"{prefix}-{sh['id']}", str(out), "--codec=h264", "--crf=18", "--timeout=180000"],
                       cwd=ROOT / "video", check=True, shell=True, stdout=subprocess.DEVNULL, env=env)
        print(sh["id"], round(dur, 1), "s ->", out.name, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
