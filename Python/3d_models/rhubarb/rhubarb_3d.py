# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "shapely>=2", "manifold3d>=3.5", "trimesh"]
# ///
"""Generate a two-part, two-color 3D printable rhubarb.

    uv run rhubarb_3d.py [output_dir]   (default: ./out)

Writes two STLs (units: mm), each flat on the bed and support-free:
  rhubarb_stalk_red.stl   - ridged stalk that branches into the leaf veins
  rhubarb_leaf_green.stl  - crinkled leaf with a pocket the veins glue into
"""

import sys
from pathlib import Path

import numpy as np
import shapely
import trimesh
from manifold3d import CrossSection, Manifold, Mesh, OpType
from shapely.geometry import LineString, Polygon

# ---- Things you may want to tweak (mm) ----
CLEARANCE = 0.2  # gap per side between veins and pocket; raise if too tight
FLOOR = 1.2  # green thickness left behind the veins
EMBED = 2.4  # how deep the veins sit in the leaf
STALK_LEN = 105.0  # from the bottom of the stalk to the leaf joint
RIDGE = 0.45  # height of the ridges along the stalk

# Leaf joint is at (0, 0); the stalk runs toward -Y and the leaf tip is at +Y.
LEAF_HALF = [(0, -5), (8, -15), (19, -21), (32, -18), (41, -6), (42, 11),
             (36, 30), (25, 47), (12, 62), (0, 73)]

# Side veins for the +X side (mirrored): control points, start width, end width
SIDE_VEINS = [
    ([(0, 0), (12, -5), (22, -11), (28, -12)], 4.0, 1.8),
    ([(0, 1), (13, 5), (25, 9), (34, 10)], 4.4, 1.8),
    ([(0, 15), (9, 21), (20, 27), (28, 30)], 3.6, 1.8),
    ([(0, 33), (6, 38), (13, 43), (18, 46)], 3.0, 1.8),
]


def smooth(points, n=60):
    """Catmull-Rom curve through the points."""
    p = np.asarray(points, float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    out = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2
                          + (3 * b - a - 3 * c + d) * t**3))
    return np.vstack(out + [p[-2][None]])


def to_manifold(verts, faces):
    m = Manifold(Mesh(np.asarray(verts, np.float32), np.asarray(faces, np.uint32)))
    if m.is_empty() or m.volume() <= 0:
        raise ValueError(f"bad solid: {m.status()}")
    return m


def loft(path, widths, heights, ridges, n=72):
    """Sweep a flat-bottomed, domed section along a path in the XY plane."""
    path = np.asarray(path, float)
    tangent = np.gradient(path, axis=0)
    tangent /= np.linalg.norm(tangent, axis=1)[:, None]
    side = np.column_stack([tangent[:, 1], -tangent[:, 0]])
    theta = np.linspace(0, np.pi, n)
    verts = []
    for p, s, w, h, r in zip(path, side, widths, heights, ridges):
        # Straight walls as deep as the pocket, then a dome with ridges on it.
        wall = min(EMBED, 0.6 * h)
        bump = r * np.cos(11 * theta) * np.sin(theta) ** 0.5
        u = (w / 2 + bump) * np.cos(theta)
        z = wall + (h - wall + bump) * np.sin(theta)
        u = np.concatenate([[w / 2], u, [-w / 2]])
        z = np.concatenate([[0], z, [0]])
        verts.append(np.column_stack([p[0] + s[0] * u, p[1] + s[1] * u, z]))
    k, m = len(path), n + 2
    faces = []
    for i in range(k - 1):
        for j in range(m):
            a, b = i * m + j, i * m + (j + 1) % m
            faces += [(a, b, b + m), (a, b + m, a + m)]
    for j in range(1, m - 1):
        faces.append((0, j + 1, j))
        faces.append(((k - 1) * m, (k - 1) * m + j, (k - 1) * m + j + 1))
    verts, faces = np.vstack(verts), np.array(faces)
    if trimesh.Trimesh(verts, faces, process=False).volume < 0:
        faces = faces[:, ::-1]
    return to_manifold(verts, faces)


def extrude(shape, z0, z1):
    rings = []
    for g in getattr(shape, "geoms", [shape]):
        g = shapely.geometry.polygon.orient(g)
        rings += [np.asarray(r.coords)[:-1] for r in [g.exterior, *g.interiors]]
    return Manifold.extrude(CrossSection(rings), z1 - z0).translate((0, 0, z0))


def make_stalk():
    """Return the red solid and the centerlines of its veins."""
    y = np.concatenate([np.linspace(-STALK_LEN, -STALK_LEN + 4, 12),
                        np.linspace(-STALK_LEN + 5, 62, 160)])
    t = (y + STALK_LEN) / STALK_LEN  # 0 = bottom, 1 = leaf joint
    x = 5 * np.sin(np.pi * np.clip(t, 0, 1)) ** 2  # gentle bend
    # Flared foot, slim stalk, then a midrib that tapers to the leaf tip.
    width = np.interp(t, [0, 0.12, 0.35, 0.9, 1.08, 1.6], [21, 18, 14, 12, 7.5, 2])
    height = np.interp(t, [0, 0.12, 0.35, 0.9, 1.08, 1.6], [9, 10.5, 11, 10, 6.5, 3.8])
    kernel = np.hanning(17) / np.hanning(17).sum()
    soften = lambda v: np.convolve(np.pad(v, 8, "edge"), kernel, "valid")
    width, height = soften(width), soften(height)
    # Round over the cut end.
    e = np.clip((y + STALK_LEN) / 4, 0, 1)
    rnd = np.sqrt(1 - (1 - e) ** 2)
    width, height = width * (0.8 + 0.2 * rnd), height * (0.7 + 0.3 * rnd)
    ridges = RIDGE * np.interp(t, [0, 0.05, 0.9, 1.1], [0.3, 1, 1, 0])

    main = np.column_stack([x, y])
    solids, lines = [loft(main, width, height, ridges)], [LineString(main[y > 0])]
    for pts, w0, w1 in SIDE_VEINS:
        for sx in (1, -1):
            c = smooth(np.array(pts, float) * (sx, 1), 16)
            s = np.linspace(0, 1, len(c))
            solids.append(loft(c, w0 + (w1 - w0) * s, 4.6 - 1.0 * s, 0 * s, n=32))
            lines.append(LineString(c))
    return Manifold.batch_boolean(solids, OpType.Add), lines


