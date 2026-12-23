# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "shapely>=2", "manifold3d>=3.5", "trimesh"]
# ///
"""Generate a one-piece, multi-color 3D printable peeled banana ornament.

    uv run banana_3d.py [output_dir]   (default: ./out)

The colors are stacked by height, so every layer is a single color and the
whole print needs only one filament swap per extra color:

    bottom  cream   the fruit, and the back of the ornament
    middle  brown   a thin layer that shows as the outlines and marks
    top     yellow  the peel

Lines on the peel are cut down to the brown layer. Lines on the fruit stand up
into it. Without brown, those lines simply come out cream.

Writes (units: mm), flat on the bed and support-free:
  banana_3color.3mf  - filaments 1 cream, 2 brown, 3 yellow (two swaps)
  banana_2color.3mf  - filaments 1 cream, 2 yellow (one swap)
  banana.stl         - the whole shape, for adding color changes by hand
"""

import sys
import zipfile
from pathlib import Path

import numpy as np
import shapely
import trimesh
from manifold3d import CrossSection, Manifold, Mesh
from shapely.geometry import LineString, Point, Polygon

# ---- Things you may want to tweak (mm) ----
PX_PER_MM = 13.5  # drawing pixels per mm; lower makes the whole model bigger
HOLE = 3.0  # diameter of the hanging hole
HOLE_AT = (425, 528)  # position of the hole, in drawing pixels
LINE = 0.86  # width of the outlines; two passes of a 0.4 mm nozzle
TICK = 0.6  # width of the ticks on the fruit; thinner ones get lost in slicing
GRID = 0.15  # surface resolution
# Heights where the color changes. Keep them multiples of the layer height.
CREAM_TOP = 2.4
BROWN_TOP = 2.8

COLORS = {"cream": "#F5E9C8", "brown": "#4A2F1B", "yellow": "#F7CE2B"}

# Shapes are drawn in pixels: x to the right, y down.
ORIGIN = (680, 1085)

# The fruit is a clean curve (Bezier control points, base to tip) with a width.
FRUIT_CURVE = [(594, 1065), (572, 740), (455, 540), (222, 470)]
FRUIT_WIDTH = (272, 236)  # at the base and near the tip
BODY = [
    (578, 1036),
    (600, 975),
    (632, 922),
    (690, 888),
    (738, 896),
    (754, 945),
    (745, 1100),
    (728, 1240),
    (706, 1335),
    (680, 1460),
    (640, 1580),
    (585, 1680),
    (543, 1746),
    (505, 1752),
    (466, 1744),
    (434, 1680),
    (400, 1600),
    (383, 1500),
    (378, 1350),
    (386, 1200),
    (404, 1090),
    (438, 1000),
    (480, 955),
    (525, 965),
    (556, 1000),
]
BACK_FLAP = [
    (440, 942),
    (395, 931),
    (340, 935),
    (290, 965),
    (250, 1020),
    (225, 1090),
    (215, 1180),
    (224, 1260),
    (240, 1312),
    (262, 1340),
    (285, 1290),
    (310, 1130),
    (370, 1030),
    (430, 980),
]
LEFT_FLAP = [
    (580, 1046),
    (566, 990),
    (525, 946),
    (472, 932),
    (428, 948),
    (380, 984),
    (330, 1030),
    (290, 1092),
    (267, 1180),
    (257, 1290),
    (262, 1372),
    (275, 1432),
    (292, 1460),
    (305, 1430),
    (312, 1350),
    (332, 1250),
    (362, 1170),
    (404, 1092),
    (436, 1030),
    (470, 986),
    (510, 972),
    (546, 990),
]
RIGHT_FLAP = [
    (588, 1012),
    (598, 944),
    (632, 892),
    (686, 858),
    (735, 850),
    (762, 830),
    (800, 813),
    (845, 814),
    (902, 835),
    (960, 875),
    (1020, 940),
    (1066, 1020),
    (1102, 1100),
    (1130, 1180),
    (1142, 1250),
    (1132, 1292),
    (1094, 1328),
    (1066, 1308),
    (1030, 1250),
    (980, 1170),
    (930, 1090),
    (880, 1022),
    (820, 962),
    (760, 926),
    (705, 914),
    (655, 928),
    (622, 958),
]

