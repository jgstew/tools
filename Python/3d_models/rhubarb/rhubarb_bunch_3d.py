# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "shapely>=2", "manifold3d>=3.5", "trimesh"]
# ///
"""Generate a two-part, two-color 3D printable bunch of rhubarb.

    uv run rhubarb_bunch_3d.py [output_dir]   (default: ./out)

A layered relief: a big leaf with a curled-over edge,
smaller leaves behind it, and crossed stalks. A hole through the top of the
big leaf lets it hang as an ornament.

Writes two STLs (units: mm), each flat on the bed and support-free:
  rhubarb_bunch_red.stl    - stalks and main veins, in one piece
  rhubarb_bunch_green.stl  - leaves, with a pocket the red part glues into

Reuses the geometry helpers of rhubarb_3d.py (same folder).
"""

import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon

import rhubarb_3d as rhubarb

# ---- Things you may want to tweak (mm) ----
PX_PER_MM = 15.0  # drawing pixels per mm; lower makes the whole model bigger
CLEARANCE = 0.2  # gap per side between the red part and its pocket
FLOOR = 1.2  # green thickness left behind the red part
HOLE = 3.0  # diameter of the hanging hole
HOLE_AT = (708, 268)  # position of the hole, in drawing pixels
GRID = 0.2  # surface resolution

# Shapes are drawn in pixels: x to the right, y down.
ORIGIN = (780, 1000)

BIG_LEAF = [
    (628, 138),
    (662, 178),
    (700, 206),
    (755, 208),
    (798, 250),
    (772, 296),
    (764, 350),
    (776, 395),
    (800, 372),
    (835, 335),
    (880, 315),
    (930, 340),
    (960, 385),
    (990, 400),
    (1000, 460),
    (1030, 500),
    (1040, 555),
    (1068, 620),
    (1080, 700),
    (1088, 760),
    (1098, 805),
    (1085, 880),
    (1050, 930),
    (1010, 990),
    (985, 1035),
    (970, 1090),
    (920, 1130),
    (860, 1115),
    (828, 1070),
    (785, 1045),
    (745, 1008),
    (700, 1004),
    (655, 1040),
    (600, 1056),
    (540, 1085),
    (480, 1090),
    (430, 1060),
    (404, 1010),
    (395, 965),
    (345, 945),
    (312, 890),
    (326, 830),
    (310, 760),
    (318, 680),
    (350, 635),
    (343, 590),
    (365, 545),
    (400, 497),
    (480, 492),
    (462, 450),
    (450, 400),
    (475, 340),
    (520, 312),
    (508, 280),
    (525, 235),
    (580, 190),
]
# The part of the big leaf inside its curled-over edge.
BIG_FACE = [
    (752, 300),
    (700, 322),
    (645, 360),
    (590, 400),
    (545, 450),
    (526, 500),
    (548, 545),
    (500, 562),
    (452, 620),
    (435, 680),
    (452, 712),
    (425, 760),
    (434, 850),
    (455, 905),
    (510, 935),
    (570, 948),
    (615, 968),
    (670, 962),
    (720, 955),
    (780, 985),
    (840, 1000),
    (920, 985),
    (985, 935),
    (1018, 885),
    (1008, 820),
    (975, 790),
    (985, 735),
    (1018, 690),
    (1000, 610),
    (970, 560),
    (945, 500),
    (920, 440),
    (880, 408),
    (845, 385),
    (800, 392),
    (776, 410),
]
LEFT_LEAF = [
    (122, 518),
    (165, 570),
    (235, 576),
    (290, 605),
    (330, 660),
    (420, 760),
    (400, 900),
    (330, 915),
    (240, 895),
    (190, 875),
    (142, 830),
    (132, 770),
    (163, 738),
    (125, 690),
    (103, 610),
]
LOW_LEAF = [
    (232, 940),
    (300, 905),
    (420, 940),
    (600, 1000),
    (775, 1000),
    (780, 1200),
    (735, 1185),
    (660, 1150),
    (590, 1150),
    (584, 1200),
    (540, 1231),
    (500, 1208),
    (494, 1250),
    (462, 1254),
    (400, 1222),
    (350, 1185),
    (325, 1130),
    (272, 1090),
    (250, 1035),
    (266, 995),
]
RIGHT_LEAF = [
    (1040, 860),
    (1095, 845),
    (1120, 828),
    (1155, 800),
    (1190, 825),
    (1206, 870),
    (1208, 950),
    (1197, 1030),
    (1224, 1050),
    (1228, 1100),
    (1216, 1160),
    (1200, 1214),
    (1168, 1200),
    (1146, 1160),
    (1130, 1195),
    (1105, 1214),
    (1078, 1200),
    (1058, 1165),
    (1010, 1172),
    (984, 1125),
    (955, 1166),
    (925, 1165),
    (912, 1120),
    (940, 1000),
    (980, 900),
]

