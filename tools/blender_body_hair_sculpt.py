#!/usr/bin/env python3
"""
3D Anatomical Body Silhouette & Rigid Hair Grooming Engine for VT4 (.sdo) Models.

Instead of non-uniform bone scaling (which distorted faces/hands/rackets), this sculpts
the actual 3D vertices of Body-VB, Body_lodL-VB, Wear-VB, Wear_lodL-VB, Pants-VB,
Pants_lodL-VB, and rigid crown/top Hair VBs using each player's calibrated physique
archetype (chest, shoulders, arms, thighs, calves) parsed directly from PLAYERS_3D in
tools/build_all_sdo_models.py:
  - Identical continuous radial/anatomical displacement field on Body + Wear + Pants
    so clothing never suffers skin poke-through!
  - Watertight coincident bone-cluster grouping (`max_split == 0.0000mm`)
  - Strict `0.0000mm` boundary locks on neck collar, wrists, ankles, and open hems
  - 100% preserved skinning weights & bone indices
  - Exports compact SEGA-free deltas into `assets/blender_pbr_pack/<folder>/body_hair_delta.npz`
"""
import argparse
import ast
from collections import defaultdict
import math
import os
import re
import struct
import sys
import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

import vt4_archive
from vt4_archive import load_directory, read_entry, lzss_decompress
from compress_sega_lzss import lzss_compress_literal
from build_ee3_rackets import parse_vbs, parse_ibs
from sculpt_sdo_head import HEAD_SCULPT_PROFILES, _strip_to_tris, detect_face_landmarks
import build_all_sdo_models
import sdo_blender_bridge

MODEL_DIR = os.path.join(REPO_ROOT, "game", "archive", "HIGH", "Player", "Model")
PBR_PACK_DIR = os.path.join(REPO_ROOT, "assets", "blender_pbr_pack")


def parse_player_physiques() -> dict[str, dict[str, float]]:
    """Extract exact `(chest, sh, arm, thigh, calf)` parameters per player from build_all_sdo_models.py."""
    src_path = os.path.join(REPO_ROOT, "tools", "build_all_sdo_models.py")
    src = open(src_path, "r", encoding="utf-8").read()
    tree = ast.parse(src)
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            keys = [k.value if isinstance(k, ast.Constant) else None for k in node.keys]
            if "folder" in keys and "bones" in keys:
                kv = dict(zip(keys, node.values))
                f_node = kv["folder"]
                b_node = kv["bones"]
                if isinstance(f_node, ast.Constant) and isinstance(b_node, ast.Call):
                    params = {"h": 1.0, "chest": 1.0, "sh": 1.0, "arm": 1.0, "thigh": 1.0, "calf": 1.0}
                    for kw in b_node.keywords:
                        if kw.arg in params and isinstance(kw.value, ast.Constant):
                            params[kw.arg] = float(kw.value.value)
                    out[str(f_node.value)] = params
    return out


def _smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def _gauss(x: float, cx: float, rx: float) -> float:
    d = (x - cx) / rx
    if abs(d) > 3.2:
        return 0.0
    return math.exp(-0.5 * d * d)


