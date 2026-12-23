# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "shapely>=2", "manifold3d>=3.5", "trimesh"]
# ///
"""Generate a two-part 3D printable bunch of rhubarb, with a choice of leaf colors.

    uv run rhubarb_bunch_3d.py [output_dir]               3-color leaves
    uv run rhubarb_bunch_3d.py --one-color [output_dir]   plain green leaves

The default output_dir is ./out.

A layered relief. Two big leaves in the middle are seen from behind, curving
away from the thin gap between them; the fronts of the same leaves show as a
ruffled border around their backs. Smaller leaves sit behind them, above a
bundle of crossed stalks. A hole near the top lets it hang as an ornament.

Backs of leaves have raised veins and fronts have sunken ones, as on real ones.

Writes two files (units: mm), each part flat on the bed and support-free:
  rhubarb_bunch_red.stl           - stalks and main veins, in one piece
  rhubarb_bunch_green_3color.3mf  - leaves, with a pocket the red part glues
                                    into; dark green, light green and red are
                                    filaments 1, 2 and 3
or, with --one-color, this instead of the 3mf:
  rhubarb_bunch_green.stl         - leaves in one color, with the same pocket

In the 3-color leaves the fronts are dark, the backs light and the thin veins
red. The colors are stacked by height, so a multi-filament printer swaps only
twice.

Reuses the geometry helpers of rhubarb_3d.py (same folder).
"""

import argparse
import zipfile
from pathlib import Path

import numpy as np
import shapely
import trimesh
from manifold3d import Manifold
from shapely.geometry import LineString, Point, Polygon

import rhubarb_3d as rhubarb

# ---- Things you may want to tweak (mm) ----
PX_PER_MM = 15.0  # drawing pixels per mm; lower makes the whole model bigger
CLEARANCE = 0.2  # gap per side between the red part and its pocket
FLOOR = 1.2  # green thickness left behind the red part
HOLE = 3.0  # diameter of the hanging hole
HOLE_AT = (708, 268)  # position of the hole, in drawing pixels
GRID = 0.2  # surface resolution

# The 3-color leaves; heights are whole 0.2 mm layers.
DARK_TOP = 3.0  # dark green up to here, light green above
LIGHT_TOP = 4.2  # light green up to here, red veins above
RED_TOP = 4.6
DARK_EDGE = 0.3  # width of the dark line around the light green
THIN_VEIN = 0.64  # slicers may drop lines thinner than about 0.6
COLORS = {"dark": "#1F5A2A", "light": "#7DBB4A", "red": "#C8203C"}

# Shapes are drawn in pixels: x to the right, y down.
ORIGIN = (780, 1000)

