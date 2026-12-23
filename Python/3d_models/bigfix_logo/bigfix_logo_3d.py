# /// script
# requires-python = ">=3.10"
# dependencies = ["build123d>=0.13", "manifold3d>=3.5", "trimesh"]
# ///
"""
Generate a 3D printable, multi-colour BigFix logo coin with true-arc circles.

Geometry follows BigFix_logo_DevSite.svg, a 256-unit design where every
feature is concentric:
https://github.com/jgstew/jgstew.github.io/blob/master/images/BigFix/BigFix_logo_DevSite.svg

    outer disc      r = 128
    counter (hole)  r = 70
    stem slot       x = -70 .. -32 (relative to centre), from centre up to edge
    dot             r = 32           (slot's right edge is tangent to the dot)

Layout (default, double-sided):
    face layer  (--top thick): blue ring, white counter+slot, green dot
    white core  (--base thick)
    face layer  (--top thick), mirrored through the core

The bottom face sits at z=0 so it prints against the build plate; the top
face is its mirror image, so the coin reads as a "b" from either side.

--single-sided builds one face plus a white base, face-down (the face at z=0,
so every part touches the bed). --face-up puts the white base on the bed
instead. --dot-raise raises the green dot on the upward face, so it works
double-sided or --face-up, but not single-sided face-down.

Outputs:
    .3mf  Bambu Studio project: one object, three parts pre-assigned to
          filaments 1 (white), 2 (blue), 3 (green) with their colours set,
          for a P1S at 0.12 mm layers; ~600 segments per circle
    .step exact arcs for CAD (slicers ignore STEP colours/filaments)
    _<colour>.stl one mesh per colour

Usage:
    uv run bigfix_logo_3d.py --diameter 40
"""

import argparse
import sys
from pathlib import Path

from build123d import Color, Compound, Pos, Rot, export_step, export_stl

from bigfix_logo_shared import COLORS, PROPORTIONS, disc, logo_face, mesh

# The folder above this one holds the 3mf writer.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bambu_3mf import write_bambu_3mf  # noqa: E402

LAYER_HEIGHT = 0.12  # mm; picks the process preset named in the 3mf


def build(diameter, base, top, dot_raise, proportions, layout="double"):
    """Return {"white", "blue", "green"} solids that tile the coin without overlap.

    layout:
        "double"     face (at z=0, face-down) + white core + face on top
        "face-down"  face (at z=0) + white base
        "face-up"    white base (at z=0) + face
    """
    R = diameter / 2

    def face(z0, raise_=0.0):
        return logo_face(diameter, top, z0, proportions, raise_)

    def flipped(shape, height):
        # Turn over (a rotation, not a mirror, so the logo still reads correctly
        # from that side) and sit it back on z=0.
        return Pos(0, 0, height) * Rot(180, 0, 0) * shape

    if layout == "double":
        # Bottom face: identical to the face-down single-sided coin's face.
        bottom = {n: flipped(s, top) for n, s in face(0).items()}
        # Top face: the same layer un-flipped, i.e. the bottom face mirrored
        # through the core, so the coin reads as a "b" from either side.
        upper = face(top + base, dot_raise)
        parts = {n: bottom[n] + upper[n] for n in bottom}
        parts["white"] = parts["white"] + disc(R, base, top)
    else:
        parts = face(base, dot_raise)
        parts["white"] = parts["white"] + disc(R, base, 0)
        if layout == "face-down":
            parts = {n: flipped(s, base + top + dot_raise) for n, s in parts.items()}

    for name, shape in parts.items():
        shape.label = name
        hex_rgb = COLORS[name].lstrip("#")
        shape.color = Color(*(int(hex_rgb[i : i + 2], 16) / 255 for i in (0, 2, 4)))
    return parts


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--diameter", type=float, default=40.0, help="outer diameter in mm (default 40)"
    )
    ap.add_argument(
        "--base",
        type=float,
        default=1.2,
        help="white base/core thickness in mm (default 1.2)",
    )
    ap.add_argument(
        "--top",
        type=float,
        default=0.6,
        help="coloured top layer thickness in mm (default 0.6 = 5 x 0.12)",
    )
    ap.add_argument(
        "--dot-raise",
        type=float,
        default=0.0,
        help="extra height of the green dot above the top face in mm (default 0)",
    )
    ap.add_argument(
        "--single-sided",
        action="store_true",
        help="logo on one side only, built face-down (default is double-sided)",
    )
    ap.add_argument("--proportions", choices=PROPORTIONS, default="devsite")
    ap.add_argument(
        "--face-up",
        action="store_true",
        help="single-sided with the white base on the bed instead of the face",
    )
    ap.add_argument(
        "--angular-deflection",
        type=float,
        default=0.02,
        help="mesh export angular tolerance in radians (default 0.02)",
    )
    ap.add_argument(
        "--out", type=Path, default=Path("out"), help="output folder (default ./out)"
    )
    args = ap.parse_args()
    if args.face_up:
        layout = "face-up"
    elif args.single_sided:
        layout = "face-down"
    else:
        layout = "double"
    if args.dot_raise and layout == "face-down":
        ap.error(
            "--dot-raise cannot be used with --single-sided face-down"
            " (a raised dot cannot print against the bed); add --face-up"
        )

    parts = build(
        args.diameter,
        args.base,
        args.top,
        args.dot_raise,
        args.proportions,
        layout=layout,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    suffix = "_double" if layout == "double" else ""
    stem = args.out / f"bigfix_logo_{args.proportions}_{args.diameter:g}mm{suffix}"

    assembly = Compound(label="bigfix_logo", children=list(parts.values()))
    export_step(assembly, f"{stem}.step")

    meshes = {
        name: mesh(shape, args.angular_deflection) for name, shape in parts.items()
    }
    write_bambu_3mf(meshes, COLORS, Path(f"{stem}.3mf"), LAYER_HEIGHT)

    for name, shape in parts.items():
        export_stl(
            shape,
            f"{stem}_{name}.stl",
            tolerance=0.001,
            angular_tolerance=args.angular_deflection,
        )

    for name, shape in parts.items():
        bb = shape.bounding_box()
        print(
            f"{name:6s} volume={shape.volume:8.2f} mm^3"
            f"  z={bb.min.Z:.2f}..{bb.max.Z:.2f}  valid={shape.is_valid}"
        )
    print(f"wrote {stem}.step / .3mf / _<colour>.stl")


if __name__ == "__main__":
    main()
