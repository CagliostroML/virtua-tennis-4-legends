# Virtua Tennis 4: Legends & Next-Gen Edition — `v1.0.3` (WIP)

> [!NOTE]
> **Work In Progress (`WIP`)**: `v1.0.3` resolves the critical custom-player return/AI bug for all **58 custom slots (`IDs 26..83`)**, fixes **Local 2P–4P shared-PC multiplayer**, repairs deformed body scaling, upgrades default graphics/HUD clarity, and introduces **Blender 4.2 Cycles PBR 3D faces + anatomical body/hair vertex sculpts** built offline inside the 1-click installer (`INSTALL_84_PLAYERS.bat`). As always, **0 SEGA binaries/assets** and **0 `.exe` files** are shipped in the Windows ZIP.

---

## What's New in `v1.0.3`

### 1. Critical Gameplay Fix (`P0`): Full Human & AI Swings for All Custom Players (`IDs 26–83`, GitHub `#6`)
- **Root cause fixed (`0x005495d0` `PlayerAnimSwing::BuildSwingList`)**: Vanilla VT4 checked `char_id + 45` inside a 96-bit `SwingData` bitmask table — empty for `char_id >= 26`, returning `ret=3` so neither human players nor the AI could swing or return the ball on custom slots (`Alcaraz`, `Sinner`, `Borg`, `Graf`, `Serena`, etc.).
- **Native bitmask & AI personality hooks**: Added hooks at `0x00549604` / `0x00549615` (`BuildSwingList`) plus AI playstyle lookup hooks at `0x005239ee`, `0x00526c1c`, and `0x00527661` mapping `IDs 26..83` onto authentic 1H/2H & gender proxies (including Juan Carlos Ferrero `ID 47` fixed to 2-handed backhand).
- Verified live across male, female (1H vs 2H), keyboard, and touch/gamepad matches (`ret=3(0)`, real multi-shot rallies, `0` motion errors).

### 2. Local 2P–4P Multiplayer on Shared PC Fixed (GitHub `#5`)
- Added native controller-slot detection and player-entry readiness hooks (`hk_InputMgr_IsDeviceConnected` `0x004545e0`, `hk_FPPlayerEntry_IsReady`/`IsFinished` `0x005f62d0`/`0x005f6320`) alongside dedicated per-slot routing (`local_mp_get_user_input` / `sample_local_slot_input`) and an entry-screen player indicator banner.
- Now supports multiple XInput controllers (`Pad + Pad`) as well as `Keyboard + Controller` combinations locally in Exhibition / Tournament / Arcade.

### 3. Next-Gen Blender 4.2 Cycles PBR Faces + 3D Body & Hair Silhouettes (`59/59`, Zero-Blender 1-Click Installer)
- **Eliminated weird/distorted custom bodies**: Aligned `g_custom_bone_proxy` / `bone_proxy` **1:1** with each `.sdo` donor skeleton and restricted bone scaling strictly to uniform height (`Reference`) instead of non-uniform limb multipliers that previously warped heads, hands, and rackets.
- **Blender 4.2 Cycles PBR baking (`tools/blender_pbr_pipeline.py`)**: All **59 custom 3D `.sdo` heads** now ship with Cycles-baked tangent-space **Normal Maps (`+Y`)**, baked geometric **AO + matte/satin/sweat Gloss maps**, MediaPipe 478 affine+TPS aligned `1024x1024` skin UVs (`assets/face_uv_pack/`), **3DMM head shrinkwraps**, and **watertight anatomical body & rigid 3D hair vertex sculpts** (`assets/blender_pbr_pack/`, **59/59 players**, `0.0000mm` neck/wrist/hem splits, **0 SEGA assets**).
- **Automatic offline apply**: Double-clicking **`INSTALL_84_PLAYERS.bat`** (Windows) or **`./install_full_84.sh`** (Linux / Steam Deck) builds and applies the complete PBR + 3D sculpt pack locally onto your retail `resource*.bin` using only `Pillow` + `numpy` — no Blender install needed for end users.

### 4. Upgraded Graphics & HUD Defaults (Fixing Washed-Out/Blurry Look & Overlap)
- **Native crisp defaults (`vt4_settings.ini`)**: `Width=0` / `Height=0` (1:1 auto native monitor resolution), `AntiAliasing=4` (4x MSAA with automatic safe fallback `4 -> 2 -> 0` on hardware without MSAA support), and **`CleanPostFX=2`** (gentle 35% blur reduction that restores sharp court/player detail while preserving VT4's natural sunlight warmth).
  - *Upgrading from v1.0.2?* Delete your existing `vt4_settings.ini` (or update `AntiAliasing=4`, `CleanPostFX=2`, `BroadcastHUD=0`, `Width=0`, `Height=0`) so `v1.0.3` generates fresh defaults cleanly.
- **Non-overlapping TV Scoreboard (`[F7]`)**: `BroadcastHUD=0` by default (leaving VT4's clean native score HUD untouched unless you press **`F7`** live in-match, which now anchors compactly at bottom-left with zero scoreboard overlap).

---

## Upgrading from `v1.0.2`
1. Extract **`VT4_Legends-v1.0.3-Windows-x86.zip`** over your VT4 folder (overwriting `xlive.dll`, `tools/`, `assets/`, etc.).
2. Delete your old `vt4_settings.ini` if you had one from `v1.0.2` so the new `AA=4 / CleanPostFX=2 / Width=0` defaults apply cleanly.
3. Run **`INSTALL_84_PLAYERS.bat`** (Windows) or **`./install_full_84.sh`** (Linux / Steam Deck) to rebuild your local `.sdo` player models with the new **Cycles PBR faces & 3D body/hair sculpts**.

---

## SHA-256 Checksums
Check `SHA256SUMS.txt` attached to the GitHub Release for exact verified hashes of `VT4_Legends-v1.0.3-Windows-x86.zip` and `VT4_Legends-v1.0.3-Android-Launcher.zip`.