# The two middle leaves, drawn as one outline that GAP then splits.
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
# The backs of the two middle leaves; the rest of BIG_LEAF is their fronts.
BIG_BACK = [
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
# The open gap between the two middle leaves.
GAP = [
    (788, 330),
    (797, 400),
    (808, 480),
    (812, 570),
    (811, 660),
    (805, 740),
    (799, 805),
    (793, 832),
    (787, 805),
    (780, 740),
    (776, 660),
    (776, 570),
    (771, 480),
    (767, 400),
    (772, 340),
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
        [
            (791, 985),
            (784, 900),
            (760, 825),
            (724, 735),
            (674, 620),
            (648, 500),
            (612, 435),
        ],
        [38, 30, 14],
        [3.6, 2.9],
    ),
    (
        [(789, 1000), (772, 905), (712, 812), (640, 715), (550, 625), (498, 600)],
        [38, 30, 14],
        [3.6, 2.9],
    ),
    (
        [(788, 1015), (762, 925), (695, 860), (590, 800), (478, 766)],
        [38, 30, 14],
        [3.6, 2.9],
    ),
    (
        [(788, 1040), (760, 968), (696, 918), (610, 878), (485, 860)],
        [38, 30, 14],
        [3.6, 2.9],
    ),
    (
        [
            (793, 985),
            (802, 900),
            (826, 825),
            (852, 735),
            (874, 630),
            (908, 540),
            (902, 470),
        ],
        [38, 30, 14],
        [3.6, 2.9],
    ),
    (
        [(795, 1000), (814, 908), (870, 812), (920, 725), (980, 688)],
        [38, 30, 14],
        [3.6, 2.9],
    ),
    (
        [(796, 1020), (822, 940), (876, 896), (930, 865), (980, 848)],
        [38, 30, 14],
        [3.6, 2.9],
    ),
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
            (794, 1040),
            (784, 1130),
            (782, 1210),
            (788, 1330),
            (820, 1450),
            (882, 1590),
            (950, 1710),
            (984, 1800),
            (974, 1866),
        ],
        [12, 36, 52, 58, 60, 56, 60, 44, 8],
        [3.0, 3.9, 3.9, 3.9, 3.9],
    ),
    (
        [
            (792, 1000),
            (799, 1090),
            (828, 1195),
            (888, 1310),
            (922, 1410),
            (938, 1520),
            (950, 1610),
            (980, 1690),
        ],
        [12, 30, 50, 62, 66, 60, 42, 8],
        [2.8, 3.8, 4.4, 4.4, 4.4],
    ),
    # The front stalk thins out as the veins of both middle leaves branch off.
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
            (792, 868),
        ],
        [54, 54, 54, 54, 54, 54, 54, 50, 12],
        [5.2, 5.2, 5.2, 5.2, 5.2, 5.0, 4.4, 2.2],
    ),
]

