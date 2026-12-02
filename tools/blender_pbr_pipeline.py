#!/usr/bin/env python3
"""
Blender 4.2.23 LTS Cycles Shrinkwrap + True PBR Pipeline for Virtua Tennis 4 Player Models.

Replaces procedural Sobel fake-normals with true 3DMM-guided Blender Shrinkwrap + Cycles
tangent-space Normal baking (+Y verified), Geometric AO baking, physically-grounded gloss/SSS
maps, 4x HD eyes, neck-seam lock (0.0000mm), and 2-view Blender studio audit sheets.

Usage:
  py tools/blender_pbr_pipeline.py --top12
  py tools/blender_pbr_pipeline.py --player 26_ALC
  py tools/blender_pbr_pipeline.py --all
"""
import argparse
import glob
import json
import math
import os
import re
import struct
import subprocess
import sys
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

import vt4_archive
from vt4_archive import load_directory, read_entry, lzss_decompress
from compress_sega_lzss import lzss_compress_literal
from build_ee3_rackets import parse_vbs, parse_ibs
from update_custom_assets import parse_sdo_dds_slots, extract_slot_image, replace_sdo_tex
from sculpt_sdo_head import (
    HEAD_SCULPT_PROFILES,
    detect_face_landmarks,
    compute_face_displacement,
    _read_vb_xyz_nrm,
    _write_vb_xyz_nrm,
    _shift_eye_bones,
)
from import_edited_face_uvs import (
    _soften_face_ao_alpha,
    _upgrade_hd_eyes,
)
from pack_custom_faces import _sync_body_skin
import build_all_sdo_models
import sdo_blender_bridge

BLENDER_EXE = os.path.join(REPO_ROOT, "tools", "blender", "blender.exe")
BAKE_SCRIPT = os.path.join(REPO_ROOT, "tools", "blender_scripts", "bake_face_pbr.py")
FACE3D_PY = os.path.join(REPO_ROOT, "scratch", "face3d_venv", "Scripts", "python.exe")

MODEL_DIR = os.path.join(REPO_ROOT, "game", "archive", "HIGH", "Player", "Model")
FACE_WS_DIR = os.path.join(REPO_ROOT, "assets", "face_uv_workspace")
FACE_REFS_DIR = os.path.join(REPO_ROOT, "assets", "face_refs")
FACE_PACK_DIR = os.path.join(REPO_ROOT, "assets", "face_uv_pack")
PBR_PACK_DIR = os.path.join(REPO_ROOT, "assets", "blender_pbr_pack")
PORTRAITS_PACK_DIR = os.path.join(REPO_ROOT, "assets", "portraits_pack")

TOP12_FOLDERS = [
    "26_ALC", "27_SIN", "28_SAM", "29_AG2", "30_BOR", "31_MCE",
    "32_GRA", "33_SER", "34_SWI", "35_SAB", "36_KUE", "37_NAV",
]
MISMATCH_AUDIT_FOLDERS = [
    "39_MED", "43_KYR", "45_SAF", "61_RUU",
    "62_FRI", "67_COR", "70_SOD", "77_WLD",
]


def _get_player_specs(folders: list[str] | None) -> list[dict]:
    by_folder = {p["folder"]: p for p in build_all_sdo_models.PLAYERS_3D}
    if folders is None:
        return [p for p in build_all_sdo_models.PLAYERS_3D if p["folder"] in HEAD_SCULPT_PROFILES]
    return [by_folder[f] for f in folders if f in by_folder]


def _load_clean_donor_sdo(base_name: str, entries, f0, f1, cache) -> bytes:
    target = f"HIGH/Player/Model/{base_name}.sdo"
    matches = [e for e in entries if e["name"].lower() == target.lower()]
    if not matches:
        raise FileNotFoundError(f"Donor SDO not found in archive: {target}")
    raw = read_entry(entries, matches[0], f0, f1, cache)
    return lzss_decompress(raw)


