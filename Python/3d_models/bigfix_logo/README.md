# BigFix Logo 3D

Generates a 3D-printable, multi-colour BigFix logo coin where the circles are true arcs, not stepped segments.

Importing the logo SVG into a slicer tessellates its curves coarsely, so the counter and dot come out as visible flat segments. This script builds the logo with [build123d](https://github.com/gumyr/build123d) instead, so the STEP output contains real circles and the mesh outputs use ~600 segments per circle.

![top view](https://raw.githubusercontent.com/jgstew/jgstew.github.io/master/images/BigFix/BigFix_logo_DevSite_512.png)

## Usage

The scripts use `bigfix_logo_shared.py` from this folder and `bambu_3mf.py` from the folder above, so keep them together.

With [uv](https://docs.astral.sh/uv/) (installs the dependencies automatically from the inline script metadata):

```bash
uv run bigfix_logo_3d.py --diameter 40
```

Or with pip:

```bash
pip install build123d manifold3d trimesh
python bigfix_logo_3d.py --diameter 40
```

## Options

| Option | Default | Meaning |
|---|---|---|
| `--diameter` | `40` | Outer diameter in mm |
| `--base` | `1.2` | White base thickness in mm (the core between the faces when double-sided) |
| `--top` | `0.6` | Coloured face layer thickness in mm (5 layers at 0.12 mm) |
| `--single-sided` | off | Logo on one side only, built face-down (the default is double-sided) |
| `--face-up` | off | Single-sided with the white base on the bed instead of the face |
| `--dot-raise` | `0` | Extra height of the green dot on the upward face in mm (double-sided or `--face-up` only) |
| `--proportions` | `devsite` | `devsite` or `bigfix-svg` (see Geometry) |
| `--angular-deflection` | `0.02` | Mesh angular tolerance in radians; smaller is finer |
| `--out` | `./out` | Output folder |

## Outputs

For `--diameter 40` with default proportions, written to `out/` (double-sided files end in `_double`, for example `bigfix_logo_devsite_40mm_double.3mf`):

- `bigfix_logo_devsite_40mm.3mf` - **use this for printing.** One object made of three parts, already assigned to filaments 1, 2 and 3 with their colours set. Uses ~600 segments per circle.
- `bigfix_logo_devsite_40mm.step` - the same three solids with exact arcs, for CAD. Slicers ignore STEP colours, so every part imports on filament 1.
- `bigfix_logo_devsite_40mm_{white,blue,green}.stl` - one mesh per colour.

By default the coin is **double-sided**, built from three layers:

1. The bottom face at z=0, printed against the build plate. This is the same face as the single-sided face-down coin.
2. A solid white core, `--base` thick.
3. The top face, which mirrors the bottom face through the core.

Because the top face is a mirror image, the coin reads as a "b" from either side. Turn it over top-to-bottom (stem end to round end) to see both sides upright. With the defaults the coin is 2.4 mm thick (0.6 + 1.2 + 0.6).

With `--single-sided`, the coin is built **face-down**: the coloured face layer is at z=0, so all three colours print against the build plate, with the white base on top. The flip is a rotation, not a mirror, so the logo reads correctly once the coin is turned over. Every part touches the bed, so the layout comes out right even if a slicer drops each part to the bed separately.

The three parts tile the coin exactly, with no overlaps:

| Part | Filament | Colour | Contents |
|---|---|---|---|
| white | 1 | `#FFFFFF` | Base disc or core, plus the counter and stem slot in each face layer |
| blue | 2 | `#0045D9` | Outer ring in each face layer |
| green | 3 | `#ABC450` | Centre dot in each face layer |

## Printing in Bambu Studio

1. Open the `.3mf` file with **File > Open Project**. It loads as one object with three parts on filaments 1, 2 and 3, set to white, blue and green.
2. Map the filaments to your AMS slots when you send the print.

The project selects a P1S with a 0.4 mm nozzle, the 0.12 mm High Quality process, Bambu PLA Basic and the textured PEI plate. For another printer, change these after opening the file, or edit the names at the top of `bambu_3mf.py`.

Bambu Studio only takes filaments and colours from a 3MF that is marked as one of its own projects. So `bambu_3mf.py` writes a small project: `Metadata/model_settings.config` holds each part's filament (`extruder`), and `Metadata/project_settings.config` holds the colours and preset names. If you import the file into an open project instead, that project's colours are kept.

To use the STEP or STLs instead, add the parts to one object and change each part's filament by hand.

OrcaSlicer is a fork of Bambu Studio and reads the same `model_settings.config`, but this hasn't been tested.

## Stamp

`bigfix_logo_stamp_3d.py` makes a one-piece hand stamp of the logo, for use with an ink pad:

```bash
uv run bigfix_logo_stamp_3d.py --diameter 46
```

The ring and the dot are raised and take the ink. The face is mirrored, so the logo reads correctly on paper. An arrow sunk into the end of the grip points to the top of the logo.

| Option | Default | Meaning |
|---|---|---|
| `--diameter` | `46` | Diameter of the printed logo in mm (at least 20) |
| `--relief` | `3` | How far the logo stands out in mm; deep enough that a soft ink pad does not reach the parts in between |
| `--grip` | `14` | Length of the straight part of the grip in mm |

`--proportions`, `--angular-deflection` and `--out` work as above.

The `.3mf` is a Bambu Studio project for a P1S with Bambu TPU for AMS and 0.2 mm layers. Print it as it loads, standing on the grip with the face up. It needs no supports, and the face doesn't pick up the texture of the build plate.

TPU for AMS is harder than the rubber of a normal stamp. Put a few sheets of paper or a thin foam mat under the page to help the whole ring make contact.

## Geometry

The default `devsite` proportions come from [BigFix_logo_DevSite.svg](https://github.com/jgstew/jgstew.github.io/blob/master/images/BigFix/BigFix_logo_DevSite.svg). It's a 256-unit design built only from concentric circles and one rectangle:

| Feature | SVG units | Fraction of outer radius |
|---|---|---|
| Outer disc radius | 128 | 1 |
| Counter radius | 70 | 0.547 |
| Dot radius | 32 | 0.25 |
| Stem slot, x relative to centre | -70 to -32 | -0.547 to -0.25 |

The slot's left edge lines up with the counter's leftmost point, and its right edge touches the dot.

`bigfix-svg` uses proportions measured from an older variant of the logo, where the counter is drawn with Bezier curves. It has a slightly larger counter and dot and a wider slot.
