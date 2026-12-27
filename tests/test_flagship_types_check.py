"""The types step: another brand's half-written file must not stop this brand's film."""
from __future__ import annotations

import pytest

from clipnet.flagship.types_check import blocking

OTHER = "src/brands/comet/paper/geom.ts(82,10): error TS2304: Cannot find name 'lerp'."
OWN = "src/brands/lantern/pixel/acts/janb.ts(4,1): error TS2304: Cannot find name 'x'."
KIT = "src/kit/motion.ts(9,2): error TS2322: Type 'string' is not assignable to type 'number'."
ROOT = "src/styleframes/Root.tsx(12,3): error TS2307: Cannot find module './gone'."


def test_another_brands_error_does_not_block():
    assert blocking("lantern", OTHER) == ([], [OTHER])


@pytest.mark.parametrize("line", [OWN, KIT, ROOT])
def test_an_error_in_the_brand_the_kit_or_the_root_blocks(line):
    assert blocking("lantern", f"{OTHER}\n{line}\n") == ([line], [OTHER])


def test_an_error_with_no_file_blocks():
    line = "error TS18003: No inputs were found in config file."
    assert blocking("lantern", line) == ([line], [])


def test_the_second_line_of_an_error_is_not_an_error_of_its_own():
    assert blocking("lantern", f"{OTHER}\n  Type 'undefined' is not assignable.\n") == ([], [OTHER])


def test_a_brand_whose_name_starts_the_same_is_another_brand():
    line = OWN.replace("lantern", "lantern2")
    assert blocking("lantern", line) == ([], [line])


def test_windows_paths_are_read_the_same():
    line = OTHER.replace("/", "\\")
    assert blocking("lantern", line) == ([], [line])


def test_another_brands_preview_entry_does_not_block_but_its_own_does():
    line = "src/styleframes/jan-c-comet.tsx(4,35): error TS2307: Cannot find module."
    assert blocking("lantern", line) == ([], [line])
    assert blocking("comet", line) == ([line], [])