def _restore_clean_head_from_donor(cur_dec: bytearray, donor_dec: bytes) -> dict:
    """Restore untouched donor Face-VB, Face_lodL-VB, Eyelash VBs, and eye bone translations
    so re-running Blender Shrinkwrap is 100% idempotent with ZERO double-sculpting."""
    cur_vbs = {v["short_name"]: v for v in parse_vbs(cur_dec)}
    don_vbs = {v["short_name"]: v for v in parse_vbs(donor_dec)}

    for vb_name in ("Face-VB", "Face_lodL-VB", "Eyelash-VB", "Eyelash_lodL-VB"):
        if vb_name not in cur_vbs or vb_name not in don_vbs:
            continue
        cv = cur_vbs[vb_name]
        dv = don_vbs[vb_name]
        for si in range(min(len(cv["streams"]), len(dv["streams"]))):
            cs = cv["streams"][si]
            ds = dv["streams"][si]
            if cs["bytes"] == ds["bytes"]:
                c0 = cv["data_off"] + cs["off"]
                d0 = dv["data_off"] + ds["off"]
                cur_dec[c0 : c0 + cs["bytes"]] = donor_dec[d0 : d0 + ds["bytes"]]

    # Restore LeftEye_zero & RightEye_zero bone translations from donor
    p0_cur = cur_dec.find(b"Scene_Root\x00")
    p0_don = donor_dec.find(b"Scene_Root\x00")
    if p0_cur >= 0 and p0_don >= 0:
        for bone in (b"LeftEye_zero", b"RightEye_zero"):
            ic = cur_dec.find(bone + b"\x00", p0_cur)
            id_ = donor_dec.find(bone + b"\x00", p0_don)
            if ic < 0 or id_ < 0:
                continue
            nc = cur_dec.find(b"\x04Node", ic)
            nd = donor_dec.find(b"\x04Node", id_)
            mc = re.search(b"Parameter\\.Translation\x07Variant\x02", cur_dec[ic : nc if nc > ic else ic + 512])
            md = re.search(b"Parameter\\.Translation\x07Variant\x02", donor_dec[id_ : nd if nd > id_ else id_ + 512])
            if mc and md:
                cur_dec[ic + mc.end() : ic + mc.end() + 12] = donor_dec[id_ + md.end() : id_ + md.end() + 12]

    # Extract untouched donor DDS maps (normal RGB, face AO alpha, SSS alpha)
    don_slots = parse_sdo_dds_slots(donor_dec)
    donor_maps = {}
    for sl in don_slots:
        nm = sl["name"].lower()
        if "_n_face_sweat" in nm and "n_sweat" not in donor_maps:
            donor_maps["n_sweat"] = extract_slot_image(donor_dec, sl)
        elif "_n_face" in nm and "n_face" not in donor_maps:
            donor_maps["n_face"] = extract_slot_image(donor_dec, sl)
        elif "_b_face" in nm and "b_face" not in donor_maps:
            donor_maps["b_face"] = extract_slot_image(donor_dec, sl)
        elif "_ss_face_sweat" in nm and "ss_sweat" not in donor_maps:
            donor_maps["ss_sweat"] = extract_slot_image(donor_dec, sl)
        elif "_ss_face" in nm and "ss_face" not in donor_maps:
            donor_maps["ss_face"] = extract_slot_image(donor_dec, sl)
    return donor_maps


def _ensure_bfm_targets_batch(folders: list[str], work_root: str):
    """Run 3DDFA_V2 ONNX BFM3D fitting across multiple frontal photos per player in one subprocess."""
    todo = []
    for folder in folders:
        p_dir = os.path.join(work_root, folder)
        obj_p = os.path.join(p_dir, "bfm_target.obj")
        lm_p = os.path.join(p_dir, "bfm_lm68.json")
        if os.path.isfile(obj_p) and os.path.isfile(lm_p):
            continue
        cands = (
            sorted(glob.glob(os.path.join(FACE_WS_DIR, folder, "ref_prime_*.jpg")))
            + sorted(glob.glob(os.path.join(FACE_REFS_DIR, folder, "ref_*.*")))
        )
        # Also include high-res cutout portrait as fallback candidate if workspace refs fail
        pid = folder.split("_")[0]
        p_png = os.path.join(PORTRAITS_PACK_DIR, f"{pid}.png")
        if os.path.isfile(p_png):
            cands.append(p_png)
        todo.append({"folder": folder, "out_obj": obj_p, "out_lm": lm_p, "cands": cands})

    if not todo or not os.path.isfile(FACE3D_PY):
        return

    req_json = os.path.join(work_root, "_bfm_batch_req.json")
    os.makedirs(work_root, exist_ok=True)
    open(req_json, "w", encoding="utf-8").write(json.dumps(todo, indent=2))

    worker_code = r'''
import json, os, sys
import cv2, numpy as np
from PIL import Image
sys.path.insert(0, r"''' + os.path.join(REPO_ROOT, "tools").replace("\\", "\\\\") + r'''")
import bfm3d_fit

req = json.load(open(sys.argv[1], encoding="utf-8"))
for item in req:
    shps = []
    last_res = None
    used = []
    for img_path in item["cands"]:
        try:
            rgb = np.array(Image.open(img_path).convert("RGB"))
            r = bfm3d_fit.fit_bfm3d(rgb)
            R = r["R"]
            U, _, Vt = np.linalg.svd(R)
            Rn = U @ Vt
            yaw = abs(float(np.degrees(np.arctan2(-Rn[2, 0], np.hypot(Rn[0, 0], Rn[1, 0])))))
            if yaw <= 28.0:
                shps.append(r["alpha_shp"])
                last_res = r
                used.append((os.path.basename(img_path), round(yaw, 1)))
            if len(shps) >= 3:
                break
        except Exception:
            continue
    if not shps or last_res is None:
        print(f"[BFM] {item['folder']}: no frontal face detected (profile fallback)")
        continue
    avg_shp = np.mean(shps, axis=0)
    vn = bfm3d_fit.reconstruct_neutral_bfm(avg_shp)
    tri = last_res["tri"]
    kp = last_res["kp_idx"]
    os.makedirs(os.path.dirname(item["out_obj"]), exist_ok=True)
    with open(item["out_obj"], "w", encoding="utf-8") as f:
        for x, y, z in vn:
            f.write(f"v {x:.3f} {y:.3f} {z:.3f}\n")
        for a, b, c in tri:
            f.write(f"f {a+1} {b+1} {c+1}\n")
    anchors = [
        ((vn[kp[42]] + vn[kp[45]]) * 0.5).tolist(),  # eye_l
        ((vn[kp[36]] + vn[kp[39]]) * 0.5).tolist(),  # eye_r
        vn[kp[30]].tolist(),                         # nose_tip
        vn[kp[27]].tolist(),                         # nose_bridge
        vn[kp[8]].tolist(),                          # chin
    ]
    open(item["out_lm"], "w", encoding="utf-8").write(json.dumps({"neutral_anchors": anchors, "used": used}))
    print(f"[BFM] {item['folder']}: fitted from {len(shps)} photo(s) {used}")
'''
    worker_py = os.path.join(work_root, "_bfm_batch_worker.py")
    open(worker_py, "w", encoding="utf-8").write(worker_code)
    subprocess.run([FACE3D_PY, worker_py, req_json], check=True)


