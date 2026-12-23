"""Shape, colours and meshing of the BigFix logo.

Shared by the scripts in this folder; needs build123d and trimesh.
"""

import trimesh
from build123d import Box, Cylinder, Pos

# Feature sizes as fractions of the outer radius.
PROPORTIONS = {
    # BigFix_logo_DevSite.svg (default): clean circles + rectangle
    "devsite": {
        "counter": 70 / 128,
        "dot": 32 / 128,
        "slot_l": -70 / 128,
        "slot_r": -32 / 128,
    },
    # bigfix.svg (Bezier counter, measured): bigger counter/dot, wider slot
    "bigfix-svg": {
        "counter": 2.986 / 5.29,
        "dot": 1.382 / 5.29,
        "slot_l": -2.986 / 5.29,
        "slot_r": -1.076 / 5.29,
    },
}

# Part name -> display colour. Order sets the filament number (1, 2, 3).
COLORS = {
    "white": "#FFFFFF",
    "blue": "#0045D9",
    "green": "#ABC450",  # BigFix green
}


def disc(r, h, z0):
    """A disc spanning z0..z0+h."""
    # Cylinder is centred on its height by default.
    return Pos(0, 0, z0 + h / 2) * Cylinder(r, h)


def logo_face(diameter, height, z0=0.0, proportions="devsite", dot_raise=0.0):
    """Return {"white", "blue", "green"} for one logo layer spanning z0..z0+height.

    It reads as a "b" from above, and the three solids tile the disc without
    overlap. dot_raise makes the green dot that much taller.
    """
    p = PROPORTIONS[proportions]
    R = diameter / 2
    slot_w = R * (p["slot_r"] - p["slot_l"])
    slot_cx = R * (p["slot_l"] + p["slot_r"]) / 2
    # The "b" counter: hole + stem slot (from centre straight up past the edge, +Y).
    slot = Pos(slot_cx, R / 2 + 0.5, z0 + height / 2) * Box(slot_w, R + 1, height)
    counter = disc(R * p["counter"], height, z0) + slot
    dot = disc(R * p["dot"], height + dot_raise, z0)
    return {
        "white": (counter & disc(R, height, z0)) - dot,
        "blue": disc(R, height, z0) - counter,
        "green": dot,
    }


def mesh(shape, angular_deflection):
    """Tessellate a solid into shared vertices + triangles (watertight)."""
    verts, tris = shape.tessellate(0.001, angular_deflection)
    # tessellate() repeats vertices on every face; weld them so edges are shared.
    index, points, remap = {}, [], []
    for v in verts:
        key = (round(v.X, 6), round(v.Y, 6), round(v.Z, 6))
        if key not in index:
            index[key] = len(points)
            points.append(key)
        remap.append(index[key])
    triangles = []
    for a, b, c in tris:
        a, b, c = remap[a], remap[b], remap[c]
        if a != b and b != c and a != c:
            triangles.append((a, b, c))
    return trimesh.Trimesh(points, triangles, process=False)
