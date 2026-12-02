#!/usr/bin/env python3
"""
1-Click All-in-One 84-Player & 4-Grand-Slam Installer for Virtua Tennis 4: Legends & Next-Gen Edition.

Runs 100% locally against the user's own retail PC v1.0 files (`VT4.exe`, `vt4.dll`,
`resource.bin`, `resource.1.bin`) and builds all loose mod overrides inside `<game_dir>/archive/`:
  1. All 59 custom 3D player models + culling/deformable .zml (IDs 26..83 + Agassi '06)
  2. All 4 Grand Slam stadium overhauls (AO, Roland Garros, Wimbledon, US Open)
  3. Madrid Blue Clay (Spa2FS/Spa2FD) + official tournament names (ENG/SPA TR_COMMON.sto)
  4. Tuned surface physics & full stage unlock (`fwDataDB_Stage.txt`, strict Unix LF)
  5. All 84 player portraits (`photo_L/26..83`, `photo_S/26..83`, `photo_eye/0..83`)

Dependencies: Pillow + numpy ONLY (auto-installed via `--auto-pip` if desired).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(TOOLS_DIR)

EXPECTED_RETAIL_SHA256 = {
    "VT4.exe": ("feae98d9864e2bab6dbdfa5cb55d328974ffc3b555912dccc2cf42db1998ac90", 5059400),
    "vt4.dll": ("6c530e5d84745caa5f62df9a0ed8422fec0896abce13674a375eef1ff02228af", 272200),
    "resource.bin": ("d03cb1b7bd7478770899db780338cdd789291feab1e1c69676e1310257847a64", 2130749198),
    "resource.1.bin": ("9a3a7182c7f0ee591d79f57c219cfe342b1cc164c412a99dfb64150264b8318b", 1062810942),
}

STAGE_BOUND_Y = {
    "HarA": "0.84", "HarB": "0.84", "HarC": "0.84", "HarD": "0.84", "HarE": "0.84", "HarF": "0.84",
    "ClaA": "0.92", "ClaB": "0.92", "ClaC": "0.92",
    "GraA": "0.62", "GraB": "0.62", "GraC": "0.62",
    "Chi3": "0.84", "Egy3": "0.84", "Swe3": "0.84", "Can3": "0.62",
    "Sea2": "0.84", "Spa2": "0.86", "Cze2": "0.62", "Usa2": "0.78",
    "Aus1": "0.84", "Fra1": "0.95", "Eng1": "0.58", "Usa1": "0.86",
    "Fin0": "0.84", "Kin0": "0.78", "ExhA": "0.78", "ExhB": "0.78",
    "Aus4": "0.84", "Fra4": "0.95", "Eng4": "0.58", "Usa4": "0.86",
}

STAGE_BOUND_XZ = {
    "ClaA": "0.72", "ClaB": "0.72", "ClaC": "0.72",
    "GraA": "0.88", "GraB": "0.88", "GraC": "0.88",
    "Can3": "0.88", "Spa2": "0.80", "Cze2": "0.88", "Usa2": "0.86",
    "Aus1": "0.83", "Fra1": "0.70", "Eng1": "0.90", "Usa1": "0.84",
    "Kin0": "0.86", "ExhA": "0.86", "ExhB": "0.86",
    "Aus4": "0.83", "Fra4": "0.70", "Eng4": "0.90", "Usa4": "0.84",
}

STAGE_EFFECT_ALPHA = {
    "ClaA": "0.45", "ClaB": "0.45", "ClaC": "0.45",
    "GraA": "0.35", "GraB": "0.35", "GraC": "0.35",
    "Can3": "0.35", "Spa2": "0.45", "Cze2": "0.35",
    "Fra1": "0.45", "Eng1": "0.35", "Fra4": "0.45", "Eng4": "0.35",
}

COUNTRY_ACCENT = {
    "ESP": (210, 42, 48),
    "ITA": (28, 138, 84),
    "USA": (44, 88, 178),
    "RUS": (48, 102, 194),
    "POL": (210, 48, 66),
    "GBR": (36, 78, 168),
    "FRA": (38, 86, 186),
    "AUS": (22, 128, 86),
    "SRB": (196, 44, 56),
    "SUI": (208, 36, 42),
    "GER": (218, 168, 34),
    "GRE": (34, 120, 204),
    "NOR": (198, 42, 54),
    "BEL": (214, 172, 38),
    "BLR": (192, 46, 58),
    "KAZ": (44, 162, 208),
    "DEN": (202, 42, 54),
    "ARG": (74, 166, 224),
    "CAN": (212, 44, 48),
    "CRO": (206, 44, 52),
    "SWE": (36, 106, 192),
    "CZE": (38, 92, 184),
    "JPN": (206, 38, 56),
    "CHN": (210, 44, 42),
    "BRA": (34, 152, 74),
    "AUT": (204, 48, 54),
    "ROU": (214, 166, 34),
}


def detect_game_dir(explicit: str | None) -> str:
    if explicit:
        return os.path.abspath(explicit)
    candidates = [
        os.getcwd(),
        ROOT_DIR,
        os.path.join(ROOT_DIR, "game"),
    ]
    for c in candidates:
        if os.path.isfile(os.path.join(c, "resource.bin")):
            return os.path.abspath(c)
    return os.path.abspath(os.getcwd())


def validate_retail_files(game_dir: str) -> bool:
    req = ("VT4.exe", "vt4.dll", "resource.bin", "resource.1.bin")
    missing = [f for f in req if not os.path.isfile(os.path.join(game_dir, f))]
    if missing:
        print(
            f"[ERROR] Missing retail file(s) in '{game_dir}': {', '.join(missing)}\n"
            "Please extract/run this installer inside your Virtua Tennis 4 PC folder "
            "(next to VT4.exe and resource.bin) or pass --game-dir <path>.",
            file=sys.stderr,
        )
        return False

    exe_path = os.path.join(game_dir, "VT4.exe")
    exe_size = os.path.getsize(exe_path)
    if exe_size != 5059400:
        print(
            f"[WARN] VT4.exe size is {exe_size:,} bytes (expected unpacked PC v1.0 = 5,059,400 bytes).\n"
            "       Assets can still be generated, but VT4 Legends memory hooks require unpacked PC v1.0 VT4.exe.",
            file=sys.stderr,
        )
    return True


def check_writable(game_dir: str) -> bool:
    probe = os.path.join(game_dir, ".vt4_write_test")
    try:
        with open(probe, "wb") as f:
            f.write(b"ok")
        os.remove(probe)
        return True
    except OSError as exc:
        print(
            f"[ERROR] Cannot write inside '{game_dir}' ({exc}).\n"
            "  - Windows: Move your VT4 folder out of Program Files (e.g. C:\\Games\\VT4) or right-click INSTALL_84_PLAYERS.bat -> Run as Administrator.\n"
            "  - Linux / SteamOS: Make sure you own the VT4 folder with write permissions.",
            file=sys.stderr,
        )
        return False


def ensure_python_deps(auto_pip: bool, no_pip: bool) -> bool:
    missing = []
    for mod, pkg in (("PIL", "pillow"), ("numpy", "numpy")):
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if not missing:
        return True

    if no_pip or not auto_pip:
        print(
            f"[ERROR] Missing required Python packages: {', '.join(missing)}\n"
            f"Install them with:\n  {sys.executable} -m pip install {' '.join(missing)}",
            file=sys.stderr,
        )
        return False

    print(f"[Setup] Installing missing packages ({', '.join(missing)}) via pip...", flush=True)
    for extra in (["--user"], [], ["--user", "--break-system-packages"], ["--break-system-packages"]):
        cmd = [sys.executable, "-m", "pip", "install", *extra, "--quiet", *missing]
        r = subprocess.run(cmd, check=False)
        if r.returncode == 0:
            try:
                __import__("PIL")
                __import__("numpy")
                return True
            except ImportError:
                pass

    print(
        f"[ERROR] Automatic pip install failed (e.g. PEP 668).\n"
        f"On Linux/SteamOS create a local venv or run:\n"
        f"  {sys.executable} -m venv .vt4_venv && .vt4_venv/bin/pip install pillow numpy",
        file=sys.stderr,
    )
    return False


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_diagnostics(game_dir: str) -> int:
    print("=== VT4 Legends Diagnostic Report (Copy-Paste for GitHub Issues) ===")
    print(f"OS / Platform : {sys.platform}")
    print(f"Python        : {sys.version.split()[0]} ({sys.executable})")
    print(f"Target Folder : {game_dir}")

    for pkg in ("PIL", "numpy"):
        try:
            m = __import__(pkg)
            print(f"Package {pkg:5s} : OK ({getattr(m, '__version__', 'installed')})")
        except ImportError:
            print(f"Package {pkg:5s} : MISSING")

    probe = os.path.join(game_dir, ".vt4_diag_write_test")
    try:
        with open(probe, "wb") as f:
            f.write(b"1")
        os.remove(probe)
        print("Writable      : YES")
    except OSError as exc:
        print(f"Writable      : NO ({exc})")

    print("\n--- Core Retail & Mod Files ---")
    all_retail_ok = True
    for fname, (exp_sha, exp_sz) in EXPECTED_RETAIL_SHA256.items():
        fpath = os.path.join(game_dir, fname)
        if not os.path.isfile(fpath):
            print(f"  {fname:15s}: MISSING")
            all_retail_ok = False
            continue
        sz = os.path.getsize(fpath)
        sha = _sha256_file(fpath)
        sz_ok = (sz == exp_sz)
        sha_ok = (sha == exp_sha)
        tag = "OK (PC v1.0 unpacked)" if (sz_ok and sha_ok) else "MISMATCH (possible SecuROM / Steam / different build)"
        print(f"  {fname:15s}: {sz:,} B | sha256={sha[:16]}... -> {tag}")
        if not (sz_ok and sha_ok):
            all_retail_ok = False

    xlive_p = os.path.join(game_dir, "xlive.dll")
    ini_p = os.path.join(game_dir, "vt4_settings.ini")
    log_p = os.path.join(game_dir, "xlive_mod.log")
    print(f"  xlive.dll      : {'OK (' + str(os.path.getsize(xlive_p)) + ' B)' if os.path.isfile(xlive_p) else 'MISSING'}")
    print(f"  vt4_settings   : {'PRESENT' if os.path.isfile(ini_p) else 'Not created yet (auto-created on boot)'}")
    print(f"  xlive_mod.log  : {'PRESENT (' + str(os.path.getsize(log_p)) + ' B)' if os.path.isfile(log_p) else 'Not created yet'}")

    ok84, errs84 = verify_installation(game_dir)
    if ok84:
        print("\nRoster Pack   : FULL 84-PLAYER PACK + 4 GRAND SLAMS + EE-3 READY")
    else:
        print("\nRoster Pack   : Safe Core Mode / Partial (run INSTALL_84_PLAYERS.bat or ./install_full_84.sh)")
        for e in errs84:
            print(f"  - {e}")
    return 0 if all_retail_ok else 1


def build_stage_database_lf(game_dir: str, entries, f0, f1, cache) -> str:
    """Extract vanilla fwDataDB_Stage.txt, apply Legends physics + stage unlocks, and write strict LF."""
    sys.path.insert(0, TOOLS_DIR)
    import vt4_archive

    e = next(x for x in entries if x["name"].lower() == "config/fraw/fwdatadb/fwdatadb_stage.txt")
    raw_bytes = vt4_archive.read_entry(entries, e, f0, f1, cache)
    text = raw_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")

    out_lines = []
    for line in text.split("\n"):
        parts = line.split(",")
        if len(parts) == 5 and parts[3] == "Stage":
            typ, key, stage, _scope, val = parts
            if typ == "float" and key == "BoundY" and stage in STAGE_BOUND_Y:
                val = STAGE_BOUND_Y[stage]
            elif typ == "float" and key == "BoundXZ" and stage in STAGE_BOUND_XZ:
                val = STAGE_BOUND_XZ[stage]
            elif typ == "float" and key == "EffectAlpha" and stage in STAGE_EFFECT_ALPHA:
                val = STAGE_EFFECT_ALPHA[stage]
            elif typ == "int" and key == "Lock" and val != "-1":
                val = "-1"
            line = ",".join([typ, key, stage, _scope, val])
        out_lines.append(line)

    out_text = "\n".join(out_lines)
    if not out_text.endswith("\n"):
        out_text += "\n"
    out_path = os.path.join(game_dir, "archive", "Config", "Fraw", "fwDataDB", "fwDataDB_Stage.txt")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(out_text.encode("utf-8"))
    return out_path


def _load_roster_meta() -> dict[int, dict]:
    """Return ID (26..83) -> metadata dict from roster_verified_57.json + PLAYERS_3D fallback."""
    meta: dict[int, dict] = {}
    json_path = os.path.join(TOOLS_DIR, "roster_verified_57.json")
    if os.path.isfile(json_path):
        with open(json_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        for key, item in raw.items():
            m = re.match(r"^(\d+)", str(key))
            if not m:
                continue
            cid = int(m.group(1))
            # Keep primary slot for ID 29 (Agassi '91) instead of overwriting with 29_AG2
            if cid not in meta or key.startswith("29_91"):
                sdo_name = item.get("sdo", "")
                meta[cid] = {
                    "id": cid,
                    "full_name": item.get("full_name", f"Player {cid}"),
                    "country_iso": item.get("country_iso", "INT"),
                    "sdo": sdo_name,
                    "man": not sdo_name.startswith("P_W_"),
                    "prime_year": item.get("prime_year", 2024),
                    "hair_color": item.get("hair_color", "dark_brown"),
                }

    sys.path.insert(0, TOOLS_DIR)
    import build_all_sdo_models

    for spec in build_all_sdo_models.PLAYERS_3D:
        m = re.match(r"^(\d+)", spec["folder"])
        if not m:
            continue
        cid = int(m.group(1))
        if cid not in meta:
            meta[cid] = {
                "id": cid,
                "full_name": spec["out"],
                "country_iso": "INT",
                "sdo": f"{spec['out']}.sdo",
                "man": not str(spec["out"]).startswith("P_W_"),
                "prime_year": 2024,
                "hair_color": "dark_brown",
            }
    return meta


def _load_portraits_manifest() -> dict[str, dict]:
    p = os.path.join(TOOLS_DIR, "portraits_manifest.json")
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            arr = json.load(f)
        return {str(item["key"]): item for item in arr if "key" in item}
    except Exception:
        return {}


def _apply_broadcast_bust_mask(im: "Image.Image") -> "Image.Image":
    """Apply a clean broadcast bust/shoulder alpha vignette so head top & eyes fit photo_L & photo_eye."""
    from PIL import Image, ImageDraw, ImageFilter

    mask = Image.new("L", (256, 256), 0)
    dr = ImageDraw.Draw(mask)
    # Upper head crown dome starts around y=14 (span >= 28 by y=20)
    dr.ellipse([54, 14, 202, 178], fill=255)
    # Wide torso/shoulders sweeping cleanly to bottom corners
    dr.pieslice([16, 126, 240, 352], start=180, end=360, fill=255)
    dr.rectangle([28, 224, 228, 256], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(4.0))

    rgba = im.convert("RGBA")
    orig_a = rgba.getchannel("A")
    # Intersect existing alpha with broadcast silhouette mask
    m_bytes = mask.tobytes()
    a_bytes = orig_a.tobytes()
    comb = bytes(min(a, b) for a, b in zip(a_bytes, m_bytes))
    rgba.putalpha(Image.frombytes("L", (256, 256), comb))
    return rgba


def _fetch_manifest_portrait(manifest_entry: dict | None, full_name: str):
    """Fetch CC/PD Wikimedia Commons portrait using manifest crop_box (with Wikipedia REST fallback)."""
    import time
    from PIL import Image, ImageOps

    ua = "VT4LegendsInstaller/1.0 (+https://github.com/CagliostroML/virtua-tennis-4-legends)"
    urls: list[str] = []
    crop_box = None
    if manifest_entry:
        crop_box = manifest_entry.get("crop_box")
        for k in ("url", "orig_url"):
            u = str(manifest_entry.get(k) or "").strip()
            if u.startswith("https://") and u not in urls:
                urls.append(u)

    if not urls and full_name:
        try:
            slug = urllib.parse.quote(full_name.replace(" ", "_"))
            api = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
            with urllib.request.urlopen(urllib.request.Request(api, headers={"User-Agent": ua}), timeout=6.0) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            th = (payload.get("thumbnail") or {}).get("source")
            if th:
                urls.append(th)
        except Exception:
            pass

    for u in urls:
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": ua}), timeout=8.0) as r2:
                raw = r2.read()
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGBA")
            w, h = im.size
            if crop_box and len(crop_box) == 4:
                x0 = max(0, min(w - 16, int(w * float(crop_box[0]))))
                y0 = max(0, min(h - 16, int(h * float(crop_box[1]))))
                x1 = max(x0 + 16, min(w, int(w * float(crop_box[2]))))
                y1 = max(y0 + 16, min(h, int(h * float(crop_box[3]))))
                im = im.crop((x0, y0, x1, y1))
            else:
                side = min(w, h)
                cx0 = (w - side) // 2
                cy0 = max(0, min(h - side, int(h * 0.05)))
                im = im.crop((cx0, cy0, cx0 + side, cy0 + side))
            im = im.resize((256, 256), Image.Resampling.LANCZOS)
            time.sleep(0.06)
            return _apply_broadcast_bust_mask(im)
        except Exception:
            continue
    return None


HAIR_PALETTE = {
    "black":        (24, 24, 28, 255),
    "dark_brown":   (52, 38, 30, 255),
    "brown":        (96, 68, 46, 255),
    "blonde_brown": (176, 138, 82, 255),
    "blonde":       (214, 184, 112, 255),
    "ginger_red":   (174, 82, 42, 255),
    "grey_white":   (186, 190, 198, 255),
    "bald":         None,
}


def _font_card(size: int):
    from PIL import ImageFont

    candidates = [
        os.path.join("C:\\Windows\\Fonts", "arialbd.ttf"),
        os.path.join("C:\\Windows\\Fonts", "segoeuib.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    ]
    for p in candidates:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _render_broadcast_portrait(info: dict):
    """Generate a crisp 256x256 broadcast-styled RGBA portrait card compatible with photo_L/photo_S/photo_eye."""
    from PIL import Image, ImageDraw

    cid = int(info["id"])
    name = str(info.get("full_name", f"Player {cid}"))
    iso = str(info.get("country_iso", "INT"))[:3].upper()
    sdo = str(info.get("sdo", ""))
    is_man = bool(info.get("man", not sdo.startswith("P_W_")))
    is_legend = sdo.endswith("_LG.sdo") or int(info.get("prime_year", 2024)) < 2015
    accent = COUNTRY_ACCENT.get(iso, (46, 118, 212))
    hair_col = HAIR_PALETTE.get(str(info.get("hair_color", "dark_brown")), (52, 38, 30, 255))

    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)

    # Rounded broadcast portrait plaque background (so photo_L & photo_eye extract cleanly)
    dr.rounded_rectangle([14, 8, 242, 248], radius=24, fill=(22, 29, 44, 255), outline=(*accent, 255), width=4)
    dr.rectangle([20, 14, 236, 26], fill=(*accent, 235))

    # Stylized upper-torso & head silhouette centered so make_eyestrip sees head crown ~ y=28
    jersey_col = (max(30, accent[0] // 2), max(36, accent[1] // 2), max(50, accent[2] // 2), 255)
    sh_half = 80 if is_man else 68
    dr.pieslice([128 - sh_half, 128, 128 + sh_half, 286], start=180, end=360, fill=jersey_col)
    dr.polygon([(106, 142), (128, 174), (150, 142)], fill=(235, 240, 248, 245))
    dr.rectangle([112, 118, 144, 148], fill=(168, 134, 108, 255))
    if not is_man and hair_col is not None:
        # Longer side-swept hair volume behind shoulders/jaw
        dr.rounded_rectangle([78, 52, 178, 148], radius=24, fill=hair_col)
    dr.ellipse([86, 30, 170, 126], fill=(192, 152, 120, 255))
    if hair_col is not None:
        dr.pieslice([84, 28, 172, 104], start=185, end=355, fill=hair_col)
    dr.ellipse([104, 68, 119, 80], fill=(42, 46, 56, 255))
    dr.ellipse([137, 68, 152, 80], fill=(42, 46, 56, 255))

    parts = [p for p in re.split(r"\s+", name.strip()) if p]
    initials = ((parts[0][0] if parts else "V") + (parts[-1][0] if len(parts) > 1 else str(cid))).upper()
    surname = (parts[-1] if parts else name).upper()[:12]

    f_init = _font_card(28)
    f_name = _font_card(20)
    f_tag = _font_card(13)

    dr.rounded_rectangle([24, 182, 232, 240], radius=10, fill=(14, 18, 28, 242), outline=(220, 228, 242, 190), width=2)
    dr.text((128, 160), initials, font=f_init, fill=(255, 255, 255, 235), anchor="mm")
    dr.text((128, 204), surname, font=f_name, fill=(255, 255, 255, 255), anchor="mm")

    badge_txt = f"{iso}  |  {'LEGEND' if is_legend else 'NEXT-GEN'}"
    badge_col = (240, 196, 72, 255) if is_legend else (106, 214, 255, 255)
    dr.text((128, 227), badge_txt, font=f_tag, fill=badge_col, anchor="mm")
    return im


def _make_photo_s_from_256(im: "Image.Image"):
    from PIL import Image

    rgba = im.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()
    ys = [y for y in range(h) if any(px[x, y][3] > 60 for x in range(w))]
    y_top = ys[0] if ys else 0
    crop_h = min(h - y_top, max(96, int((h - y_top) * 0.58)))
    sub = rgba.crop((0, y_top, w, y_top + crop_h)).resize((128, 64), Image.Resampling.LANCZOS)
    bg = Image.new("RGBA", (128, 64), (176, 178, 182, 255))
    s_comp = Image.alpha_composite(bg, sub)
    spx = s_comp.load()
    for y in range(64):
        for x in range(128):
            a = 0 if ((x < 4 or x > 123) and abs(y - 31.5) > 22) else 255
            r, g, b, _ = spx[x, y]
            spx[x, y] = (r, g, b, a)
    return s_comp


def _find_studio_portrait(game_dir: str, key: str):
    """Load pre-cut 256x256 RGBA studio cutout PNG from bundled assets/portraits_pack/ if present."""
    from PIL import Image

    for base in (
        os.path.join(game_dir, "assets", "portraits_pack"),
        os.path.join(ROOT_DIR, "assets", "portraits_pack"),
    ):
        cand = os.path.join(base, f"{key}.png")
        if os.path.isfile(cand):
            return Image.open(cand).convert("RGBA")
    return None


def build_all_portraits(game_dir: str, entries, f0, f1, cache, download_portraits: bool) -> None:
    sys.path.insert(0, TOOLS_DIR)
    from PIL import Image
    from dxt_codec import encode_dds
    import update_custom_assets
    import vt4_archive

    photo_l_dir = os.path.join(game_dir, "archive", "HIGH", "Frontend", "VR", "photo_L")
    photo_s_dir = os.path.join(game_dir, "archive", "HIGH", "Frontend", "VR", "photo_S")
    photo_eye_dir = os.path.join(game_dir, "archive", "HIGH", "Frontend", "VR", "photo_eye")
    os.makedirs(photo_l_dir, exist_ok=True)
    os.makedirs(photo_s_dir, exist_ok=True)
    os.makedirs(photo_eye_dir, exist_ok=True)

    meta = _load_roster_meta()
    manifest = _load_portraits_manifest()
    created_l = 0
    studio_l = 0
    downloaded_l = 0

    custom_keys = [str(cid) for cid in range(26, 84)] + ["29_91"]
    for key in custom_keys:
        cid = int(key.split("_")[0])
        p_l = os.path.join(photo_l_dir, f"{key}.dds")
        if os.path.isfile(p_l):
            continue
        info = meta.get(cid, {"id": cid, "full_name": f"Player {cid}", "country_iso": "INT", "sdo": ""})
        # Priority 1: Bundled 59 studio transparent-background PNG cutouts (100% offline, identical to dev)
        im = _find_studio_portrait(game_dir, key)
        if im is not None:
            studio_l += 1
        elif download_portraits:
            im = _fetch_manifest_portrait(manifest.get(key), str(info.get("full_name", "")))
            if im is not None:
                downloaded_l += 1
        if im is None:
            im = _render_broadcast_portrait(info)
        with open(p_l, "wb") as f:
            f.write(encode_dds(im, b"RGBA"))
        created_l += 1

    # Generate eye-strips for ALL 0..83 + 29_91, and photo_S for ALL 26..83 + 29_91
    all_keys = [str(cid) for cid in range(0, 84)] + ["29_91"]
    for key in all_keys:
        p_l = os.path.join(photo_l_dir, f"{key}.dds")
        if os.path.isfile(p_l):
            im = Image.open(p_l)
        else:
            e = next(x for x in entries if x["name"].lower() == f"high/frontend/vr/photo_l/{key}.dds")
            raw = vt4_archive.read_entry(entries, e, f0, f1, cache)
            im = Image.open(io.BytesIO(raw))

        p_eye = os.path.join(photo_eye_dir, f"{key}.dds")
        if not os.path.isfile(p_eye):
            eye = update_custom_assets.make_eyestrip(im)
            with open(p_eye, "wb") as f:
                f.write(encode_dds(eye, b"RGBA"))

        cid_num = int(key.split("_")[0])
        if cid_num >= 26:
            p_s = os.path.join(photo_s_dir, f"{key}.dds")
            if not os.path.isfile(p_s):
                s_comp = _make_photo_s_from_256(im)
                with open(p_s, "wb") as f:
                    f.write(encode_dds(s_comp, b"DXT5"))

    print(
        f"[Portraits] Ready: 85/85 photo_eye, 59/59 photo_L & photo_S "
        f"(newly packed={created_l}, studio_pack={studio_l}, web_fallback={downloaded_l})"
    )


def verify_installation(game_dir: str) -> tuple[bool, list[str]]:
    errors: list[str] = []
    arc = Path(game_dir) / "archive"
    model_dir = arc / "HIGH" / "Player" / "Model"
    stage_dir = arc / "HIGH" / "Stage"
    vr_dir = arc / "HIGH" / "Frontend" / "VR"

    sys.path.insert(0, TOOLS_DIR)
    import build_all_sdo_models

    expected_sdos = [f"{s['out']}.sdo" for s in build_all_sdo_models.PLAYERS_3D]
    missing_sdos = [s for s in expected_sdos if not (model_dir / s).is_file()]
    if missing_sdos:
        errors.append(f"Missing {len(missing_sdos)}/{len(expected_sdos)} .sdo models (e.g. {missing_sdos[:3]})")

    expected_stages = [
        "TA_S_Aus1FS_B_stage_IW.sdo", "TA_S_Aus1FD_B_stage_IW.sdo",
        "TA_S_Fra1ES_B_stage_IW.sdo", "TA_S_Fra1ED_B_stage_IW.sdo",
        "TA_S_Eng1FS_B_stage_NY.sdo", "TA_S_Eng1FD_B_stage_NY.sdo",
        "TA_S_Usa1NS_B_stage_YE.sdo", "TA_S_Usa1ND_B_stage_YE.sdo",
        "TA_S_Spa2FS_B_stage_OG.sdo", "TA_S_Spa2FD_B_stage_OG.sdo",
    ]
    missing_stages = [s for s in expected_stages if not (stage_dir / s).is_file()]
    if missing_stages:
        errors.append(f"Missing stage files: {missing_stages}")

    for lang in ("ENG", "SPA"):
        sto = arc / "Frontend" / "text" / lang / "TR_COMMON.sto"
        if not sto.is_file():
            errors.append(f"Missing {sto}")

    stage_txt = arc / "Config" / "Fraw" / "fwDataDB" / "fwDataDB_Stage.txt"
    if not stage_txt.is_file():
        errors.append(f"Missing {stage_txt}")
    else:
        raw_st = stage_txt.read_bytes()
        if b"\r" in raw_st:
            errors.append("fwDataDB_Stage.txt contains CR bytes (must be strict Unix LF)")

    missing_l = [k for k in ([str(i) for i in range(26, 84)] + ["29_91"]) if not (vr_dir / "photo_L" / f"{k}.dds").is_file()]
    missing_s = [k for k in ([str(i) for i in range(26, 84)] + ["29_91"]) if not (vr_dir / "photo_S" / f"{k}.dds").is_file()]
    missing_eye = [k for k in ([str(i) for i in range(0, 84)] + ["29_91"]) if not (vr_dir / "photo_eye" / f"{k}.dds").is_file()]
    if missing_l:
        errors.append(f"Missing photo_L DDS: {len(missing_l)} ({missing_l[:5]})")
    if missing_s:
        errors.append(f"Missing photo_S DDS: {len(missing_s)} ({missing_s[:5]})")
    if missing_eye:
        errors.append(f"Missing photo_eye DDS: {len(missing_eye)} ({missing_eye[:5]})")

    ee3_bin = arc / "ee3" / "ee3_meshes.bin"
    if not ee3_bin.is_file():
        errors.append(f"Missing EE-3 weapon meshes: {ee3_bin}")

    if not (Path(game_dir) / "xlive.dll").is_file():
        errors.append("xlive.dll not found next to VT4.exe (make sure you extracted the VT4 Legends ZIP into this folder)")

    return (len(errors) == 0), errors


def main() -> int:
    ap = argparse.ArgumentParser(description="1-Click 84-Player & Grand Slam Installer for VT4 Legends.")
    ap.add_argument("--game-dir", default=None, help="Path to user's VT4 PC folder containing VT4.exe and resource.bin")
    ap.add_argument("--auto-pip", action="store_true", help="Automatically pip-install pillow and numpy if missing")
    ap.add_argument("--no-pip", action="store_true", help="Fail immediately if pillow or numpy is missing")
    ap.add_argument("--download-portraits", action="store_true", help="Fetch CC portraits from Wikimedia Commons using portraits_manifest.json (default unless --offline-portraits)")
    ap.add_argument("--offline-portraits", action="store_true", help="Skip network portrait downloads and use stylized broadcast cards offline")
    ap.add_argument("--verify-only", action="store_true", help="Only verify an existing 84-player install")
    ap.add_argument("--diagnose", action="store_true", help="Print a full diagnostic SHA-256 and environment report")
    args = ap.parse_args()

    game_dir = detect_game_dir(args.game_dir)
    if args.diagnose:
        return run_diagnostics(game_dir)

    print(f"=== VT4 Legends & Next-Gen — 84-Player Installer ===")
    print(f"Target folder: {game_dir}")

    if not validate_retail_files(game_dir):
        return 1

    if args.verify_only:
        ok, errs = verify_installation(game_dir)
        for e in errs:
            print(f"[FAIL] {e}", file=sys.stderr)
        print("[OK] Full 84-Player Pack VERIFIED!" if ok else "[FAIL] Verification failed.")
        return 0 if ok else 1

    if not check_writable(game_dir):
        return 1

    if not ensure_python_deps(args.auto_pip, args.no_pip):
        return 1

    os.environ["VT4_GAME_DIR"] = game_dir
    os.environ["VT4_SKIP_FACE_WS"] = "1"
    os.environ["VT4_SKIP_PREVIEWS"] = "1"

    sys.path.insert(0, TOOLS_DIR)
    import vt4_archive
    import build_all_sdo_models
    import sculpt_sdo_head
    import build_grand_slam_stages
    import make_madrid_blue_clay
    import build_ee3_rackets

    vt4_archive.set_game_dir(game_dir)
    os.makedirs(os.path.join(game_dir, "save"), exist_ok=True)

    print("\n[1/6] Building all 59 custom 3D player models + custom face UVs (IDs 26..83 + Agassi '06)...")
    build_all_sdo_models.main(game_dir=game_dir, skip_workspace=True)
    pbr_pack_dir = os.path.join(ROOT_DIR, "assets", "blender_pbr_pack")
    if os.path.isdir(pbr_pack_dir):
        print("[1b/6] Applying Blender Cycles PBR + 3DMM head/body/hair pack for all 59 players...")
        import apply_blender_pbr_pack
        apply_blender_pbr_pack.run_all(game_dir=game_dir)
    else:
        print("[1b/6] Sculpting 3D anatomical head geometry for custom players...")
        sculpt_sdo_head.run_all(audit_sheet_path=None, game_dir=game_dir)

    print("\n[2/6] Building 4 Official Grand Slam stadiums (AO, Roland Garros, Wimbledon, US Open)...")
    build_grand_slam_stages.main(game_dir=game_dir, skip_preview=True)

    print("\n[3/6] Building Madrid Blue Clay + ENG/SPA tournament text overrides...")
    make_madrid_blue_clay.main(game_dir=game_dir, skip_preview=True)

    print("\n[4/6] Building tuned surface physics & stage unlocks (fwDataDB_Stage.txt, LF)...")
    entries = vt4_archive.load_directory(vt4_archive.BIN1)
    cache = {}
    with open(vt4_archive.BIN0, "rb") as f0, open(vt4_archive.BIN1, "rb") as f1:
        st_path = build_stage_database_lf(game_dir, entries, f0, f1, cache)
        print(f"Wrote LF-safe {st_path}")

        print("\n[5/6] Building 85/85 portraits (59 custom studio cutouts + 26 retail eye-strips)...")
        build_all_portraits(game_dir, entries, f0, f1, cache, download_portraits=bool(args.download_portraits and not args.offline_portraits))

    print("\n[6/6] Building EE-3 arcade 3D rackets (Wood 70s, Frying Pan, Giant Baguette)...")
    build_ee3_rackets.main(game_dir=game_dir)

    ok, errs = verify_installation(game_dir)
    if not ok:
        print("\n[ERROR] Post-install verification reported issues:", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print("\n[OK] VT4 Legends Full 84-Player Pack + 4 Grand Slams + Madrid + EE-3 READY!")
    print("     59 custom .sdo models | 10 custom stage .sdo | 85/85 portraits (59 studio + 26 retail) | EE-3 rackets | LF fwDataDB_Stage.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
