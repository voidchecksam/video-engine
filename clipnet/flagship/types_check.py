"""Which TypeScript errors stop a film. `tsc` reads the whole project, so a file somebody is still writing for another
brand (its folder, or its preview entry `styleframes/<set>-<brand>.tsx`) used to fail every film. Errors in the film's
own brand, the kit, the root file or no file at all still stop it."""
from __future__ import annotations

import re

_ERROR = re.compile(r"^(?:(?P<file>\S.*?)\(\d+,\d+\): )?error TS\d+:")
_BRAND = re.compile(r"^src/(?:brands/([^/]+)/|styleframes/.+-([a-z0-9]+)\.tsx?$)")


def blocking(brand: str, output: str) -> tuple[list[str], list[str]]:
    """The error lines that stop this brand's film, then the ones that belong to other brands."""
    stop: list[str] = []
    elsewhere: list[str] = []
    for line in output.splitlines():
        found = _ERROR.match(line)
        if not found:
            continue
        owner = _BRAND.match((found["file"] or "").replace("\\", "/"))
        (elsewhere if owner and (owner[1] or owner[2]) != brand else stop).append(line)
    return stop, elsewhere