# Thin veins: raised on the backs of leaves, engraved on their fronts.
BACK_LINES = [
    [(712, 670), (748, 560), (742, 460), (690, 385)],
    [(650, 500), (668, 450), (655, 415)],
    [(640, 715), (560, 690), (480, 672)],
    [(590, 800), (530, 822), (470, 818)],
    [(610, 880), (570, 905), (510, 905)],
    [(852, 735), (838, 620), (846, 500), (866, 430)],
    [(885, 585), (935, 575), (955, 600)],
    [(862, 800), (920, 790), (955, 765)],
    [(850, 955), (910, 940), (960, 905)],
]
# The same for the 3-color leaves, where it shows if a thin vein stops short of
# the main vein it branches off: three of them start further down that vein.
RED_LINES = [
    [(724, 735), (746, 650), (752, 560), (742, 460), (690, 385)],
    *BACK_LINES[1:6],
    [(874, 630), (900, 592), (932, 578), (958, 596)],
    BACK_LINES[7],
    [(826, 936), (866, 948), (912, 938), (960, 905)],
]
RIGHT_LINES = [
    [(960, 1050), (1050, 1035), (1130, 1070), (1205, 1130)],
    [(1000, 1040), (1080, 990), (1135, 920), (1165, 830)],
    [(1090, 975), (1140, 980), (1190, 960)],
    [(1080, 1045), (1105, 1110), (1105, 1190)],
]
RED_RIGHT_LINES = [
    *RIGHT_LINES[:2],
    [(1100, 974), (1140, 980), (1190, 960)],
    RIGHT_LINES[3],
]
FRONT_LINES = [
    # Far left leaf.
    [(128, 535), (180, 640), (240, 745), (330, 835)],
    [(212, 695), (185, 690), (135, 640)],
    [(240, 745), (252, 670), (240, 600)],
    [(275, 785), (215, 790), (160, 775)],
    # Low left leaf.
    [(400, 1085), (350, 1030), (280, 960)],
    [(400, 1085), (370, 1125), (350, 1150)],
    [(500, 1105), (450, 1160), (450, 1225)],
    # Fronts of the two middle leaves.
    [(630, 165), (634, 240), (645, 325)],
    [(640, 290), (590, 260), (550, 262)],
    [(540, 420), (510, 400), (480, 398)],
    [(470, 590), (430, 560), (390, 565)],
    [(425, 720), (385, 700), (345, 715)],
    [(425, 840), (380, 840), (335, 870)],
    [(500, 950), (470, 985), (430, 1000)],
    [(885, 400), (900, 370), (890, 335)],
    [(960, 520), (985, 480), (985, 430)],
    [(1018, 660), (1045, 640), (1055, 610)],
    [(1020, 800), (1055, 800), (1085, 790)],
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
        # A soft maximum, so veins grow out of the stalk without a hard edge.
        blend = 0.25 * np.logaddexp(top / 0.25, h / 0.25)
        top = np.where(grid.dist(shape) == 0, blend, top)
        shapes.append(shape)
    # Rounding inner corners also makes the pocket printable.
    outline = shapely.union_all(shapes).buffer(0.4).buffer(-0.4)
    top = np.maximum(top, 1.7)
    return grid.solid(top, outline), outline


def leaf_shapes():
    """Return outlines: all leaves, middle ones, their backs, right one, gap."""
    big, gap = blob(BIG_LEAF), blob(GAP)
    back = blob(BIG_BACK).intersection(big.buffer(-0.8)).difference(gap)
    big = big.difference(gap)
    right = blob(RIGHT_LEAF)
    leaves = shapely.union_all([big, blob(LEFT_LEAF), blob(LOW_LEAF), right])
    outline = leaves.buffer(0.4).buffer(-0.8).buffer(0.4).difference(gap)
    return outline, big, back, right, gap


def crinkles(grid):
    x, y = grid.x, grid.y
    return np.sin(1.3 * x + 1.4 * np.sin(0.7 * y)) * np.sin(
        1.2 * y + 1.2 * np.sin(0.8 * x)
    )


def hanging_hole(big, red_outline):
    hole = Point(mm([HOLE_AT])[0]).buffer(HOLE / 2)
    rim = min(hole.distance(big.exterior), hole.distance(red_outline))
    if not big.contains(hole) or rim < 1.8:
        raise ValueError(
            f"only {rim:.2f} mm left around the hanging hole; move HOLE_AT"
        )
    return rhubarb.extrude(hole, -1, 20)


def make_green(red_outline):
    """Return the leaves for printing in one color."""
    outline, big, back, right, gap = leaf_shapes()
    grid = Grid(outline.bounds)
    red, to_gap = grid.dist(red_outline), grid.dist(gap)
    sunken = grid.dist(curves(FRONT_LINES))
    raised = grid.dist(curves(RIGHT_LINES))
    crinkle = crinkles(grid)

    # Leaves at the sides, lowest: left ones from the front, right one from behind.
    front = 2.1 + 0.9 * bulge(np.minimum(red, sunken), 3) - 0.4 * groove(sunken, 0.45)
    behind = 2.0 + 0.7 * bulge(raised, 3) + 0.7 * groove(raised, 0.5)
    side = np.where(grid.dist(right) == 0, behind, front) + 0.12 * crinkle
    side = 1.5 + (side - 1.5) * bulge(grid.dist(outline.exterior), 1.4)
    side -= 0.7 * groove(grid.dist(big), 0.8)

    # Fronts of the middle leaves: ruffled, rising outward from under the backs.
    along = shapely.line_locate_point(big.exterior, grid.pts)
    outward = bulge(grid.dist(back), 4)
    border = 2.4 + 1.0 * outward + 0.35 * outward * np.sin(2 * np.pi * along / 5.5)
    border -= 0.4 * groove(sunken, 0.45)
    border = 1.9 + (border - 1.9) * bulge(grid.dist(big.exterior), 1.4)

    # Backs of the middle leaves, highest: they round over at the border and
    # curve down into the gap.
    ribs = grid.dist(curves(BACK_LINES))
    panel = 3.3 + 0.9 * bulge(np.minimum(red, ribs), 3.2) + 0.12 * crinkle
    panel += 0.6 * groove(ribs, 0.5)
    panel = 3.0 + (panel - 3.0) * bulge(grid.dist(back.exterior), 1.2)
    panel -= 1.2 * (1 - bulge(to_gap, 2.0))

    top = np.where(
        grid.dist(back) == 0, panel, np.where(grid.dist(big) == 0, border, side)
    )
    top = np.maximum(top, FLOOR + 0.3)

    # Opening the shape by 0.45 mm drops slivers too thin to print.
    upper = outline.difference(red_outline.buffer(CLEARANCE)).buffer(-0.45).buffer(0.45)
    body = rhubarb.extrude(outline, 0, FLOOR) + rhubarb.extrude(upper, 0, 20)
    return (grid.solid(top, outline) ^ body) - hanging_hole(big, red_outline)


def make_green_3color(red_outline):
    """Return the leaves for printing in dark green, light green and red.

    Same drawing as make_green, but fronts of leaves stay below DARK_TOP, backs
    end between there and LIGHT_TOP, and only thin veins rise above that.
    """
    outline, big, back, right, _ = leaf_shapes()
    grid = Grid(outline.bounds)
    red = grid.dist(red_outline)
    sunken = grid.dist(curves(FRONT_LINES))
    crinkle = crinkles(grid)

    # Leaves at the sides: left ones from the front, right one from behind.
    front = 1.9 + 0.75 * bulge(np.minimum(red, sunken), 3) - 0.4 * groove(sunken, 0.45)
    front = 1.5 + (front - 1.5) * bulge(grid.dist(outline.exterior), 1.4)
    front -= 0.5 * groove(grid.dist(big), 0.8)
    behind = 3.5 + 0.45 * bulge(grid.dist(curves(RED_RIGHT_LINES)), 3)
    side = np.where(grid.dist(right) == 0, behind, front + 0.1 * crinkle)

    # Fronts of the middle leaves.
    along = shapely.line_locate_point(big.exterior, grid.pts)
    outward = bulge(grid.dist(back), 4)
    border = 2.1 + 0.6 * outward + 0.2 * outward * np.sin(2 * np.pi * along / 5.5)
    border -= 0.4 * groove(sunken, 0.45)
    border = 1.8 + (border - 1.8) * bulge(grid.dist(big.exterior), 1.4)
    border = np.minimum(border, DARK_TOP - 0.1)

    # Backs of the middle leaves.
    ribs = grid.dist(curves(RED_LINES))
    panel = 3.45 + 0.6 * bulge(np.minimum(red, ribs), 3.2) + 0.12 * crinkle
    panel = 3.4 + (panel - 3.4) * bulge(grid.dist(back.exterior), 1.0)
    panel = np.minimum(panel, LIGHT_TOP)

    top = np.where(
        grid.dist(back) == 0, panel, np.where(grid.dist(big) == 0, border, side)
    )
    top = np.maximum(top, FLOOR + 0.3)

    # Opening a shape drops slivers too thin to print.
    upper = outline.difference(red_outline.buffer(CLEARANCE)).buffer(-0.23).buffer(0.23)
    light = back.buffer(-DARK_EDGE).union(right.difference(big.buffer(DARK_EDGE)))
    light = light.intersection(outline.buffer(-DARK_EDGE)).intersection(upper)
    light = light.buffer(-0.23).buffer(0.23)
    # Leave out specks, such as the one between the veins at the tip of the gap.
    light = shapely.union_all([p for p in shapely.get_parts(light) if p.area > 5])
    veins = curves([*RED_LINES, *RED_RIGHT_LINES]).buffer(THIN_VEIN / 2)
    veins = veins.intersection(light).buffer(-0.2).buffer(0.2)

    body = rhubarb.extrude(outline, 0, FLOOR) + rhubarb.extrude(upper, 0, DARK_TOP)
    body += rhubarb.extrude(light, 0, 20)
    solid = grid.solid(top, outline) ^ body
    solid += rhubarb.extrude(veins, DARK_TOP - 0.1, RED_TOP)
    return solid - hanging_hole(big, red_outline)


def slab(solid, z0, z1):
    """The part of a solid between two heights."""
    return solid ^ Manifold.cube((400, 400, z1 - z0)).translate((-200, -200, z0))


def to_mesh(solid):
    m = solid.simplify(0.01).to_mesh()
    mesh = trimesh.Trimesh(m.vert_properties[:, :3], m.tri_verts)
    if not mesh.is_watertight:
        raise ValueError("a part is not watertight")
    return mesh


def write_bambu_3mf(parts, path):
    """Write one object whose parts are already assigned to filaments 1, 2, 3...

    Bambu Studio and OrcaSlicer read the filament of each part from
    Metadata/model_settings.config; the colors are only a hint for matching.
    """
    ids = {name: i + 2 for i, name in enumerate(parts)}
    whole = len(parts) + 2
    model = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US"'
        ' xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"'
        ' xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">',
        ' <metadata name="Application">rhubarb_bunch_3d.py</metadata>',
        " <resources>",
        '  <m:colorgroup id="1">',
        *(f'   <m:color color="{COLORS[name]}FF"/>' for name in parts),
        "  </m:colorgroup>",
    ]
    for index, (name, mesh) in enumerate(parts.items()):
        model += [
            f'  <object id="{ids[name]}" name="{name}" type="model" pid="1" pindex="{index}">',
            "   <mesh>",
            "    <vertices>",
            *(
                f'     <vertex x="{x:.8g}" y="{y:.8g}" z="{z:.8g}"/>'
                for x, y, z in mesh.vertices
            ),
            "    </vertices>",
            "    <triangles>",
            *(f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in mesh.faces),
            "    </triangles>",
            "   </mesh>",
            "  </object>",
        ]
    model += [
        f'  <object id="{whole}" name="{path.stem}" type="model">',
        "   <components>",
        *(f'    <component objectid="{ids[name]}"/>' for name in parts),
        "   </components>",
        "  </object>",
        " </resources>",
        f' <build><item objectid="{whole}"/></build>',
        "</model>",
    ]
    config = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<config>",
        f' <object id="{whole}">',
        f'  <metadata key="name" value="{path.stem}"/>',
        '  <metadata key="extruder" value="1"/>',
    ]
    for filament, name in enumerate(parts, start=1):
        config += [
            f'  <part id="{ids[name]}" subtype="normal_part">',
            f'   <metadata key="name" value="{name}"/>',
            f'   <metadata key="extruder" value="{filament}"/>',
            "  </part>",
        ]
    config += [" </object>", "</config>"]
    types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels"'
        ' ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="model"'
        ' ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>\n'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0"'
        ' Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>\n'
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", "\n".join(model) + "\n")
        z.writestr("Metadata/model_settings.config", "\n".join(config) + "\n")


