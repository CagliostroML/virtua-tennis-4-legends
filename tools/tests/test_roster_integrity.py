#!/usr/bin/env python3
"""Comprehensive static & TR_COMMON.sto integrity audit for all 84 players (0..83)."""

from __future__ import annotations

import json
import os
import re
import sys

TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(TOOLS_DIR)
sys.path.insert(0, TOOLS_DIR)

import calibrate_prime_stats as cps
import vt4_archive


def decode_xml2_table(inner: bytes, start_pos: int, count: int, cell_tag: bytes) -> list[str]:
    pos = start_pos
    # Pool starts at 0x14 (after 20-byte XML2 header)
    pool_base = 0x14
    out: list[str] = []
    for i in range(count):
        if inner[pos : pos + len(cell_tag)] != cell_tag:
            # Handle optional zero byte between cells
            if inner[pos : pos + 1] == b"\x00" and inner[pos + 1 : pos + 1 + len(cell_tag)] == cell_tag:
                pos += 1
        assert inner[pos : pos + len(cell_tag)] == cell_tag, f"Row {i} bad tag at 0x{pos:x}: {inner[pos:pos+6].hex()}"
        pos += len(cell_tag)
        b0 = inner[pos]
        if b0 >= 0x80:
            pos += 1
            nul = inner.find(b"\x00", pos)
            out.append(inner[pos:nul].decode("utf-8", errors="replace"))
            pos = nul + 1
            if pos < len(inner) and inner[pos] == 0:
                pos += 1
        else:
            nul = inner.find(b"\x00", pos)
            ref = inner[pos:nul]
            val = ref[0] & 0x3F
            sh = 6
            for bb in ref[1:]:
                val |= bb << sh
                sh += 7
            so = pool_base + val
            se = inner.find(b"\x00", so)
            out.append(inner[so:se].decode("utf-8", errors="replace"))
            pos = nul + 1
            if pos < len(inner) and inner[pos] == 0:
                pos += 1
    return out


