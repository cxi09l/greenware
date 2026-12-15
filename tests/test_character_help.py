"""A porter with many rigid details should be able to plan the rig before a build."""
import pytest

from greenware import Asset
from greenware.guide.catalog import entries_by_id
from greenware.record.limits import LIMITS, author_limits


def test_character_call_limits_are_visible_in_plain_words_and_in_detail():
    entries = entries_by_id()
    words = author_limits()
    for operation in ("skin", "inside"):
        assert f"{LIMITS[operation]} calls" in words[operation]
        assert "list of groups" in words[operation]
        assert str(LIMITS[operation]) in entries["api:" + operation]["limits"]
    assert "['boot_L', 'sole_L']" in entries["api:skin"]["example"]


def test_grouping_two_rigid_pieces_uses_one_call():
    asset = Asset("porter")
    foot_l = asset.bone("foot_l")
    for i in range(LIMITS["skin"] - 1):
        asset.skin("detail_" + str(i), rigid=foot_l)
    asset.skin(["boot_L", "sole_L"], rigid=foot_l)
    with pytest.raises(ValueError, match="name several groups"):
        asset.skin("buckle_L", rigid=foot_l)
