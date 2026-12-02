#!/usr/bin/env python3
"""
Standalone Zero-Blender PBR & 3DMM Sculpt Applier for VT4 Legends 1-Click Installer.

Applies the SEGA-free pre-baked Blender 4.2 Cycles outputs in `assets/blender_pbr_pack/<folder>/`
  - `normal_rgb.webp`     (Cycles tangent-space Normal RGB, +Y verified)
  - `ao_gloss.webp`       (R = Cycles geometric AO, G = matte/satin gloss, B = sweat gloss)
  - `head_delta.npz`      (3DMM Shrinkwrap + profile head & LOD vertex deltas + eye spacing)
  - `body_hair_delta.npz` (Athletic body silhouette + rigid 3D hair vertex deltas)
onto freshly built local retail `.sdo` files using ONLY Pillow + NumPy.
"""
import argparse
from collections import defaultdict
import os
import struct
import sys
import numpy as np
from PIL import Image

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

from vt4_archive import lzss_decompress
from compress_sega_lzss import lzss_compress_literal
from build_ee3_rackets import parse_vbs, parse_ibs
from update_custom_assets import parse_sdo_dds_slots, extract_slot_image, replace_sdo_tex
from sculpt_sdo_head import _strip_to_tris, detect_face_landmarks, _read_vb_xyz_nrm, _write_vb_xyz_nrm, _shift_eye_bones
from import_edited_face_uvs import _soften_face_ao_alpha, _upgrade_hd_eyes
import build_all_sdo_models
import sdo_blender_bridge
import blender_body_hair_sculpt

PBR_PACK_DIR = os.path.join(REPO_ROOT, "assets", "blender_pbr_pack")


def _apply_face_deltas(dec_ba: bytearray, head_npz: dict, neck_lock_y: float) -> float:
    vbs = {v["short_name"]: v for v in parse_vbs(dec_ba)}
    ibs = parse_ibs(dec_ba)
    max_neck_mm = 0.0

    for vb_name, key in (("Face-VB", "face_dxyz"), ("Face_lodL-VB", "face_lodL_dxyz")):
        if vb_name not in vbs or key not in head_npz:
            continue
        vb = vbs[vb_name]
        s = vb["streams"][0]
        d_dm = head_npz[key].astype(np.float64) / 10000.0
        if len(d_dm) != s["nverts"]:
            continue

        xyz, nrm, uv_dx, tan, lay = sdo_blender_bridge.read_stream_arrays(dec_ba, vb, 0)
        ib = sdo_blender_bridge.match_ib_for_stream(vbs, ibs, vb_name, 0)
        tris = _strip_to_tris(ib["inds"]) if ib else []

        locked = xyz[:, 1] <= neck_lock_y
        new_xyz = xyz.copy()
        new_xyz[~locked] += d_dm[~locked]
        if vb_name == "Face-VB" and np.any(locked):
            max_neck_mm = float(np.linalg.norm(new_xyz[locked] - xyz[locked], axis=1).max() * 100.0)

        new_nrm, new_tan = sdo_blender_bridge.recompute_normals_and_tangents(
            xyz, new_xyz, nrm, tan, uv_dx, tris, locked, normal_blend=0.65
        )
        base = vb["data_off"] + s["off"]
        st = s["stride"]
        for i in range(s["nverts"]):
            off = base + i * st
            struct.pack_into(">3f", dec_ba, off + lay["pos_off"], float(new_xyz[i, 0]), float(new_xyz[i, 1]), float(new_xyz[i, 2]))
            if lay["nrm_off"] is not None:
                struct.pack_into(">4h", dec_ba, off + lay["nrm_off"], int(new_nrm[i, 0]), int(new_nrm[i, 1]), int(new_nrm[i, 2]), int(new_nrm[i, 3]))
            if new_tan is not None and lay["tan_off"] is not None:
                struct.pack_into(">4h", dec_ba, off + lay["tan_off"], int(new_tan[i, 0]), int(new_tan[i, 1]), int(new_tan[i, 2]), int(new_tan[i, 3]))

    esp = float(head_npz["eye_spacing"][0]) if "eye_spacing" in head_npz else 0.0
    if abs(esp) > 1e-5:
        _shift_eye_bones(dec_ba, esp)
        fvbs = {v["short_name"]: v for v in parse_vbs(dec_ba)}
        for lash_name in ("Eyelash-VB", "Eyelash_lodL-VB"):
            if lash_name in fvbs:
                lvb = fvbs[lash_name]
                lxyz, lnrm = _read_vb_xyz_nrm(dec_ba, lvb)
                lnew = [(x + (esp if x >= 0 else -esp), y, z) for (x, y, z) in lxyz]
                _write_vb_xyz_nrm(dec_ba, lvb, lnew, lnrm)
    return max_neck_mm


