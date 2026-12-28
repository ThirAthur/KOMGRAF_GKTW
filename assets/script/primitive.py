import bpy
import math
import bmesh
from mathutils import Vector


def _to_radians(rotation_deg):
    return (
        math.radians(rotation_deg[0]),
        math.radians(rotation_deg[1]),
        math.radians(rotation_deg[2]),
    )


def _finalize_object(obj, name, scale, material=None, collection=None):
    obj.name = name
    if scale != (1.0, 1.0, 1.0):
        obj.scale = Vector(scale)
        bpy.ops.object.transform_apply(scale=True)
    if material is not None:
        if len(obj.data.materials) == 0:
            obj.data.materials.append(material)
        else:
            obj.data.materials[0] = material
    if collection is not None:
        for col in list(obj.users_collection):
            col.objects.unlink(obj)
        collection.objects.link(obj)
    return obj


def get_or_create_collection(name):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def create_material(
    name,
    rgba,
    roughness=0.5,
    metallic=0.0,
    emission=None,
    emission_strength=0.0,
    texture=None,
    uv_scale=None,
):
    if name in bpy.data.materials:
        mat = bpy.data.materials[name]
    else:
        mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = roughness
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = metallic
        if emission and emission_strength > 0.0:
            em_input = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
            if em_input:
                em_input.default_value = emission
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = emission_strength
        if texture:
            tex_img = nodes.get("Image Texture") or nodes.new(type="ShaderNodeTexImage")
            tex_img.image = bpy.data.images.load(texture, check_existing=True)
            tex_coord = nodes.get("Texture Coordinate") or nodes.new(type="ShaderNodeTexCoord")

            if uv_scale is not None:
                mapping = nodes.get("Mapping") or nodes.new(type="ShaderNodeMapping")
                sx, sy = uv_scale[0], uv_scale[1]
                mapping.inputs["Scale"].default_value = (sx, sy, 1.0)
                links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])
                links.new(mapping.outputs["Vector"], tex_img.inputs["Vector"])
            else:
                links.new(tex_coord.outputs["UV"], tex_img.inputs["Vector"])

            links.new(tex_img.outputs["Color"], bsdf.inputs["Base Color"])
    mat.diffuse_color = rgba
    return mat


def uv_project(obj, mode="smart", angle_limit_deg=66.0, island_margin=0.02):
    """Ensure the object has a UV map and unwrap all faces."""
    if not obj or obj.type != "MESH":
        return obj
    if not obj.data.uv_layers:
        obj.data.uv_layers.new(name="UVMap")

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")

    proj = (mode or "smart").lower()
    if proj == "cube":
        bpy.ops.uv.cube_project()
    elif proj == "cylinder":
        bpy.ops.uv.cylinder_project()
    elif proj == "sphere":
        bpy.ops.uv.sphere_project()
    elif proj == "unwrap":
        bpy.ops.uv.unwrap(margin=island_margin)
    else:
        bpy.ops.uv.smart_project(
            angle_limit=math.radians(angle_limit_deg),
            island_margin=island_margin,
        )

    bpy.ops.object.mode_set(mode="OBJECT")
    return obj

def delete_faces(obj, face_indices=None, directions=None):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()

    targets = set()

    if face_indices:
        for idx in face_indices:
            if 0 <= idx < len(bm.faces):
                targets.add(bm.faces[idx])

    if directions:
        dir_checks = {
            "top": lambda n: n.z > 0.9,
            "bottom": lambda n: n.z < -0.9,
            "front": lambda n: n.y < -0.9,
            "back": lambda n: n.y > 0.9,
            "left": lambda n: n.x < -0.9,
            "right": lambda n: n.x > 0.9,
        }
        for d in directions:
            check = dir_checks.get(d)
            if check:
                for f in bm.faces:
                    if check(f.normal):
                        targets.add(f)

    if targets:
        bmesh.ops.delete(bm, geom=list(targets), context="FACES")
        bm.to_mesh(obj.data)
        obj.data.update()

    bm.free()
    return obj


