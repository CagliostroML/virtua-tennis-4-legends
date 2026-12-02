"""Automated live verification of Phase 1: Custom Players (IDs 26..83) Human Swing + AI Returns."""
import ctypes
import ctypes.wintypes
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vt4_test_lib as vt4

VK_C = 0x43
VK_V = 0x56
VK_I = 0x49
VK_J = 0x4A
VK_K = 0x4B
VK_L = 0x4C

WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001


def move_grid_cursor(hwnd, cur_row, cur_col, tgt_row, tgt_col):
    while cur_row < tgt_row:
        vt4.send_key(hwnd, vt4.VK_DOWN, hold=0.09, post_wait=0.35)
        cur_row += 1
    while cur_row > tgt_row:
        vt4.send_key(hwnd, vt4.VK_UP, hold=0.09, post_wait=0.35)
        cur_row -= 1
    while cur_col < tgt_col:
        vt4.send_key(hwnd, vt4.VK_RIGHT, hold=0.09, post_wait=0.35)
        cur_col += 1
    while cur_col > tgt_col:
        vt4.send_key(hwnd, vt4.VK_LEFT, hold=0.09, post_wait=0.35)
        cur_col -= 1


def send_client_click(hwnd, vx_1280, vy_720, hold=0.14, post_wait=0.25):
    rc = ctypes.wintypes.RECT()
    vt4.user32.GetClientRect(hwnd, ctypes.byref(rc))
    cw = max(1, rc.right - rc.left)
    ch = max(1, rc.bottom - rc.top)
    cx = int(vx_1280 * cw / 1280.0)
    cy = int(vy_720 * ch / 720.0)
    lparam = ((cy & 0xFFFF) << 16) | (cx & 0xFFFF)
    vt4.user32.SetForegroundWindow(hwnd)
    vt4.user32.PostMessageA(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam)
    time.sleep(hold)
    vt4.user32.PostMessageA(hwnd, WM_LBUTTONUP, 0, lparam)
    time.sleep(post_wait)


