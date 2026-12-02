"""Phase 2 verification suite: Auto-defaults, BroadcastHUD bottom-left, Local 2P MP (VT4_MP_TEST=1), and Installer verify."""
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vt4_test_lib as vt4

VK_F7 = 0x76
VK_NUMPAD0 = 0x60
VK_NUMPAD4 = 0x64
VK_NUMPAD6 = 0x66


def test_b_defaults_and_bhud():
    print("\n=== TEST B: Auto-Defaults (Width=0, Height=0, AA=4, PostFX=2, BHUD=0) & Bottom-Left BroadcastHUD ===")
    vt4.kill_vt4()
    vt4.clean_artifacts()
    if os.path.exists(vt4.INI_PATH):
        os.remove(vt4.INI_PATH)

    p, hwnd = vt4.launch_vt4()
    try:
        vt4.boot_to_main_menu(hwnd)
        # Verify auto-created vt4_settings.ini
        with open(vt4.INI_PATH, "r", encoding="utf-8", errors="replace") as f:
            ini_txt = f.read()
        for needle in ("Width=0", "Height=0", "AntiAliasing=4", "CleanPostFX=2", "BroadcastHUD=0"):
            if needle not in ini_txt:
                raise AssertionError(f"Auto-created vt4_settings.ini missing '{needle}'")

        # Enter Exhibition to test F7 BroadcastHUD bottom-left screenshot
        if not vt4.navigate_carousel(hwnd, 2):
            raise RuntimeError("Failed to select ExhibitionMode")
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=2.5)
        for _ in range(6):
            vt4.send_key(hwnd, vt4.VK_DOWN, hold=0.11, post_wait=0.75)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=3.5)
        if not vt4.wait_for_log("FPPlayerEntry::IsReady called", timeout=12.0):
            raise RuntimeError("Did not reach FPPlayerEntry")
        time.sleep(0.8)
        for _ in range(8):
            if "FPCharaSelect_Update frame " in vt4.read_log():
                break
            vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.12, post_wait=1.0)
        time.sleep(1.2)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.3)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.3)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.5)

        if not vt4.wait_for_log("Dismissing loading screen", timeout=25.0):
            raise RuntimeError("Did not dismiss loading screen")
        time.sleep(2.5)
        for _ in range(4):
            if "LiveMatch ready at frame " in vt4.read_log():
                break
            vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.5)
        vt4.wait_for_log("LiveMatch ready at frame ", timeout=6.0)
        time.sleep(2.5)
        vt4.send_key(hwnd, vt4.VK_F10, hold=0.08, post_wait=0.5)  # Screenshot 1: Clean HUD off (BHUD=0)
        vt4.send_key(hwnd, VK_F7, hold=0.10, post_wait=0.8)       # Toggle BHUD ON
        vt4.send_key(hwnd, vt4.VK_F10, hold=0.08, post_wait=0.8)  # Screenshot 2: Bottom-left BHUD ON
        log_txt = vt4.read_log()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        time.sleep(0.5)

    for expected in (
        "Auto resolution (1:1 screen match)",
        "CreateDevice SUCCESS",
        "PostFX sharpness active: mode=2",
        "[BHUD] F7 toggled BroadcastHUD=1",
    ):
        if expected not in log_txt:
            raise AssertionError(f"TEST B log missing '{expected}'")
    pngs = vt4.verify_pngs()
    if len(pngs) < 2 or not all(ok for _, ok, _, _ in pngs):
        raise AssertionError(f"TEST B PNG check failed: {pngs}")
    out_dir = os.path.join(vt4.REPO_ROOT, "scratch", "phase2_verify")
    os.makedirs(out_dir, exist_ok=True)
    import shutil
    for idx, (name, _, _, _) in enumerate(pngs[-2:]):
        shutil.copy2(os.path.join(vt4.GAME_DIR, name), os.path.join(out_dir, f"test_b_{idx}_{name}"))
    print(f"TEST B PASSED! PNGs={[(n, sz) for n, _, sz, _ in pngs]}")


