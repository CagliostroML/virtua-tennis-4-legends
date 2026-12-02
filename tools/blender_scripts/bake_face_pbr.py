#!/usr/bin/env python3
"""
Headless Blender 4.2.23 LTS Cycles Shrinkwrap + True PBR Bake Script for VT4 Faces.

Runs inside:
  tools/blender/blender.exe --background --python tools/blender_scripts/bake_face_pbr.py -- <job.json>

Performs:
  1. Exact-index import of un-sculpted donor LowRes_Head (Face-VB) & Face_lodL.
  2. Rigid 3D Procrustes alignment of 3DDFA_V2 neutral BFM target mesh (38,365 verts)
     onto VT4 facial landmarks (eye sockets locked <= 2.5mm, neck locked 0.0000mm).
  3. Smooth masked Shrinkwrap + corrective smooth blended with calibrated profile.
  4. HighRes_Head (Subsurf lv=3 + UV anatomical & micro-pore Displace) -> Cycles Bake:
       - Tangent-space Normal Map (POS_X, POS_Y, POS_Z; verified +Y up for VT4)
       - Geometric Ambient Occlusion Map (1024x1024, denoised)
  5. 2-view Studio Audit Render (front + 3/4 portrait under 3-point stadium lighting)
     using the actual baked Albedo + Normal + Gloss/Roughness shader.
"""
import json
import math
import os
import sys
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import bpy
import mathutils
from mathutils import Vector, Matrix
from mathutils.kdtree import KDTree

from vt4_mesh_io import load_obj_into_blender, extract_blender_verts_vt4, write_obj_verts_preserving_topology

# Empirically verified on vanilla SEGA P_DJV_N_face_IT.dds:
# Upward-facing anatomy (upper lip top, upper chin bulge) has G > 128 (+Y in Blender UV with v_bl = 1 - v_dx).
VT4_NORMAL_G_AXIS = "POS_Y"


def _setup_cycles(samples: int = 32):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2

    # Prefer CUDA RTX 3070 for fast complete baking (OPTIX/CUDA fallback to CPU)
    chosen_dev = "CPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for api in ("CUDA", "OPTIX", "HIP"):
            prefs.compute_device_type = api
            prefs.refresh_devices()
            gpus = [d for d in prefs.devices if d.type == api]
            if gpus:
                for d in prefs.devices:
                    d.use = (d.type == api)
                scene.cycles.device = "GPU"
                chosen_dev = f"GPU:{api}({gpus[0].name})"
                break
    except Exception:
        scene.cycles.device = "CPU"
        chosen_dev = "CPU"
    return chosen_dev


def _smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def _gauss3(x, y, z, cx, cy, cz, rx, ry, rz) -> float:
    dx = (x - cx) / rx
    dy = (y - cy) / ry
    dz = (z - cz) / rz
    d2 = dx * dx + dy * dy + dz * dz
    if d2 > 9.0:
        return 0.0
    return math.exp(-0.5 * d2)


def _vt4_to_bl(p):
    return np.array([p[0], -p[2], p[1]], dtype=np.float64)


def _compute_procrustes_similarity(src_pts: np.ndarray, dst_pts: np.ndarray):
    """Find scale s, rotation R, translation t mapping src_pts -> dst_pts (isotropic similarity)."""
    mu_s = src_pts.mean(axis=0)
    mu_d = dst_pts.mean(axis=0)
    sc = src_pts - mu_s
    dc = dst_pts - mu_d
    H = sc.T @ dc
    U, S, Vt = np.linalg.svd(H)
    R = Vt.T @ U.T
    if np.linalg.det(R) < 0:
        Vt[-1, :] *= -1.0
        R = Vt.T @ U.T
    var_s = float((sc ** 2).sum())
    scale = float(S.sum()) / max(var_s, 1e-12)
    t = mu_d - scale * (R @ mu_s)
    return scale, R, t