def bevel_mesh(obj, width=0.1, segments=2, affect="EDGES", clamp_overlap=True):
    """Bevel edges or vertices of an object's mesh."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    affect_mode = (affect or "EDGES").upper()
    geom = list(bm.verts) if affect_mode == "VERTICES" else list(bm.edges)
    if geom and width > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=geom,
            offset=width,
            segments=segments,
            affect=affect_mode,
            clamp_overlap=clamp_overlap,
        )
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        obj.data.update()
    bm.free()
    return obj


def _extract_boundary_loops(edges):
    """Group boundary BMEdges into connected loops."""
    remaining = set(edges)
    loops = []
    while remaining:
        start = next(iter(remaining))
        loop = []
        stack = [start]
        remaining.remove(start)
        while stack:
            edge = stack.pop()
            loop.append(edge)
            for v in edge.verts:
                for other in v.link_edges:
                    if other in remaining:
                        remaining.remove(other)
                        stack.append(other)
        loops.append(loop)
    return loops


def _loop_centroid(loop):
    verts = {v for e in loop for v in e.verts}
    if not verts:
        return Vector((0.0, 0.0, 0.0))
    return sum((v.co for v in verts), Vector((0.0, 0.0, 0.0))) / len(verts)


def _pick_boundary_loop(part_edges, part_center, target_center, direction=None):
    boundary_edges = [e for e in part_edges if e.is_boundary]
    if not boundary_edges:
        return []
    loops = _extract_boundary_loops(boundary_edges)
    if len(loops) == 1:
        return loops[0]

    dir_vectors = {
        "top": Vector((0.0, 0.0, 1.0)),
        "bottom": Vector((0.0, 0.0, -1.0)),
        "front": Vector((0.0, -1.0, 0.0)),
        "back": Vector((0.0, 1.0, 0.0)),
        "left": Vector((-1.0, 0.0, 0.0)),
        "right": Vector((1.0, 0.0, 0.0)),
    }
    if direction and direction in dir_vectors:
        dvec = dir_vectors[direction]
        return max(loops, key=lambda lp: (_loop_centroid(lp) - part_center).dot(dvec))

    return min(loops, key=lambda lp: (_loop_centroid(lp) - target_center).length)


def _order_loop_verts(loop_edges):
    """Return an ordered list of BMVerts along a single closed or open edge loop."""
    if not loop_edges:
        return []
    adj = {}
    for e in loop_edges:
        v0, v1 = e.verts[0], e.verts[1]
        adj.setdefault(v0, []).append(v1)
        adj.setdefault(v1, []).append(v0)

    start = loop_edges[0].verts[0]
    for v, nbrs in adj.items():
        if len(nbrs) == 1:
            start = v
            break

    ordered = [start]
    visited = {start}
    curr = start
    while True:
        next_v = None
        for nbr in adj.get(curr, []):
            if nbr not in visited:
                next_v = nbr
                break
        if next_v is None:
            break
        ordered.append(next_v)
        visited.add(next_v)
        curr = next_v
    return ordered


def _bridge_two_loops_bmesh(bm, loop_a, loop_b, twist_offset=0):
    """Directly bridge two edge loops in bmesh with quad/tri faces."""
    verts_a = _order_loop_verts(loop_a)
    verts_b = _order_loop_verts(loop_b)
    if len(verts_a) < 2 or len(verts_b) < 2:
        return []

    if len(verts_a) == len(verts_b):
        n = len(verts_a)
        best_score = None
        best_b = verts_b
        for candidate in (verts_b, list(reversed(verts_b))):
            for shift in range(n):
                score = sum(
                    (verts_a[i].co - candidate[(i + shift) % n].co).length_squared
                    for i in range(n)
                )
                if best_score is None or score < best_score:
                    best_score = score
                    best_b = candidate[shift:] + candidate[:shift]

        if twist_offset:
            t = twist_offset % n
            best_b = best_b[t:] + best_b[:t]

        created_faces = []
        for i in range(n):
            v0 = verts_a[i]
            v1 = verts_a[(i + 1) % n]
            v2 = best_b[(i + 1) % n]
            v3 = best_b[i]
            try:
                f = bm.faces.new((v0, v1, v2, v3))
                created_faces.append(f)
            except ValueError:
                pass
        return created_faces

    na, nb = len(verts_a), len(verts_b)
    best_score = None
    best_b = verts_b
    for candidate in (verts_b, list(reversed(verts_b))):
        for shift in range(nb):
            rotated = candidate[shift:] + candidate[:shift]
            score = sum(
                (verts_a[i].co - rotated[(i * nb) // na].co).length_squared
                for i in range(na)
            )
            if best_score is None or score < best_score:
                best_score = score
                best_b = rotated

    created_faces = []
    ia, ib = 0, 0
    while ia < na or ib < nb:
        va0 = verts_a[ia % na]
        vb0 = best_b[ib % nb]
        advance_a = (ia + 1) / na <= (ib + 1) / nb if ia < na else False
        if ib >= nb:
            advance_a = True
        if advance_a:
            va1 = verts_a[(ia + 1) % na]
            try:
                created_faces.append(bm.faces.new((va0, va1, vb0)))
            except ValueError:
                pass
            ia += 1
        else:
            vb1 = best_b[(ib + 1) % nb]
            try:
                created_faces.append(bm.faces.new((va0, vb1, vb0)))
            except ValueError:
                pass
            ib += 1
    return created_faces


def connect_parts(
    obj,
    part_a_verts=None,
    part_b_verts=None,
    mode="bridge",
    dir_a=None,
    dir_b=None,
    edge_indices=None,
    vertex_indices=None,
    use_pairs=False,
    use_merge=False,
    twist_offset=0,
):
    """Join two parts (or explicit vertices/edges) of a mesh with edges and/or new faces."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    mode = (mode or "bridge").lower()

    if mode == "bridge":
        if edge_indices:
            bridge_edges = [bm.edges[i] for i in edge_indices if 0 <= i < len(bm.edges)]
        else:
            if not part_a_verts or not part_b_verts:
                bm.free()
                raise ValueError("Mode 'bridge' memerlukan 'from' dan 'to' atau 'edges'.")

            set_a = {bm.verts[i] for i in part_a_verts if 0 <= i < len(bm.verts)}
            set_b = {bm.verts[i] for i in part_b_verts if 0 <= i < len(bm.verts)}

            center_a = sum((v.co for v in set_a), Vector((0.0, 0.0, 0.0))) / max(len(set_a), 1)
            center_b = sum((v.co for v in set_b), Vector((0.0, 0.0, 0.0))) / max(len(set_b), 1)

            edges_a = [e for e in bm.edges if e.verts[0] in set_a and e.verts[1] in set_a]
            edges_b = [e for e in bm.edges if e.verts[0] in set_b and e.verts[1] in set_b]

            loop_a = _pick_boundary_loop(edges_a, center_a, center_b, dir_a)
            loop_b = _pick_boundary_loop(edges_b, center_b, center_a, dir_b)

            if not loop_a or not loop_b:
                bm.free()
                raise ValueError(
                    "Tidak ditemukan boundary edge loop terbuka pada salah satu part. "
                    "Hapus face terlebih dahulu dengan 'delete_faces' atau 'delete_face_dirs'."
                )
            bridge_edges = loop_a + loop_b

        if not edge_indices and not use_pairs and not use_merge:
            _bridge_two_loops_bmesh(bm, loop_a, loop_b, twist_offset=twist_offset)
        else:
            res = bmesh.ops.bridge_loops(
                bm,
                edges=bridge_edges,
                use_pairs=use_pairs,
                use_merge=use_merge,
                twist_offset=twist_offset,
            )
            if not res.get("faces") and not edge_indices:
                _bridge_two_loops_bmesh(bm, loop_a, loop_b, twist_offset=twist_offset)

        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    elif mode == "face":
        geom = []
        if vertex_indices:
            geom.extend(bm.verts[i] for i in vertex_indices if 0 <= i < len(bm.verts))
        if edge_indices:
            geom.extend(bm.edges[i] for i in edge_indices if 0 <= i < len(bm.edges))
        if not geom and part_a_verts and part_b_verts:
            set_a = {bm.verts[i] for i in part_a_verts if 0 <= i < len(bm.verts)}
            set_b = {bm.verts[i] for i in part_b_verts if 0 <= i < len(bm.verts)}
            center_a = sum((v.co for v in set_a), Vector((0.0, 0.0, 0.0))) / max(len(set_a), 1)
            center_b = sum((v.co for v in set_b), Vector((0.0, 0.0, 0.0))) / max(len(set_b), 1)
            edges_a = [e for e in bm.edges if e.verts[0] in set_a and e.verts[1] in set_a]
            edges_b = [e for e in bm.edges if e.verts[0] in set_b and e.verts[1] in set_b]
            geom.extend(_pick_boundary_loop(edges_a, center_a, center_b, dir_a))
            geom.extend(_pick_boundary_loop(edges_b, center_b, center_a, dir_b))
        if not geom:
            bm.free()
            raise ValueError("Mode 'face' memerlukan 'vertices', 'edges', atau 'from' dan 'to'.")
        bmesh.ops.contextual_create(bm, geom=geom)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    elif mode == "edge":
        if not vertex_indices or len(vertex_indices) < 2:
            bm.free()
            raise ValueError("Mode 'edge' memerlukan minimal 2 indeks pada 'vertices'.")
        for i in range(len(vertex_indices) - 1):
            v1 = bm.verts[vertex_indices[i]]
            v2 = bm.verts[vertex_indices[i + 1]]
            if bm.edges.get((v1, v2)) is None:
                bm.edges.new((v1, v2))

    else:
        bm.free()
        raise ValueError(f"Mode koneksi tidak dikenal: {mode!r}")

    bm.to_mesh(obj.data)
    obj.data.update()
    bm.free()
    return obj