# Red strokes: points, then widths (px) and heights (mm) spread along them.
VEINS = [
    (
        [(790, 850), (742, 740), (680, 620), (650, 500), (612, 435)],
        [38, 30, 14],
        [3.0, 2.6],
    ),
    (
        [(790, 900), (720, 800), (640, 715), (550, 625), (498, 600)],
        [38, 30, 14],
        [3.0, 2.6],
    ),
    ([(790, 945), (700, 862), (590, 800), (478, 766)], [38, 30, 14], [3.0, 2.6]),
    ([(790, 990), (700, 920), (610, 878), (485, 860)], [38, 30, 14], [3.0, 2.6]),
    (
        [(796, 860), (838, 740), (866, 630), (905, 540), (902, 470)],
        [38, 30, 14],
        [3.0, 2.6],
    ),
    ([(796, 910), (862, 800), (920, 725), (980, 688)], [38, 30, 14], [3.0, 2.6]),
    ([(796, 965), (870, 900), (930, 865), (980, 848)], [38, 30, 14], [3.0, 2.6]),
]
# Back to front; each one visibly crosses over those before it.
STALKS = [
    (
        [(290, 1058), (400, 1085), (520, 1108), (620, 1138), (710, 1182), (790, 1240)],
        [12, 26, 36, 46, 52, 56],
        [2.4, 3.4],
    ),
    (
        [
            (806, 1100),
            (782, 1210),
            (788, 1330),
            (820, 1450),
            (882, 1590),
            (950, 1710),
            (984, 1800),
            (974, 1866),
        ],
        [40, 52, 58, 60, 56, 60, 44, 8],
        [3.9],
    ),
    (
        [
            (806, 1090),
            (838, 1200),
            (888, 1310),
            (922, 1410),
            (938, 1520),
            (950, 1610),
            (980, 1690),
        ],
        [40, 52, 62, 66, 60, 42, 8],
        [4.4],
    ),
    # The front stalk carries on as the midrib of the big leaf.
    (
        [
            (866, 1816),
            (892, 1740),
            (910, 1640),
            (893, 1540),
            (850, 1400),
            (806, 1260),
            (788, 1140),
            (790, 1000),
            (794, 820),
            (796, 660),
            (791, 520),
            (786, 430),
        ],
        [54, 54, 54, 54, 54, 54, 56, 56, 46, 36, 28, 16],
        [5.2, 5.2, 5.2, 5.2, 4.0, 3.4, 2.8],
    ),
]

# Thin veins, engraved into the green.
FACE_LINES = [
    [(712, 670), (748, 560), (742, 460), (690, 385)],
    [(650, 500), (668, 450), (655, 415)],
    [(640, 715), (560, 690), (480, 672)],
    [(590, 800), (530, 822), (470, 818)],
    [(610, 880), (570, 905), (510, 905)],
    [(838, 740), (832, 620), (850, 500), (868, 430)],
    [(885, 585), (935, 575), (955, 600)],
    [(862, 800), (920, 790), (955, 765)],
    [(850, 955), (910, 940), (960, 905)],
]
SIDE_LINES = [
    [(128, 535), (180, 640), (240, 745), (330, 835)],
    [(212, 695), (185, 690), (135, 640)],
    [(240, 745), (252, 670), (240, 600)],
    [(275, 785), (215, 790), (160, 775)],
    [(960, 1050), (1050, 1035), (1130, 1070), (1205, 1130)],
    [(1000, 1040), (1080, 990), (1135, 920), (1165, 830)],
    [(1090, 975), (1140, 980), (1190, 960)],
    [(1080, 1045), (1105, 1110), (1105, 1190)],
    [(400, 1085), (350, 1030), (280, 960)],
    [(400, 1085), (370, 1125), (350, 1150)],
    [(500, 1105), (450, 1160), (450, 1225)],
]


