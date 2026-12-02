#!/usr/bin/env python3
"""
Full .sdo <-> .obj + DDS PBR Bridge for Virtua Tennis 4 Player Models.

Supports Head (Face, Face_lodL), Hair (Hair_fix / Hair_*), Body (Body, Body_lodL),
Wear, Pants, Eyes, Eyelashes, and Accessories across ALL 59 male & female models:
  - Automatic stream layout decoding from binary VertexBuffer `attrs`
  - Exact IB <-> VB stream matching (handles multi-stream Body-VB / Accessory-VB)
  - 100% preserved skinning bone indices & weights (bytes never touched)
  - Strict topological boundary + neck-seam locks (0.0000mm seam drift)
  - Smooth area-weighted normal recalculation & UV-aligned/rotation-tracked tangents
  - Round-trip DDS texture extraction & re-injection (DXT5 full mipmaps)

Usage:
  py tools/sdo_blender_bridge.py --inspect <in.sdo>
  py tools/sdo_blender_bridge.py --export <in.sdo> <out_dir>
  py tools/sdo_blender_bridge.py --import <in.sdo> <work_dir> <out.sdo>
  py tools/sdo_blender_bridge.py --test-roundtrip <in.sdo>
"""
import argparse
import json
import math
import os
import sys
import struct
import tempfile
import numpy as np
from PIL import Image

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

from vt4_archive import lzss_decompress
from compress_sega_lzss import lzss_compress_literal
from build_ee3_rackets import parse_vbs, parse_ibs
from update_custom_assets import parse_sdo_dds_slots, extract_slot_image, replace_sdo_tex
from sculpt_sdo_head import _strip_to_tris, detect_face_landmarks


TYPE_BYTES = {1: 1, 2: 2, 4: 4}


def decode_stream_layout(attrs: list[tuple[int, int]], stride: int) -> dict:
    """Decode exact field byte offsets directly from VertexBuffer stream `attrs`."""
    cur = 0
    layout = {
        "pos_off": None,
        "nrm_off": None,
        "col_off": None,
        "uv_off": None,
        "tan_off": None,
        "tail_off": None,
        "stride": stride,
    }
    for t, c in attrs:
        sz = TYPE_BYTES[t] * c
        if t == 4 and c == 3 and layout["pos_off"] is None:
            layout["pos_off"] = cur
        elif t == 2 and c == 4 and layout["nrm_off"] is None:
            layout["nrm_off"] = cur
        elif t == 2 and c == 2 and layout["uv_off"] is None:
            layout["uv_off"] = cur
        elif t == 1 and c == 4 and layout["uv_off"] is None and layout["col_off"] is None:
            layout["col_off"] = cur
        elif t == 2 and c == 4 and layout["uv_off"] is not None and layout["tan_off"] is None:
            layout["tan_off"] = cur
        elif layout["tail_off"] is None and (t == 1 and layout["uv_off"] is not None):
            layout["tail_off"] = cur
        cur += sz
    assert cur == stride, f"Decoded attr size {cur} != stride {stride}"
    return layout


def match_ib_for_stream(vbs_by_name: dict, ibs: list[dict], vb_name: str, stream_idx: int):
    """Match an exact IndexBuffer to `(vb_name, stream_idx)` cleanly for 1- or multi-stream VBs."""
    prefix = vb_name[:-3] if vb_name.endswith("-VB") else vb_name
    cands = [ib for ib in ibs if ib["short_name"].startswith(prefix + "-")]
    if not cands:
        # Case-insensitive fallback
        low = prefix.lower() + "-"
        cands = [ib for ib in ibs if ib["short_name"].lower().startswith(low)]
    if not cands:
        return None
    tag = f"-{stream_idx:04d}-IB"
    for ib in cands:
        if ib["short_name"].endswith(tag):
            return ib
    if len(vbs_by_name[vb_name]["streams"]) == 1:
        return cands[0]
    return cands[stream_idx] if stream_idx < len(cands) else None


