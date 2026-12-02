#!/usr/bin/env python3
"""Export compact WebP RGB custom face UV pack (assets/face_uv_pack/) from face_uv_workspace."""
from __future__ import annotations

import glob
import os
from PIL import Image

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS_DIR = os.path.join(REPO_ROOT, "assets", "face_uv_workspace")
PACK_DIR = os.path.join(REPO_ROOT, "assets", "face_uv_pack")


def export_pack(quality: int = 90) -> int:
    os.makedirs(PACK_DIR, exist_ok=True)
    src_files = sorted(glob.glob(os.path.join(WS_DIR, "*", "edited_face_uv.png")))
    total_bytes = 0
    for src in src_files:
        folder = os.path.basename(os.path.dirname(src))
        dst = os.path.join(PACK_DIR, f"{folder}.webp")
        im = Image.open(src).convert("RGB")
        im.save(dst, "WEBP", quality=quality, method=6)
        total_bytes += os.path.getsize(dst)
    print(f"Exported {len(src_files)} WebP face UVs -> {PACK_DIR} ({total_bytes / (1024 * 1024):.2f} MB)")
    return len(src_files)


if __name__ == "__main__":
    export_pack()