def _compute_body_cloth_delta(x: float, y: float, z: float, phys: dict[str, float], neck_lock_y: float) -> tuple[float, float, float]:
    """Smooth continuous 3D athletic silhouette deformation field in VT4 decimeters.
    Applied identically to Body, Wear, and Pants so ZERO poke-through occurs."""
    # Strict safety lock near neck collar and below ankles (shoes junction)
    neck_safe = 1.0 - _smoothstep(neck_lock_y - 0.55, neck_lock_y - 0.12, y)
    ankle_safe = _smoothstep(2.05, 2.95, y)
    # Wrist/hand safety lock along T-pose X axis (|X| > 5.8 dm = wrists & hands)
    hand_safe = 1.0 - _smoothstep(4.70, 5.85, abs(x))
    if neck_safe <= 0.0 or ankle_safe <= 0.0:
        return (0.0, 0.0, 0.0)

    k_chest = (phys.get("chest", 1.0) - 1.0) * 0.70  # subtle +-6..7% silhouette modulation
    k_sh = (phys.get("sh", 1.0) - 1.0) * 0.85
    k_arm = (phys.get("arm", 1.0) - 1.0) * 0.65
    k_thigh = (phys.get("thigh", 1.0) - 1.0) * 0.65
    k_calf = (phys.get("calf", 1.0) - 1.0) * 0.65

    dx = dy = dz = 0.0
    ax = abs(x)
    sgn_x = 1.0 if x >= 0.0 else -1.0

    # 1. Torso / Chest / Pecs / Waist taper (central column |X| < 1.9, Y in 10.2..15.2)
    torso_x = 1.0 - _smoothstep(1.35, 2.25, ax)
    chest_y = _gauss(y, 13.6, 1.05) * _smoothstep(10.8, 12.2, y)
    torso_z = z - 0.12  # slight torso center offset in VT4 world space
    dx += x * (k_chest * 0.55) * torso_x * chest_y
    dz += torso_z * (k_chest * 0.80) * torso_x * chest_y
    # Athletic waist taper / fullness
    waist_y = _gauss(y, 10.9, 0.85)
    k_waist = k_chest * 0.40 - max(0.0, k_chest) * 0.18
    dx += x * k_waist * torso_x * waist_y
    dz += torso_z * (k_waist * 0.65) * torso_x * waist_y

    # 2. Shoulders / Deltoids (|X| in 1.3..2.9, Y in 13.4..15.4)
    sh_w = _gauss(ax, 1.95, 0.62) * _gauss(y, 14.35, 0.72) * _smoothstep(1.10, 1.55, ax)
    dx += sgn_x * (k_sh * 1.15) * sh_w
    dy += (y - 14.2) * (k_sh * 0.35) * sh_w
    dz += z * (k_sh * 0.45) * sh_w

    # 3. Upper Arms / Forearms along T-pose X-axis (|X| in 2.3..5.7, Y in 12.6..15.2)
    arm_w = _smoothstep(2.15, 2.85, ax) * hand_safe * _gauss(y, 14.05, 0.88)
    arm_cy = 14.05
    dy += (y - arm_cy) * (k_arm * 0.72) * arm_w
    dz += z * (k_arm * 0.72) * arm_w

    # 4. Thighs (|X| < 2.2, Y in 5.8..9.9)
    thigh_w = _gauss(y, 7.9, 1.25) * _smoothstep(5.4, 6.4, y) * (1.0 - _smoothstep(9.3, 10.5, y)) * (1.0 - _smoothstep(1.8, 2.4, ax))
    # Approximate thigh centerline at |X| ~ 0.88 so widening/toning stays centered on each leg
    leg_cx = sgn_x * 0.88
    dx += (x - leg_cx) * (k_thigh * 0.68) * thigh_w + sgn_x * (k_thigh * 0.12) * thigh_w
    dz += z * (k_thigh * 0.72) * thigh_w

    # 5. Calves (|X| < 2.0, Y in 2.7..5.4)
    calf_w = _gauss(y, 4.15, 0.75) * ankle_safe * (1.0 - _smoothstep(5.1, 5.9, y)) * (1.0 - _smoothstep(1.6, 2.2, ax))
    dx += (x - leg_cx) * (k_calf * 0.65) * calf_w
    dz += z * (k_calf * 0.68) * calf_w

    gate = neck_safe * ankle_safe
    dx *= gate
    dy *= gate
    dz *= gate

    # Hard safety cap at 9.5 mm max vertex displacement for anatomical realism & zero rig tear
    mag = math.sqrt(dx * dx + dy * dy + dz * dz)
    if mag > 0.095:
        k = 0.095 / mag
        dx *= k; dy *= k; dz *= k
    return (dx, dy, dz)


def _load_clean_donor_meshes(base_name: str, entries, f0, f1, cache) -> bytes:
    target = f"HIGH/Player/Model/{base_name}.sdo"
    matches = [e for e in entries if e["name"].lower() == target.lower()]
    if not matches:
        raise FileNotFoundError(f"Donor SDO missing: {target}")
    return lzss_decompress(read_entry(entries, matches[0], f0, f1, cache))