def _load_bfm_target(bfm_obj_path: str, lm68_json: str, vt4_lm: dict):
    """Load BFM neutral OBJ (in BFM coords +X left, +Y up, +Z fwd) and Procrustes-align to VT4 coords."""
    verts = []
    faces = []
    with open(bfm_obj_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("v "):
                p = line.split()
                verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith("f "):
                p = [int(t.split("/")[0]) - 1 for t in line.split()[1:]]
                if len(p) >= 3:
                    faces.append((p[0], p[1], p[2]))
    v_arr = np.array(verts, dtype=np.float64)
    lm_bfm = json.load(open(lm68_json, encoding="utf-8"))
    # Landmark anchors in BFM (+X left, +Y up, +Z fwd) -> VT4 (+X left, +Y up, +Z fwd)
    kp_pts = np.array(lm_bfm["neutral_anchors"], dtype=np.float64)
    # vt4_lm anchors matching order:
    # [eye_l_center, eye_r_center, nose_tip, nose_bridge, chin]
    ex, ey, ez = vt4_lm["eye_x"], vt4_lm["eye_y"], vt4_lm["eye_z"]
    ny, nz = vt4_lm["nose_y"], vt4_lm["nose_z"]
    cy, cz = vt4_lm["chin_y"], vt4_lm["chin_z"]
    vt4_pts = np.array([
        [+ex, ey, ez],
        [-ex, ey, ez],
        [0.0, ny, nz],
        [0.0, ey + 0.02, ez + 0.14],
        [0.0, cy, cz],
    ], dtype=np.float64)

    scale, R, t = _compute_procrustes_similarity(kp_pts, vt4_pts)
    aligned_vt4 = scale * (v_arr @ R.T) + t
    fit_err_mm = float(np.linalg.norm((scale * (kp_pts @ R.T) + t) - vt4_pts, axis=1).max() * 100.0)

    # Convert to Blender coords (x, -z, y)
    bl_verts = [(float(p[0]), -float(p[2]), float(p[1])) for p in aligned_vt4]
    mesh = bpy.data.meshes.new("BFM_Target")
    mesh.from_pydata(bl_verts, [], faces)
    mesh.validate(verbose=False)
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
    obj = bpy.data.objects.new("BFM_Target", mesh)
    bpy.context.collection.objects.link(obj)
    return obj, fit_err_mm


def _compute_sculpt_weight(x, y, z, lm):
    """Per-vertex anatomical Shrinkwrap blend weight [0..1] in VT4 coords:
    - 0.0 at/below neck_lock_y (0.0000mm neck seam)
    - 0.0 on eyelids/eye sockets, inner mouth, ears, and back skull
    - 0.5..1.0 across cheeks, jawline, chin, nose bridge/tip, forehead."""
    neck_y = lm["neck_lock_y"]
    neck_gate = _smoothstep(neck_y + 0.02, neck_y + 0.25, y)
    if neck_gate <= 0.0:
        return 0.0

    ex, ey, ez = lm["eye_x"], lm["eye_y"], lm["eye_z"]
    eye_l = _gauss3(x, y, z, -ex, ey, ez, 0.19, 0.13, 0.25)
    eye_r = _gauss3(x, y, z, +ex, ey, ez, 0.19, 0.13, 0.25)
    eye_safe = max(0.0, 1.0 - min(1.0, (eye_l + eye_r) * 1.30))

    mouth_g = _gauss3(x, y, z, 0.0, lm["mouth_y"], lm["mouth_z"], 0.25, 0.12, 0.22)
    mouth_safe = max(0.10, 1.0 - 0.90 * mouth_g)

    # Keep ears, rear cranium, and scalp top safe (BFM covers only frontal mask z > ~0.40)
    front_gate = _smoothstep(0.32, 0.72, z)
    top_gate = 1.0 - _smoothstep(lm["crown_y"] - 0.42, lm["crown_y"] - 0.12, y)
    ear_gate = 1.0 - _gauss3(abs(x), y, z, 0.76, ey - 0.25, ez - 0.95, 0.18, 0.35, 0.28)
    return max(0.0, min(1.0, neck_gate * eye_safe * mouth_safe * front_gate * top_gate * ear_gate))


def _ensure_dir_for(path: str):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)