def run_exhibition_case(label, p1_id, cpu_id, use_touch_hud=False):
    print(f"\n=== Running {label}: P1={p1_id} vs CPU={cpu_id} (touch_hud={use_touch_hud}) ===", flush=True)
    p1_page, p1_row, p1_col = vt4.locate_char(p1_id)
    cpu_page, cpu_row, cpu_col = vt4.locate_char(cpu_id)

    vt4.kill_vt4()
    vt4.clean_artifacts()
    ini_bytes = vt4.format_ini(
        clean_postfx=1,
        tv_cam=0,
        speed=0,
        exb_rules=0,
        multiverse=0,
        debug_log=1,
    )
    if use_touch_hud:
        ini_bytes = ini_bytes.replace(b"[Debug]\r\n", b"TouchXboxHUD=2\r\n[Debug]\r\n")
    with open(vt4.INI_PATH, "wb") as f:
        f.write(ini_bytes)

    os.environ["VT4_INPUT_TEST"] = "1"
    p, hwnd = vt4.launch_vt4()
    try:
        vt4.boot_to_main_menu(hwnd)
        if not vt4.navigate_carousel(hwnd, 2):
            raise RuntimeError("Failed to select ExhibitionMode")
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=2.5)
        for _ in range(6):
            vt4.send_key(hwnd, vt4.VK_DOWN, hold=0.11, post_wait=0.75)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=3.5)

        if not vt4.wait_for_log("FPPlayerEntry::IsReady called", timeout=12.0):
            raise RuntimeError("Did not reach FPPlayerEntry")
        time.sleep(1.0)
        for _ in range(8):
            if "FPCharaSelect_Update frame " in vt4.read_log():
                break
            vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.12, post_wait=1.0)
        if "FPCharaSelect_Update frame " not in vt4.read_log():
            raise RuntimeError("Did not reach FPCharaSelect")
        time.sleep(1.4)

        cur_page = 0
        while cur_page != p1_page:
            step = 1 if p1_page > cur_page else -1
            vt4.send_key(hwnd, vt4.VK_E if step > 0 else vt4.VK_Q, hold=0.10, post_wait=1.2)
            cur_page += step
        move_grid_cursor(hwnd, 0, 0, p1_row, p1_col)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.4)

        while cur_page != cpu_page:
            step = 1 if cpu_page > cur_page else -1
            vt4.send_key(hwnd, vt4.VK_E if step > 0 else vt4.VK_Q, hold=0.10, post_wait=1.2)
            cur_page += step
        move_grid_cursor(hwnd, 0, 0, cpu_row, cpu_col)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.3)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.5)

        if not vt4.wait_for_log("Dismissing loading screen", timeout=25.0):
            raise RuntimeError("Did not dismiss loading screen")
        time.sleep(2.5)
        for _ in range(4):
            if "LiveMatch ready at frame " in vt4.read_log():
                break
            vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.5)
        if not vt4.wait_for_log("LiveMatch ready at frame ", timeout=8.0):
            raise RuntimeError("LiveMatch did not become ready")
        time.sleep(3.2)

        if not use_touch_hud:
            # Play multiple points with serves + active center recovery & groundstroke swings
            shot_keys = [vt4.VK_Z, VK_C, vt4.VK_X, vt4.VK_Z, VK_C, vt4.VK_X]
            for round_idx in range(3):
                vt4.send_key(hwnd, vt4.VK_Z, hold=0.12, post_wait=0.45)
                vt4.send_key(hwnd, vt4.VK_Z, hold=0.12, post_wait=0.85)
                # Recover near center & swing repeatedly as AI returns
                for step_idx in range(14):
                    move_vk = vt4.VK_D if (step_idx % 4 < 2) else vt4.VK_A
                    vt4.send_key(hwnd, move_vk, hold=0.10, post_wait=0.05)
                    sk = shot_keys[(round_idx + step_idx) % len(shot_keys)]
                    vt4.send_key(hwnd, sk, hold=0.11, post_wait=0.32)
                time.sleep(1.5)
        else:
            # TouchXboxHUD=2 virtual gamepad: A=(1132,626), X=(1074,568), B=(1190,568)
            btns = [(1132, 626), (1074, 568), (1190, 568)]
            for round_idx in range(3):
                send_client_click(hwnd, 1132, 626, hold=0.14, post_wait=0.45)
                send_client_click(hwnd, 1132, 626, hold=0.14, post_wait=0.85)
                for step_idx in range(12):
                    bx, by = btns[(round_idx + step_idx) % len(btns)]
                    send_client_click(hwnd, bx, by, hold=0.13, post_wait=0.35)
                time.sleep(1.5)

        log_text = vt4.read_log()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        time.sleep(0.5)

    # Analyze log strictly
    hooks_ok = "Custom PlayerAnimSwing & AI hooks installed (5/5)" in log_text
    swings = re.findall(
        r"\[VT4-SwingDiag\] tick=\d+ p1=(\d+) st=(\d+) ctrl=(\d+) q=\d+ kind=(\d+) flag=\d+ ret=(\d+)",
        log_text,
    )
    ret1_swings = [s for s in swings if int(s[0]) == p1_id and int(s[4]) == 1]
    ret3_swings = [s for s in swings if int(s[0]) == p1_id and int(s[4]) == 3]
    rallies = [int(x) for x in re.findall(r"\[BHUD\] Shot spd=[^r]+rally=(\d+)", log_text)]
    max_rally = max(rallies) if rallies else 0
    exceptions = [l for l in log_text.splitlines() if "EXCEPTION CAUGHT" in l]
    mot_errors = [l for l in log_text.splitlines() if "[MOT-FIX]" in l or "[DIAG-MOT]" in l]

    print(f"  hooks_5_5={hooks_ok} | SwingDiag total={len(swings)} ret=1({len(ret1_swings)}) ret=3({len(ret3_swings)}) | max_rally={max_rally} (shots={len(rallies)}) | exceptions={len(exceptions)} | mot_err={len(mot_errors)}")
    if not hooks_ok:
        raise AssertionError(f"{label}: Missing 5/5 Swing/AI hooks log")
    if len(ret1_swings) == 0:
        raise AssertionError(f"{label}: P1 ({p1_id}) never got ret=1 in TryStartSwing!")
    if exceptions:
        raise AssertionError(f"{label}: Exception caught: {exceptions[0]}")
    return {
        "ret1": len(ret1_swings),
        "ret3": len(ret3_swings),
        "max_rally": max_rally,
        "shots": len(rallies),
        "mot_err": len(mot_errors),
    }


def main():
    try:
        r1 = run_exhibition_case("TC1_Male_Keyboard", 26, 27, use_touch_hud=False)
        r2 = run_exhibition_case("TC2_Female_1H_vs_2H_Keyboard", 32, 33, use_touch_hud=False)
        r3 = run_exhibition_case("TC3_Male_TouchGamepad", 26, 27, use_touch_hud=True)
    finally:
        vt4.kill_vt4()
        vt4.write_clean_ini(
            clean_postfx=1,
            tv_cam=0,
            speed=0,
            exb_rules=0,
            multiverse=0,
            debug_log=0,
        )

    print("\n=== SUMMARY ===")
    print("TC1:", r1)
    print("TC2:", r2)
    print("TC3:", r3)
    if r1["max_rally"] < 3:
        raise AssertionError(f"TC1 max_rally={r1['max_rally']} < 3 (AI or P1 did not sustain rally)")
    if r2["max_rally"] < 3:
        raise AssertionError(f"TC2 max_rally={r2['max_rally']} < 3 (Female AI or 1H P1 did not sustain rally)")
    if r3["max_rally"] < 2:
        raise AssertionError(f"TC3 max_rally={r3['max_rally']} < 2 (TouchGamepad rally failed)")
    print("ALL PHASE 1 TESTS PASSED!")


if __name__ == "__main__":
    main()
