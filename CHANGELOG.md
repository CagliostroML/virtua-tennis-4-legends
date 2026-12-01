# Changelog

All notable changes to **Virtua Tennis 4: Legends & Next-Gen Edition (WIP)** are documented here.

## [v1.0.2] - 2026-12-01 (WIP)
See detailed notes in [RELEASE_NOTES_v1.0.2.md](RELEASE_NOTES_v1.0.2.md).

### Added
- **1-Click All-in-One 84-Player & Stage Installer** (`INSTALL_84_PLAYERS.bat`, `install_full_84.sh`, `tools/install_full_84.py`) bundled in `VT4_Legends-v1.0.2-Windows-x86.zip` (still 0 `.exe` files). Builds all 59 custom `.sdo`/`.zml` models, 4 Grand Slams, Madrid Blue Clay, `TR_COMMON.sto`, `84/84` portraits, EE-3 arcade weapons (`archive/ee3/`), and strict-LF `fwDataDB_Stage.txt` using only `Pillow` + `numpy`.
- **Android All-in-One Builder & Winlator Profiles**: `BUILD_ANDROID_PACKAGE.bat`, `VT4_Legends_Gamepad.icp` (persistent non-disappearing D-Pad + tennis diamond), and `VT4_Legends_KeyboardTouch.icp` (keyboard fallback).
- **`--diagnose` Diagnostic Mode** and PEP 668 virtual environment / UAC write checks in `install_full_84.py`.
- **Scientific Prime Stats & 22 Decoupled PlayStyles (`0..83`)**: Added `tools/calibrate_prime_stats.py` and `docs/PRIME_STATS_METHODOLOGY.md` (cohort-normalized `tanh(z/1.75)` over 13 empirical ATP/WTA/UTS metrics mapped into safe `PlayStyle::LoadInner` bounds for all 84 players, including the 26 retail SEGA pros), plus decoupled `hk_PlayerDB_GetStyleName` / `hk_PlayerDB_GetStyleEnum` across all 22 official VT4 styles.
- **59 Studio Cutout Portraits Shipped in PC Release (`assets/portraits_pack/*.png` + `CREDITS_PORTRAITS.md`)**: Bundled all 59 custom 256×256 transparent-background PNG portraits (`IDs 26..83` + `29_91` Agassi `'91`, 0 `.dds`, 0 SEGA files) directly inside `VT4_Legends-v1.0.2-Windows-x86.zip`, so 1-click installs build `85/85` identical studio portraits 100% offline in seconds.
- **CI & Community Scaffolding**: MIT `LICENSE`, GitHub Actions Zig build + safety audit workflow, Issue templates, `CONTRIBUTING.md`, `.gitattributes` strict LF rules, and per-session `xlive_mod.log` rotation with GPU adapter diagnostics.

### Fixed
- **Loading-Screen Country Text (`"Albania"` / `"Andorra"` / `"Armenia"` bug) & Bio Strings**: Fixed `hk_StoLookup` redirecting `TR_COMMON.sto` `table_id=7` AND `CMN_LOAD_PL_HOME` (`table_id=country_tbl=31`, previously hardcoded to stage table `16`) across all 6 languages; normalized `%dcm`/`%dlbs` formatting and corrected official ATP heights (Safin `193cm`, Gasquet `185cm`), verified by `test_roster_integrity.py` and live Loading Screen capture.
- **IDs `26..37` without custom `fwDataDB_Player.bin`** (GitHub `#3`): All 16 `hk_PlayerDB_*` hooks, `hk_ModelSdo_GetAuthor`, and `hk_ServeMin_GetFloat` now serve `26..37` from RAM cleanly (`height is zero`, `[MOT-FIX] ID[0x308]`, and `0xc0000005` fixed).
- **`"Ordinal not found"` on Steam/Retail builds** (GitHub `#2`): Expanded `xlive.def` + `xlive.c` from 79 to 138 GFWL ordinals and clarified PC v1.0 signature dialog.
- **Black screens, missing textures & `1440p` DPI scaling**: Changed default `AntiAliasing=0`, locked RT/DS `MultiSample`, upgraded to `SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)` + `GetMonitorInfoA` monitor rect clamp.
- **`D3DPOOL_DEFAULT` Reset Leak**: Released all dynamic roster HUD/card textures in `hk_Reset()` to prevent Alt-Tab crashes under `UseD3D9Ex=0`.
- **Winlator / Mobile fixes**: 1:1 `Auto` resolution without `540p` crop, multi-slot `XInput + joyGetPosEx` merging, and native shot bit folding into the 20-tick return-of-serve buffer.

## [v1.0.1] - 2026-11-27 (WIP)
See detailed notes in [RELEASE_NOTES_v1.0.1.md](RELEASE_NOTES_v1.0.1.md).
- Portable relative path resolution (`init_portable_paths()`), auto-created UTF-16LE `save\Config.txt`, PE signature guard, Safe Core Mode (`26+2`), `Locale=auto`, `UseD3D9Ex=1` -> `D3D9` fallback, `launch_linux.sh` / Steam Deck `1280x800`, `4:3` Arcade resolutions, `recomplauncher.json`, `PLAY_VT4_LEGENDS.exe` Android 1-tap launcher, and split zero-`.exe` Windows release ZIP.

## [v1.0.0] - 2026-11-26 (WIP)
See detailed notes in [RELEASE_NOTES_v1.0.md](RELEASE_NOTES_v1.0.md).
- Initial public release: 84-player 4-page roster, 59 custom 3D `.sdo` models with UV faces, 4 Grand Slams + Madrid Blue Clay, Broadcast TV HUD (`[F7]`), NextGenFX (`[F8]`), Precision 60 FPS Frame Pacer, P2P UDP Netplay (`EN LÍNEA`), and 5 Multiverse Arcade modes.