def classify_vb_part(vb_name: str, stream_idx: int, num_streams: int) -> str | None:
    """Assign a clean logical part name to exportable character mesh streams."""
    if vb_name == "Face-VB" and stream_idx == 0:
        return "face"
    if vb_name == "Face_lodL-VB" and stream_idx == 0:
        return "face_lodL"
    if vb_name == "Body-VB":
        if num_streams == 1 or stream_idx == 1:
            return "body"
        if stream_idx == 0:
            return "body_acc"
    if vb_name == "Body_lodL-VB":
        if (num_streams == 1 and stream_idx == 0) or (num_streams >= 2 and stream_idx == 1):
            return "body_lodL"
    if vb_name == "Wear-VB" and stream_idx == 0:
        return "wear"
    if vb_name == "Wear_lodL-VB" and stream_idx == 0:
        return "wear_lodL"
    if vb_name == "Pants-VB" and stream_idx == 0:
        return "pants"
    if vb_name == "Pants_lodL-VB" and stream_idx == 0:
        return "pants_lodL"
    if vb_name == "Eyelash-VB" and stream_idx == 0:
        return "eyelash"
    if vb_name == "Eyelash_lodL-VB" and stream_idx == 0:
        return "eyelash_lodL"
    if vb_name == "LeftEye-VB" and stream_idx == 0:
        return "left_eye"
    if vb_name == "RightEye-VB" and stream_idx == 0:
        return "right_eye"
    if vb_name == "Shoes-VB" and stream_idx == 0:
        return "shoes"
    if vb_name.startswith("Accessory-VB"):
        return f"accessory_{stream_idx}" if num_streams > 1 else "accessory"
    if vb_name.startswith("Accessory_lodL-VB"):
        return f"accessory_lodL_{stream_idx}" if num_streams > 1 else "accessory_lodL"
    if vb_name == "Hair_fix-VB" and stream_idx == 0:
        return "hair"
    if vb_name == "Hair_fix_lodL-VB" and stream_idx == 0:
        return "hair_lodL"
    if "hair" in vb_name.lower() and "shadow" not in vb_name.lower():
        safe = vb_name.replace("-VB", "").lower()
        return safe if num_streams == 1 else f"{safe}_{stream_idx}"
    return None


def read_stream_arrays(dec: bytes, vb: dict, stream_idx: int):
    """Read xyz, nrm (raw 4h), uv_dx [0..1], tan (raw 4h or None) from a VB stream."""
    s = vb["streams"][stream_idx]
    lay = decode_stream_layout(s["attrs"], s["stride"])
    base = vb["data_off"] + s["off"]
    st = s["stride"]
    nv = s["nverts"]

    xyz = np.zeros((nv, 3), dtype=np.float64)
    nrm = np.zeros((nv, 4), dtype=np.int32)
    uv = np.zeros((nv, 2), dtype=np.float64)
    tan = np.zeros((nv, 4), dtype=np.int32) if lay["tan_off"] is not None else None

    for i in range(nv):
        off = base + i * st
        xyz[i] = struct.unpack_from(">3f", dec, off + lay["pos_off"])
        if lay["nrm_off"] is not None:
            nrm[i] = struct.unpack_from(">4h", dec, off + lay["nrm_off"])
        if lay["uv_off"] is not None:
            u_r, v_r = struct.unpack_from(">2h", dec, off + lay["uv_off"])
            uv[i, 0] = u_r / 65536.0 + 0.5
            uv[i, 1] = v_r / 65536.0 + 0.5
        if tan is not None:
            tan[i] = struct.unpack_from(">4h", dec, off + lay["tan_off"])
    if lay["uv_off"] is not None and nv > 0 and float(uv[:, 0].max()) < 0.55 and float(uv[:, 1].max()) < 0.55:
        uv = np.clip(uv * 2.0, 0.0, 1.0)
    return xyz, nrm, uv, tan, lay


def detect_face_uv_bounds(dec: bytes, vbs_by_name: dict, lm: dict | None = None) -> dict:
    """Compute exact normalized [0..1] face UV landmark coordinates & bounding box directly from `Face-VB`."""
    if lm is None:
        lm = detect_face_landmarks(dec, vbs_by_name)
    fvb = vbs_by_name["Face-VB"]
    xyz, _nrm, uv, _tan, _lay = read_stream_arrays(dec, fvb, 0)

    def _uv_near(pt):
        idx = int(np.argmin(np.linalg.norm(xyz - np.array(pt, dtype=np.float64), axis=1)))
        return [float(uv[idx, 0]), float(uv[idx, 1])]

    le = _uv_near([+lm["eye_x"], lm["eye_y"], lm["eye_z"]])
    re = _uv_near([-lm["eye_x"], lm["eye_y"], lm["eye_z"]])
    nose = _uv_near([0.0, lm["nose_y"], lm["nose_z"]])
    mouth = _uv_near([0.0, lm["mouth_y"], lm["mouth_z"]])
    chin = _uv_near([0.0, lm["chin_y"], lm["chin_z"]])

    cx = float(nose[0])
    eye_y = 0.5 * (le[1] + re[1])
    eye_span = max(0.08, abs(le[0] - re[0]))
    face_h = max(0.10, chin[1] - eye_y)

    u0 = max(0.02, cx - eye_span * 1.45)
    u1 = min(0.98, cx + eye_span * 1.45)
    v0 = max(0.02, eye_y - face_h * 0.72)
    v1 = min(0.98, chin[1] + face_h * 0.16)
    return {
        "re": re,
        "le": le,
        "nose": nose,
        "mouth": mouth,
        "chin": chin,
        "face_box": [round(u0, 4), round(v0, 4), round(u1, 4), round(v1, 4)],
    }


