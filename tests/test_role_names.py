"""BLENDER-ROLES: every role and sidedness gets its own material name.

A two-sided `leaf` and a one-sided role named `leaf_TwoSided` were both given `leaf_TwoSided`, in Blender and in
Unreal (`MI_leaf_TwoSided`). The naming now keeps today's names and gives a one-sided role that ends in a reserved
suffix a suffix of its own. Unreal ignores case in names, so the map must stay one to one ignoring case, except
for roles that themselves differ only in case."""
from __future__ import annotations

import itertools
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "importers" / "shared"))

from greenware.author.asset import NAME  # noqa: E402
from greenware_roles import role_material_name  # noqa: E402

ROLES = ["leaf", "Leaf", "bark", "leaf_TwoSided", "leaf_twosided", "LEAF_TWOSIDED", "leaf_OneSided",
         "leaf_onesided", "leaf_OneSided_OneSided", "leaf_TwoSided_OneSided", "leaf_TwoSided_TwoSided",
         "leaf_OneSided_TwoSided", "TwoSided", "OneSided", "x_TwoSidedx", "leaf-TwoSided", "a" * 64,
         "a" * 55 + "_TwoSided", "a" * 55 + "_OneSided"]


def test_todays_names_are_kept():
    assert role_material_name("leaf", False) == "leaf"
    assert role_material_name("leaf", True) == "leaf_TwoSided"
    assert role_material_name("bark", True) == "bark_TwoSided"
    assert role_material_name("leaf-TwoSided", False) == "leaf-TwoSided"  # not the reserved suffix


def test_codex_pair_gets_two_names():
    assert role_material_name("leaf", True) == "leaf_TwoSided"
    assert role_material_name("leaf_TwoSided", False) == "leaf_TwoSided_OneSided"


@pytest.mark.parametrize("role", ROLES)
def test_every_role_is_legal_and_its_names_use_the_role_alphabet(role):
    assert NAME.match(role), role
    for two_sided in (False, True):
        name = role_material_name(role, two_sided)
        assert re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name) and len(name) <= 64 + 9, name


def test_one_name_per_request_exactly_and_ignoring_case():
    requests = [(r, s) for r in ROLES for s in (False, True)]
    for (ra, sa), (rb, sb) in itertools.combinations(requests, 2):
        a, b = role_material_name(ra, sa), role_material_name(rb, sb)
        assert a != b, (ra, sa, rb, sb, a)
        # equal ignoring case only for the same sidedness of roles that differ only in case
        assert (a.casefold() == b.casefold()) == (ra.casefold() == rb.casefold() and sa == sb), (ra, sa, rb, sb)