def _restore_body_hair_from_donor(cur_dec: bytearray, donor_dec: bytes):
    """Restore clean un-sculpted donor vertices for Body, Wear, Pants, Accessory, and rigid Hair VBs
    so running 3D body/hair sculpting is 100% idempotent."""
    cur_vbs = {v["short_name"]: v for v in parse_vbs(cur_dec)}
    don_vbs = {v["short_name"]: v for v in parse_vbs(donor_dec)}
    for vbn, cv in cur_vbs.items():
        if vbn not in don_vbs:
            continue
        low = vbn.lower()
        is_target = (
            low.startswith("body")
            or low.startswith("wear")
            or low.startswith("pants")
            or low.startswith("accessory")
            or ("hair" in low and "cloth" not in low and "bone" not in low and "band" not in low)
        )
        if not is_target:
            continue
        dv = don_vbs[vbn]
        for si in range(min(len(cv["streams"]), len(dv["streams"]))):
            cs = cv["streams"][si]
            ds = dv["streams"][si]
            if cs["bytes"] == ds["bytes"]:
                c0 = cv["data_off"] + cs["off"]
                d0 = dv["data_off"] + ds["off"]
                cur_dec[c0 : c0 + cs["bytes"]] = donor_dec[d0 : d0 + cs["bytes"]]


def apply_body_hair_deltas_to_dec(
    dec_ba: bytearray,
    deltas_dict: dict[str, np.ndarray],
    hide_visor: bool = False,
) -> dict:
    """Apply precomputed `(vb_key -> float64 dxyz)` deltas onto a decompressed .sdo cleanly,
    recomputing watertight smooth normals & tangents and locking neck/wrists/ankles/boundaries."""
    vbs = {v["short_name"]: v for v in parse_vbs(dec_ba)}
    ibs = parse_ibs(dec_ba)
    lm = detect_face_landmarks(dec_ba, vbs)
    neck_lock_y = lm["neck_lock_y"]

    stats = {"parts": 0, "max_disp_mm": 0.0, "max_split_mm": 0.0}
    for vbn, vb in vbs.items():
        for si, s in enumerate(vb["streams"]):
            key = f"{vbn}#{si}"
            if key not in deltas_dict:
                continue
            dxyz = deltas_dict[key]
            if len(dxyz) != s["nverts"]:
                continue

            xyz, nrm, uv_dx, tan, lay = sdo_blender_bridge.read_stream_arrays(dec_ba, vb, si)
            ib = sdo_blender_bridge.match_ib_for_stream(vbs, ibs, vbn, si)
            tris = _strip_to_tris(ib["inds"]) if ib else []

            nv = s["nverts"]
            locked = np.zeros(nv, dtype=bool)
            low = vbn.lower()
            if low.startswith("body") or low.startswith("wear") or low.startswith("pants"):
                locked |= (xyz[:, 1] >= neck_lock_y - 0.12)
                locked |= (xyz[:, 1] <= 2.05)
                locked |= (np.abs(xyz[:, 0]) >= 5.85)
                if tris:
                    for bvi in sdo_blender_bridge.find_boundary_vertices(nv, tris, xyz):
                        locked[bvi] = True

            # Enforce identical quantized group coords & boundary lock (preserving any native sub-micron diff)
            orig_split_mm = 0.0
            new_xyz = xyz.copy()
            groups = defaultdict(list)
            for i in range(nv):
                k = (round(float(xyz[i, 0]) * 10000), round(float(xyz[i, 1]) * 10000), round(float(xyz[i, 2]) * 10000))
                groups[k].append(i)
            for g in groups.values():
                if len(g) > 1:
                    p0 = xyz[g[0]]
                    for gi in g[1:]:
                        orig_split_mm = max(orig_split_mm, float(np.linalg.norm(p0 - xyz[gi]) * 100.0))
                if any(locked[gi] for gi in g):
                    for gi in g:
                        locked[gi] = True
                    continue
                md = dxyz[g].mean(axis=0)
                for gi in g:
                    new_xyz[gi] = xyz[gi] + md

            for g in groups.values():
                if len(g) > 1:
                    p0 = new_xyz[g[0]]
                    for gi in g[1:]:
                        sp = float(np.linalg.norm(p0 - new_xyz[gi]) * 100.0)
                        stats["max_split_mm"] = max(stats["max_split_mm"], max(0.0, sp - orig_split_mm))

            new_nrm, new_tan = sdo_blender_bridge.recompute_normals_and_tangents(
                xyz, new_xyz, nrm, tan, uv_dx, tris, locked, normal_blend=0.55
            )

            base = vb["data_off"] + s["off"]
            st = s["stride"]
            for i in range(nv):
                off = base + i * st
                struct.pack_into(">3f", dec_ba, off + lay["pos_off"], float(new_xyz[i, 0]), float(new_xyz[i, 1]), float(new_xyz[i, 2]))
                if lay["nrm_off"] is not None:
                    struct.pack_into(">4h", dec_ba, off + lay["nrm_off"], int(new_nrm[i, 0]), int(new_nrm[i, 1]), int(new_nrm[i, 2]), int(new_nrm[i, 3]))
                if new_tan is not None and lay["tan_off"] is not None:
                    struct.pack_into(">4h", dec_ba, off + lay["tan_off"], int(new_tan[i, 0]), int(new_tan[i, 1]), int(new_tan[i, 2]), int(new_tan[i, 3]))

            stats["max_disp_mm"] = max(stats["max_disp_mm"], float(np.linalg.norm(new_xyz - xyz, axis=1).max() * 100.0))
            stats["parts"] += 1

    if hide_visor:
        for acc_name in ("Accessory-VB", "Accessory_lodL-VB"):
            if acc_name in vbs and len(vbs[acc_name]["streams"]) >= 2:
                avb = vbs[acc_name]
                s0 = avb["streams"][0]
                lay = sdo_blender_bridge.decode_stream_layout(s0["attrs"], s0["stride"])
                base = avb["data_off"] + s0["off"]
                for i in range(s0["nverts"]):
                    struct.pack_into(">3f", dec_ba, base + i * s0["stride"] + lay["pos_off"], 0.0, 0.0, 0.0)
    return stats