def make_dynamic_face_mask(w: int, h: int, uv_lm: dict | None = None, strength: float = 0.85) -> Image.Image:
    """Create feathered elliptical inner-face mask anchored to exact Face-VB UV coordinates."""
    from PIL import ImageDraw, ImageFilter
    u0, v0, u1, v1 = (uv_lm["face_box"] if (uv_lm and "face_box" in uv_lm) else (0.24, 0.21, 0.76, 0.76))
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((int(w * u0), int(h * v0), int(w * u1), int(h * v1)), fill=int(round(255 * strength)))
    return mask.filter(ImageFilter.GaussianBlur(radius=max(4, w // 22)))


def find_boundary_vertices(nverts: int, tris: list[tuple[int, int, int]], xyz: np.ndarray | None = None) -> set[int]:
    """Find open topological boundary vertices (edges belonging to only 1 triangle),
    welding coincident bone-cluster vertices when `xyz` is provided so internal splits aren't misflagged."""
    if xyz is not None:
        from collections import defaultdict
        groups = defaultdict(list)
        v_to_grp = {}
        for i in range(len(xyz)):
            k = (round(float(xyz[i, 0]) * 10000), round(float(xyz[i, 1]) * 10000), round(float(xyz[i, 2]) * 10000))
            if k not in groups:
                groups[k] = []
            groups[k].append(i)
            v_to_grp[i] = k
        grp_id = {k: idx for idx, k in enumerate(groups.keys())}
        edge_counts = {}
        for a, b, c in tris:
            ga, gb, gc = grp_id[v_to_grp[a]], grp_id[v_to_grp[b]], grp_id[v_to_grp[c]]
            for u, v in ((ga, gb), (gb, gc), (gc, ga)):
                if u == v:
                    continue
                ek = (u, v) if u < v else (v, u)
                edge_counts[ek] = edge_counts.get(ek, 0) + 1
        b_grps = set()
        for (u, v), cnt in edge_counts.items():
            if cnt == 1:
                b_grps.add(u)
                b_grps.add(v)
        grp_list = list(groups.values())
        bverts = set()
        for gid in b_grps:
            bverts.update(grp_list[gid])
        return bverts

    edge_counts = {}
    for a, b, c in tris:
        for u, v in ((a, b), (b, c), (c, a)):
            if u == v:
                continue
            k = (u, v) if u < v else (v, u)
            edge_counts[k] = edge_counts.get(k, 0) + 1
    bverts = set()
    for (u, v), cnt in edge_counts.items():
        if cnt == 1:
            bverts.add(u)
            bverts.add(v)
    return bverts


def _rodrigues_rotate_vec(vec: np.ndarray, n_old: np.ndarray, n_new: np.ndarray) -> np.ndarray:
    """Apply minimal geodesic rotation mapping `n_old -> n_new` to `vec`."""
    d = float(np.clip(np.dot(n_old, n_new), -1.0, 1.0))
    if d > 0.999999:
        return vec
    axis = np.cross(n_old, n_new)
    s = float(np.linalg.norm(axis))
    if s < 1e-8:
        return vec
    k = axis / s
    c = d
    return vec * c + np.cross(k, vec) * s + k * (np.dot(k, vec) * (1.0 - c))


def recompute_normals_and_tangents(
    orig_xyz: np.ndarray,
    new_xyz: np.ndarray,
    orig_nrm_raw: np.ndarray,
    orig_tan_raw: np.ndarray | None,
    uv_dx: np.ndarray,
    tris: list[tuple[int, int, int]],
    locked_mask: np.ndarray,
    normal_blend: float = 0.65,
):
    """Recalculate smooth area-weighted normals and tangents on moved vertices while keeping locked
    and untouched vertices 100% verbatim."""
    nv = len(new_xyz)
    acc_n = np.zeros((nv, 3), dtype=np.float64)
    acc_t = np.zeros((nv, 3), dtype=np.float64)

    for a, b, c in tris:
        if a >= nv or b >= nv or c >= nv:
            continue
        p0, p1, p2 = new_xyz[a], new_xyz[b], new_xyz[c]
        e1 = p1 - p0
        e2 = p2 - p0
        fn = np.cross(e1, e2)
        acc_n[a] += fn
        acc_n[b] += fn
        acc_n[c] += fn

        duv1 = uv_dx[b] - uv_dx[a]
        duv2 = uv_dx[c] - uv_dx[a]
        det = duv1[0] * duv2[1] - duv1[1] * duv2[0]
        if abs(det) > 1e-10:
            t_tri = (e1 * duv2[1] - e2 * duv1[1]) / det
            acc_t[a] += t_tri
            acc_t[b] += t_tri
            acc_t[c] += t_tri

    # Accumulate smooth normals across coincident bone-cluster vertex groups so splits shade seamlessly
    from collections import defaultdict
    pos_groups = defaultdict(list)
    for i in range(nv):
        pos_groups[(round(float(new_xyz[i, 0]) * 10000), round(float(new_xyz[i, 1]) * 10000), round(float(new_xyz[i, 2]) * 10000))].append(i)
    for g_idxs in pos_groups.values():
        if len(g_idxs) > 1:
            sum_n = acc_n[g_idxs].sum(axis=0)
            for gi in g_idxs:
                acc_n[gi] = sum_n

    # Check whether original tangents were UV-aligned and orthogonal (like Body-VB / Hair_fix-VB)
    # vs non-orthogonal rest/morph tangents (like Face-VB / Wear-VB).
    uv_aligned_ortho = False
    if orig_tan_raw is not None and nv > 0:
        SampleDots = []
        OrthDots = []
        for i in range(0, nv, max(1, nv // 200)):
            on = orig_nrm_raw[i, :3].astype(np.float64) / 16384.0
            ot = orig_tan_raw[i, :3].astype(np.float64) / 16384.0
            on_l = np.linalg.norm(on)
            ot_l = np.linalg.norm(ot)
            if on_l > 0.5 and ot_l > 0.5:
                on /= on_l
                ot /= ot_l
                OrthDots.append(abs(float(np.dot(on, ot))))
                nt = np.linalg.norm(acc_t[i])
                if nt > 1e-6:
                    tu = acc_t[i] - on * np.dot(acc_t[i], on)
                    tul = np.linalg.norm(tu)
                    if tul > 1e-6:
                        SampleDots.append(float(np.dot(tu / tul, ot)))
        if OrthDots and np.median(OrthDots) < 0.05 and SampleDots and np.median(SampleDots) > 0.85:
            uv_aligned_ortho = True

    out_nrm = orig_nrm_raw.copy()
    out_tan = orig_tan_raw.copy() if orig_tan_raw is not None else None

    disp = np.linalg.norm(new_xyz - orig_xyz, axis=1)
    for i in range(nv):
        if locked_mask[i] or disp[i] < 1e-6:
            continue
        on = orig_nrm_raw[i, :3].astype(np.float64)
        olen = np.linalg.norm(on) or 16384.0
        on_u = on / olen

        cn = acc_n[i]
        clen = np.linalg.norm(cn)
        if clen < 1e-10:
            continue
        cn_u = cn / clen
        if np.dot(cn_u, on_u) < 0.0:
            cn_u = -cn_u

        mn = on_u * (1.0 - normal_blend) + cn_u * normal_blend
        mlen = np.linalg.norm(mn) or 1.0
        mn_u = mn / mlen
        out_nrm[i, 0] = int(np.clip(round(mn_u[0] * 16384.0), -32767, 32767))
        out_nrm[i, 1] = int(np.clip(round(mn_u[1] * 16384.0), -32767, 32767))
        out_nrm[i, 2] = int(np.clip(round(mn_u[2] * 16384.0), -32767, 32767))

        if out_tan is not None:
            ot = orig_tan_raw[i, :3].astype(np.float64)
            otlen = np.linalg.norm(ot)
            if otlen > 1e-6:
                ot_u = ot / otlen
                if uv_aligned_ortho and np.linalg.norm(acc_t[i]) > 1e-6:
                    tu = acc_t[i] - mn_u * np.dot(acc_t[i], mn_u)
                    tul = np.linalg.norm(tu)
                    if tul > 1e-6:
                        nt_u = tu / tul
                        if np.dot(nt_u, ot_u) < 0.0:
                            nt_u = -nt_u
                    else:
                        nt_u = _rodrigues_rotate_vec(ot_u, on_u, mn_u)
                else:
                    nt_u = _rodrigues_rotate_vec(ot_u, on_u, mn_u)
                ntlen = np.linalg.norm(nt_u) or 1.0
                nt_u /= ntlen
                out_tan[i, 0] = int(np.clip(round(nt_u[0] * 16384.0), -32767, 32767))
                out_tan[i, 1] = int(np.clip(round(nt_u[1] * 16384.0), -32767, 32767))
                out_tan[i, 2] = int(np.clip(round(nt_u[2] * 16384.0), -32767, 32767))
                # Preserve original handedness tw (e.g. +16384 or -16384)
    return out_nrm, out_tan


def extract_dds_slots_to_dir(dec: bytes, tex_dir: str) -> dict:
    """Extract all key character DDS textures from `.sdo` to RGBA PNGs."""
    os.makedirs(tex_dir, exist_ok=True)
    slots = parse_sdo_dds_slots(dec)
    tex_map = {}

    def pick_key(sname: str) -> str | None:
        sl = sname.lower()
        if "_b_face" in sl:
            return "face_albedo"
        if "_n_face_sweat" in sl:
            return "face_normal_sweat"
        if "_n_face" in sl:
            return "face_normal"
        if "_ss_face_sweat" in sl:
            return "face_sss_sweat"
        if "_ss_face" in sl:
            return "face_sss"
        if "_b_hair" in sl:
            return "hair_albedo"
        if "_n_hair" in sl:
            return "hair_normal"
        if "_b_body" in sl:
            return "body_albedo"
        if "_n_body_muscle" in sl:
            return "body_normal_muscle"
        if "_n_body" in sl:
            return "body_normal"
        if "_b_eye" in sl:
            return "eye_albedo"
        if "_s_eye" in sl:
            return "eye_spec"
        return None

    for sl in slots:
        key = pick_key(sl["name"])
        if not key or key in tex_map:
            continue
        im = extract_slot_image(dec, sl)
        out_png = os.path.join(tex_dir, f"{key}.png")
        im.save(out_png)
        tex_map[key] = {
            "slot_name": sl["name"],
            "w": sl["w"],
            "h": sl["h"],
            "fourcc": sl["fourcc"].decode("ascii", "replace"),
            "mips": sl["mips"],
            "file": f"textures/{key}.png",
        }
    return tex_map


def export_sdo(sdo_path: str, out_dir: str):
    """Export all character mesh parts (OBJ) + DDS PNGs + landmarks into `out_dir`."""
    dec = lzss_decompress(open(sdo_path, "rb").read())
    vbs = parse_vbs(dec)
    vbs_by_name = {v["short_name"]: v for v in vbs}
    ibs = parse_ibs(dec)
    lm = detect_face_landmarks(dec, vbs_by_name)

    os.makedirs(out_dir, exist_ok=True)
    parts = {}

    for vb in vbs:
        vname = vb["short_name"]
        num_streams = len(vb["streams"])
        for si, s in enumerate(vb["streams"]):
            part = classify_vb_part(vname, si, num_streams)
            if not part or part in parts:
                continue
            ib = match_ib_for_stream(vbs_by_name, ibs, vname, si)
            if not ib:
                continue
            tris = _strip_to_tris(ib["inds"])
            if not tris:
                continue
            xyz, nrm, uv_dx, _tan, lay = read_stream_arrays(dec, vb, si)
            obj_name = f"{part}.obj"
            obj_path = os.path.join(out_dir, obj_name)
            with open(obj_path, "w", encoding="utf-8") as f:
                f.write(f"# VT4 SDO Part={part} VB={vname}[{si}] IB={ib['short_name']} N={s['nverts']}\n")
                f.write(f"o {part}\n")
                for i in range(len(xyz)):
                    f.write(f"v {xyz[i,0]:.6f} {xyz[i,1]:.6f} {xyz[i,2]:.6f}\n")
                for i in range(len(uv_dx)):
                    # Flip V for standard OBJ/Blender bottom-left UV origin so PNG maps 1:1
                    f.write(f"vt {uv_dx[i,0]:.6f} {1.0 - uv_dx[i,1]:.6f}\n")
                for i in range(len(nrm)):
                    nx, ny, nz = nrm[i, 0] / 16384.0, nrm[i, 1] / 16384.0, nrm[i, 2] / 16384.0
                    f.write(f"vn {nx:.6f} {ny:.6f} {nz:.6f}\n")
                for a, b, c in tris:
                    f.write(f"f {a+1}/{a+1}/{a+1} {b+1}/{b+1}/{b+1} {c+1}/{c+1}/{c+1}\n")

            parts[part] = {
                "vb": vname,
                "stream_idx": si,
                "stride": s["stride"],
                "nverts": s["nverts"],
                "ib": ib["short_name"],
                "tris": len(tris),
                "has_tangent": lay["tan_off"] is not None,
                "obj": obj_name,
            }

    tex_map = extract_dds_slots_to_dir(dec, os.path.join(out_dir, "textures"))
    manifest = {
        "source_sdo": os.path.abspath(sdo_path),
        "landmarks": lm,
        "parts": parts,
        "textures": tex_map,
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def _load_obj_verts(obj_path: str) -> np.ndarray:
    verts = []
    with open(obj_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("v "):
                p = line.split()
                verts.append((float(p[1]), float(p[2]), float(p[3])))
    return np.array(verts, dtype=np.float64)


def import_sdo(sdo_path: str, work_dir: str, out_sdo: str, baked_tex_dir: str | None = None) -> dict:
    """Re-import sculpted OBJs + baked PNGs from `work_dir` into `out_sdo`, preserving weights & seams."""
    dec = bytearray(lzss_decompress(open(sdo_path, "rb").read()))
    vbs = parse_vbs(dec)
    vbs_by_name = {v["short_name"]: v for v in vbs}
    ibs = parse_ibs(dec)
    lm = detect_face_landmarks(dec, vbs_by_name)

    manifest_path = os.path.join(work_dir, "manifest.json")
    manifest = json.load(open(manifest_path, encoding="utf-8")) if os.path.isfile(manifest_path) else None
    neck_lock_y = (manifest["landmarks"]["neck_lock_y"] if manifest else lm["neck_lock_y"])

    stats = {"parts_imported": [], "max_disp_mm": 0.0, "neck_seam_mm": 0.0, "textures_replaced": []}

    part_iter = manifest["parts"].items() if manifest else [
        (part, {"vb": v["short_name"], "stream_idx": si, "obj": f"{part}.obj"})
        for v in vbs
        for si in range(len(v["streams"]))
        for part in [classify_vb_part(v["short_name"], si, len(v["streams"]))]
        if part
    ]

    for part, pinfo in part_iter:
        sculpt_cand = os.path.join(work_dir, f"{part}_sculpted.obj")
        plain_cand = os.path.join(work_dir, pinfo.get("obj", f"{part}.obj"))
        obj_path = sculpt_cand if os.path.isfile(sculpt_cand) else plain_cand
        if not os.path.isfile(obj_path):
            continue

        vb = vbs_by_name[pinfo["vb"]]
        si = pinfo["stream_idx"]
        s = vb["streams"][si]
        nv = s["nverts"]
        new_xyz = _load_obj_verts(obj_path)
        if len(new_xyz) != nv:
            raise ValueError(f"Part {part}: OBJ vertex count {len(new_xyz)} != VB stream {nv}")
        if not np.all(np.isfinite(new_xyz)):
            raise ValueError(f"Part {part}: non-finite vertex coordinate detected")

        orig_xyz, orig_nrm, uv_dx, orig_tan, lay = read_stream_arrays(dec, vb, si)
        ib = match_ib_for_stream(vbs_by_name, ibs, pinfo["vb"], si)
        tris = _strip_to_tris(ib["inds"]) if ib else []

        # Seam & boundary locks
        locked = np.zeros(nv, dtype=bool)
        if part in ("face", "face_lodL"):
            locked |= (orig_xyz[:, 1] <= neck_lock_y)
        elif part in ("body", "body_lodL"):
            # Lock top neck collar + physical boundary rings so neck/wrist/ankle seams stay 0.0000mm airtight
            locked |= (orig_xyz[:, 1] >= neck_lock_y - 0.05)
            for bvi in find_boundary_vertices(nv, tris, orig_xyz):
                locked[bvi] = True
            # Also explicitly clamp wrists/ankles if skin boundary doesn't catch hand/shoe seams
            y_min = float(orig_xyz[:, 1].min())
            locked |= (orig_xyz[:, 1] <= y_min + 0.12)
        elif part in ("wear", "wear_lodL", "pants", "pants_lodL"):
            for bvi in find_boundary_vertices(nv, tris, orig_xyz):
                locked[bvi] = True

        # Enforce locks strictly on coordinates
        new_xyz[locked] = orig_xyz[locked]

        new_nrm, new_tan = recompute_normals_and_tangents(
            orig_xyz, new_xyz, orig_nrm, orig_tan, uv_dx, tris, locked, normal_blend=0.65
        )

        # Write ONLY pos, nrm, tan back into stream (leaving UV, vertex color, and bone weights 100% untouched!)
        base = vb["data_off"] + s["off"]
        st = s["stride"]
        for i in range(nv):
            off = base + i * st
            struct.pack_into(">3f", dec, off + lay["pos_off"], float(new_xyz[i, 0]), float(new_xyz[i, 1]), float(new_xyz[i, 2]))
            if lay["nrm_off"] is not None:
                struct.pack_into(">4h", dec, off + lay["nrm_off"], int(new_nrm[i, 0]), int(new_nrm[i, 1]), int(new_nrm[i, 2]), int(new_nrm[i, 3]))
            if new_tan is not None and lay["tan_off"] is not None:
                struct.pack_into(">4h", dec, off + lay["tan_off"], int(new_tan[i, 0]), int(new_tan[i, 1]), int(new_tan[i, 2]), int(new_tan[i, 3]))

        disp_mm = np.linalg.norm(new_xyz - orig_xyz, axis=1) * 100.0
        part_max_mm = float(disp_mm.max()) if nv > 0 else 0.0
        stats["max_disp_mm"] = max(stats["max_disp_mm"], part_max_mm)
        if part in ("face", "face_lodL") and np.any(locked):
            neck_err = float(disp_mm[orig_xyz[:, 1] <= neck_lock_y].max()) if np.any(orig_xyz[:, 1] <= neck_lock_y) else 0.0
            stats["neck_seam_mm"] = max(stats["neck_seam_mm"], neck_err)
        stats["parts_imported"].append({"part": part, "nverts": nv, "max_disp_mm": round(part_max_mm, 4)})

    # Replace any baked DDS textures if present
    tex_dir = baked_tex_dir or os.path.join(work_dir, "textures_baked")
    if os.path.isdir(tex_dir) and manifest:
        slots = {s["name"]: s for s in parse_sdo_dds_slots(dec)}
        for key, tinfo in manifest.get("textures", {}).items():
            cand = os.path.join(tex_dir, f"{key}.png")
            sname = tinfo["slot_name"]
            if os.path.isfile(cand) and sname in slots:
                im = Image.open(cand).convert("RGBA")
                replace_sdo_tex(dec, slots[sname], im)
                stats["textures_replaced"].append(sname)

    os.makedirs(os.path.dirname(os.path.abspath(out_sdo)), exist_ok=True)
    open(out_sdo, "wb").write(lzss_compress_literal(bytes(dec)))
    return stats


def inspect_sdo(sdo_path: str):
    dec = lzss_decompress(open(sdo_path, "rb").read())
    vbs = parse_vbs(dec)
    vbs_by_name = {v["short_name"]: v for v in vbs}
    ibs = parse_ibs(dec)
    print(f"=== {os.path.basename(sdo_path)} (dec={len(dec):,} bytes) ===")
    for vb in vbs:
        nstr = len(vb["streams"])
        for si, s in enumerate(vb["streams"]):
            part = classify_vb_part(vb["short_name"], si, nstr)
            ib = match_ib_for_stream(vbs_by_name, ibs, vb["short_name"], si)
            lay = decode_stream_layout(s["attrs"], s["stride"])
            print(f"  {vb['short_name']:24s}[{si}] part={str(part):16s} st={s['stride']:2d} nv={s['nverts']:4d} ib={(ib['short_name'] if ib else None)} lay=({lay['pos_off']},{lay['nrm_off']},{lay['uv_off']},{lay['tan_off']})")


def verify_roundtrip(sdo_path: str):
    """Run lossless round-trip verification checking vertex accuracy, skin weights, normals, and tangents."""
    orig_dec = lzss_decompress(open(sdo_path, "rb").read())
    orig_vbs = {v["short_name"]: v for v in parse_vbs(orig_dec)}

    with tempfile.TemporaryDirectory(prefix="vt4_bridge_rt_") as tmp:
        manifest = export_sdo(sdo_path, tmp)
        out_sdo = os.path.join(tmp, "roundtrip.sdo")
        stats = import_sdo(sdo_path, tmp, out_sdo)

        rt_dec = lzss_decompress(open(out_sdo, "rb").read())
        rt_vbs = {v["short_name"]: v for v in parse_vbs(rt_dec)}

        max_v_err = 0.0
        bad_weights = 0
        bad_norms = 0
        bad_tans = 0
        for part, pinfo in manifest["parts"].items():
            ovb = orig_vbs[pinfo["vb"]]; rvb = rt_vbs[pinfo["vb"]]
            si = pinfo["stream_idx"]
            os_ = ovb["streams"][si]; rs_ = rvb["streams"][si]
            lay = decode_stream_layout(os_["attrs"], os_["stride"])
            st = os_["stride"]
            ob = ovb["data_off"] + os_["off"]
            rb = rvb["data_off"] + rs_["off"]
            for i in range(os_["nverts"]):
                oo = ob + i * st; ro = rb + i * st
                ox, oy, oz = struct.unpack_from(">3f", orig_dec, oo)
                rx, ry, rz = struct.unpack_from(">3f", rt_dec, ro)
                max_v_err = max(max_v_err, math.dist((ox, oy, oz), (rx, ry, rz)))
                if lay["uv_off"] is not None:
                    # Tail bytes after tan (or uv if no tan) must be 100% byte-identical!
                    tstart = (lay["tan_off"] + 8) if lay["tan_off"] is not None else (lay["uv_off"] + 4)
                    if orig_dec[oo + tstart : oo + st] != rt_dec[ro + tstart : ro + st]:
                        bad_weights += 1
                if lay["nrm_off"] is not None:
                    nx, ny, nz, _ = struct.unpack_from(">4h", rt_dec, ro + lay["nrm_off"])
                    nl = math.sqrt((nx / 16384.0) ** 2 + (ny / 16384.0) ** 2 + (nz / 16384.0) ** 2)
                    if not (0.98 <= nl <= 1.02):
                        bad_norms += 1
                if lay["tan_off"] is not None:
                    tx, ty, tz, tw = struct.unpack_from(">4h", rt_dec, ro + lay["tan_off"])
                    tl = math.sqrt((tx / 16384.0) ** 2 + (ty / 16384.0) ** 2 + (tz / 16384.0) ** 2)
                    if not (0.98 <= tl <= 1.02) or tw not in (-16384, 16384):
                        bad_tans += 1

        print(
            f"[ROUNDTRIP] {os.path.basename(sdo_path)}: parts={len(manifest['parts'])} "
            f"max_v_err={max_v_err:.2e} max_disp_mm={stats['max_disp_mm']:.4f} "
            f"neck_mm={stats['neck_seam_mm']:.4f} bad_weights={bad_weights} bad_norms={bad_norms} bad_tans={bad_tans}"
        )
        assert max_v_err < 1e-5, f"max_v_err too high: {max_v_err}"
        assert bad_weights == 0 and bad_norms == 0 and bad_tans == 0
        assert stats["neck_seam_mm"] == 0.0
    return manifest


def main():
    ap = argparse.ArgumentParser(description="Full VT4 .sdo <-> .obj + DDS PBR Bridge")
    ap.add_argument("--inspect", help="Inspect streams & matched parts of an .sdo")
    ap.add_argument("--export", nargs=2, metavar=("IN_SDO", "OUT_DIR"))
    ap.add_argument("--import", dest="import_args", nargs=3, metavar=("IN_SDO", "WORK_DIR", "OUT_SDO"))
    ap.add_argument("--baked-tex-dir", default=None, help="Optional override folder for baked PNGs")
    ap.add_argument("--test-roundtrip", help="Verify lossless roundtrip on a target .sdo")
    args = ap.parse_args()

    if args.inspect:
        inspect_sdo(args.inspect)
    elif args.export:
        m = export_sdo(args.export[0], args.export[1])
        print(f"Exported {len(m['parts'])} parts + {len(m['textures'])} textures -> {args.export[1]}")
    elif args.import_args:
        st = import_sdo(args.import_args[0], args.import_args[1], args.import_args[2], args.baked_tex_dir)
        print(f"Imported {len(st['parts_imported'])} parts, {len(st['textures_replaced'])} textures -> {args.import_args[2]} (max_disp={st['max_disp_mm']:.2f}mm, neck={st['neck_seam_mm']:.4f}mm)")
    elif args.test_roundtrip:
        verify_roundtrip(args.test_roundtrip)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
