"""Gate: fail if a render flashes anywhere that is not a planned chapter turn.  flicker.py <video> [<episode ep01.ts>] [--reach 40]"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from clipnet.flagship.flicker import flashes, luma, unexplained  # noqa: E402


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    reach = int(sys.argv[sys.argv.index("--reach") + 1]) if "--reach" in sys.argv else 40
    turns = [int(x) for x in re.findall(r'"start": (\d+), "end"', Path(args[1]).read_text(encoding="utf-8"))] if len(args) > 1 and args[1].endswith(".ts") else []
    m = luma(Path(args[0]))
    found = flashes(m)
    bad = unexplained(found, turns, reach)
    print(f"{len(m)} frames, {len(found)} flashes, {len(bad)} unexplained")
    for a, b in bad:
        print(f"  {a}-{b} ({a / 30:.2f}s) {m[a - 3]:.0f} -> {m[a:b + 1].min():.0f}..{m[a:b + 1].max():.0f}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