def sculpt_player_body_and_hair(spec: dict, phys: dict[str, float], entries, f0, f1, cache) -> dict:
    folder = spec["folder"]
    sdo_name = f"{spec['out']}.sdo"
    sdo_path = os.path.join(MODEL_DIR, sdo_name)
    cur_dec = bytearray(lzss_decompress(open(sdo_path, "rb").read()))
    donor_dec = _load_clean_donor_meshes(spec["base"], entries, f0, f1, cache)

    # Restore clean Body/Wear/Pants/Accessory/Hair vertices before computing fresh deltas
    _restore_body_hair_from_donor(cur_dec, donor_dec)

    vbs = {v["short_name"]: v for v in parse_vbs(cur_dec)}
    lm = detect_face_landmarks(cur_dec, vbs)
    neck_lock_y = lm["neck_lock_y"]
    prof = HEAD_SCULPT_PROFILES[folder]

    deltas_to_save = {}
    npz_payload = {}

    # 1. Body / Wear / Pants continuous vertex silhouettes
    for vbn, vb in vbs.items():
        low = vbn.lower()
        is_body_stream = (vbn in ("Body-VB", "Body_lodL-VB"))
        is_cloth_stream = (vbn in ("Wear-VB", "Wear_lodL-VB", "Pants-VB", "Pants_lodL-VB"))
        if not (is_body_stream or is_cloth_stream):
            continue
        for si, s in enumerate(vb["streams"]):
            if is_body_stream and len(vb["streams"]) > 1 and si == 0:
                continue  # skip accessory stream 0 inside Body-VB
            xyz, _, _, _, _ = sdo_blender_bridge.read_stream_arrays(cur_dec, vb, si)
            d_arr = np.zeros_like(xyz)
            for i in range(len(xyz)):
                d_arr[i] = _compute_body_cloth_delta(float(xyz[i, 0]), float(xyz[i, 1]), float(xyz[i, 2]), phys, neck_lock_y)
            key = f"{vbn}#{si}"
            deltas_to_save[key] = d_arr
            npz_payload[f"vb_{key}"] = np.clip(np.round(d_arr * 10000.0), -32767, 32767).astype(np.int16)

    # 2. Rigid 3D Hair sculpting (skip dynamic cloth/bone/band streams)
    hy, hx = float(prof.get("hair_y", 0.0)), float(prof.get("hair_x", 0.0))
    if abs(hy) > 1e-4 or abs(hx) > 1e-4:
        for vbn, vb in vbs.items():
            low = vbn.lower()
            if "hair" not in low or "cloth" in low or "bone" in low or "band" in low:
                continue
            for si, s in enumerate(vb["streams"]):
                if s["nverts"] <= 4 or s["attrs"][0] != (4, 3):
                    continue
                xyz, _, _, _, _ = sdo_blender_bridge.read_stream_arrays(cur_dec, vb, si)
                ymin = float(xyz[:, 1].min())
                ymax = float(xyz[:, 1].max())
                d_arr = np.zeros_like(xyz)
                for i in range(len(xyz)):
                    x, y, z = float(xyz[i, 0]), float(xyz[i, 1]), float(xyz[i, 2])
                    t = _smoothstep(ymin + max(0.2, ymax - ymin) * 0.10, ymax, y)
                    dy_h = hy * (0.25 + 0.75 * t)
                    dx_h = x * (hx * _smoothstep(0.18, 0.62, abs(x)))
                    dz_h = -0.022 * t if hy < -0.04 else (0.018 * t if hy > 0.03 else 0.0)
                    mag = math.sqrt(dx_h * dx_h + dy_h * dy_h + dz_h * dz_h)
                    if mag > 0.110:
                        k = 0.110 / mag
                        dx_h *= k; dy_h *= k; dz_h *= k
                    d_arr[i] = [dx_h, dy_h, dz_h]
                key = f"{vbn}#{si}"
                deltas_to_save[key] = d_arr
                npz_payload[f"vb_{key}"] = np.clip(np.round(d_arr * 10000.0), -32767, 32767).astype(np.int16)

    hide_visor = bool(prof.get("hide_visor", False))
    st = apply_body_hair_deltas_to_dec(cur_dec, deltas_to_save, hide_visor=hide_visor)
    assert st["max_split_mm"] < 1e-4, f"{folder}: body/hair split {st['max_split_mm']:.4f}mm"

    open(sdo_path, "wb").write(lzss_compress_literal(bytes(cur_dec)))

    pack_dir = os.path.join(PBR_PACK_DIR, folder)
    os.makedirs(pack_dir, exist_ok=True)
    npz_payload["hide_visor"] = np.array([1 if hide_visor else 0], dtype=np.uint8)
    np.savez_compressed(os.path.join(pack_dir, "body_hair_delta.npz"), **npz_payload)

    return {"folder": folder, "sdo": sdo_name, **st}


