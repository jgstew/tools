# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "shapely>=2", "manifold3d>=3.5", "trimesh", "matplotlib"]
# ///
"""Generate a two-part, two-color 3D printable rhubarb Christmas ornament.

    uv run rhubarb_ornament_3d.py [output_dir] [--text 2026]   (default: ./out)

The rhubarb leaf is the tree, its stalk is the trunk, and its veins are
branches with baubles. A small star on top has the hanging hole in its middle.

Writes two STLs (units: mm), each flat on the bed and support-free:
  rhubarb_ornament_red.stl    - trunk, branches, baubles and star
  rhubarb_ornament_green.stl  - leaf with a glue-in pocket, text on the back

Reuses the geometry helpers and leaf shape of rhubarb_3d.py (same folder).
"""

import argparse
from datetime import date
from pathlib import Path

import numpy as np
from manifold3d import Manifold, OpType
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from shapely.geometry import LineString, Point, Polygon

import rhubarb_3d as rhubarb

# ---- Things you may want to tweak (finished size, mm) ----
SCALE = 0.7  # size relative to the full rhubarb leaf
CLEARANCE = 0.2  # gap per side between the red part and its pocket
FLOOR = 1.2  # green thickness left behind the red part
HOLE = 3.0  # diameter of the hanging hole in the star
TEXT_SIZE = 9.0  # cap height of the text on the back
TEXT_DEPTH = 0.4  # must stay well below FLOOR
MIN_RIM = 2.0  # least leaf left outside a bauble pocket; its edge slopes down

# Everything below is in full-size rhubarb units and is shrunk by SCALE at the
# end, so the finished-size values above are divided by SCALE first.
rhubarb.CLEARANCE = CLEARANCE / SCALE
rhubarb.FLOOR = FLOOR / SCALE

TRUNK_LEN = 48.0
STAR_Y, STAR_R = 80.0, 10.5
BAUBLE_R = 4.2
# How much to shorten each pair of side veins, lowest pair first, so that the
# baubles on their ends stay clear of the ruffled leaf edge.
VEIN_TRIM = [4.5, 1.7, 2.1, 2.8]


def dome(outline, center, wall, height, steps):
    """Extrude an outline, then close it toward its center with a cap.

    steps=1 gives a faceted pyramid; more steps give a rounded dome.
    """
    ring = np.asarray(outline.exterior.coords)[:-1] - center
    if not outline.exterior.is_ccw:
        ring = ring[::-1]
    n, verts = len(ring), [np.column_stack([ring, np.zeros(len(ring))])]
    for a in np.linspace(0, np.pi / 2, steps, endpoint=False):
        verts.append(
            np.column_stack(
                [ring * np.cos(a), np.full(n, wall + (height - wall) * np.sin(a))]
            )
        )
    k = len(verts)
    verts = np.vstack(verts + [[[0, 0, 0], [0, 0, height]]])
    i, j = np.arange(n), (np.arange(n) + 1) % n
    faces = [np.column_stack([j, i, np.full(n, k * n)])]
    for r in range(0, (k - 1) * n, n):
        faces += [
            np.column_stack([i + r, j + r, j + r + n]),
            np.column_stack([i + r, j + r + n, i + r + n]),
        ]
    r = (k - 1) * n
    faces.append(np.column_stack([i + r, j + r, np.full(n, k * n + 1)]))
    return rhubarb.to_manifold(verts, np.vstack(faces)).translate((*center, 0))


def make_star():
    a = np.pi / 2 + np.arange(10) * np.pi / 5
    r = np.where(np.arange(10) % 2, 0.55, 1) * (STAR_R - 1)
    points = np.column_stack([r * np.cos(a), STAR_Y + r * np.sin(a)])
    return dome(Polygon(points).buffer(1), (0, STAR_Y), rhubarb.EMBED, 7.5, steps=1)


def shorten(path, length):
    """Remove a length from the end of a path, keeping its point count."""
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    t = np.linspace(0, s[-1] - length, len(path))
    return np.column_stack([np.interp(t, s, path[:, k]) for k in (0, 1)])