# The lit middle of the peel; its sides sit a step lower.
BODY_MIDDLE = [
    (578, 1030),
    (604, 950),
    (692, 872),
    (701, 985),
    (690, 1100),
    (665, 1270),
    (630, 1430),
    (590, 1590),
    (545, 1745),
    (468, 1742),
    (446, 1600),
    (441, 1450),
    (452, 1250),
    (466, 1100),
    (482, 985),
    (540, 990),
]
# Short ticks on the edge of the fruit: position along it (0 base, 1 tip), side,
# and length in mm.
FRUIT_TICKS = [
    (0.38, 1, 0.9),
    (0.57, 1, 1.3),
    (0.47, -1, 1.2),
    (0.66, -1, 0.8),
]
PEEL_MARKS = [
    # Creases along the flaps.
    [(405, 962), (330, 1005), (272, 1085), (246, 1190), (247, 1260)],
    [(778, 852), (880, 895), (985, 1005), (1058, 1130), (1098, 1245)],
]
FRECKLES = [
    (560, 1120),
    (610, 1085),
    (520, 1190),
    (585, 1215),
    (640, 1160),
    (505, 1300),
    (560, 1330),
    (615, 1310),
    (490, 1420),
    (545, 1450),
    (590, 1420),
    (500, 1540),
    (550, 1570),
    (505, 1650),
]


def mm(points):
    p = np.asarray(points, float)
    return np.column_stack([p[:, 0] - ORIGIN[0], ORIGIN[1] - p[:, 1]]) / PX_PER_MM


def smooth(p, n=12):
    """Catmull-Rom curve through the points."""
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    out = [
        0.5
        * (
            2 * b
            + (c - a) * t
            + (2 * a - 5 * b + 4 * c - d) * t**2
            + (3 * b - a - 3 * c + d) * t**3
        )
        for a, b, c, d in zip(p, p[1:], p[2:], p[3:])
    ]
    return np.vstack(out + [p[-2][None]])


def blob(points):
    """Smooth closed outline through drawn points."""
    p = mm(points)
    return Polygon(smooth(np.vstack([p[-2:], p, p[:3]]))[24:-24]).buffer(0)


def fruit_section(t, scale=1.0):
    """Points on both edges of the fruit at positions t along it."""
    t = np.asarray(t, float)[:, None]
    a, b, c, d = mm(FRUIT_CURVE)
    center = (
        (1 - t) ** 3 * a + 3 * t * (1 - t) ** 2 * b + 3 * t**2 * (1 - t) * c + t**3 * d
    )
    along = (1 - t) ** 2 * (b - a) + 2 * t * (1 - t) * (c - b) + t**2 * (d - c)
    along /= np.linalg.norm(along, axis=1)[:, None]
    side = np.column_stack([-along[:, 1], along[:, 0]])
    wide, narrow = FRUIT_WIDTH
    half = (wide + (narrow - wide) * t) / 2 / PX_PER_MM
    # Rounded tip: the width closes along an ellipse.
    tip = np.clip((t - 0.65) / 0.35, 0, 1)
    half = scale * half * np.sqrt(1 - tip**2.6)
    return center + side * half, center - side * half, side


def fruit_outline(scale=1.0):
    t = np.sin(np.linspace(0, np.pi / 2, 160))  # finer steps at the tip
    left, right, _ = fruit_section(t, scale)
    return Polygon(np.vstack([left, right[::-1]])).buffer(0)


def fruit_ticks():
    ticks = []
    for t, sign, length in FRUIT_TICKS:
        left, right, side = fruit_section([t])
        edge = left[0] if sign > 0 else right[0]
        ticks.append(LineString([edge, edge - sign * side[0] * (LINE + length)]))
    return shapely.union_all(ticks)


def curves(lines):
    return shapely.union_all([LineString(smooth(mm(q))) for q in lines])


def bulge(d, radius):
    """0 at d=0, rising like a quarter circle to 1 at d=radius."""
    return np.sqrt(1 - (1 - np.clip(d / radius, 0, 1)) ** 2)


