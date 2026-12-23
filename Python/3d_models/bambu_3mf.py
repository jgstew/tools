"""Write multi-color 3mf files that Bambu Studio opens with the colors in place.

Shared by the model generators in the folders next to this file. Needs manifold3d
and trimesh.

Bambu Studio only takes filaments and colors from a 3mf that says it is a Bambu
Studio project; from any other it loads the shape alone, or asks which colors to
use. So this writes a small project. It names the printer, process and filament
presets, and Bambu Studio fills in their settings from its own copies.
"""

import json
import zipfile

import trimesh
from manifold3d import Manifold

# Marks the file as a project (OrcaSlicer does the same). Files from before 2.0
# get old prime tower settings, and ones newer than the app give a warning.
APPLICATION = "BambuStudio-02.00.00.95"

# Names of presets that come with Bambu Studio, for a Bambu Lab P1S.
PRINTER = "Bambu Lab P1S 0.4 nozzle"
PROCESSES = {  # by layer height in mm; the X1C ones are also for the P1S
    0.2: "0.20mm Standard @BBL X1C",
    0.12: "0.12mm High Quality @BBL X1C",
}
FIRST_LAYER = 0.2  # mm, in all of these
FILAMENT = "Bambu PLA Basic @BBL P1S 0.4 nozzle"
PLATE = "Textured PEI Plate"
PLATE_CENTER = (128, 128)  # mm

# Filament flushed at each color change, in mm3: this much, plus up to FLUSH_LIGHTER
# for going from black to white, as dark colors tint light ones. These are estimates
# on the safe side; "Flushing volumes" > "Auto-calc" in Bambu Studio may find less.
FLUSH = 350
FLUSH_LIGHTER = 500


def layer_top(z, layer_height):
    """Return the top of the printed layer that ends nearest to height z."""
    return FIRST_LAYER + round((z - FIRST_LAYER) / layer_height) * layer_height


def slab(solid, z0, z1):
    """The part of a solid between two heights."""
    return solid ^ Manifold.cube((400, 400, z1 - z0)).translate((-200, -200, z0))


def to_mesh(solid):
    m = solid.simplify(0.01).to_mesh()
    mesh = trimesh.Trimesh(m.vert_properties[:, :3], m.tri_verts)
    if not mesh.is_watertight:
        raise ValueError("a part is not watertight")
    return mesh


def brightness(color):
    """Return how light a "#RRGGBB" color looks, from 0 to 1."""
    r, g, b = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.3 * r + 0.59 * g + 0.11 * b


def flush_volume(old, new):
    if old == new:
        return 0
    lighter = max(0, brightness(new) - brightness(old))
    return round(FLUSH + FLUSH_LIGHTER * lighter)


def project_settings(colors, layer_height, filament):
    """Return the project settings for a list of filament colors."""
    n = len(colors)
    return {
        "from": "project",
        "name": "project_settings",
        "version": APPLICATION.split("-")[1],
        "printer_settings_id": PRINTER,
        "print_settings_id": PROCESSES[layer_height],
        "filament_settings_id": [filament] * n,
        "filament_colour": colors,
        # No changes from the presets: process, each filament, printer.
        "different_settings_to_system": [""] * (n + 2),
        # Bambu Studio rejects the settings unless these cover every filament.
        "filament_self_index": [str(i + 1) for i in range(n)],
        "filament_extruder_variant": ["Direct Drive Standard"] * n,
        "filament_map": ["1"] * n,
        "flush_volumes_matrix": [
            str(flush_volume(old, new)) for old in colors for new in colors
        ],
        "curr_bed_type": PLATE,
    }


def write_bambu_3mf(parts, colors, path, layer_height=0.2, filament=FILAMENT):
    """Write one object whose parts are assigned to filaments 1, 2, 3...

    parts maps names to meshes, and colors maps the same names to "#RRGGBB".
    filament is the name of the filament preset that all of them use.
    """
    ids = {name: i + 2 for i, name in enumerate(parts)}
    whole = len(parts) + 2
    low = [min(m.bounds[0][k] for m in parts.values()) for k in range(3)]
    high = [max(m.bounds[1][k] for m in parts.values()) for k in range(3)]
    shift = [PLATE_CENTER[k] - (low[k] + high[k]) / 2 for k in range(2)] + [-low[2]]
    transform = "1 0 0 0 1 0 0 0 1 " + " ".join(f"{v:.6g}" for v in shift)

    model = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US"'
        ' xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"'
        ' xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">',
        f' <metadata name="Application">{APPLICATION}</metadata>',
        " <resources>",
        # For other programs; Bambu Studio uses filament_colour.
        '  <m:colorgroup id="1">',
        *(f'   <m:color color="{colors[name]}FF"/>' for name in parts),
        "  </m:colorgroup>",
    ]
    for index, (name, mesh) in enumerate(parts.items()):
        model += [
            f'  <object id="{ids[name]}" name="{name}" type="model"'
            f' pid="1" pindex="{index}">',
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
        f' <build><item objectid="{whole}" transform="{transform}"/></build>',
        "</model>",
    ]
    config = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<config>",
        f' <object id="{whole}">',
        f'  <metadata key="name" value="{path.stem}"/>',
        '  <metadata key="extruder" value="1"/>',
    ]
    for number, name in enumerate(parts, start=1):
        config += [
            f'  <part id="{ids[name]}" subtype="normal_part">',
            f'   <metadata key="name" value="{name}"/>',
            f'   <metadata key="extruder" value="{number}"/>',
            "  </part>",
        ]
    config += [
        " </object>",
        " <plate>",
        '  <metadata key="plater_id" value="1"/>',
        "  <model_instance>",
        f'   <metadata key="object_id" value="{whole}"/>',
        '   <metadata key="instance_id" value="0"/>',
        "  </model_instance>",
        " </plate>",
        "</config>",
    ]
    types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels"'
        ' ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="model"'
        ' ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
        "</Types>\n"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Relationships"
        ' xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0"'
        ' Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        "</Relationships>\n"
    )
    settings = project_settings(
        [colors[name] for name in parts], layer_height, filament
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", "\n".join(model) + "\n")
        z.writestr("Metadata/model_settings.config", "\n".join(config) + "\n")
        z.writestr("Metadata/project_settings.config", json.dumps(settings, indent=4))
