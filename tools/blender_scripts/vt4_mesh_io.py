#!/usr/bin/env python3
"""
Exact Vertex-Order Mesh I/O for Blender 4.2+ <-> VT4 .sdo Bridge.

Blender's built-in OBJ importer can split or reorder vertices along UV seams or
loose verts. This helper creates and updates `bpy.data.meshes` directly from
our JSON/OBJ vertex arrays so vertex index `i` in Blender is GUARANTEED 1:1
identical to vertex index `i` in the `.sdo` VertexBuffer stream.
"""
import math
import os
import re


def read_obj_exact(obj_path: str):
    """Read `v`, `vt`, `vn`, and `f v/vt/vn` triangles from an exported OBJ preserving exact vertex order."""
    verts = []
    uvs = []
    norms = []
    faces = []
    face_uvs = []
    with open(obj_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("v "):
                p = line.split()
                verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith("vt "):
                p = line.split()
                uvs.append((float(p[1]), float(p[2])))
            elif line.startswith("vn "):
                p = line.split()
                norms.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith("f "):
                tokens = line.split()[1:]
                tri_v = []
                tri_vt = []
                for tok in tokens:
                    sub = tok.split("/")
                    vi = int(sub[0]) - 1
                    vti = (int(sub[1]) - 1) if (len(sub) > 1 and sub[1]) else vi
                    tri_v.append(vi)
                    tri_vt.append(vti)
                if len(tri_v) >= 3:
                    # Fan-triangulate if needed (exported files are already triangles)
                    for k in range(1, len(tri_v) - 1):
                        a, b, c = tri_v[0], tri_v[k], tri_v[k + 1]
                        if a != b and b != c and a != c:
                            faces.append((a, b, c))
                            face_uvs.append((tri_vt[0], tri_vt[k], tri_vt[k + 1]))
    return verts, uvs, norms, faces, face_uvs


def write_obj_verts_preserving_topology(src_obj_path: str, dst_obj_path: str, new_verts, new_norms=None):
    """Write OBJ updating vertex positions (and optionally normals) while preserving exact vertex count, order, UVs, and faces."""
    v_idx = 0
    vn_idx = 0
    out_lines = []
    with open(src_obj_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("v "):
                x, y, z = new_verts[v_idx]
                out_lines.append(f"v {x:.6f} {y:.6f} {z:.6f}\n")
                v_idx += 1
            elif new_norms is not None and line.startswith("vn "):
                nx, ny, nz = new_norms[vn_idx]
                out_lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}\n")
                vn_idx += 1
            else:
                out_lines.append(line)
    if v_idx != len(new_verts):
        raise ValueError(f"Vertex count mismatch writing {dst_obj_path}: expected {v_idx}, got {len(new_verts)}")
    os.makedirs(os.path.dirname(os.path.abspath(dst_obj_path)), exist_ok=True)
    with open(dst_obj_path, "w", encoding="utf-8") as f:
        f.writelines(out_lines)


def load_obj_into_blender(name: str, obj_path: str, smooth_shade: bool = True):
    """Create a Blender Object/Mesh from `obj_path` with GUARANTEED 1:1 vertex index correspondence.

    Note: VT4 coordinates are (+X=left, +Y=up, +Z=forward) in decimeters (1 unit = 10 cm).
    Blender's Z-up space matches naturally if we map VT4 (x, y, z) -> Blender (x, -z, y).
    We apply the exact inverse (bx, bz, -by) when extracting evaluated vertices back to VT4.
    """
    import bpy

    verts, uvs, norms, faces, _face_uvs = read_obj_exact(obj_path)
    # Map VT4 (x, y_up, z_fwd) -> Blender (x, -z_fwd, y_up) so Z is UP and front faces -Y
    bl_verts = [(x, -z, y) for (x, y, z) in verts]

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(bl_verts, [], faces)
    mesh.validate(verbose=False)

    if len(mesh.vertices) != len(verts):
        raise RuntimeError(f"Mesh {name} vertex count changed during validate: {len(mesh.vertices)} vs {len(verts)}")

    # Populate UVMap per-loop using exact vertex_index (safe even if validate() drops degenerate strip tris)
    if uvs:
        uv_layer = mesh.uv_layers.new(name="UVMap")
        uv_data = uv_layer.data
        loops = mesh.loops
        n_uv = len(uvs)
        for li in range(len(loops)):
            vi = loops[li].vertex_index
            if vi < n_uv:
                uv_data[li].uv = uvs[vi]
        assert len(mesh.uv_layers) == 1

    # Outward winding safeguard: check polygon normals against original vertex normals mapped (nx, -nz, ny)
    mesh.update()
    if norms and len(mesh.polygons) > 0:
        bl_norms = [(nx, -nz, ny) for (nx, ny, nz) in norms]
        dot_sum = 0.0
        n_checked = 0
        for poly in mesh.polygons:
            if len(poly.vertices) < 3:
                continue
            v0 = poly.vertices[0]
            if v0 < len(bl_norms):
                pn = poly.normal
                on = bl_norms[v0]
                dot_sum += pn.x * on[0] + pn.y * on[1] + pn.z * on[2]
                n_checked += 1
        if n_checked > 0 and (dot_sum / n_checked) < 0.0:
            mesh.flip_normals()
            mesh.update()

    if smooth_shade:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj["vt4_coord_mode"] = "Z_UP_NEG_Z_FWD"
    return obj, len(verts)


def extract_blender_verts_vt4(obj, evaluated: bool = True):
    """Extract vertex coordinates back to VT4 (+X, +Y_up, +Z_fwd) in exact vertex index order."""
    import bpy

    if evaluated:
        deps = bpy.context.evaluated_depsgraph_get()
        eval_obj = obj.evaluated_get(deps)
        mesh = eval_obj.to_mesh()
        coords = [(v.co.x, v.co.z, -v.co.y) for v in mesh.vertices]
        eval_obj.to_mesh_clear()
        return coords
    return [(v.co.x, v.co.z, -v.co.y) for v in obj.data.vertices]