def mm(points):
    p = np.asarray(points, float)
    return np.column_stack([p[:, 0] - ORIGIN[0], ORIGIN[1] - p[:, 1]]) / PX_PER_MM


def blob(points):
    """Smooth closed outline through drawn points."""
    p = mm(points)
    curve = rhubarb.smooth(np.vstack([p[-2:], p, p[:3]]), 10)[20:-20]
    return Polygon(curve).buffer(0)


def curves(lines):
    return shapely.union_all([LineString(rhubarb.smooth(mm(q), 12)) for q in lines])


class Grid:
    """Sample points for the height fields, and the solids made from them."""

    def __init__(self, bounds):
        x0, y0, x1, y1 = bounds
        self.x, self.y = np.meshgrid(
            np.arange(x0 - 1, x1 + 1, GRID), np.arange(y0 - 1, y1 + 1, GRID)
        )
        self.pts = shapely.points(self.x, self.y)

    def dist(self, geometry):
        return shapely.distance(geometry, self.pts)

    def solid(self, top, shape):
        """Cut a height field to a 2D shape."""
        ny, nx = top.shape
        n = nx * ny
        v = np.column_stack(
            [
                np.tile(self.x.ravel(), 2),
                np.tile(self.y.ravel(), 2),
                np.concatenate([top.ravel(), np.full(n, -1.0)]),
            ]
        )
        i = np.arange(n).reshape(ny, nx)
        a, b, c, d = (
            q.ravel() for q in (i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1])
        )
        rim = np.concatenate([i[0], i[1:, -1], i[-1, -2::-1], i[-2:0:-1, 0]])
        nxt = np.roll(rim, -1)
        faces = [
            (a, b, c),
            (a, c, d),
            (a + n, c + n, b + n),
            (a + n, d + n, c + n),
            (rim, rim + n, nxt + n),
            (rim, nxt + n, nxt),
        ]
        field = rhubarb.to_manifold(v, np.vstack([np.column_stack(f) for f in faces]))
        return field ^ rhubarb.extrude(shape, 0, 20)


def bulge(d, radius):
    """0 at d=0, rising like a quarter circle to 1 at d=radius."""
    return np.sqrt(1 - (1 - np.clip(d / radius, 0, 1)) ** 2)


def groove(d, width):
    return np.exp(-((d / width) ** 2))


def stroke(grid, points, widths, heights, ridge):
    """Return the outline of a tapered stroke and its domed height field."""
    c = rhubarb.smooth(mm(points), 16)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))])

    def along(values):
        """Spread values evenly along the stroke."""
        return np.interp(s, np.linspace(0, s[-1], len(values)), values)

    half = along(widths) / PX_PER_MM / 2
    t = np.gradient(c, axis=0)
    t /= np.linalg.norm(t, axis=1)[:, None]
    side = np.column_stack([-t[:, 1], t[:, 0]]) * half[:, None]
    shape = Polygon(np.vstack([c + side, (c - side)[::-1]])).buffer(0)
    line = LineString(c)
    at = shapely.line_locate_point(line, grid.pts)
    u = grid.dist(line) / np.interp(at, s, half)
    wall = 1.7
    top = wall + (np.interp(at, s, along(heights)) - wall) * np.sqrt(
        np.clip(1 - u**2, 0, 1)
    )
    return shape, top + ridge * np.cos(3 * np.pi * u) * np.clip(1.2 - u, 0, 1)


