#!/usr/bin/env python3
"""
2D Thin-Plate Spline (TPS) Face-UV Re-Projector for Base-Mismatched VT4 Players.

Uses MediaPipe FaceLandmarker (478 landmarks) directly on both the painted
`edited_face_uv.png` and the target vanilla SEGA donor `_B_face` texture so that
eyebrows, eyelids, nose bridge/tip/nostrils, upper/lower lips, mouth corners,
chin, and jaw contour align to the exact pixel coordinates expected by `spec["base"]`.

Key features:
1. Only remaps players whose core eyes/nose/mouth features differ from `spec["base"]`
   (`max_d >= threshold`), preserving already-aligned likeness artwork (`26_ALC`,
   `28_SAM`, `29_AG2`, `32_GRA`, `37_NAV`, `46_TSO`, etc.) pixel-for-pixel.
2. Uses affine-consistent boundary anchors + low regularization (`reg=1.5e-5`) so TPS
   interpolates eyes, nostrils, lips, and chin within ~1-3px without pinching cheeks or
   stretching the forehead vertically.
3. For `P_M_DEL_SN`-sourced textures or large upward UV shifts where the source scalp
   above the forehead is clipped or carries Del Potro's cyan/blue bandana, cleans
   bandana pixels ONLY for `ws_b == P_M_DEL_SN` and fills above an arched anatomical
   hairline using texture sampled from the player's own lateral temple hair.

Run with `scratch/face3d_venv/Scripts/python.exe tools/reproject_mismatched_face_uvs.py`.
"""
import argparse
import json
import os
import subprocess
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools"))

import vt4_archive
from vt4_archive import load_directory, read_entry, lzss_decompress
from update_custom_assets import parse_sdo_dds_slots, extract_slot_image
import build_all_sdo_models

FACE_WS_DIR = os.path.join(REPO_ROOT, "assets", "face_uv_workspace")
FACE_PACK_DIR = os.path.join(REPO_ROOT, "assets", "face_uv_pack")
SEGA_CACHE_DIR = os.path.join(REPO_ROOT, "scratch", "sega_base_cache")
MP_TASK_PATH = os.path.join(REPO_ROOT, "scratch", "real_alcaraz_3d", "face_landmarker.task")
FACE3D_PY = os.path.join(REPO_ROOT, "scratch", "face3d_venv", "Scripts", "python.exe")

# 32 canonical MediaPipe 478 indices spanning eyes, brows, nose, lips, chin, cheeks, forehead
MP_LANDMARK_IDS = (
    33, 133, 159, 145,       # 0..3: left eye (outer, inner, upper, lower)
    362, 263, 386, 374,      # 4..7: right eye (inner, outer, upper, lower)
    46, 105, 107,            # 8..10: left brow
    336, 334, 276,           # 11..13: right brow
    6, 1, 2, 129, 358,       # 14..18: nose bridge, tip, subnasale, left/right alar
    61, 291, 0, 13, 14, 17,  # 19..24: mouth corners, outer/inner upper lip, inner/outer lower lip
    152, 172, 397, 234, 454, # 25..29: chin, jaw L/R, cheek/ear-contour L/R
    10, 151,                 # 30..31: top forehead center, mid forehead
)

# Core feature indices used to decide whether UV layout is mismatched (excludes chin shape variance)
CORE_FEATURE_IDS = (0, 1, 4, 5, 15, 22, 23)


def _create_landmarker():
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision as mp_vision

    return mp_vision.FaceLandmarker.create_from_options(
        mp_vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=MP_TASK_PATH),
            num_faces=1,
        )
    )


def _detect_mp_points(detector, rgb_arr: np.ndarray) -> np.ndarray | None:
    from mediapipe.tasks.python.vision.core import image as mp_image

    res = detector.detect(mp_image.Image(image_format=mp_image.ImageFormat.SRGB, data=rgb_arr))
    if not res.face_landmarks:
        return None
    lm = res.face_landmarks[0]
    return np.array([[lm[i].x, lm[i].y] for i in MP_LANDMARK_IDS], dtype=np.float64)