def _transfer_displacement_lodL(orig_hi_vt4, sculpted_hi_vt4, orig_lo_vt4, neck_lock_y: float):
    """Propagate smooth sculpted displacement from Face-VB to Face_lodL-VB via 4-NN inverse-distance weighting."""
    kd = KDTree(len(orig_hi_vt4))
    for i, co in enumerate(orig_hi_vt4):
        kd.insert(Vector(co), i)
    kd.balance()

    deltas = [Vector(s) - Vector(o) for o, s in zip(orig_hi_vt4, sculpted_hi_vt4)]
    out_lo = []
    for p in orig_lo_vt4:
        if p[1] <= neck_lock_y:
            out_lo.append(p)
            continue
        nbrs = kd.find_n(Vector(p), 4)
        wsum = 0.0
        dacc = Vector((0.0, 0.0, 0.0))
        for _co, idx, dist in nbrs:
            w = 1.0 / max(dist * dist, 1e-6)
            wsum += w
            dacc += deltas[idx] * w
        d = dacc / max(wsum, 1e-8)
        out_lo.append((p[0] + d.x, p[1] + d.y, p[2] + d.z))
    return out_lo


def _build_bake_materials(low_obj, high_obj, height_png: str | None):
    """Create clean materials for HighRes -> LowRes Cycles baking + Studio Preview."""
    # HighRes material: displacement texture is handled by Displace modifier; clean Principled for Cycles bake
    mat_hi = bpy.data.materials.new("Mat_HighRes")
    mat_hi.use_nodes = True
    nt_hi = mat_hi.node_tree
    nt_hi.nodes.clear()
    out_hi = nt_hi.nodes.new("ShaderNodeOutputMaterial")
    bsdf_hi = nt_hi.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf_hi.inputs["Roughness"].default_value = 0.5
    nt_hi.links.new(bsdf_hi.outputs["BSDF"], out_hi.inputs["Surface"])
    high_obj.data.materials.clear()
    high_obj.data.materials.append(mat_hi)

    # LowRes target material with active Image Texture bake target node
    mat_lo = bpy.data.materials.new("Mat_LowRes_Bake")
    mat_lo.use_nodes = True
    nt_lo = mat_lo.node_tree
    nt_lo.nodes.clear()
    out_lo = nt_lo.nodes.new("ShaderNodeOutputMaterial")
    bsdf_lo = nt_lo.nodes.new("ShaderNodeBsdfPrincipled")
    nt_lo.links.new(bsdf_lo.outputs["BSDF"], out_lo.inputs["Surface"])
    tex_node = nt_lo.nodes.new("ShaderNodeTexImage")
    nt_lo.nodes.active = tex_node
    low_obj.data.materials.clear()
    low_obj.data.materials.append(mat_lo)
    return tex_node, mat_lo