def _load_face_albedo(folder: str, target_size: tuple[int, int], cur_dec: bytes | None = None) -> Image.Image:
    ed_al = os.path.join(FACE_WS_DIR, folder, "edited_face_uv_aligned.png")
    ed = os.path.join(FACE_WS_DIR, folder, "edited_face_uv.png")
    pk = os.path.join(FACE_PACK_DIR, f"{folder}.webp")
    src = ed_al if os.path.isfile(ed_al) else (ed if os.path.isfile(ed) else pk)
    if os.path.isfile(src):
        return Image.open(src).convert("RGB").resize(target_size, Image.Resampling.LANCZOS)
    if cur_dec is not None:
        for sl in parse_sdo_dds_slots(cur_dec):
            if "_b_face" in sl["name"].lower():
                return extract_slot_image(cur_dec, sl).convert("RGB").resize(target_size, Image.Resampling.LANCZOS)
    raise FileNotFoundError(f"Missing face albedo for {folder}: {ed} / {pk}")


def _build_skin_height_and_gloss(face_rgb: Image.Image, uv_lm: dict, out_height_png: str, out_gloss_png: str):
    """Build clean multi-frequency UV heightmap (0.5 neutral, masked to dynamic inner face) for Blender DISPLACE,
    and physically-grounded matte/satin gloss map anchored cleanly to Face-VB eye/nose/mouth UVs."""
    w, h = face_rgb.size
    arr = np.asarray(face_rgb, dtype=np.float32)
    lum = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]

    lum_im = Image.fromarray(np.clip(lum, 0, 255).astype(np.uint8), "L")
    l_broad = np.asarray(lum_im.filter(ImageFilter.GaussianBlur(radius=20)), dtype=np.float32)
    l_med = np.asarray(lum_im.filter(ImageFilter.GaussianBlur(radius=3.2)), dtype=np.float32)
    l_fine = np.asarray(lum_im.filter(ImageFilter.GaussianBlur(radius=0.8)), dtype=np.float32)

    band_med = np.clip((l_med - l_broad) / 140.0, -0.12, 0.12)
    band_fine = np.clip((l_fine - l_med) / 95.0, -0.11, 0.11)
    l_grad = np.hypot(np.gradient(l_broad, axis=0), np.gradient(l_broad, axis=1))
    edge_damp = np.clip(1.0 - np.clip((l_grad - 4.0) / 10.0, 0.0, 1.0) * 0.85, 0.15, 1.0)

    rng = np.random.default_rng(20261202)
    pore_base = rng.normal(0.0, 1.0, (512, 512)).astype(np.float32)
    pore_im = Image.fromarray(np.clip(128.0 + pore_base * 34.0, 0, 255).astype(np.uint8), "L").filter(
        ImageFilter.GaussianBlur(radius=0.75)
    )
    if pore_im.size != (w, h):
        pore_im = pore_im.resize((w, h), Image.Resampling.BILINEAR)
    pore_field = (np.asarray(pore_im, dtype=np.float32) - 128.0) / 128.0

    mask_im = sdo_blender_bridge.make_dynamic_face_mask(w, h, uv_lm, strength=1.0)
    mask = np.asarray(mask_im, dtype=np.float32) / 255.0

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    un = xx / float(w)
    vn = yy / float(h)
    r_minus_g = (arr[..., 0] - arr[..., 1]) / 255.0

    rel_h = (0.45 * band_med * edge_damp + 0.55 * band_fine * edge_damp + 0.10 * pore_field) * mask
    h_u8 = np.clip(np.round((0.5 + rel_h) * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(h_u8, "L").save(out_height_png)

    # Anchor T-zone dynamically to Face-VB landmarks
    nu, nv = uv_lm["nose"]
    mu, mv = uv_lm["mouth"]
    ey_v = 0.5 * (uv_lm["re"][1] + uv_lm["le"][1])
    eye_sep = max(0.08, abs(uv_lm["le"][0] - uv_lm["re"][0]))
    f_h = max(0.10, uv_lm["chin"][1] - ey_v)

    dark_hair = np.clip((95.0 - lum) / 55.0, 0.0, 1.0)
    t_nose = np.exp(-0.5 * (((un - nu) / (0.22 * eye_sep)) ** 2 + ((vn - (nv - 0.12 * f_h)) / (0.38 * f_h)) ** 2))
    t_fore = np.exp(-0.5 * (((un - nu) / (0.68 * eye_sep)) ** 2 + ((vn - (ey_v - 0.34 * f_h)) / (0.22 * f_h)) ** 2))
    t_lips = np.exp(-0.5 * (((un - mu) / (0.36 * eye_sep)) ** 2 + ((vn - mv) / (0.13 * f_h)) ** 2)) * np.clip(r_minus_g * 3.5, 0.0, 1.0)
    gloss = (40.0 + 30.0 * t_nose + 18.0 * t_fore + 34.0 * t_lips) * (1.0 - 0.76 * dark_hair)
    gloss_im = Image.fromarray(np.clip(np.round(gloss), 6, 105).astype(np.uint8), "L").resize(
        (512, 512), Image.Resampling.BILINEAR
    )
    gloss_im.save(out_gloss_png)
    return gloss_im


def _compose_final_textures(
    folder: str,
    sdo_name: str,
    face_rgb: Image.Image,
    donor_maps: dict,
    baked_normal_raw: Image.Image,
    baked_ao_raw: Image.Image,
    gloss_512: Image.Image,
    uv_lm: dict,
    out_tex_dir: str,
):
    """Composite Cycles-baked Normal, Cycles-baked AO, physically-grounded Gloss & Sweat,
    and player-matched SSS into <out_tex_dir>/ matching bridge DDS filenames."""
    os.makedirs(out_tex_dir, exist_ok=True)

    bw, bh = face_rgb.size
    if "b_face" in donor_maps:
        don_a = donor_maps["b_face"].getchannel("A").resize((bw, bh), Image.Resampling.BILINEAR)
        don_a = _soften_face_ao_alpha(don_a, sdo_name)
        don_a_arr = np.asarray(don_a, dtype=np.float32)
    else:
        don_a_arr = np.full((bh, bw), 235.0, dtype=np.float32)

    cyc_ao = np.asarray(baked_ao_raw.convert("L").resize((bw, bh), Image.Resampling.BILINEAR), dtype=np.float32)
    cyc_ao_norm = np.clip(65.0 + cyc_ao * 0.78, 0.0, 255.0)
    mask_ao = np.asarray(sdo_blender_bridge.make_dynamic_face_mask(bw, bh, uv_lm, strength=0.72), dtype=np.float32) / 255.0
    final_ao = np.clip(don_a_arr * (1.0 - 0.42 * mask_ao) + cyc_ao_norm * (0.42 * mask_ao), 0, 255).astype(np.uint8)
    face_rgba = Image.merge("RGBA", (*face_rgb.split(), Image.fromarray(final_ao, "L")))
    face_rgba.save(os.path.join(out_tex_dir, "face_albedo.png"))

    nw, nh = 512, 512
    don_n_im = donor_maps.get("n_face")
    if don_n_im is not None:
        don_n_rgb = don_n_im.convert("RGB").resize((nw, nh), Image.Resampling.BILINEAR)
        don_n_a = don_n_im.getchannel("A").resize((nw, nh), Image.Resampling.BILINEAR)
    else:
        don_n_rgb = Image.new("RGB", (nw, nh), (128, 128, 255))
        don_n_a = Image.new("L", (nw, nh), 40)

    cyc_n_rgb = baked_normal_raw.convert("RGB").resize((nw, nh), Image.Resampling.LANCZOS)
    mask_n = sdo_blender_bridge.make_dynamic_face_mask(nw, nh, uv_lm, strength=0.90)
    comp_n_rgb = Image.composite(cyc_n_rgb, don_n_rgb, mask_n)

    mask_g = np.asarray(sdo_blender_bridge.make_dynamic_face_mask(nw, nh, uv_lm, strength=0.92), dtype=np.float32) / 255.0
    g_new = np.asarray(gloss_512, dtype=np.float32)
    g_don = np.asarray(don_n_a, dtype=np.float32)
    comp_n_a = np.clip(g_don * (1.0 - mask_g) + g_new * mask_g, 0, 255).astype(np.uint8)
    Image.merge("RGBA", (*comp_n_rgb.split(), Image.fromarray(comp_n_a, "L"))).save(
        os.path.join(out_tex_dir, "face_normal.png")
    )

    nu, nv = uv_lm["nose"]
    ey_v = 0.5 * (uv_lm["re"][1] + uv_lm["le"][1])
    eye_sep = max(0.08, abs(uv_lm["le"][0] - uv_lm["re"][0]))
    f_h = max(0.10, uv_lm["chin"][1] - ey_v)
    yy, xx = np.mgrid[0:nh, 0:nw].astype(np.float32)
    un, vn = xx / nw, yy / nh
    sweat_zone = (
        np.exp(-0.5 * (((un - nu) / (0.78 * eye_sep)) ** 2 + ((vn - (ey_v - 0.30 * f_h)) / (0.30 * f_h)) ** 2))
        + 0.75 * np.exp(-0.5 * (((abs(un - nu) - 0.70 * eye_sep) / (0.40 * eye_sep)) ** 2 + ((vn - nv) / (0.30 * f_h)) ** 2))
        + 0.65 * np.exp(-0.5 * (((un - nu) / (0.25 * eye_sep)) ** 2 + ((vn - (nv - 0.10 * f_h)) / (0.42 * f_h)) ** 2))
    )
    sweat_a = np.clip(comp_n_a.astype(np.float32) + sweat_zone * 125.0 * mask_g, 0, 225).astype(np.uint8)
    Image.merge("RGBA", (*comp_n_rgb.split(), Image.fromarray(sweat_a, "L"))).save(
        os.path.join(out_tex_dir, "face_normal_sweat.png")
    )

    # 3. face_sss.png & face_sss_sweat.png (256x256): player-matched warm subsurface tint
    sw, sh = 256, 256
    f_small = np.asarray(face_rgb.resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.float32)
    # Subsurface scattering energy matches SEGA's ~ (0.46*R, 0.42*G, 0.45*B) warm hemoglobin shift
    sss_r = np.clip(f_small[..., 0] * 0.47, 10, 200)
    sss_g = np.clip(f_small[..., 1] * 0.42, 6, 140)
    sss_b = np.clip(f_small[..., 2] * 0.44, 5, 115)
    sss_rgb = np.stack([sss_r, sss_g, sss_b], axis=-1).astype(np.uint8)
    for k, fname in (("ss_face", "face_sss.png"), ("ss_sweat", "face_sss_sweat.png")):
        if k in donor_maps:
            sa = donor_maps[k].getchannel("A").resize((sw, sh), Image.Resampling.BILINEAR)
        else:
            sa = Image.new("L", (sw, sh), 225)
        Image.merge("RGBA", (*Image.fromarray(sss_rgb, "RGB").split(), sa)).save(os.path.join(out_tex_dir, fname))


def _tile_audit_sheet(render_entries: list[dict], out_path: str):
    """Assemble all studio renders (front + 3/4) into a single visual inspection grid PNG."""
    cols = 4  # 4 players per row, each tile shows Front | 3/4 side by side
    pw, ph = 380, 250
    pad, hdr = 10, 48
    rows = max(1, math.ceil(len(render_entries) / cols))
    W = cols * pw + (cols + 1) * pad
    H = hdr + rows * ph + (rows + 1) * pad
    sheet = Image.new("RGB", (W, H), (12, 14, 20))
    draw = ImageDraw.Draw(sheet)
    draw.text((16, 10), "VT4 BLENDER 4.2 CYCLES SHRINKWRAP + TRUE PBR AUDIT (FRONT + 3/4)", fill=(240, 246, 255))
    draw.text((16, 28), "3DMM Shrinkwrap + Calibrated Profile | Cycles Tangent Normal (+Y) + Geometric AO + Matte/Satin Gloss", fill=(155, 205, 180))

    for i, item in enumerate(render_entries):
        r, c = divmod(i, cols)
        x0 = pad + c * (pw + pad)
        y0 = hdr + pad + r * (ph + pad)
        draw.rectangle((x0, y0, x0 + pw - 1, y0 + ph - 1), fill=(20, 23, 30), outline=(55, 62, 78))
        hw = (pw - 12) // 2
        vh = ph - 30
        if os.path.isfile(item["front"]):
            f_im = Image.open(item["front"]).convert("RGB").resize((hw, vh), Image.Resampling.LANCZOS)
            sheet.paste(f_im, (x0 + 4, y0 + 24))
        if os.path.isfile(item["three_q"]):
            q_im = Image.open(item["three_q"]).convert("RGB").resize((hw, vh), Image.Resampling.LANCZOS)
            sheet.paste(q_im, (x0 + 8 + hw, y0 + 24))
        lbl = f"{item['folder']} | disp={item['max_disp_mm']:.1f}mm | bfm={'Y' if item['has_bfm'] else 'N'}"
        draw.text((x0 + 6, y0 + 5), lbl, fill=(140, 240, 190))

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    sheet.save(out_path)
    print(f"Saved Blender Studio Audit Sheet -> {out_path}")


def _export_sega_free_pbr_pack(
    folder: str,
    face_xyz_clean: np.ndarray,
    face_xyz_sculpted: np.ndarray,
    lodL_xyz_clean: np.ndarray | None,
    lodL_xyz_sculpted: np.ndarray | None,
    prof: dict,
    uv_lm: dict,
    baked_normal_raw: Image.Image,
    baked_ao_raw: Image.Image,
    gloss_512: Image.Image,
):
    """Export 100% SEGA-free original Blender outputs (`normal_rgb.webp`, `ao_gloss.webp`, `head_delta.npz`)
    into `assets/blender_pbr_pack/<folder>/` for offline 1-click installer reconstruction."""
    out_dir = os.path.join(PBR_PACK_DIR, folder)
    os.makedirs(out_dir, exist_ok=True)

    nw, nh = 512, 512
    # Blend baked normal cleanly toward neutral flat tangent (128,128,255) outside dynamic inner-face mask (0% SEGA pixels!)
    flat_n = Image.new("RGB", (nw, nh), (128, 128, 255))
    cyc_n = baked_normal_raw.convert("RGB").resize((nw, nh), Image.Resampling.LANCZOS)
    mask_n = sdo_blender_bridge.make_dynamic_face_mask(nw, nh, uv_lm, strength=0.95)
    pure_n = Image.composite(cyc_n, flat_n, mask_n)
    pure_n.save(os.path.join(out_dir, "normal_rgb.webp"), format="WEBP", quality=92, method=4)

    # Pack R=Cycles geometric AO (512x512), G=matte/satin gloss (512x512), B=sweat T-zone gloss (512x512)
    ao_512 = baked_ao_raw.convert("L").resize((nw, nh), Image.Resampling.LANCZOS)
    g_arr = np.asarray(gloss_512.resize((nw, nh), Image.Resampling.BILINEAR), dtype=np.float32)
    mask_g = np.asarray(sdo_blender_bridge.make_dynamic_face_mask(nw, nh, uv_lm, strength=0.92), dtype=np.float32) / 255.0
    nu, nv = uv_lm["nose"]
    ey_v = 0.5 * (uv_lm["re"][1] + uv_lm["le"][1])
    eye_sep = max(0.08, abs(uv_lm["le"][0] - uv_lm["re"][0]))
    f_h = max(0.10, uv_lm["chin"][1] - ey_v)
    yy, xx = np.mgrid[0:nh, 0:nw].astype(np.float32)
    un, vn = xx / nw, yy / nh
    sweat_zone = (
        np.exp(-0.5 * (((un - nu) / (0.78 * eye_sep)) ** 2 + ((vn - (ey_v - 0.30 * f_h)) / (0.30 * f_h)) ** 2))
        + 0.75 * np.exp(-0.5 * (((abs(un - nu) - 0.70 * eye_sep) / (0.40 * eye_sep)) ** 2 + ((vn - nv) / (0.30 * f_h)) ** 2))
        + 0.65 * np.exp(-0.5 * (((un - nu) / (0.25 * eye_sep)) ** 2 + ((vn - (nv - 0.10 * f_h)) / (0.42 * f_h)) ** 2))
    )
    sweat_512 = np.clip(g_arr + sweat_zone * 125.0 * mask_g, 0, 225).astype(np.uint8)
    ao_gloss_rgb = Image.merge("RGB", (ao_512, Image.fromarray(np.clip(g_arr, 0, 255).astype(np.uint8), "L"), Image.fromarray(sweat_512, "L")))
    ao_gloss_rgb.save(os.path.join(out_dir, "ao_gloss.webp"), format="WEBP", quality=90, method=4)

    # Pure displacement deltas in 0.01 mm integer units (1.0 dm = 100 mm -> * 10000.0 fits int16 up to +-327mm!)
    d_face = np.clip(np.round((face_xyz_sculpted - face_xyz_clean) * 10000.0), -32767, 32767).astype(np.int16)
    save_kwargs = {
        "face_dxyz": d_face,
        "eye_spacing": np.array([float(prof.get("eye_spacing", 0.0))], dtype=np.float32),
        "hide_visor": np.array([1 if prof.get("hide_visor", False) else 0], dtype=np.uint8),
    }
    if lodL_xyz_clean is not None and lodL_xyz_sculpted is not None:
        save_kwargs["face_lodL_dxyz"] = np.clip(
            np.round((lodL_xyz_sculpted - lodL_xyz_clean) * 10000.0), -32767, 32767
        ).astype(np.int16)
    np.savez_compressed(os.path.join(out_dir, "head_delta.npz"), **save_kwargs)


def process_player(spec: dict, work_root: str, entries, f0, f1, cache, samples: int = 32, render_audit: bool = True) -> dict:
    t0 = time.perf_counter()
    folder = spec["folder"]
    sdo_name = f"{spec['out']}.sdo"
    sdo_path = os.path.join(MODEL_DIR, sdo_name)
    if not os.path.isfile(sdo_path):
        raise FileNotFoundError(f"Missing target SDO: {sdo_path}")

    p_work = os.path.join(work_root, folder)
    exp_dir = os.path.join(p_work, "export")
    os.makedirs(p_work, exist_ok=True)

    # 1. Restore clean donor head geometry/bones into a staging buffer before exporting
    cur_dec = bytearray(lzss_decompress(open(sdo_path, "rb").read()))
    donor_dec = _load_clean_donor_sdo(spec["base"], entries, f0, f1, cache)
    donor_maps = _restore_clean_head_from_donor(cur_dec, donor_dec)

    clean_stage_sdo = os.path.join(p_work, "_clean_stage.sdo")
    open(clean_stage_sdo, "wb").write(lzss_compress_literal(bytes(cur_dec)))

    manifest = sdo_blender_bridge.export_sdo(clean_stage_sdo, exp_dir)
    lm = manifest["landmarks"]

    # Precompute curated profile deltas for clean donor Face-VB vertices & dynamic UV bounds
    vbs = {v["short_name"]: v for v in parse_vbs(cur_dec)}
    face_xyz, _ = _read_vb_xyz_nrm(cur_dec, vbs["Face-VB"])
    uv_lm = sdo_blender_bridge.detect_face_uv_bounds(cur_dec, vbs, lm)
    prof = HEAD_SCULPT_PROFILES[folder]
    prof_deltas = [list(compute_face_displacement(x, y, z, lm, prof)) for (x, y, z) in face_xyz]

    # 2. Load high-res face albedo and build multi-band heightmap + gloss mask
    face_rgb = _load_face_albedo(folder, (1024, 1024), cur_dec=bytes(cur_dec))
    alb_png = os.path.join(p_work, "player_face_albedo.png")
    height_png = os.path.join(p_work, "skin_height.png")
    gloss_png = os.path.join(p_work, "skin_gloss_512.png")
    face_rgb.save(alb_png)
    gloss_512 = _build_skin_height_and_gloss(face_rgb, uv_lm, height_png, gloss_png)

    # 3. Prepare Blender job JSON
    baked_raw_dir = os.path.join(p_work, "baked_raw")
    os.makedirs(baked_raw_dir, exist_ok=True)
    out_face_obj = os.path.join(exp_dir, "face_sculpted.obj")
    out_face_lo_obj = os.path.join(exp_dir, "face_lodL_sculpted.obj")
    out_nrm_raw = os.path.join(baked_raw_dir, "face_normal_raw.png")
    out_ao_raw = os.path.join(baked_raw_dir, "face_ao_raw.png")
    out_front = os.path.join(p_work, "studio_front.png")
    out_3q = os.path.join(p_work, "studio_3q.png")
    out_stats = os.path.join(p_work, "blender_stats.json")

    bfm_obj = os.path.join(p_work, "bfm_target.obj")
    bfm_lm = os.path.join(p_work, "bfm_lm68.json")

    job = {
        "folder": folder,
        "work_dir": p_work,
        "samples": samples,
        "face_obj": os.path.join(exp_dir, "face.obj"),
        "face_lodL_obj": os.path.join(exp_dir, "face_lodL.obj"),
        "out_face_obj": out_face_obj,
        "out_face_lodL_obj": out_face_lo_obj,
        "bfm_obj": bfm_obj if os.path.isfile(bfm_obj) else None,
        "bfm_lm_json": bfm_lm if os.path.isfile(bfm_lm) else None,
        "landmarks": lm,
        "sculpt_profile": prof,
        "profile_deltas": prof_deltas,
        "height_png": height_png,
        "normal_w": 512,
        "normal_h": 512,
        "ao_w": 1024,
        "ao_h": 1024,
        "out_normal_raw_png": out_nrm_raw,
        "out_ao_raw_png": out_ao_raw,
        "preview_albedo_png": alb_png if render_audit else None,
        "preview_gloss_png": gloss_png if render_audit else None,
        "render_audit_front": out_front if render_audit else None,
        "render_audit_3q": out_3q if render_audit else None,
        "out_stats_json": out_stats,
    }
    job_path = os.path.join(p_work, "blender_job.json")
    open(job_path, "w", encoding="utf-8").write(json.dumps(job))

    subprocess.run(
        [BLENDER_EXE, "--background", "--python", BAKE_SCRIPT, "--", job_path],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    bl_stats = json.load(open(out_stats, encoding="utf-8"))

    # 4. Compose final textures & re-import sculpted meshes + textures into staging SDO
    baked_final_dir = os.path.join(exp_dir, "textures_baked")
    nrm_raw_im = Image.open(out_nrm_raw)
    ao_raw_im = Image.open(out_ao_raw)
    _compose_final_textures(
        folder,
        sdo_name,
        face_rgb,
        donor_maps,
        nrm_raw_im,
        ao_raw_im,
        gloss_512,
        uv_lm,
        baked_final_dir,
    )

    # Export SEGA-free PBR pack & pure displacement deltas for standalone installer
    sculpt_face_arr = sdo_blender_bridge._load_obj_verts(out_face_obj)
    clean_face_arr = np.array(face_xyz, dtype=np.float64)
    clean_lodL_arr = None
    sculpt_lodL_arr = None
    if "Face_lodL-VB" in vbs and os.path.isfile(out_face_lo_obj):
        lo_xyz, _ = _read_vb_xyz_nrm(cur_dec, vbs["Face_lodL-VB"])
        clean_lodL_arr = np.array(lo_xyz, dtype=np.float64)
        sculpt_lodL_arr = sdo_blender_bridge._load_obj_verts(out_face_lo_obj)
    _export_sega_free_pbr_pack(
        folder, clean_face_arr, sculpt_face_arr, clean_lodL_arr, sculpt_lodL_arr,
        prof, uv_lm, nrm_raw_im, ao_raw_im, gloss_512,
    )

    repacked_stage = os.path.join(p_work, "_repacked_stage.sdo")
    imp_stats = sdo_blender_bridge.import_sdo(clean_stage_sdo, exp_dir, repacked_stage, baked_tex_dir=baked_final_dir)

    # 5. Apply eye_spacing bone/lash sync + 4x HD eyes + body skin tone sync -> write final .sdo!
    final_dec = bytearray(lzss_decompress(open(repacked_stage, "rb").read()))
    esp = float(prof.get("eye_spacing", 0.0))
    if abs(esp) > 1e-5:
        _shift_eye_bones(final_dec, esp)
        fvbs = {v["short_name"]: v for v in parse_vbs(final_dec)}
        for lash_name in ("Eyelash-VB", "Eyelash_lodL-VB"):
            if lash_name in fvbs:
                lvb = fvbs[lash_name]
                lxyz, lnrm = _read_vb_xyz_nrm(final_dec, lvb)
                lnew = [(x + (esp if x >= 0 else -esp), y, z) for (x, y, z) in lxyz]
                _write_vb_xyz_nrm(final_dec, lvb, lnew, lnrm)

    final_slots = {s["name"]: s for s in parse_sdo_dds_slots(final_dec)}
    _upgrade_hd_eyes(final_dec, final_slots, folder)
    face_rgba_final = Image.open(os.path.join(baked_final_dir, "face_albedo.png")).convert("RGBA")
    donor_b_face = donor_maps.get("b_face", face_rgba_final).convert("RGBA")
    _sync_body_skin(final_dec, final_slots, donor_b_face, face_rgba_final)

    open(sdo_path, "wb").write(lzss_compress_literal(bytes(final_dec)))

    # Assert strict physical & seam invariants
    assert imp_stats["neck_seam_mm"] == 0.0, f"{folder}: neck_seam={imp_stats['neck_seam_mm']}"
    assert bl_stats["max_disp_mm"] <= 13.5, f"{folder}: max_disp={bl_stats['max_disp_mm']}"
    assert bl_stats["eye_max_mm"] <= 2.5, f"{folder}: eye_max={bl_stats['eye_max_mm']}"

    dt = time.perf_counter() - t0
    print(
        f"  [OK] {folder:9s} ({sdo_name:14s}) dev={bl_stats['device']} bfm={bl_stats['has_bfm']} "
        f"disp={bl_stats['max_disp_mm']:.2f}mm neck={imp_stats['neck_seam_mm']:.4f}mm "
        f"eye={bl_stats['eye_max_mm']:.2f}mm tex={len(imp_stats['textures_replaced'])} ({dt:.1f}s)"
    )
    return {
        "folder": folder,
        "sdo": sdo_name,
        "has_bfm": bl_stats["has_bfm"],
        "max_disp_mm": bl_stats["max_disp_mm"],
        "neck_seam_mm": imp_stats["neck_seam_mm"],
        "eye_max_mm": bl_stats["eye_max_mm"],
        "front": out_front,
        "three_q": out_3q,
        "sec": round(dt, 1),
    }


def main():
    ap = argparse.ArgumentParser(description="VT4 Blender 4.2 Cycles Shrinkwrap + PBR Pipeline")
    ap.add_argument("--top12", action="store_true", help="Run pilot on Top 12 priority stars")
    ap.add_argument("--player", help="Run on a single player folder (e.g. 26_ALC)")
    ap.add_argument("--all", action="store_true", help="Run on all 57 sculpted players")
    ap.add_argument("--samples", type=int, default=32, help="Cycles samples per bake")
    ap.add_argument("--work-dir", default=None, help="Override scratch working directory")
    ap.add_argument("--skip-existing", action="store_true", help="Skip players whose blender_stats.json + PBR pack already exist")
    args = ap.parse_args()

    if args.player:
        targets = [args.player]
        work_root = args.work_dir or os.path.join(REPO_ROOT, "scratch", "blender_pbr_work")
        audit_png = os.path.join(work_root, f"audit_{args.player}.png")
    elif args.top12:
        targets = TOP12_FOLDERS
        work_root = args.work_dir or os.path.join(REPO_ROOT, "scratch", "blender_pbr_top12")
        audit_png = os.path.join(work_root, "turntable_audit_top12.png")
    elif args.all:
        targets = None
        work_root = args.work_dir or os.path.join(REPO_ROOT, "scratch", "blender_pbr_all")
        audit_png = os.path.join(work_root, "turntable_audit_all.png")
    else:
        ap.print_help()
        return

    specs = _get_player_specs(targets)
    folders = [s["folder"] for s in specs]
    print(f"=== BLENDER 4.2 CYCLES PBR PIPELINE ({len(specs)} player(s), samples={args.samples}) ===")

    _ensure_bfm_targets_batch(folders, work_root)

    entries = load_directory()
    cache = {}
    results = []
    with open(vt4_archive.BIN0, "rb") as f0, open(vt4_archive.BIN1, "rb") as f1:
        for spec in specs:
            f = spec["folder"]
            do_render = (not args.all) or (f in TOP12_FOLDERS) or (f in MISMATCH_AUDIT_FOLDERS)
            st_json = os.path.join(work_root, f, "blender_stats.json")
            pk_dir = os.path.join(PBR_PACK_DIR, f)
            if (
                args.skip_existing
                and os.path.isfile(st_json)
                and os.path.isfile(os.path.join(pk_dir, "head_delta.npz"))
                and os.path.isfile(os.path.join(pk_dir, "normal_rgb.webp"))
                and os.path.isfile(os.path.join(MODEL_DIR, f"{spec['out']}.sdo"))
            ):
                bl_st = json.load(open(st_json, encoding="utf-8"))
                results.append({
                    "folder": f,
                    "sdo": f"{spec['out']}.sdo",
                    "has_bfm": bl_st["has_bfm"],
                    "max_disp_mm": bl_st["max_disp_mm"],
                    "neck_seam_mm": bl_st["neck_seam_mm"],
                    "eye_max_mm": bl_st["eye_max_mm"],
                    "front": os.path.join(work_root, f, "studio_front.png"),
                    "three_q": os.path.join(work_root, f, "studio_3q.png"),
                    "sec": 0.0,
                })
                continue
            res = process_player(spec, work_root, entries, f0, f1, cache, samples=args.samples, render_audit=do_render)
            results.append(res)

    audit_items = [r for r in results if os.path.isfile(r["front"])]
    if args.all:
        top_items = [r for r in audit_items if r["folder"] in TOP12_FOLDERS]
        mis_items = [r for r in audit_items if r["folder"] in MISMATCH_AUDIT_FOLDERS]
        if top_items:
            _tile_audit_sheet(top_items, os.path.join(work_root, "turntable_audit_top12.png"))
        if mis_items:
            _tile_audit_sheet(mis_items, os.path.join(work_root, "turntable_audit_mismatches.png"))
    elif audit_items:
        _tile_audit_sheet(audit_items, audit_png)
    open(os.path.join(work_root, "summary.json"), "w", encoding="utf-8").write(json.dumps(results, indent=2))
    print(f"DONE: {len(results)}/{len(specs)} baked & verified!")


if __name__ == "__main__":
    main()