def add_light(
    name="Light",
    light_type="POINT",
    location=(0.0, 0.0, 3.0),
    rotation_deg=(0.0, 0.0, 0.0),
    energy=100.0,
    color=(1.0, 1.0, 1.0),
    radius=0.25,
    spot_size_deg=45.0,
    spot_blend=0.15,
    size=1.0,
    collection=None,
):
    light_data = bpy.data.lights.new(name=f"{name}_Data", type=light_type.upper())
    light_data.energy = energy
    light_data.color = color

    lt = light_type.upper()
    if lt in {"POINT", "SPOT"}:
        light_data.shadow_soft_size = radius
    if lt == "SPOT":
        light_data.spot_size = math.radians(spot_size_deg)
        light_data.spot_blend = spot_blend
    if lt == "AREA":
        light_data.size = size

    light_obj = bpy.data.objects.new(name=name, object_data=light_data)
    light_obj.location = location
    light_obj.rotation_euler = _to_radians(rotation_deg)

    if collection is not None:
        collection.objects.link(light_obj)
    else:
        bpy.context.scene.collection.objects.link(light_obj)

    return light_obj


def add_plane(name="Plane", size=2.0, location=(0.0, 0.0, 0.0), rotation_deg=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), material=None, collection=None):
    bpy.ops.mesh.primitive_plane_add(size=size, location=location, rotation=_to_radians(rotation_deg))
    return _finalize_object(bpy.context.active_object, name, scale, material, collection)