def main():
    ap = argparse.ArgumentParser(description="3D Body & Rigid Hair Sculpt + Installer Delta Export")
    ap.add_argument("--player", help="Process single player folder (e.g. 26_ALC)")
    ap.add_argument("--all", action="store_true", help="Process all 59 players")
    args = ap.parse_args()

    physiques = parse_player_physiques()
    specs = build_all_sdo_models.PLAYERS_3D
    if args.player:
        specs = [s for s in specs if s["folder"] == args.player]
    elif not args.all:
        ap.print_help()
        return

    entries = load_directory()
    cache = {}
    with open(vt4_archive.BIN0, "rb") as f0, open(vt4_archive.BIN1, "rb") as f1:
        for spec in specs:
            f = spec["folder"]
            phys = physiques.get(f, {"h": 1.0, "chest": 1.0, "sh": 1.0, "arm": 1.0, "thigh": 1.0, "calf": 1.0})
            st = sculpt_player_body_and_hair(spec, phys, entries, f0, f1, cache)
            print(f"  [BODY+HAIR] {f:9s} ({st['sdo']:14s}) parts={st['parts']} max_disp={st['max_disp_mm']:.2f}mm split={st['max_split_mm']:.4f}mm")
    print(f"DONE: {len(specs)}/{len(specs)} body + hair silhouettes sculpted & exported!")


if __name__ == "__main__":
    main()