def make_top(x, y):
    """Return the outline and the height of the surface at each grid point."""
    pts = shapely.points(x, y)

    def inside(shape):
        """Distance to the edge of a shape, negative outside it."""
        d = shapely.distance(shape.exterior, pts)
        return np.where(shapely.contains(shape, pts), d, -d)

    fruit, body = fruit_outline(), blob(BODY)
    back, left, right = blob(BACK_FLAP), blob(LEFT_FLAP), blob(RIGHT_FLAP)

    # Fruit: cream, with its outline and marks standing up into the brown.
    d = inside(fruit)
    top = np.where(inside(fruit_outline(0.52)) > 0, CREAM_TOP, CREAM_TOP - 0.4)
    marks = shapely.distance(fruit_ticks(), pts) < TICK / 2
    hole = Point(mm([HOLE_AT])[0])
    top = np.where((d < LINE) | marks, BROWN_TOP, top)

    # Peel, back to front: yellow, with a brown ledge as the outline of each part.
    creases = shapely.distance(curves(PEEL_MARKS), pts)
    middle = bulge(inside(blob(BODY_MIDDLE)), 1.2)
    freckles = shapely.distance(shapely.multipoints(mm(FRECKLES)), pts) < 0.5
    tip = y < mm([(0, 1722)])[0, 1]
    for shape, low, rise, radius in (
        (back, 3.4, 0.6, 1.5),
        (body, 3.4, 0.4 + 0.8 * middle, 1.6),
        (left, 3.8, 1.2, 1.6),
        (right, 3.8, 1.4, 2.6),
    ):
        d = inside(shape)
        h = low + rise * bulge(d - LINE, radius)
        if shape is body:
            h = np.where(freckles | tip, BROWN_TOP, h)
        else:
            h = np.where(creases < LINE / 2, BROWN_TOP, h)
        top = np.where(d < 0, top, np.where(d < LINE, BROWN_TOP, h))

    outline = shapely.union_all([fruit, body, back, left, right])
    # Close pinholes and slivers between the parts.
    outline = outline.buffer(0.3).buffer(-0.6).buffer(0.3)
    if outline.geom_type != "Polygon":
        raise ValueError("the outline is in more than one piece")
    top = np.where(shapely.contains(outline, pts), top, BROWN_TOP)
    cut = hole.buffer(HOLE / 2)
    if not fruit.contains(cut) or cut.distance(fruit.exterior) < 2:
        raise ValueError("the hanging hole is too close to the edge; move HOLE_AT")
    return outline.difference(cut), top


def to_manifold(verts, faces):
    m = Manifold(Mesh(np.asarray(verts, np.float32), np.asarray(faces, np.uint32)))
    if m.is_empty() or m.volume() <= 0:
        raise ValueError(f"bad solid: {m.status()}")
    return m


def make_solid():
    bounds = mm([(200, 1770), (1160, 400)])
    x, y = np.meshgrid(*(np.arange(lo, hi, GRID) for lo, hi in bounds.T))
    outline, top = make_top(x, y)
    ny, nx = top.shape
    n = nx * ny
    v = np.column_stack(
        [
            np.tile(x.ravel(), 2),
            np.tile(y.ravel(), 2),
            np.r_[top.ravel(), np.full(n, -1.0)],
        ]
    )
    i = np.arange(n).reshape(ny, nx)
    a, b, c, d = (q.ravel() for q in (i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]))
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
    field = to_manifold(v, np.vstack([np.column_stack(f) for f in faces]))
    outline = shapely.geometry.polygon.orient(outline)
    rings = [np.asarray(r.coords)[:-1] for r in (outline.exterior, *outline.interiors)]
    return field ^ Manifold.extrude(CrossSection(rings), 20)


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
        ' <metadata name="Application">banana_3d.py</metadata>',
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
                f'     <vertex x="{x:.5g}" y="{y:.5g}" z="{z:.5g}"/>'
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
        f'  <object id="{whole}" name="banana" type="model">',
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
        '  <metadata key="name" value="banana"/>',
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
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "out"
    out.mkdir(parents=True, exist_ok=True)
    solid = make_solid()
    if len(solid.decompose()) != 1:
        raise ValueError(f"the banana is in {len(solid.decompose())} pieces")
    whole = to_mesh(solid)
    yellow = to_mesh(slab(solid, BROWN_TOP, 30))
    whole.export(out / "banana.stl")
    write_bambu_3mf(
        {
            "cream": to_mesh(slab(solid, 0, CREAM_TOP)),
            "brown": to_mesh(slab(solid, CREAM_TOP, BROWN_TOP)),
            "yellow": yellow,
        },
        out / "banana_3color.3mf",
    )
    write_bambu_3mf(
        {"cream": to_mesh(slab(solid, 0, BROWN_TOP)), "yellow": yellow},
        out / "banana_2color.3mf",
    )
    print(f"{out}  {np.round(whole.extents, 1)} mm  {whole.volume / 1000:.1f} cm3")


if __name__ == "__main__":
    main()
