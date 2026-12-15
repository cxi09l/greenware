"""Shared survey and stone shop for Gallery of Tides. All lengths are in metres."""

CENTERS = (-17.5, -10.5, -3.5, 3.5, 10.5, 17.5)
AXES = (-21, -14, -7, 0, 7, 14, 21)
SPRING = 14.0
VAULT_RADIUS = 9.0
RAISED = 1.4
PICTURES = tuple(
    (f"painting{i * 3 + j + 1}", side, y, 4.7)
    for i, side in enumerate((-1, 1))
    for j, y in enumerate(CENTERS[1:4])
)
# Asset name, placement key, underside centre, turn in degrees about Z.
EXHIBITS = (
    ("armillary", "solar_clock", (0, 12, 3.60), 0),
    ("griffin", "west_griffin", (-6, 8.5, 3.05), 8),
    ("griffin", "east_griffin", (6, 8.5, 3.05), -8),
    ("lion", "west_lion", (-6, -6.25, 1.50), 6),
    ("lion", "east_lion", (6, -6.25, 1.50), -6),
)

# sRGB, roughness, metallic. Use these as a starting point for the sculpted pieces.
SWATCH = {
    "gilt": ("#E9B459", .265, .94),
    "gold": ("#FFD786", .215, .98),
    "bronze": ("#996138", .34, .85),
    "bronze_dark": ("#5C4335", .43, .74),
    "patina": ("#46766D", .47, .51),
    "carrara": ("#F2E7D5", .34, .02),
    "limestone": ("#D3BFA3", .64, .0),
    "basalt": ("#485558", .77, .04),
    "verde": ("#1B3937", .27, .03),
    "lapis": ("#172C49", .28, .06),
    "ink": ("#1B2327", .31, .04),
}


def paint(asset, *names):
    """Register untextured sculpture materials by role, without claiming unused slots."""
    for name in names:
        colour, roughness, metallic = SWATCH[name]
        asset.material(name, base_color=colour, roughness=roughness, metallic=metallic)
