"""Where things are on this computer. Each value comes from an environment variable, else from `engine.toml` at the repository
root (copy `engine.example.toml`), else from a default where there is one."""
from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = "engine.toml"
KEYS = {"data_dir": "CLIPNET_VAR", "chatterbox_python": "CLIPNET_CHATTERBOX_PYTHON",
        "chatterbox_model": "CLIPNET_CHATTERBOX_MODEL", "whisper_model": "CLIPNET_WHISPER_MODEL",
        "sound_model": "CLIPNET_SOUND_MODEL"}


def get(key: str, root: Path = ROOT, environ: Mapping[str, str] = os.environ) -> str:
    """The value of one setting, "" when it is not set anywhere."""
    if value := environ.get(KEYS[key]):
        return value
    file = root / CONFIG
    if not file.is_file():
        return ""
    try:
        return str(tomllib.loads(file.read_text(encoding="utf-8")).get(key, ""))
    except tomllib.TOMLDecodeError as err:
        raise SystemExit(f"{file} cannot be read: {err}. Write paths with forward slashes, in quotes.") from err


def require(key: str) -> str:
    """A path the voice step cannot do without. Stops with what to set when it is missing or points nowhere."""
    value = get(key)
    if not value:
        raise SystemExit(f"`{key}` is not set: put it in {ROOT / CONFIG} (see engine.example.toml) or set {KEYS[key]}")
    if not Path(value).exists():
        raise SystemExit(f"`{key}` points to {value}, which does not exist")
    return value


def var_dir(root: Path = ROOT, environ: Mapping[str, str] = os.environ) -> Path:
    """The data folder: voices, recordings, renders, logs. `var/` in the repository unless `data_dir` says otherwise."""
    value = get("data_dir", root, environ)
    return root / value if value else root / "var"
