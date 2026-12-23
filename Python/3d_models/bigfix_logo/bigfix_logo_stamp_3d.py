# /// script
# requires-python = ">=3.10"
# dependencies = ["build123d>=0.13", "manifold3d>=3.5", "trimesh"]
# ///
"""
Generate a 3D printable BigFix logo hand stamp, for a flexible filament.

One piece: a round grip that widens into the stamp face. The ring and the dot of
the logo are raised, so both print in the colour of the ink. The face is mirrored
to read correctly on paper.

It prints standing on the grip with the face up, without supports. The face then
gets a smooth top layer rather than the texture of the build plate. An arrow sunk
into the end of the grip points to the top of the logo.

Outputs:
    .3mf  Bambu Studio project for a P1S, Bambu TPU for AMS and 0.2 mm layers
    .stl  the same shape for other slicers

Usage:
    uv run bigfix_logo_stamp_3d.py --diameter 46
"""

import argparse
import sys
from pathlib import Path

from build123d import Cone, Plane, Polygon, Pos, export_stl, extrude, mirror

from bigfix_logo_shared import COLORS, PROPORTIONS, disc, logo_face, mesh

# The folder above this one holds the 3mf writer.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bambu_3mf import write_bambu_3mf  # noqa: E402

LAYER_HEIGHT = 0.2  # mm; picks the process preset named in the 3mf
FILAMENT = "Bambu TPU for AMS @BBL X1C"  # this preset is also for the P1S

PLATE = 2.0  # mm, solid disc behind the raised logo
CHAMFER = 1.0  # mm, at the end of the grip
ARROW_DEPTH = 0.6  # mm


def build(diameter, relief, grip, proportions):
    """Return the stamp, standing on its grip at z=0 with the face on top."""
    R = diameter / 2
    r_grip = max(8.0, 0.6 * R)
    flare = R - r_grip  # as tall as it is wide: 45 degrees needs no supports

    def cone(r0, r1, h, z0):
        return Pos(0, 0, z0 + h / 2) * Cone(r0, r1, h)

    body = cone(r_grip - CHAMFER, r_grip, CHAMFER, 0)
    body += disc(r_grip, grip - CHAMFER, CHAMFER)
    body += cone(r_grip, R, flare, grip)
    body += disc(R, PLATE, grip + flare)

    face = logo_face(diameter, relief, grip + flare + PLATE, proportions)
    body += mirror(face["blue"] + face["green"], about=Plane.YZ)

    a = 0.5 * r_grip
    arrow = Polygon((-a, -a), (a, -a), (0, a), align=None)
    return body - extrude(arrow, ARROW_DEPTH)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--diameter",
        type=float,
        default=46.0,
        help="diameter of the printed logo in mm (default 46)",
    )
    ap.add_argument(
        "--relief",
        type=float,
        default=3.0,
        help="how far the logo stands out in mm (default 3)",
    )
    ap.add_argument(
        "--grip",
        type=float,
        default=14.0,
        help="length of the straight part of the grip in mm (default 14)",
    )
    ap.add_argument("--proportions", choices=PROPORTIONS, default="devsite")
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
    if args.diameter < 20:
        ap.error("--diameter must be at least 20")
    if args.relief <= 0:
        ap.error("--relief must be more than 0")
    if args.grip <= CHAMFER:
        ap.error(f"--grip must be more than {CHAMFER:g}")

    stamp = build(args.diameter, args.relief, args.grip, args.proportions)
    if len(stamp.solids()) != 1 or not stamp.is_valid:
        raise ValueError("the stamp is not one valid solid")

    args.out.mkdir(parents=True, exist_ok=True)
    stem = f"bigfix_logo_stamp_{args.proportions}_{args.diameter:g}mm"
    write_bambu_3mf(
        {"stamp": mesh(stamp, args.angular_deflection)},
        {"stamp": COLORS["blue"]},
        args.out / f"{stem}.3mf",
        LAYER_HEIGHT,
        FILAMENT,
    )
    export_stl(
        stamp,
        args.out / f"{stem}.stl",
        tolerance=0.001,
        angular_tolerance=args.angular_deflection,
    )
    size = stamp.bounding_box().size
    print(
        f"wrote {args.out / stem}.3mf / .stl"
        f"  {size.X:.1f} x {size.Y:.1f} x {size.Z:.1f} mm, {stamp.volume / 1000:.1f} cm3"
    )


if __name__ == "__main__":
    main()