def _ensure_sega_base_png(base_stem: str, entries, f0, f1, cache: dict) -> str:
    os.makedirs(SEGA_CACHE_DIR, exist_ok=True)
    out_path = os.path.join(SEGA_CACHE_DIR, f"{base_stem}.png")
    if os.path.isfile(out_path):
        return out_path
    m = [e for e in entries if e["name"].lower() == f"high/player/model/{base_stem.lower()}.sdo"]
    if not m:
        raise FileNotFoundError(f"Base SDO not found in VT4 archive: {base_stem}")
    dec = lzss_decompress(read_entry(entries, m[0], f0, f1, cache))
    for sl in parse_sdo_dds_slots(dec):
        if "_b_face" in sl["name"].lower():
            extract_slot_image(dec, sl).convert("RGB").save(out_path)
            return out_path
    raise FileNotFoundError(f"No *_B_face slot in {base_stem}")


def _clean_del_headband(im: Image.Image, pts_src: np.ndarray) -> Image.Image:
    """
    Remove Del Potro's cyan/teal headband from `P_M_DEL_SN` source textures cleanly BEFORE TPS.
    Replaces cyan pixels `(B - R > 15) & ((B + G)/2 - R > 12)` in the upper band with smooth
    forehead skin (in center above eyebrows) or median lateral temple hair (on temples/sides).
    """
    arr = np.array(im.convert("RGB"), dtype=np.float32)
    h, w, _ = arr.shape
    eye_v = float((pts_src[0, 1] + pts_src[5, 1]) * 0.5)
    brow_v = float(np.min(pts_src[8:14, 1]))

    top_h = min(h, int(round((eye_v + 0.06) * h)))
    top = arr[:top_h]
    r, g, b = top[..., 0], top[..., 1], top[..., 2]
    mask = ((b - r) > 15.0) & (((b + g) * 0.5 - r) > 12.0)
    if float(mask.mean()) < 0.02:
        return im

    m_img = Image.fromarray((mask.astype(np.uint8) * 255), mode="L").filter(ImageFilter.MaxFilter(7))
    mask = np.asarray(m_img) > 0

    # Sample clean skin right between/above brows inside forehead center
    y_skin0 = max(0, int(round((brow_v - 0.025) * h)))
    y_skin1 = min(h, int(round((eye_v - 0.005) * h)))
    x_mid0, x_mid1 = int(w * 0.42), int(w * 0.58)
    skin_patch = arr[y_skin0:y_skin1, x_mid0:x_mid1]
    skin_r, skin_g, skin_b = skin_patch[..., 0], skin_patch[..., 1], skin_patch[..., 2]
    skin_ok = ~(((skin_b - skin_r) > 12.0) & (((skin_b + skin_g) * 0.5 - skin_r) > 10.0))
    if skin_ok.any():
        skin_rgb = np.median(skin_patch[skin_ok], axis=0)
    else:
        skin_rgb = np.array([175.0, 132.0, 108.0], dtype=np.float32)

    # Sample clean temple hair from lateral strips at eye..nose height
    nose_v = float(pts_src[15, 1])
    y_h0 = max(0, int(round(eye_v * h)))
    y_h1 = min(h, int(round(nose_v * h)))
    hair_l = arr[y_h0:y_h1, int(w * 0.04):int(w * 0.16)]
    hair_r = arr[y_h0:y_h1, int(w * 0.84):int(w * 0.96)]
    hair_samples = np.concatenate([hair_l.reshape(-1, 3), hair_r.reshape(-1, 3)], axis=0)
    h_ok = ~(((hair_samples[:, 2] - hair_samples[:, 0]) > 12.0))
    hair_rgb = np.median(hair_samples[h_ok], axis=0) if h_ok.any() else np.array([55.0, 42.0, 32.0], dtype=np.float32)

    # Build clean upper forehead/hair fill (forehead skin in central oval, hair outside/top)
    yy, xx = np.mgrid[0:top_h, 0:w].astype(np.float32)
    u_n = xx / max(w - 1, 1)
    v_n = yy / max(h - 1, 1)
    # Central forehead oval rises slightly in middle and drops smoothly at temples
    hair_thresh_v = (brow_v - 0.055) + 0.16 * (((u_n - 0.5) / 0.24) ** 2)
    hair_w = np.clip((hair_thresh_v - v_n) / 0.045, 0.0, 1.0)[..., None]
    fill_rgb = skin_rgb[None, None, :] * (1.0 - hair_w) + hair_rgb[None, None, :] * hair_w

    blend_m = Image.fromarray((mask.astype(np.uint8) * 255), mode="L").filter(ImageFilter.GaussianBlur(radius=3.5))
    alpha = (np.asarray(blend_m, dtype=np.float32) / 255.0)[..., None]
    out = arr.copy()
    out[:top_h] = arr[:top_h] * (1.0 - alpha) + fill_rgb * alpha
    return Image.fromarray(np.clip(np.round(out), 0, 255).astype(np.uint8), "RGB")