def make_red():
    """Return the red solid and its outline."""
    paths = [*VEINS, *STALKS]
    grid = Grid(LineString(np.vstack([mm(p[0]) for p in paths])).buffer(4).bounds)
    top, shapes = np.zeros(grid.x.shape), []
    for points, widths, heights in STALKS:
        shape, h = stroke(grid, points, widths, heights, 0.22)
        d = grid.dist(shape)
        # Sink what is behind along the edge of the stalk that crosses it.
        top = np.where(d == 0, h, top - 0.9 * groove(d, 0.7) * (top > 0))
        shapes.append(shape)
    for points, widths, heights in VEINS:
        shape, h = stroke(grid, points, widths, heights, 0)
        top = np.where(grid.dist(shape) == 0, np.maximum(top, h), top)
        shapes.append(shape)
    # Rounding inner corners also makes the pocket printable.
    outline = shapely.union_all(shapes).buffer(0.4).buffer(-0.4)
    top = np.maximum(top, 1.7)
    return grid.solid(top, outline), outline


def make_green(red_outline):
    big, face = blob(BIG_LEAF), blob(BIG_FACE)
    face = face.intersection(big.buffer(-0.8))
    sides = [blob(p) for p in (LEFT_LEAF, LOW_LEAF, RIGHT_LEAF)]
    outline = shapely.union_all([big, *sides]).buffer(0.4).buffer(-0.8).buffer(0.4)
    grid = Grid(outline.bounds)
    x, y = grid.x, grid.y
    red, ink = grid.dist(red_outline), grid.dist(curves(FACE_LINES))
    crinkle = np.sin(1.3 * x + 1.4 * np.sin(0.7 * y)) * np.sin(
        1.2 * y + 1.2 * np.sin(0.8 * x)
    )

    # Leaves behind: low, puffed up between their veins.
    side_ink = grid.dist(curves(SIDE_LINES))
    near = np.minimum(red, side_ink)
    side = 2.1 + 1.0 * bulge(near, 3) + 0.12 * crinkle - 0.4 * groove(side_ink, 0.45)
    side = 1.5 + (side - 1.5) * bulge(grid.dist(outline.exterior), 1.4)
    side -= 0.7 * groove(grid.dist(big), 0.8)

    # Big leaf: puffed panels between the veins...
    near = np.minimum(red, ink)
    panel = 2.9 + 1.2 * bulge(near, 3.2) + 0.12 * crinkle - 0.45 * groove(ink, 0.4)
    panel -= 0.9 * groove(grid.dist(face.exterior), 0.7)
    # ...inside a rolled-over edge with ruffles running across it.
    along = shapely.line_locate_point(big.exterior, grid.pts)
    roll = np.minimum(grid.dist(big.exterior), grid.dist(face))
    edge = (
        2.7
        + 2.3 * bulge(roll, 2.2)
        + 0.35 * np.sin(2 * np.pi * along / 5.5) * bulge(roll, 2.2)
    )

    top = np.where(
        grid.dist(face) == 0, panel, np.where(grid.dist(big) == 0, edge, side)
    )
    top = np.maximum(top, FLOOR + 0.3)

    # Opening the shape by 0.45 mm drops slivers too thin to print.
    upper = outline.difference(red_outline.buffer(CLEARANCE)).buffer(-0.45).buffer(0.45)
    hole = Point(mm([HOLE_AT])[0]).buffer(HOLE / 2)
    rim = min(hole.distance(big.exterior), hole.distance(red_outline))
    if not big.contains(hole) or rim < 1.8:
        raise ValueError(
            f"only {rim:.2f} mm left around the hanging hole; move HOLE_AT"
        )
    body = rhubarb.extrude(outline, 0, FLOOR) + rhubarb.extrude(upper, 0, 20)
    return (grid.solid(top, outline) ^ body) - rhubarb.extrude(hole, -1, 20)


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "out"
    out.mkdir(parents=True, exist_ok=True)
    red, red_outline = make_red()
    green = make_green(red_outline)
    overlap = (red.translate((0, 0, FLOOR + 0.01)) ^ green).volume()
    if overlap > 0.01:
        raise ValueError(f"parts collide when assembled ({overlap:.2f} mm3)")
    for name, solid in (("red", red), ("green", green)):
        if len(solid.decompose()) != 1:
            raise ValueError(f"the {name} part is in {len(solid.decompose())} pieces")
        rhubarb.save(solid, out / f"rhubarb_bunch_{name}.stl")


if __name__ == "__main__":
    main()