def make_red():
    """Return the red solid, the centerlines of its veins and the bauble centers."""
    y = np.concatenate(
        [
            np.linspace(-TRUNK_LEN, -TRUNK_LEN + 4, 12),
            np.linspace(-TRUNK_LEN + 5, STAR_Y, 160),
        ]
    )
    stops = [-TRUNK_LEN, -TRUNK_LEN + 12, -8, 8, 60, STAR_Y]
    width = np.interp(y, stops, [18, 15, 12, 8, 4.4, 4.4])
    height = np.interp(y, stops, [9, 10, 9.5, 6.5, 4.6, 4.6])
    e = np.clip((y + TRUNK_LEN) / 4, 0, 1)  # round over the cut end
    rnd = np.sqrt(1 - (1 - e) ** 2)
    width, height = width * (0.8 + 0.2 * rnd), height * (0.7 + 0.3 * rnd)
    ridges = 0.6 * np.interp(y, [-TRUNK_LEN, -TRUNK_LEN + 5, -8, 8], [0.3, 1, 1, 0])
    x = 1.5 * np.sin(
        np.pi * np.clip((y + TRUNK_LEN) / TRUNK_LEN, 0, 1) * 2
    )  # slight S-bend

    main = np.column_stack([x, y])
    solids = [rhubarb.loft(main, width, height, ridges), make_star()]
    lines, baubles = [LineString(main[y > 0])], []
    for (pts, w0, w1), trim in zip(rhubarb.SIDE_VEINS, VEIN_TRIM, strict=True):
        for sx in (1, -1):
            c = shorten(rhubarb.smooth(np.array(pts, float) * (sx, 1), 16), trim)
            s = np.linspace(0, 1, len(c))
            solids.append(
                rhubarb.loft(c, w0 + (w1 + 0.6 - w0) * s, 4.6 - 0.6 * s, 0 * s, n=32)
            )
            solids.append(
                dome(Point(c[-1]).buffer(BAUBLE_R), c[-1], rhubarb.EMBED, 7.2, steps=12)
            )
            baubles.append(Point(c[-1]))
            lines += [LineString(c), Point(c[-1]).buffer(BAUBLE_R - 1)]
    # Cut the hole last so the midrib, which runs into the star, cannot block it.
    hole = rhubarb.extrude(Point(0, STAR_Y).buffer(HOLE / SCALE / 2), -1, 20)
    return Manifold.batch_boolean(solids, OpType.Add) - hole, lines, baubles


def engrave(leaf, text):
    """Cut mirrored text into the back so it reads correctly from behind."""
    path = TextPath(
        (0, 0), text, size=100, prop=FontProperties(family="DejaVu Sans", weight="bold")
    )
    rings = [p[:-1] if np.allclose(p[0], p[-1]) else p for p in path.to_polygons()]
    if not rings:
        raise ValueError(f"no printable characters in {text!r}")
    pts = np.vstack(rings)
    lo, hi = pts.min(0), pts.max(0)
    size = min(
        TEXT_SIZE / SCALE / (hi[1] - lo[1]), 58 / (hi[0] - lo[0])
    )  # fit the leaf width
    rings = [(p - (lo + hi) / 2) * (-size, size) + (0, 12) for p in rings]
    letters = Polygon()
    for ring in rings:  # XOR keeps the holes in letters like 0 and 6
        letters = letters.symmetric_difference(Polygon(ring).buffer(0))
    return leaf - rhubarb.extrude(letters, -1, TEXT_DEPTH / SCALE)


def main():
    here = Path(__file__).parent
    parser = argparse.ArgumentParser(
        description="Generate a 3D printable rhubarb Christmas ornament."
    )
    parser.add_argument("output_dir", nargs="?", type=Path, default=here / "out")
    parser.add_argument(
        "--text",
        default=str(date.today().year),
        help="text for the back; '' for none (default: this year)",
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    red, veins, baubles = make_red()
    green = rhubarb.make_leaf(red, veins)
    overlap = (red.translate((0, 0, rhubarb.FLOOR + 0.01)) ^ green).volume()
    if overlap > 0.01:
        raise ValueError(f"parts collide when assembled ({overlap:.2f} mm3)")
    edge = rhubarb.footprint(green).exterior
    rim = min(edge.distance(b) - BAUBLE_R for b in baubles) * SCALE - CLEARANCE
    if rim < MIN_RIM:
        raise ValueError(
            f"a bauble is too close to the leaf edge ({rim:.2f} mm); raise VEIN_TRIM"
        )
    if args.text.strip():
        green = engrave(green, args.text)
    for name, solid in (("red", red), ("green", green)):
        if len(solid.decompose()) != 1:
            raise ValueError(f"the {name} part is in {len(solid.decompose())} pieces")
        rhubarb.save(
            solid.scale((SCALE,) * 3), args.output_dir / f"rhubarb_ornament_{name}.stl"
        )


if __name__ == "__main__":
    main()