def test_c_local_2p_mp():
    print("\n=== TEST C: Local 2P Multiplayer (VT4_MP_TEST=1 -> Keyboard P1 + Simulated Pad P2) ===")
    vt4.kill_vt4()
    vt4.clean_artifacts()
    vt4.write_clean_ini(clean_postfx=2, tv_cam=0, speed=0, exb_rules=0, multiverse=0, debug_log=1)

    os.environ["VT4_MP_TEST"] = "1"
    p, hwnd = vt4.launch_vt4()
    try:
        vt4.boot_to_main_menu(hwnd)
        if not vt4.navigate_carousel(hwnd, 2):
            raise RuntimeError("Failed to select ExhibitionMode")
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=2.5)
        # Row 1 (NUM. DE JUGADORES) is highlighted by default: Enter -> Down (option 2 = 2P) -> Enter
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.0)
        vt4.send_key(hwnd, vt4.VK_DOWN, hold=0.11, post_wait=0.8)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=1.2)
        for _ in range(6):
            vt4.send_key(hwnd, vt4.VK_DOWN, hold=0.11, post_wait=0.85)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.10, post_wait=3.5)
        if not vt4.wait_for_log("FPPlayerEntry LocalMP active:", timeout=12.0):
            raise RuntimeError("FPPlayerEntry LocalMP did not activate")
        time.sleep(1.5)
        vt4.send_key(hwnd, vt4.VK_F10, hold=0.08, post_wait=0.5)  # Screenshot of LocalMP Court Entry banner!

        # P2 (Simulated Pad 2 = NUMPAD0) joins (0->1) and picks top/side, P1 (Keyboard) + P2 confirm (1->2)
        vt4.send_key(hwnd, VK_NUMPAD0, hold=0.14, post_wait=0.8)
        vt4.send_key(hwnd, 0x68, hold=0.14, post_wait=0.7)        # NUMPAD8 (Up/Top)
        vt4.send_key(hwnd, VK_NUMPAD4, hold=0.14, post_wait=0.7)
        vt4.send_key(hwnd, vt4.VK_LEFT, hold=0.14, post_wait=0.7)
        vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.14, post_wait=0.8)
        vt4.send_key(hwnd, VK_NUMPAD0, hold=0.14, post_wait=1.0)

        # Wait for both humans to transition into CharaSelect (or re-tap confirm once if needed)
        for _ in range(6):
            lt = vt4.read_log()
            if "FPCharaSelect_Update frame " in lt and "LocalMP ready:" in lt:
                break
            vt4.send_key(hwnd, vt4.VK_RETURN, hold=0.12, post_wait=0.6)
            vt4.send_key(hwnd, VK_NUMPAD0, hold=0.12, post_wait=0.8)

        log_txt = vt4.read_log()
    finally:
        os.environ.pop("VT4_MP_TEST", None)
        if p.poll() is None:
            p.kill()
            p.wait()
        time.sleep(0.5)

    m_ready = re.search(r"LocalMP ready: (\d+) human\(s\) \(users=\[([^\]]+)\]", log_txt)
    if not m_ready:
        raise AssertionError("TEST C failed: 'LocalMP ready' not logged!")
    humans = int(m_ready.group(1))
    print(f"  Logged LocalMP ready: {humans} human(s), users=[{m_ready.group(2)}]")
    if humans < 2:
        raise AssertionError(f"TEST C failed: expected >= 2 humans joined, got {humans}")
    if "FPCharaSelect_Update frame " not in log_txt:
        raise AssertionError("TEST C failed: did not advance to FPCharaSelect after 2P confirm")
    pngs_c = vt4.verify_pngs()
    if pngs_c:
        out_dir = os.path.join(vt4.REPO_ROOT, "scratch", "phase2_verify")
        os.makedirs(out_dir, exist_ok=True)
        import shutil
        shutil.copy2(os.path.join(vt4.GAME_DIR, pngs_c[-1][0]), os.path.join(out_dir, f"test_c_entry_{pngs_c[-1][0]}"))
    print("TEST C PASSED!")


def test_d_installer_verify():
    print("\n=== TEST D: Installer Verification & Face UV Pack ===")
    r = subprocess.run([sys.executable, "-u", "tools/install_full_84.py", "--verify-only", "--game-dir", "game"], check=False)
    if r.returncode != 0:
        raise AssertionError("TEST D failed: install_full_84.py --verify-only returned non-zero")
    pack_dir = os.path.join(vt4.REPO_ROOT, "assets", "face_uv_pack")
    webps = [f for f in os.listdir(pack_dir) if f.endswith(".webp")]
    if len(webps) != 57:
        raise AssertionError(f"TEST D failed: expected 57 WebPs in face_uv_pack, got {len(webps)}")
    print(f"TEST D PASSED! ({len(webps)} WebPs verified)")


def main():
    try:
        test_b_defaults_and_bhud()
        test_c_local_2p_mp()
        test_d_installer_verify()
    finally:
        vt4.kill_vt4()
        vt4.write_clean_ini(
            clean_postfx=2,
            tv_cam=0,
            speed=0,
            exb_rules=0,
            multiverse=0,
            debug_log=0,
        )
    print("\nALL PHASE 2 SUITE TESTS PASSED!")


if __name__ == "__main__":
    main()