def _apply_pbr_textures(dec_ba: bytearray, sdo_name: str, folder: str, nrm_webp: str, ao_gloss_webp: str, uv_lm: dict | None = None):
    slots = {s["name"]: s for s in parse_sdo_dds_slots(dec_ba)}
    nrm_pure = Image.open(nrm_webp).convert("RGB")
    ao_g_r, gloss_g, sweat_b = Image.open(ao_gloss_webp).convert("RGB").split()

    face_rgb = None
    for sname, fslot in slots.items():
        if "_b_face" in sname.lower():
            cur_f = extract_slot_image(dec_ba, fslot)
            bw, bh = cur_f.size
            face_rgb = cur_f.convert("RGB")
            don_a = _soften_face_ao_alpha(cur_f.getchannel("A"), sdo_name)
            don_a_arr = np.asarray(don_a, dtype=np.float32)
            cyc_ao = np.asarray(ao_g_r.resize((bw, bh), Image.Resampling.BILINEAR), dtype=np.float32)
            cyc_ao_norm = np.clip(65.0 + cyc_ao * 0.78, 0.0, 255.0)
            mask_ao = np.asarray(sdo_blender_bridge.make_dynamic_face_mask(bw, bh, uv_lm, strength=0.72), dtype=np.float32) / 255.0
            final_ao = np.clip(don_a_arr * (1.0 - 0.42 * mask_ao) + cyc_ao_norm * (0.42 * mask_ao), 0, 255).astype(np.uint8)
            replace_sdo_tex(dec_ba, fslot, Image.merge("RGBA", (*face_rgb.split(), Image.fromarray(final_ao, "L"))))
            break

    for sname, nslot in slots.items():
        low = sname.lower()
        if "_n_face" in low:
            nw, nh = nslot["w"], nslot["h"]
            orig_n = extract_slot_image(dec_ba, nslot)
            don_rgb = orig_n.convert("RGB").resize((nw, nh), Image.Resampling.BILINEAR)
            don_a = np.asarray(orig_n.getchannel("A").resize((nw, nh), Image.Resampling.BILINEAR), dtype=np.float32)
            comp_rgb = Image.composite(nrm_pure.resize((nw, nh), Image.Resampling.LANCZOS), don_rgb, sdo_blender_bridge.make_dynamic_face_mask(nw, nh, uv_lm, strength=0.90))
            g_src = sweat_b if "sweat" in low else gloss_g
            g_new = np.asarray(g_src.resize((nw, nh), Image.Resampling.BILINEAR), dtype=np.float32)
            mask_g = np.asarray(sdo_blender_bridge.make_dynamic_face_mask(nw, nh, uv_lm, strength=0.92), dtype=np.float32) / 255.0
            comp_a = np.clip(don_a * (1.0 - mask_g) + g_new * mask_g, 0, 255).astype(np.uint8)
            replace_sdo_tex(dec_ba, nslot, Image.merge("RGBA", (*comp_rgb.split(), Image.fromarray(comp_a, "L"))))
        elif "_ss_face" in low and face_rgb is not None:
            sw, sh = nslot["w"], nslot["h"]
            orig_ss = extract_slot_image(dec_ba, nslot)
            f_sm = np.asarray(face_rgb.resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.float32)
            sss_rgb = np.stack([np.clip(f_sm[..., 0] * 0.47, 10, 200), np.clip(f_sm[..., 1] * 0.42, 6, 140), np.clip(f_sm[..., 2] * 0.44, 5, 115)], axis=-1).astype(np.uint8)
            replace_sdo_tex(dec_ba, nslot, Image.merge("RGBA", (*Image.fromarray(sss_rgb, "RGB").split(), orig_ss.getchannel("A"))))

    _upgrade_hd_eyes(dec_ba, slots, folder)