def _fit_tps(src_pts: np.ndarray, dst_pts: np.ndarray, reg: float = 1.5e-5):
    """Fit regularized 2D TPS mapping `dst_pts (u_dst, v_dst) -> src_pts (u_src, v_src)`."""
    n = len(dst_pts)
    diff = dst_pts[:, None, :] - dst_pts[None, :, :]
    r2 = (diff ** 2).sum(axis=-1)
    K = r2 * np.log(r2 + 1e-12)
    K += np.eye(n) * reg

    P = np.hstack([np.ones((n, 1)), dst_pts])
    L = np.zeros((n + 3, n + 3), dtype=np.float64)
    L[:n, :n] = K
    L[:n, n:] = P
    L[n:, :n] = P.T

    rhs = np.zeros((n + 3, 2), dtype=np.float64)
    rhs[:n, :] = src_pts
    sol = np.linalg.solve(L, rhs)
    return dst_pts.copy(), sol[:n, :], sol[n:, :]


def _eval_tps_grid(ctrl_pts: np.ndarray, W: np.ndarray, A: np.ndarray, w: int, h: int, grid_res: int = 256):
    """Evaluate TPS on a coarse grid and bilinearly upsample to `(h, w)` pixel coords."""
    gx = np.linspace(0.0, 1.0, grid_res, dtype=np.float64)
    gy = np.linspace(0.0, 1.0, grid_res, dtype=np.float64)
    uu, vv = np.meshgrid(gx, gy)
    q = np.stack([uu.ravel(), vv.ravel()], axis=1)

    diff = q[:, None, :] - ctrl_pts[None, :, :]
    r2 = (diff ** 2).sum(axis=-1)
    K = r2 * np.log(r2 + 1e-12)
    P = np.hstack([np.ones((len(q), 1)), q])
    mapped = (K @ W + P @ A).reshape(grid_res, grid_res, 2)

    u_grid = Image.fromarray(mapped[..., 0].astype(np.float32), mode="F").resize((w, h), Image.Resampling.BILINEAR)
    v_grid = Image.fromarray(mapped[..., 1].astype(np.float32), mode="F").resize((w, h), Image.Resampling.BILINEAR)
    return np.asarray(u_grid, dtype=np.float64), np.asarray(v_grid, dtype=np.float64)