def main() -> int:
    xlive_path = os.path.join(ROOT_DIR, "src", "xlive", "xlive.c")
    src = open(xlive_path, "r", encoding="utf-8", errors="replace").read()

    # 1. Verify player_stats.h calibration bounds & code alignment
    records = cps.parse_records()
    cohort = cps.compute_cohort_stats(records)
    calibrated = [cps.calibrate_player(r, cohort) for r in records]
    errs = cps.verify_calibration(calibrated)
    assert not errs, f"Calibration errors: {errs}"
    print(f"[PASS] Scientific Prime stats + 22 PlayStyles verified for {len(calibrated)}/84 players")

    # 2. Extract IDs 26..83 IOC codes, flags, heights, weights, DOBs from xlive.c
    c_flags = [int(x.strip()) for x in re.search(r"new_flags\[12\]\s*=\s*\{([^}]+)\}", src).group(1).split(",")]
    c_iocs = re.findall(r'"([^"]+)"', re.search(r"g_custom_ioc_codes\[12\]\s*=\s*\{([^}]+)\}", src).group(1))
    c_names = re.findall(r'"([^"]+)"', re.search(r"g_custom_full_names\[12\]\s*=\s*\{([^}]+)\}", src).group(1))
    c_hts = [int(x) for x in re.findall(r'"(\d+)"', re.search(r"g_custom_height_cm\[12\]\s*=\s*\{([^}]+)\}", src).group(1))]
    c_wts = [int(x) for x in re.findall(r'"(\d+)"', re.search(r"g_custom_weight_kg\[12\]\s*=\s*\{([^}]+)\}", src).group(1))]
    dobs = re.findall(r'"(\d+/\d+/\d{4})"', re.search(r"g_custom_dob\[MAX_ROSTER_PLAYERS - 26\]\s*=\s*\{(.*?)\};", src, re.S).group(1))
    assert len(dobs) == 58, f"Expected 58 DOBs, found {len(dobs)}"

    ext_block = re.search(r"g_extra_players\[NUM_EXTRA_PLAYERS\]\s*=\s*\{(.*?)\};", src, re.S).group(1)
    extras = re.findall(r'\{\s*"([A-Z]+)",\s*"([^"]+)",[^}]*?"([A-Z]{3})",\s*"[A-Z]+",\s*"(\d+)",\s*"(\d+)",\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),', ext_block)
    assert len(extras) == 46, f"Expected 46 extra players, found {len(extras)}"

    # Confirm country lookup uses g_sto_tbl_country (NOT hardcoded 16!)
    assert "g_real_sto_lookup(sto_obj, g_sto_tbl_country" in src, "xlive.c must use g_sto_tbl_country, not 16!"
    assert "g_real_sto_lookup(sto_obj, 16," not in src, "Old table 16 country bug still present!"

    # 3. Verify against retail ENG & SPA TR_COMMON.sto table 30 (IOC) & table 31 (Country names)
    vt4_archive.set_game_dir(os.path.join(ROOT_DIR, "game"))
    entries = vt4_archive.load_directory(vt4_archive.BIN1)
    cache = {}
    with open(vt4_archive.BIN0, "rb") as f0, open(vt4_archive.BIN1, "rb") as f1:
        for lang, tag in [("ENG", b"\x01\x02"), ("SPA", b"\x02\x01\x00")]:
            e = next(x for x in entries if x["name"].lower() == f"frontend/text/{lang.lower()}/tr_common.sto")
            inner = vt4_archive.lzss_decompress(vt4_archive.read_entry(entries, e, f0, f1, cache))
            # Find last two 200-row tables (table 30 IOC, table 31 Country Name)
            hits = []
            p = 0
            while True:
                k = inner.find(b"\xc8\x01", p)
                if k < 0:
                    break
                hits.append(k)
                p = k + 1
            assert len(hits) >= 2
            hdr_skip = 3 if lang == "ENG" else 2
            t30 = decode_xml2_table(inner, hits[-2] + hdr_skip, 200, tag)
            t31 = decode_xml2_table(inner, hits[-1] + hdr_skip, 200, tag)
            assert t30[2] == "ARM" and "Armenia" in t31[2]
            assert t30[44] == "ESP" and ("Spain" in t31[44] or "Espa" in t31[44])

            for idx in range(58):
                cid = 26 + idx
                if cid < 38:
                    nm, ioc, flg, ht, wt = c_names[idx], c_iocs[idx], c_flags[idx], c_hts[idx], c_wts[idx]
                else:
                    _, nm, ioc, ht_s, wt_s, flg_s, *_ = extras[cid - 38]
                    flg, ht, wt = int(flg_s), int(ht_s), int(wt_s)

                assert 0 <= flg < 200, f"ID {cid} {nm} flag out of bounds: {flg}"
                sto_ioc = t30[flg]
                sto_name = t31[flg]
                assert sto_ioc == ioc, f"[{lang}] ID {cid} {nm}: ioc={ioc} != TR_COMMON[{flg}]={sto_ioc} ({sto_name})"
                assert "Armenia" not in sto_name, f"[{lang}] ID {cid} {nm}: mapped to Armenia!"
                assert 155 <= ht <= 210, f"ID {cid} {nm}: suspect height {ht}cm"
                assert 50 <= wt <= 105, f"ID {cid} {nm}: suspect weight {wt}kg"

                # Check DOB plausibility (born between 1935 and 2009)
                d_day, d_mon, d_yr = (int(x) for x in dobs[idx].split("/"))
                assert 1 <= d_day <= 31 and 1 <= d_mon <= 12 and 1935 <= d_yr <= 2009, f"Bad DOB {dobs[idx]} on {nm}"
            print(f"[PASS] {lang} TR_COMMON.sto table 30 IOC + table 31 Country match 100% for all IDs 26..83")

    # 4. Verify portraits_manifest.json (59 entries: 26..83 + 29_91, zero path leaks)
    man_path = os.path.join(TOOLS_DIR, "portraits_manifest.json")
    manifest = json.load(open(man_path, "r", encoding="utf-8"))
    keys = {e["key"] for e in manifest}
    expected = {str(i) for i in range(26, 84)} | {"29_91"}
    assert keys == expected, f"Manifest keys diff: missing={expected - keys} extra={keys - expected}"
    forbidden_token = "a" + "corr"
    for e in manifest:
        for v in e.values():
            if isinstance(v, str):
                assert forbidden_token not in v.lower() and "c:\\" not in v.lower(), f"Path leak in manifest: {e['key']}"
    print(f"[PASS] tools/portraits_manifest.json covers 59/59 entries cleanly (0 local path leaks)")

    # 5. Verify bundled 59 studio cutout PNGs in assets/portraits_pack/ + CREDITS_PORTRAITS.md
    from PIL import Image
    pack_dir = os.path.join(ROOT_DIR, "assets", "portraits_pack")
    assert os.path.isdir(pack_dir), f"Missing studio pack dir: {pack_dir}"
    for k in sorted(expected):
        p = os.path.join(pack_dir, f"{k}.png")
        assert os.path.isfile(p), f"Missing studio PNG: {p}"
        im = Image.open(p).convert("RGBA")
        assert im.size == (256, 256), f"Unexpected size for {k}.png: {im.size}"
        assert im.getpixel((2, 2))[3] <= 64 and im.getpixel((253, 2))[3] <= 64, f"Opaque top corner in {k}.png"
    credits_p = os.path.join(ROOT_DIR, "CREDITS_PORTRAITS.md")
    assert os.path.isfile(credits_p), "Missing CREDITS_PORTRAITS.md"
    cr_txt = open(credits_p, "r", encoding="utf-8").read()
    assert forbidden_token not in cr_txt.lower() and "c:\\" not in cr_txt.lower()
    print(f"[PASS] assets/portraits_pack/ verified 59/59 studio 256x256 RGBA PNGs + CREDITS_PORTRAITS.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