def run_all(game_dir: str | None = None, single_player: str | None = None) -> int:
    target_game = os.path.abspath(game_dir) if game_dir else os.path.join(REPO_ROOT, "game")
    model_dir = os.path.join(target_game, "archive", "HIGH", "Player", "Model")
    specs = build_all_sdo_models.PLAYERS_3D
    if single_player:
        specs = [s for s in specs if s["folder"] == single_player]

    applied = 0
    max_neck_all = 0.0
    for spec in specs:
        folder = spec["folder"]
        sdo_name = f"{spec['out']}.sdo"
        sdo_path = os.path.join(model_dir, sdo_name)
        pack_dir = os.path.join(PBR_PACK_DIR, folder)
        head_p = os.path.join(pack_dir, "head_delta.npz")
        body_p = os.path.join(pack_dir, "body_hair_delta.npz")
        nrm_p = os.path.join(pack_dir, "normal_rgb.webp")
        ao_p = os.path.join(pack_dir, "ao_gloss.webp")
        if not (os.path.isfile(sdo_path) and os.path.isfile(head_p) and os.path.isfile(nrm_p) and os.path.isfile(ao_p)):
            continue

        dec_ba = bytearray(lzss_decompress(open(sdo_path, "rb").read()))
        vbs = {v["short_name"]: v for v in parse_vbs(dec_ba)}
        lm = detect_face_landmarks(dec_ba, vbs)
        neck_lock_y = lm["neck_lock_y"]
        uv_lm = sdo_blender_bridge.detect_face_uv_bounds(dec_ba, vbs, lm)

        with np.load(head_p) as hz:
            max_neck_all = max(max_neck_all, _apply_face_deltas(dec_ba, hz, neck_lock_y))
            hide_visor = bool(int(hz["hide_visor"][0])) if "hide_visor" in hz else False

        if os.path.isfile(body_p):
            with np.load(body_p) as bz:
                deltas = {k[3:]: bz[k].astype(np.float64) / 10000.0 for k in bz.files if k.startswith("vb_")}
                if "hide_visor" in bz:
                    hide_visor = hide_visor or bool(int(bz["hide_visor"][0]))
            blender_body_hair_sculpt.apply_body_hair_deltas_to_dec(dec_ba, deltas, hide_visor=hide_visor)

        _apply_pbr_textures(dec_ba, sdo_name, folder, nrm_p, ao_p, uv_lm=uv_lm)
        open(sdo_path, "wb").write(lzss_compress_literal(bytes(dec_ba)))
        applied += 1

    print(f"Applied Blender PBR + 3DMM head/body/hair pack -> {applied}/{len(specs)} SDOs (max_neck={max_neck_all:.4f}mm)")
    return applied


def main():
    ap = argparse.ArgumentParser(description="Apply pre-baked Blender PBR + 3DMM sculpt pack to VT4 .sdo files")
    ap.add_argument("--game-dir", default=None)
    ap.add_argument("--player", default=None)
    args = ap.parse_args()
    run_all(game_dir=args.game_dir, single_player=args.player)


if __name__ == "__main__":
    main()
