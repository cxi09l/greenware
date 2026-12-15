"""The see-through box of M1-55 (tests/test_see_through.py): a red core inside a glass shell, a blue tab in front.

On 10 December 2026 the sheet drew the glass solid while every engine drew it see-through, and the matrix passed:
nothing compared an engine's picture with the sheet. M2-08's engine test plants that fault again in the sheet's
drawing, for the test only, and the deeper matrix must fail."""
from greenware import Asset, box


def build(p):
    a = Asset("panes")
    a.material("red", base_color=(0.85, 0.05, 0.05, 1.0), roughness=0.8)
    a.material("blue", base_color=(0.05, 0.05, 0.85, 1.0), roughness=0.8)
    a.material("glass", base_color=(0.8, 0.9, 1.0, 0.25), roughness=0.6, alpha_mode="BLEND")
    a.part(box(0.2, 0.2, 0.2, at=(0, 0, 0.3)), group="core", material="red")
    a.part(box(0.6, 0.6, 0.6, at=(0, 0, 0.3)), group="shell", material="glass")
    a.part(box(0.1, 0.02, 0.1, at=(0.2, -0.4, 0.5)), group="front", material="blue")
    return a