def main():
    parser = argparse.ArgumentParser(
        description="Generate a 3D printable rhubarb bunch."
    )
    parser.add_argument(
        "output_dir", nargs="?", type=Path, default=Path(__file__).parent / "out"
    )
    parser.add_argument(
        "--one-color",
        action="store_true",
        help="write plain green leaves instead of the 3-color ones",
    )
    args = parser.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)

    red, red_outline = make_red()
    green = (make_green if args.one_color else make_green_3color)(red_outline)
    overlap = (red.translate((0, 0, FLOOR + 0.01)) ^ green).volume()
    if overlap > 0.01:
        raise ValueError(f"parts collide when assembled ({overlap:.2f} mm3)")
    for name, solid in (("red", red), ("green", green)):
        if len(solid.decompose()) != 1:
            raise ValueError(f"the {name} part is in {len(solid.decompose())} pieces")

    rhubarb.save(red, out / "rhubarb_bunch_red.stl")
    if args.one_color:
        rhubarb.save(green, out / "rhubarb_bunch_green.stl")
        return
    layers = {
        "dark": to_mesh(slab(green, 0, DARK_TOP)),
        "light": to_mesh(slab(green, DARK_TOP, LIGHT_TOP)),
        "red": to_mesh(slab(green, LIGHT_TOP, 30)),
    }
    path = out / "rhubarb_bunch_green_3color.3mf"
    write_bambu_3mf(layers, path)
    volumes = ", ".join(f"{n} {m.volume / 1000:.2f}" for n, m in layers.items())
    print(f"{path}  {volumes} cm3")


if __name__ == "__main__":
    main()