def footprint(solid):
    polys = [Polygon(p) for p in solid.project().to_polygons()]
    out = Polygon()
    for p in sorted(polys, key=lambda p: -p.area):
        out = out.symmetric_difference(p.buffer(0))
    return out


def make_leaf(stalk, veins):
    half = smooth(LEAF_HALF, 40)
    outline = np.vstack([half, (half * (-1, 1))[::-1][1:-1]])
    # Ruffle the edge, fading out at the stalk notch and at the tip.
    d = np.roll(outline, -1, 0) - np.roll(outline, 1, 0)
    normal = np.column_stack([d[:, 1], -d[:, 0]]) / np.linalg.norm(d, axis=1)[:, None]
    s = np.cumsum(np.linalg.norm(d, axis=1)) / 2
    s = s / s[-1] * 2 * np.pi
    fade = np.clip(np.hypot(*(outline - (0, -5)).T) / 14, 0, 1)
    fade = fade * np.clip(np.hypot(*(outline - (0, 73)).T) / 12, 0.1, 1)
    wave = 1.5 * np.sin(19 * s) + 0.8 * np.sin(31 * s + 1)
    outline = Polygon(outline + normal * (wave * fade)[:, None]).buffer(0)
    outline = outline.buffer(-0.8).buffer(1.6).buffer(-0.8)

    # Green top surface as a height field.
    x0, y0, x1, y1 = outline.bounds
    xs, ys = np.arange(x0 - 1, x1 + 1.5, 0.5), np.arange(y0 - 1, y1 + 1.5, 0.5)
    gx, gy = np.meshgrid(xs, ys)
    pts = shapely.points(gx, gy)
    dv = shapely.distance(shapely.union_all(veins), pts)
    de = shapely.distance(outline.exterior, pts)
    puff = 2.6 * (1 - np.exp(-((np.maximum(dv - 1.5, 0) / 4.5) ** 2)))
    crinkle = np.sin(gx * 0.75 + 1.3 * np.sin(gy * 0.33)) * np.sin(gy * 0.7 + 1.2 * np.sin(gx * 0.4))
    top = FLOOR + EMBED + puff + 0.7 * crinkle * np.clip((dv - 2) / 4, 0, 1)
    edge = np.clip(de / 5, 0, 1)
    top = 2.4 + (top - 2.4) * np.sqrt(1 - (1 - edge) ** 2)
    ny, nx = gx.shape
    v = np.column_stack([np.tile(gx.ravel(), 2), np.tile(gy.ravel(), 2),
                         np.concatenate([top.ravel(), np.zeros(top.size)])])
    i = np.arange(nx * ny).reshape(ny, nx)
    a, b, c, e = (q.ravel() for q in (i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]))
    n = nx * ny
    f = [np.column_stack(q) for q in ((a, b, c), (a, c, e), (a + n, c + n, b + n), (a + n, e + n, c + n))]
    rim = np.concatenate([i[0], i[1:, -1], i[-1, -2::-1], i[-2:0:-1, 0]])
    nxt = np.roll(rim, -1)
    f += [np.column_stack([rim, rim + n, nxt + n]), np.column_stack([rim, nxt + n, nxt])]
    field = to_manifold(v, np.vstack(f))

    # Pocket for the veins; opening by 0.6 mm drops slivers too thin to print.
    pocket = footprint(stalk).buffer(CLEARANCE)
    upper = outline.difference(pocket).buffer(-0.6).buffer(0.6)
    solid = extrude(outline, 0, FLOOR) + extrude(upper, 0, 20)
    return field ^ solid


def save(solid, path):
    m = solid.simplify(0.01).to_mesh()
    mesh = trimesh.Trimesh(m.vert_properties[:, :3], m.tri_verts)
    if not mesh.is_watertight:
        raise ValueError(f"{path.name} is not watertight")
    mesh.export(path)
    print(f"{path}  {np.round(mesh.extents, 1)} mm  {mesh.volume / 1000:.1f} cm3")


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "out"
    out.mkdir(parents=True, exist_ok=True)
    stalk, veins = make_stalk()
    leaf = make_leaf(stalk, veins)
    overlap = (stalk.translate((0, 0, FLOOR + 0.01)) ^ leaf).volume()
    if overlap > 0.01:
        raise ValueError(f"parts collide when assembled ({overlap:.2f} mm3)")
    save(stalk, out / "rhubarb_stalk_red.stl")
    save(leaf, out / "rhubarb_leaf_green.stl")


if __name__ == "__main__":
    main()