def _bilinear_sample_with_hair_extrap(
    img_arr: np.ndarray,
    map_u: np.ndarray,
    map_v: np.ndarray,
    pts_src: np.ndarray,
    pts_dst: np.ndarray,
) -> np.ndarray:
    """
    Sample `img_arr` at `(map_u, map_v)`. Where `map_v < 0.02` (upward shift past the top
    of the source image, e.g. `DEL -> FED/BEC/EDB/MRY`), synthesize a clean hairline transition
    into the player's natural lateral temple hair texture instead of smearing row 0 vertically!
    """
    h, w, _c = img_arr.shape
    fx = np.clip(map_u * (w - 1), 0.0, w - 1.001)
    fy = np.clip(map_v * (h - 1), 0.0, h - 1.001)
    x0 = np.floor(fx).astype(np.int32)
    y0 = np.floor(fy).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    dx = (fx - x0)[..., None]
    dy = (fy - y0)[..., None]

    out = (
        img_arr[y0, x0] * (1.0 - dx) * (1.0 - dy)
        + img_arr[y0, x1] * dx * (1.0 - dy)
        + img_arr[y1, x0] * (1.0 - dx) * dy
        + img_arr[y1, x1] * dx * dy
    )

    # Check if top region extrapolated past source top (e.g. map_v < 0.03)
    if float(np.min(map_v)) < 0.025:
        eye_v_s = float((pts_src[0, 1] + pts_src[5, 1]) * 0.5)
        nose_v_s = float(pts_src[15, 1])
        y0s = max(0, int(round(eye_v_s * h)))
        y1s = min(h, int(round(nose_v_s * h)))
        hair_l = img_arr[y0s:y1s, int(w * 0.03):int(w * 0.14)].reshape(-1, 3)
        hair_r = img_arr[y0s:y1s, int(w * 0.86):int(w * 0.97)].reshape(-1, 3)
        hair_pool = np.concatenate([hair_l, hair_r], axis=0)
        h_ok = ~(((hair_pool[:, 2] - hair_pool[:, 0]) > 12.0))
        hair_rgb = np.median(hair_pool[h_ok], axis=0) if h_ok.any() else np.array([52.0, 40.0, 30.0])

        # Also sample clean mid-forehead skin
        brow_v_s = float(np.min(pts_src[8:14, 1]))
        fy0 = max(0, int(round((brow_v_s - 0.02) * h)))
        fy1 = max(fy0 + 4, min(h, int(round(eye_v_s * h))))
        skin_rgb = np.median(img_arr[fy0:fy1, int(w * 0.43):int(w * 0.57)].reshape(-1, 3), axis=0)

        # Blend cleanly above the destination hairline
        brow_v_d = float(np.min(pts_dst[8:14, 1]))
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
        u_d = xx / max(w - 1, 1)
        v_d = yy / max(h - 1, 1)
        # Anatomical hairline arc in destination UV space (lower, wider arc with soft feather)
        eye_sep_d = max(0.10, float(pts_dst[5, 0] - pts_dst[0, 0]))
        hairline_v_d = (brow_v_d - 0.34 * eye_sep_d) + (0.38 * eye_sep_d) * (((u_d - 0.5) / 0.25) ** 2)

        # Procedural multi-frequency vertical hair-strand modulation (+/-9% luminance, 100% SEGA-free)
        rng = np.random.default_rng(1337)
        col_noise = rng.uniform(-0.045, 0.045, size=(1, w))
        strand_mod = 1.0 + (
            0.040 * np.sin(u_d * 210.0 + v_d * 18.0)
            + 0.025 * np.cos(u_d * 430.0 - v_d * 29.0)
            + col_noise
        )
        hair_tex = np.clip(hair_rgb[None, None, :] * strand_mod[..., None], 0.0, 255.0)

        # Smooth extrapolation fade (eliminates flat horizontal scalp step across temples)
        clip_w = np.clip((0.11 - map_v) / 0.11, 0.0, 1.0)
        arch_w = np.clip((hairline_v_d - v_d) / 0.065, 0.0, 1.0)
        scalp_fill = skin_rgb[None, None, :] * (1.0 - arch_w[..., None]) + hair_tex * arch_w[..., None]
        eff_w = np.clip(clip_w * (v_d < brow_v_d - 0.005), 0.0, 1.0)[..., None]
        out = out * (1.0 - eff_w) + scalp_fill * eff_w

    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def main():
    try:
        import mediapipe  # noqa: F401
    except ImportError:
        if os.path.isfile(FACE3D_PY):
            raise SystemExit(subprocess.call([FACE3D_PY, os.path.abspath(__file__)] + sys.argv[1:]))
        raise

    ap = argparse.ArgumentParser(description="MediaPipe-exact 2D TPS Face-UV Re-Projector")
    ap.add_argument("--threshold", type=float, default=0.025, help="Min core eye/nose/lip UV delta to trigger TPS")
    ap.add_argument("--audit-out", default=os.path.join(REPO_ROOT, "scratch", "uv_reproject_audit.png"))
    args = ap.parse_args()

    detector = _create_landmarker()
    ws_manifest = json.load(open(os.path.join(FACE_WS_DIR, "manifest.json"), encoding="utf-8"))
    entries = load_directory()
    cache = {}
    base_pts_cache = {}

    remapped = []
    removed_stale = []
    audit_panels = []

    with open(vt4_archive.BIN0, "rb") as f0, open(vt4_archive.BIN1, "rb") as f1:
        for spec in build_all_sdo_models.PLAYERS_3D:
            folder = spec["folder"]
            dst_base = spec["base"]
            src_png = os.path.join(FACE_WS_DIR, folder, "edited_face_uv.png")
            out_aligned = os.path.join(FACE_WS_DIR, folder, "edited_face_uv_aligned.png")
            if not os.path.isfile(src_png):
                continue

            if dst_base not in base_pts_cache:
                base_png = _ensure_sega_base_png(dst_base, entries, f0, f1, cache)
                base_arr = np.array(Image.open(base_png).convert("RGB"))
                pts = _detect_mp_points(detector, base_arr)
                if pts is None:
                    raise RuntimeError(f"MediaPipe failed to detect face on vanilla SEGA base {dst_base}")
                base_pts_cache[dst_base] = pts
            pts_dst_mp = base_pts_cache[dst_base]

            im_orig = Image.open(src_png).convert("RGB")
            raw_arr = np.array(im_orig)
            pts_src_mp = _detect_mp_points(detector, raw_arr)
            if pts_src_mp is None:
                print(f"  [WARN] MediaPipe no face on {folder}, skipping TPS")
                continue

            ws_b = ws_manifest.get(folder, {}).get("base_sega_sdo", "").replace(".sdo", "")
            max_core_d = float(np.max(np.linalg.norm(pts_src_mp[list(CORE_FEATURE_IDS)] - pts_dst_mp[list(CORE_FEATURE_IDS)], axis=1)))

            if max_core_d < args.threshold:
                if os.path.isfile(out_aligned):
                    os.remove(out_aligned)
                    os.makedirs(FACE_PACK_DIR, exist_ok=True)
                    im_orig.save(os.path.join(FACE_PACK_DIR, f"{folder}.webp"), format="WEBP", quality=92, method=4)
                    removed_stale.append(folder)
                continue

            # Only strip Del Potro's cyan/teal headband when source actually came from P_M_DEL_SN!
            im_work = _clean_del_headband(im_orig, pts_src_mp) if ws_b == "P_M_DEL_SN" else im_orig

            # Affine-consistent outer anchors: shift top corners vertically by nose/brow shift
            # so upward mappings don't stretch the forehead 7x vertically!
            dv_top = float(pts_src_mp[30, 1] - pts_dst_mp[30, 1])  # MP 10 forehead center delta
            scale_x = float((pts_src_mp[29, 0] - pts_src_mp[28, 0]) / max(1e-4, pts_dst_mp[29, 0] - pts_dst_mp[28, 0]))
            scale_y = float((pts_src_mp[25, 1] - pts_src_mp[30, 1]) / max(1e-4, pts_dst_mp[25, 1] - pts_dst_mp[30, 1]))

            dst_anchors = np.array([
                [0.0, 0.0], [1.0, 0.0],
                [0.0, 0.60], [1.0, 0.60],
                [0.0, 1.0], [0.5, 1.0], [1.0, 1.0],
            ], dtype=np.float64)
            # Project outer borders via rigid face center + scale so cheeks/forehead never pinch!
            cx_s, cy_s = pts_src_mp[15, 0], pts_src_mp[15, 1]
            cx_d, cy_d = pts_dst_mp[15, 0], pts_dst_mp[15, 1]
            src_anchors = np.empty_like(dst_anchors)
            src_anchors[:, 0] = cx_s + (dst_anchors[:, 0] - cx_d) * scale_x
            src_anchors[:, 1] = cy_s + (dst_anchors[:, 1] - cy_d) * scale_y
            # Pin bottom neck corners gently inside canvas bottom so collar doesn't float
            src_anchors[4:, 1] = np.clip(src_anchors[4:, 1], 0.85, 1.02)

            pts_src = np.vstack([pts_src_mp, src_anchors])
            pts_dst = np.vstack([pts_dst_mp, dst_anchors])
            ctrl_pts, W, A = _fit_tps(pts_src, pts_dst, reg=1.5e-5)

            im_arr = np.asarray(im_work, dtype=np.float64)
            h, w = im_arr.shape[:2]
            map_u, map_v = _eval_tps_grid(ctrl_pts, W, A, w, h, grid_res=256)

            warped_arr = _bilinear_sample_with_hair_extrap(im_arr, map_u, map_v, pts_src_mp, pts_dst_mp)
            warped_im = Image.fromarray(warped_arr, "RGB")

            warped_mp = _detect_mp_points(detector, warped_arr)
            post_err_px = (
                float(np.max(np.linalg.norm(warped_mp[list(CORE_FEATURE_IDS)] - pts_dst_mp[list(CORE_FEATURE_IDS)], axis=1)) * w)
                if warped_mp is not None else -1.0
            )

            warped_im.save(out_aligned)
            os.makedirs(FACE_PACK_DIR, exist_ok=True)
            warped_im.save(os.path.join(FACE_PACK_DIR, f"{folder}.webp"), format="WEBP", quality=92, method=4)

            deband = "+DEBAND" if ws_b == "P_M_DEL_SN" else ""
            remapped.append(folder)
            print(f"  [MP-TPS{deband:7s}] {folder:9s}: {ws_b:10s} -> {dst_base:10s} (core_d={max_core_d:.3f} post_err={post_err_px:.1f}px)")

            if folder in (
                "27_SIN", "30_BOR", "31_MCE", "36_KUE", "39_MED",
                "43_KYR", "45_SAF", "61_RUU", "62_FRI", "70_SOD",
                "71_BER", "77_WLD",
            ):
                audit_panels.append((folder, ws_b, dst_base, im_orig, warped_im, pts_dst_mp))

    if audit_panels and args.audit_out:
        pw, ph, pad, hdr = 420, 230, 10, 42
        cols = 2
        rows = (len(audit_panels) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * pw + (cols + 1) * pad, rows * ph + (rows + 1) * pad + hdr), (14, 16, 22))
        dr = ImageDraw.Draw(sheet)
        dr.text((14, 12), "MEDIAPIPE 478 AFFINE+TPS AUDIT (RAW -> WARPED + TARGET SEGA DOTS)", fill=(235, 245, 255))
        for i, (fold, sb, db, im_o, im_w, pdst) in enumerate(audit_panels):
            r, c = divmod(i, cols)
            x0, y0 = pad + c * (pw + pad), hdr + pad + r * (ph + pad)
            dr.rectangle((x0, y0, x0 + pw - 1, y0 + ph - 1), fill=(22, 24, 30), outline=(60, 70, 88))
            dr.text((x0 + 6, y0 + 4), f"{fold} ({sb} -> {db})", fill=(140, 240, 185))
            hw = 196
            sheet.paste(im_o.resize((hw, hw)), (x0 + 6, y0 + 24))
            im_ann = im_w.resize((hw, hw)).copy()
            da = ImageDraw.Draw(im_ann)
            for idx in (0, 1, 4, 5, 15, 19, 20, 22, 24, 25):
                ux, vx = pdst[idx, 0] * hw, pdst[idx, 1] * hw
                da.ellipse((ux - 2.5, vx - 2.5, ux + 2.5, vx + 2.5), fill=(0, 255, 120))
            sheet.paste(im_ann, (x0 + 14 + hw, y0 + 24))
        os.makedirs(os.path.dirname(os.path.abspath(args.audit_out)), exist_ok=True)
        sheet.save(args.audit_out)
        print(f"Saved MediaPipe TPS audit -> {args.audit_out}")

    print(f"DONE: remapped={len(remapped)} ({','.join(remapped)}), removed_stale={removed_stale}")


if __name__ == "__main__":
    main()