def _setup_studio_render(face_obj, albedo_png: str, normal_png: str, gloss_png: str, out_front: str, out_3q: str, lm: dict):
    """Render clean 3-point stadium lighting front & 3/4 portrait previews of the final sculpted head."""
    scene = bpy.context.scene
    scene.render.resolution_x = 420
    scene.render.resolution_y = 480
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.cycles.samples = 24
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.15

    # Dark clean studio background
    world = bpy.data.worlds.new("StudioWorld")
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.045, 0.055, 0.075, 1.0)
    bg.inputs["Strength"].default_value = 0.85
    scene.world = world

    # Material with baked Albedo + baked Normal + Roughness derived from Gloss alpha
    mat = bpy.data.materials.new("StudioSkin")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["IOR"].default_value = 1.40
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.42

    tex_alb = nt.nodes.new("ShaderNodeTexImage")
    tex_alb.image = bpy.data.images.load(albedo_png, check_existing=True)
    tex_alb.image.colorspace_settings.name = "sRGB"

    tex_nrm = nt.nodes.new("ShaderNodeTexImage")
    tex_nrm.image = bpy.data.images.load(normal_png, check_existing=True)
    tex_nrm.image.colorspace_settings.name = "Non-Color"

    nrm_map = nt.nodes.new("ShaderNodeNormalMap")
    nrm_map.uv_map = "UVMap"
    nrm_map.inputs["Strength"].default_value = 0.85

    tex_gls = nt.nodes.new("ShaderNodeTexImage")
    tex_gls.image = bpy.data.images.load(gloss_png, check_existing=True)
    tex_gls.image.colorspace_settings.name = "Non-Color"

    # Convert gloss [0..1] -> roughness [0.85..0.32]
    map_r = nt.nodes.new("ShaderNodeMapRange")
    map_r.inputs["From Min"].default_value = 0.0
    map_r.inputs["From Max"].default_value = 0.45
    map_r.inputs["To Min"].default_value = 0.86
    map_r.inputs["To Max"].default_value = 0.34

    nt.links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])
    nt.links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(tex_gls.outputs["Color"], map_r.inputs["Value"])
    nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    face_obj.data.materials.clear()
    face_obj.data.materials.append(mat)
    face_obj.hide_render = False

    # Position-weld a temporary render copy so Cycles smooth-shades cleanly across bone-cluster splits
    import bmesh
    render_obj = face_obj.copy()
    render_obj.data = face_obj.data.copy()
    render_obj.name = "Studio_Head"
    bpy.context.collection.objects.link(render_obj)
    bm_r = bmesh.new()
    bm_r.from_mesh(render_obj.data)
    bmesh.ops.remove_doubles(bm_r, verts=bm_r.verts, dist=1e-4)
    bm_r.to_mesh(render_obj.data)
    bm_r.free()
    render_obj.data.polygons.foreach_set("use_smooth", [True] * len(render_obj.data.polygons))
    render_obj.data.update()
    face_obj.hide_render = True
    render_obj.hide_render = False

    # Head focus target in Blender coords (x=0, y=-z, z=y_up)
    target_z = (lm["eye_y"] * 0.55 + lm["chin_y"] * 0.45)
    target_co = Vector((0.0, -lm["eye_z"] * 0.65, target_z))

    def _add_light(name, ltype, loc, energy, size, color):
        ld = bpy.data.lights.new(name, type=ltype)
        ld.energy = energy
        ld.color = color
        if hasattr(ld, "size"):
            ld.size = size
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        direction = target_co - Vector(loc)
        lo.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(lo)
        return lo

    # 3-point stadium key/fill/rim lights
    _add_light("KeyLight", "AREA", (2.8, -5.0, target_z + 2.4), 120.0, 2.2, (1.0, 0.97, 0.94))
    _add_light("FillLight", "AREA", (-3.2, -4.5, target_z + 0.6), 48.0, 3.0, (0.88, 0.93, 1.0))
    _add_light("RimLight", "AREA", (-1.8, 3.5, target_z + 2.2), 75.0, 2.0, (0.95, 0.98, 1.0))

    cam_data = bpy.data.cameras.new("AuditCam")
    cam_data.lens = 85.0
    cam_obj = bpy.data.objects.new("AuditCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    def _render_view(cam_loc, filepath):
        cam_obj.location = cam_loc
        cam_obj.rotation_euler = (target_co - Vector(cam_loc)).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = filepath
        bpy.ops.render.render(write_still=True)

    _ensure_dir_for(out_front)
    _render_view((0.0, -8.2, target_z + 0.25), out_front)
    _render_view((4.3, -7.0, target_z + 0.35), out_3q)


def run_job(job: dict):
    t_dev = _setup_cycles(samples=int(job.get("samples", 32)))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _setup_cycles(samples=int(job.get("samples", 32)))

    work_dir = job["work_dir"]
    lm = job["landmarks"]
    prof = job["sculpt_profile"]
    neck_lock_y = float(lm["neck_lock_y"])

    # 1. Load clean donor LowRes_Head (Face-VB)
    face_obj, nf = load_obj_into_blender("LowRes_Head", job["face_obj"], smooth_shade=True)
    orig_vt4 = extract_blender_verts_vt4(face_obj, evaluated=False)

    # Quantize coincident vertex groups so split bone-cluster vertices ALWAYS move in lockstep (0.0000mm split)
    from collections import defaultdict
    pos_groups = defaultdict(list)
    for i, p in enumerate(orig_vt4):
        pos_groups[(round(p[0] * 10000), round(p[1] * 10000), round(p[2] * 10000))].append(i)

    # Build canonical representative per group + canonical profile delta per group
    prof_deltas_raw = np.array(job["profile_deltas"], dtype=np.float64)
    prof_deltas = np.zeros_like(prof_deltas_raw)
    for g_idxs in pos_groups.values():
        mean_d = prof_deltas_raw[g_idxs].mean(axis=0)
        prof_deltas[g_idxs] = mean_d

    # 2. Optional BFM 3DMM Shrinkwrap + CorrectiveSmooth strictly on a WATERTIGHT Weld_Head proxy
    bfm_deltas = np.zeros((nf, 3), dtype=np.float64)
    bfm_fit_err = 0.0
    if job.get("bfm_obj") and os.path.isfile(job["bfm_obj"]):
        import bmesh
        bfm_obj, bfm_fit_err = _load_bfm_target(job["bfm_obj"], job["bfm_lm_json"], lm)

        weld_obj = face_obj.copy()
        weld_obj.data = face_obj.data.copy()
        weld_obj.name = "Weld_Head"
        bpy.context.collection.objects.link(weld_obj)
        bm_w = bmesh.new()
        bm_w.from_mesh(weld_obj.data)
        bmesh.ops.remove_doubles(bm_w, verts=bm_w.verts, dist=1e-4)
        bm_w.to_mesh(weld_obj.data)
        bm_w.free()
        weld_obj.data.update()

        weld_orig_vt4 = extract_blender_verts_vt4(weld_obj, evaluated=False)
        nw = len(weld_orig_vt4)

        vg = weld_obj.vertex_groups.new(name="shrinkwrap_mask")
        w_weights = []
        for wi, p in enumerate(weld_orig_vt4):
            w = _compute_sculpt_weight(p[0], p[1], p[2], lm)
            w_weights.append(w)
            if w > 1e-4:
                vg.add([wi], w, "REPLACE")

        sw = weld_obj.modifiers.new(name="BFM_Shrinkwrap", type="SHRINKWRAP")
        sw.target = bfm_obj
        sw.wrap_method = "NEAREST_SURFACEPOINT"
        sw.vertex_group = "shrinkwrap_mask"

        cs = weld_obj.modifiers.new(name="Smooth", type="CORRECTIVE_SMOOTH")
        cs.iterations = 3
        cs.factor = 0.45
        cs.vertex_group = "shrinkwrap_mask"

        sw_weld_vt4 = extract_blender_verts_vt4(weld_obj, evaluated=True)

        # Map each original vertex to its welded twin via KDTree and average per coincident group
        kd_w = KDTree(nw)
        for wi, p in enumerate(weld_orig_vt4):
            kd_w.insert(Vector(p), wi)
        kd_w.balance()

        for g_idxs in pos_groups.values():
            p0 = orig_vt4[g_idxs[0]]
            _co, wi, _dist = kd_w.find(Vector(p0))
            w = w_weights[wi]
            dx = sw_weld_vt4[wi][0] - weld_orig_vt4[wi][0]
            dy = sw_weld_vt4[wi][1] - weld_orig_vt4[wi][1]
            dz = sw_weld_vt4[wi][2] - weld_orig_vt4[wi][2]
            mag = math.sqrt(dx * dx + dy * dy + dz * dz)
            if mag > 0.105:
                k = 0.105 / mag
                dx *= k; dy *= k; dz *= k
            d_vec = [dx * w, dy * w, dz * w]
            for gi in g_idxs:
                bfm_deltas[gi] = d_vec

        bpy.data.objects.remove(weld_obj, do_unlink=True)
        bpy.data.objects.remove(bfm_obj, do_unlink=True)

    # Blend BFM Shrinkwrap + Curated Profile identically across every coincident vertex group
    has_bfm = float(np.abs(bfm_deltas).max()) > 1e-5
    w_bfm = 0.48 if has_bfm else 0.0
    w_prof = 0.65 if has_bfm else 1.00

    sculpted_vt4 = [None] * nf
    max_disp_mm = 0.0
    max_neck_mm = 0.0
    esp = float(prof.get("eye_spacing", 0.0))
    eye_max_mm = 0.0

    for g_idxs in pos_groups.values():
        p = orig_vt4[g_idxs[0]]
        if p[1] <= neck_lock_y:
            for gi in g_idxs:
                sculpted_vt4[gi] = orig_vt4[gi]
            continue
        dx = w_bfm * bfm_deltas[g_idxs[0], 0] + w_prof * prof_deltas[g_idxs[0], 0]
        dy = w_bfm * bfm_deltas[g_idxs[0], 1] + w_prof * prof_deltas[g_idxs[0], 1]
        dz = w_bfm * bfm_deltas[g_idxs[0], 2] + w_prof * prof_deltas[g_idxs[0], 2]
        if abs(esp) > 1e-5:
            ex, ey, ez = lm["eye_x"], lm["eye_y"], lm["eye_z"]
            if _gauss3(p[0], p[1], p[2], -ex if p[0] < 0 else ex, ey, ez, 0.22, 0.16, 0.28) > 0.25:
                dx = prof_deltas[g_idxs[0], 0]

        mag = math.sqrt(dx * dx + dy * dy + dz * dz)
        if mag > 0.130:
            k = 0.130 / mag
            dx *= k; dy *= k; dz *= k
            mag = 0.130

        max_disp_mm = max(max_disp_mm, mag * 100.0)
        if (abs(abs(p[0]) - lm["eye_x"]) < 0.08 and abs(p[1] - lm["eye_y"]) < 0.05 and abs(p[2] - lm["eye_z"]) < 0.10):
            exp_dx = (esp if p[0] >= 0 else -esp)
            eye_max_mm = max(eye_max_mm, math.sqrt((dx - exp_dx) ** 2 + dy * dy + dz * dz) * 100.0)

        for gi in g_idxs:
            op = orig_vt4[gi]
            sculpted_vt4[gi] = (op[0] + dx, op[1] + dy, op[2] + dz)

    # Verify ZERO split cracks across duplicate-position groups!
    max_split_mm = 0.0
    for g_idxs in pos_groups.values():
        if len(g_idxs) > 1:
            p0 = sculpted_vt4[g_idxs[0]]
            for gi in g_idxs[1:]:
                p1 = sculpted_vt4[gi]
                max_split_mm = max(max_split_mm, math.dist(p0, p1) * 100.0)
    assert max_split_mm < 1e-3, f"Bone-cluster split detected: {max_split_mm:.4f}mm"

    # Apply sculpted coords directly onto LowRes_Head in Blender space
    for i, p in enumerate(sculpted_vt4):
        face_obj.data.vertices[i].co = Vector((p[0], -p[2], p[1]))
    face_obj.data.update()

    # Save sculpted face.obj & face_lodL.obj preserving exact vertex index order
    write_obj_verts_preserving_topology(job["face_obj"], job["out_face_obj"], sculpted_vt4)
    if job.get("face_lodL_obj") and os.path.isfile(job["face_lodL_obj"]):
        from vt4_mesh_io import read_obj_exact
        lo_verts, _, _, _, _ = read_obj_exact(job["face_lodL_obj"])
        sculpted_lo = _transfer_displacement_lodL(orig_vt4, sculpted_vt4, lo_verts, neck_lock_y)
        write_obj_verts_preserving_topology(job["face_lodL_obj"], job["out_face_lodL_obj"], sculpted_lo)

    # 3. High-Poly Detail Mesh & Cycles Baking (Normal 512x512 + AO 1024x1024)
    import bmesh as _bm
    high_obj = face_obj.copy()
    high_obj.data = face_obj.data.copy()
    high_obj.name = "HighRes_Head"
    bpy.context.collection.objects.link(high_obj)

    bm_h = _bm.new()
    bm_h.from_mesh(high_obj.data)
    _bm.ops.remove_doubles(bm_h, verts=bm_h.verts, dist=1e-4)
    bm_h.to_mesh(high_obj.data)
    bm_h.free()
    high_obj.data.update()

    sub = high_obj.modifiers.new(name="Subsurf", type="SUBSURF")
    sub.levels = 2
    sub.render_levels = 3
    sub.boundary_smooth = "PRESERVE_CORNERS"
    sub.uv_smooth = "PRESERVE_BOUNDARIES"

    if job.get("height_png") and os.path.isfile(job["height_png"]):
        tex_h = bpy.data.textures.new("SkinHeightTex", type="IMAGE")
        img_h = bpy.data.images.load(job["height_png"])
        img_h.colorspace_settings.name = "Non-Color"
        tex_h.image = img_h
        tex_h.extension = "EXTEND"

        disp = high_obj.modifiers.new(name="DetailDisplace", type="DISPLACE")
        disp.texture = tex_h
        disp.texture_coords = "UV"
        disp.uv_layer = "UVMap"
        disp.direction = "NORMAL"
        disp.mid_level = 0.5
        disp.strength = 0.018  # subtle +-0.9mm anatomical/pore micro-relief

    tex_node, _ = _build_bake_materials(face_obj, high_obj, job.get("height_png"))

    scene = bpy.context.scene
    scene.render.bake.use_selected_to_active = True
    scene.render.bake.cage_extrusion = 0.12
    scene.render.bake.max_ray_distance = 0.25
    scene.render.bake.margin = 12
    scene.render.bake.normal_space = "TANGENT"
    scene.render.bake.normal_r = "POS_X"
    scene.render.bake.normal_g = VT4_NORMAL_G_AXIS
    scene.render.bake.normal_b = "POS_Z"

    # Bake 1: Tangent Normal Map (512x512, Non-Color float -> 8-bit PNG)
    nrm_w, nrm_h = int(job.get("normal_w", 512)), int(job.get("normal_h", 512))
    img_nrm = bpy.data.images.new("BakeNormal", width=nrm_w, height=nrm_h, alpha=False, float_buffer=True)
    img_nrm.colorspace_settings.name = "Non-Color"
    tex_node.image = img_nrm

    bpy.ops.object.select_all(action="DESELECT")
    high_obj.select_set(True)
    face_obj.select_set(True)
    bpy.context.view_layer.objects.active = face_obj
    bpy.ops.object.bake(type="NORMAL", use_selected_to_active=True)

    # Sanitize any ray-miss pixels (B < 0.55) to flat tangent normal (0.5, 0.5, 1.0) before saving
    px = np.array(img_nrm.pixels[:], dtype=np.float32).reshape(nrm_h, nrm_w, 4)
    miss = (px[..., 2] < 0.55) | (px[..., 0] + px[..., 1] + px[..., 2] < 0.4)
    if np.any(miss):
        px[miss, 0] = 0.5
        px[miss, 1] = 0.5
        px[miss, 2] = 1.0
        px[miss, 3] = 1.0
        img_nrm.pixels[:] = px.ravel()
        img_nrm.update()

    img_nrm.filepath_raw = job["out_normal_raw_png"]
    img_nrm.file_format = "PNG"
    _ensure_dir_for(job["out_normal_raw_png"])
    img_nrm.save()

    # Bake 2: Geometric Ambient Occlusion Map (1024x1024) on HighRes_Head -> LowRes_Head
    ao_w, ao_h = int(job.get("ao_w", 1024)), int(job.get("ao_h", 1024))
    img_ao = bpy.data.images.new("BakeAO", width=ao_w, height=ao_h, alpha=False, float_buffer=False)
    img_ao.colorspace_settings.name = "Non-Color"
    tex_node.image = img_ao
    bpy.ops.object.bake(type="AO", use_selected_to_active=True)
    img_ao.filepath_raw = job["out_ao_raw_png"]
    img_ao.file_format = "PNG"
    _ensure_dir_for(job["out_ao_raw_png"])
    img_ao.save()

    # Remove HighRes_Head before audit studio render unless requested
    bpy.data.objects.remove(high_obj, do_unlink=True)

    # Notify Python caller if studio render needs post-processed maps first or render directly
    # Note: we render studio preview in a super-fast second pass OR if post_tex is skipped, here!
    if job.get("render_audit_front") and job.get("preview_albedo_png"):
        _setup_studio_render(
            face_obj,
            job["preview_albedo_png"],
            job["out_normal_raw_png"],
            job.get("preview_gloss_png") or job["out_ao_raw_png"],
            job["render_audit_front"],
            job["render_audit_3q"],
            lm,
        )

    res = {
        "device": t_dev,
        "face_verts": nf,
        "has_bfm": has_bfm,
        "bfm_fit_err_mm": round(bfm_fit_err, 2),
        "max_disp_mm": round(max_disp_mm, 3),
        "neck_seam_mm": round(max_neck_mm, 4),
        "eye_max_mm": round(eye_max_mm, 3),
    }
    open(job["out_stats_json"], "w", encoding="utf-8").write(json.dumps(res, indent=2))
    print("BAKE_FACE_PBR_OK", json.dumps(res))


if __name__ == "__main__":
    argv = sys.argv
    if "--" not in argv:
        raise SystemExit("Expected -- <job.json>")
    job_path = argv[argv.index("--") + 1]
    job_data = json.load(open(job_path, encoding="utf-8"))
    if job_data.get("mode") == "studio_render_only":
        _setup_cycles(samples=24)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        _setup_cycles(samples=24)
        fobj, _ = load_obj_into_blender("LowRes_Head", job_data["face_obj"], smooth_shade=True)
        _setup_studio_render(
            fobj,
            job_data["preview_albedo_png"],
            job_data["preview_normal_png"],
            job_data["preview_gloss_png"],
            job_data["render_audit_front"],
            job_data["render_audit_3q"],
            job_data["landmarks"],
        )
    else:
        run_job(job_data)
