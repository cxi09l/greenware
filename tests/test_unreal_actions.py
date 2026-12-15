"""Asset registry order must not choose a player action for the matrix diagnostic."""
from pathlib import Path
import runpy

import pytest

actions = runpy.run_path(str(Path(__file__).parents[1] /
                              "importers/greenware-unreal/greenware_unreal/actions.py"))
resolve = actions["resolve"]


def test_unreal_matches_authored_take_and_diagnostic_without_suffix_guessing():
    actions = {"panelContest": 4, "panelLift": 2, "paneltest": 3, "panelLift_L": 1}
    assert resolve(["test", "Lift_L", "Lift", "Contest"], actions) == {
        "test": 3, "Lift_L": 1, "Lift": 2, "Contest": 4}
    assert resolve(["test"], {"Legacy": 9}) == {"test": 9}


@pytest.mark.parametrize("actions", [{"xtest": 1}, {"xtest": 1, "yLift": 2},
                                     {"xtest": 1, "xLift": 2, "xLift2": 3}])
def test_unreal_refuses_incomplete_or_ambiguous_sets(actions):
    with pytest.raises(ValueError, match="animation set"):
        resolve(["test", "Lift"], actions)


def test_validate_loaded_actions_and_revision_membership():
    class Sequence:
        def __init__(self, path, skeleton="body"):
            self.path = path
            self.skeleton = skeleton

        def get_name(self):
            return self.path.split("/")[-1]

        def get_path_name(self):
            return self.path

        def get_editor_property(self, key):
            assert key == "skeleton"
            return self.skeleton

    class Library:
        catalog = {}

        @classmethod
        def load_asset(cls, path):
            return cls.catalog.get(path)

    def verify(mapping, local=None):
        tag = {"clip": "/a/bodytest", "actions": mapping}
        return actions["load_sequences"](tag, ["test", "Contest"], "body", Library, Sequence, local)

    links = {"test": "/a/bodytest", "Contest": "/a/bodyContest"}
    Library.catalog = {path: Sequence(path) for path in links.values()}
    assert verify(links)["Contest"].get_name() == "bodyContest"
    for wrong in ({"test": "/a/bodytest"}, dict.fromkeys(links, "/a/bodytest"),
                  dict(zip(links, reversed(links.values())))):
        with pytest.raises(ValueError):
            verify(wrong)
    with pytest.raises(ValueError):
        verify(links, {"/a/bodytest"})
    for substitute in (None, Sequence("/b/bodyContest"), Sequence("/a/bodyContest", "other")):
        Library.catalog[links["Contest"]] = substitute
        with pytest.raises(ValueError):
            verify(links)