def add_cube(name="Cube", size=1.0, location=(0.0, 0.0, 0.0), rotation_deg=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), material=None, collection=None):
    bpy.ops.mesh.primitive_cube_add(size=size, location=location, rotation=_to_radians(rotation_deg))
    return _finalize_object(bpy.context.active_object, name, scale, material, collection)


def add_circle(name="Circle", vertices=32, radius=1.0, fill_type="NOTHING", location=(0.0, 0.0, 0.0), rotation_deg=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), material=None, collection=None):
    bpy.ops.mesh.primitive_circle_add(vertices=vertices, radius=radius, fill_type=fill_type, location=location, rotation=_to_radians(rotation_deg))
    return _finalize_object(bpy.context.active_object, name, scale, material, collection)


def add_uv_sphere(name="UVSphere", segments=32, ring_count=16, radius=1.0, location=(0.0, 0.0, 0.0), rotation_deg=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), material=None, collection=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=ring_count, radius=radius, location=location, rotation=_to_radians(rotation_deg))
    return _finalize_object(bpy.context.active_object, name, scale, material, collection)


def add_ico_sphere(name="IcoSphere", subdivisions=2, radius=1.0, location=(0.0, 0.0, 0.0), rotation_deg=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), material=None, collection=None):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=subdivisions, radius=radius, location=location, rotation=_to_radians(rotation_deg))
    return _finalize_object(bpy.context.active_object, name, scale, material, collection)


def add_cylinder(name="Cylinder", vertices=16, radius=1.0, depth=2.0, end_fill_type="NGON", location=(0.0, 0.0, 0.0), rotation_deg=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), material=None, collection=None):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, end_fill_type=end_fill_type, location=location, rotation=_to_radians(rotation_deg))
    return _finalize_object(bpy.context.active_object, name, scale, material, collection)


def add_cone(name="Cone", vertices=16, radius1=1.0, radius2=0.0, depth=2.0, end_fill_type="NGON", location=(0.0, 0.0, 0.0), rotation_deg=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), material=None, collection=None):
    bpy.ops.mesh.primitive_cone_add(vertices=vertices, radius1=radius1, radius2=radius2, depth=depth, end_fill_type=end_fill_type, location=location, rotation=_to_radians(rotation_deg))
    return _finalize_object(bpy.context.active_object, name, scale, material, collection)


def add_torus(name="Torus", major_segments=24, minor_segments=12, major_radius=1.0, minor_radius=0.25, location=(0.0, 0.0, 0.0), rotation_deg=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), material=None, collection=None):
    bpy.ops.mesh.primitive_torus_add(
        major_segments=major_segments,
        minor_segments=minor_segments,
        major_radius=major_radius,
        minor_radius=minor_radius,
        location=location,
        rotation=_to_radians(rotation_deg),
    )
    return _finalize_object(bpy.context.active_object, name, scale, material, collection)