import glob
import importlib
import json
import math
import os
import sys
import bpy

module_dir = r"D:\gdt\3Dlearn\Tubes\assets\script"
if module_dir not in sys.path:
    sys.path.append(module_dir)

import primitive as prim
importlib.reload(prim)

PRIMITIVE_BUILDERS = {
    "plane": prim.add_plane,
    "cube": prim.add_cube,
    "circle": prim.add_circle,
    "uv_sphere": prim.add_uv_sphere,
    "ico_sphere": prim.add_ico_sphere,
    "cylinder": prim.add_cylinder,
    "cone": prim.add_cone,
    "torus": prim.add_torus,
}


def _tag_part_vertex_group(obj, vg_name):
    vg = obj.vertex_groups.new(name=vg_name)
    vert_indices = list(range(len(obj.data.vertices)))
    if vert_indices:
        vg.add(vert_indices, 1.0, "REPLACE")


def _get_vertex_group_indices(obj, vg_name):
    vg = obj.vertex_groups.get(vg_name)
    if vg is None:
        return []
    vg_idx = vg.index
    return [
        v.index
        for v in obj.data.vertices
        if any(g.group == vg_idx for g in v.groups)
    ]


def _cleanup_part_vertex_groups(obj, vg_names):
    for vg_name in vg_names:
        vg = obj.vertex_groups.get(vg_name)
        if vg is not None:
            obj.vertex_groups.remove(vg)


def join_objects(objs, name):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    result = bpy.context.active_object
    result.name = name
    return result


def build_from_json(json_path):
    if "*" in json_path or "?" in json_path:
        for path in sorted(glob.glob(json_path)):
            build_from_json(path)
        return

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    kol = prim.get_or_create_collection(data.get("koleksi", "AsetJSON"))

    json_dir = os.path.dirname(os.path.abspath(json_path))
    materials = {}
    textured_materials = set()
    for mat_name, mat_spec in data.get("material", {}).items():
        tex_path = mat_spec.get("texture")
        if tex_path and not os.path.isabs(tex_path):
            tex_path = os.path.normpath(os.path.join(json_dir, tex_path))
        if tex_path:
            textured_materials.add(mat_name)
        materials[mat_name] = prim.create_material(
            mat_name,
            rgba=tuple(mat_spec["rgba"]),
            roughness=mat_spec.get("roughness", 0.5),
            metallic=mat_spec.get("metallic", 0.0),
            emission=tuple(mat_spec["emission"]) if "emission" in mat_spec else None,
            emission_strength=mat_spec.get("emission_strength", 0.0),
            texture=tex_path,
            uv_scale=tuple(mat_spec["uv_scale"]) if "uv_scale" in mat_spec else None,
        )

    for entry in data.get("objek", []):
        created_parts = []
        part_vg_map = {}
        part_vg_names = []
        connections = entry.get("connections", [])

        for idx, part in enumerate(entry.get("parts", [])):
            spec = dict(part)
            prim_type = spec.pop("type")
            builder_fn = PRIMITIVE_BUILDERS.get(prim_type)
            if builder_fn is None:
                raise ValueError(f"Tipe primitif tidak dikenal: {prim_type!r}")

            mat_name = spec.pop("material", None)
            if mat_name is not None:
                spec["material"] = materials[mat_name]
            part_col_name = spec.pop("koleksi", None)
            spec["collection"] = prim.get_or_create_collection(part_col_name) if part_col_name else kol

            if "location" in spec:
                spec["location"] = tuple(spec["location"])
            if "rotation_deg" in spec:
                spec["rotation_deg"] = tuple(spec["rotation_deg"])
            if "scale" in spec:
                spec["scale"] = tuple(spec["scale"])

            delete_indices = spec.pop("delete_faces", None)
            delete_dirs = spec.pop("delete_face_dirs", None)
            bevel_spec = spec.pop("bevel", None)

            obj = builder_fn(**spec)

            if bevel_spec is not None:
                if isinstance(bevel_spec, (int, float)):
                    prim.bevel_mesh(obj, width=float(bevel_spec))
                elif isinstance(bevel_spec, dict):
                    prim.bevel_mesh(
                        obj,
                        width=bevel_spec.get("width", 0.1),
                        segments=bevel_spec.get("segments", 2),
                        affect=bevel_spec.get("affect", "EDGES"),
                        clamp_overlap=bevel_spec.get("clamp_overlap", True),
                    )

            if delete_indices or delete_dirs:
                prim.delete_faces(obj, face_indices=delete_indices, directions=delete_dirs)

            if entry.get("join") and connections:
                vg_name = f"__part_{idx}"
                _tag_part_vertex_group(obj, vg_name)
                part_vg_names.append(vg_name)
                part_vg_map[idx] = vg_name
                part_vg_map[str(idx)] = vg_name
                if "name" in part:
                    part_vg_map[part["name"]] = vg_name

            created_parts.append(obj)

        if entry.get("join") and created_parts:
            final_obj = join_objects(created_parts, entry["name"])

            for conn in connections:
                from_ref = conn.get("from")
                to_ref = conn.get("to")
                part_a_verts = (
                    _get_vertex_group_indices(final_obj, part_vg_map[from_ref])
                    if from_ref is not None and from_ref in part_vg_map
                    else None
                )
                part_b_verts = (
                    _get_vertex_group_indices(final_obj, part_vg_map[to_ref])
                    if to_ref is not None and to_ref in part_vg_map
                    else None
                )
                prim.connect_parts(
                    final_obj,
                    part_a_verts=part_a_verts,
                    part_b_verts=part_b_verts,
                    mode=conn.get("mode", "bridge"),
                    dir_a=conn.get("from_dir"),
                    dir_b=conn.get("to_dir"),
                    edge_indices=conn.get("edges"),
                    vertex_indices=conn.get("vertices"),
                    use_pairs=conn.get("use_pairs", False),
                    use_merge=conn.get("use_merge", False),
                    twist_offset=conn.get("twist_offset", 0),
                )

            if part_vg_names:
                _cleanup_part_vertex_groups(final_obj, part_vg_names)

            uv_mode = entry.get("uv_project")
            uses_texture = any(p.get("material") in textured_materials for p in entry.get("parts", []))
            if uv_mode is False:
                pass
            elif uv_mode:
                prim.uv_project(final_obj, mode=uv_mode)
            elif uses_texture:
                prim.uv_project(final_obj, mode="smart")

            bpy.ops.object.select_all(action="DESELECT")
            final_obj.select_set(True)
            bpy.context.view_layer.objects.active = final_obj
            bpy.ops.object.transform_apply(location=True)

            if "location" in entry:
                final_obj.location = tuple(entry["location"])
            if "rotation_deg" in entry:
                rx, ry, rz = entry["rotation_deg"]
                final_obj.rotation_euler = (math.radians(rx), math.radians(ry), math.radians(rz))
    
    for light_spec in data.get("lampu", []):
        spec = dict(light_spec)
        spec["collection"] = kol
        if "location" in spec:
            spec["location"] = tuple(spec["location"])
        if "rotation_deg" in spec:
            spec["rotation_deg"] = tuple(spec["rotation_deg"])
        if "color" in spec:
            spec["color"] = tuple(spec["color"])
        prim.add_light(**spec)
 
if __name__ == "__main__":
    json_path = r"D:\gdt\3Dlearn\Tubes\assets\script\dataset\asset\*.json"
    build_from_json(json_path)