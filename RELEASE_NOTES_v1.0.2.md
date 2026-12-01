# Virtua Tennis 4: Legends & Next-Gen Edition — `v1.0.2` (WIP)

> [!NOTE]
> **Work In Progress (`WIP`)**: `v1.0.2` focuses on true plug-and-play installation (**84 players in 1 click** on PC & Steam Deck, plus zero-friction Winlator/Android profiles) and resolves every major community bug reported on `r/decomps` and GitHub Issues `#1..#4`. As always, **0 SEGA executables/assets** and **0 `.exe` files** are shipped in the Windows ZIP.

---

## What's New in `v1.0.2`

### 1. 1-Click 84-Player & 4-Grand-Slam Installer + 59 Bundled Studio Portraits (`P0.7`)
- **Windows**: Extract `VT4_Legends-v1.0.2-Windows-x86.zip` into your VT4 folder and double-click **`INSTALL_84_PLAYERS.bat`** *(5-second default runs a 100% offline build using the bundled **59 hand-cut RGBA studio PNG portraits** so every user gets the exact same portraits as the dev build, `[2]` runs `--diagnose` SHA-256 report)*.
- **Linux / Steam Deck**: Run `chmod +x install_full_84.sh && ./install_full_84.sh` *(automatically handles PEP 668 / SteamOS read-only Python via local `.vt4_venv`)*.
- Locally builds from your own `resource.bin` / `resource.1.bin` using only `Pillow` + `numpy`:
  - All **59 custom 3D `.sdo` + `.zml` player models** (`IDs 26..83` + Agassi `'91`/`'06`)
  - All **4 Official Grand Slam stadiums** (`Aus1`, `Fra1`, `Eng1`, `Usa1`) + **Madrid Blue Clay (`Spa2`)** + `TR_COMMON.sto`
  - **EE-3 Arcade 3D Weapons (`archive/ee3/`)**: Wood Racket 70s, Frying Pan, and Giant Baguette
  - **All 85/85 Player Portraits (`photo_L`, `photo_S`, `photo_eye`)** packed 100% offline from the **59 custom transparent-background PNG cutouts** (`assets/portraits_pack/`, including Agassi `'91` `29_91` & Sergi Bruguera `75` — see `CREDITS_PORTRAITS.md`) + 26 retail eye-strips & strict Unix-LF `fwDataDB_Stage.txt`
- *(Dropping `xlive.dll` alone without running the installer still boots safely in **Safe Core Mode** (`26+2`).)*

### 2. Exact Loading-Screen Countries, Bios, Authentic 22 PlayStyles & Scientific Prime Stats (`84/84`)
- **Country & Bio Card Fix (`TR_COMMON.sto` `tbl[31]` + `TR_CMN.sto` `CMN_LOAD_PL_HOME`)**: Fixed `hk_StoLookup` redirecting `table_id=7` AND `table_id=country_tbl` (`31`) instead of `16` (`Satellite Court...`), eliminating wrong country text like `"Albania"`, `"Andorra"`, or `"Armenia"` on the loading screen across all 6 languages; normalized `%dcm` / `%dlbs` formatting and corrected official ATP heights (`Safin 193cm`, `Gasquet 185cm`).
- **All 22 Official VT4 PlayStyles Decoupled**: `hk_PlayerDB_GetStyleName` and `hk_PlayerDB_GetStyleEnum` now assign every athlete's authentic PlayStyle directly (e.g., Alcaraz = `All Round`, Sinner = `Hard Hit`, Sampras/Edberg/Becker/Navratilova = `Serve & Volley`, Kuerten/Świątek/Nadal = `Heavy Spin`, Djokovic/Agassi = `Great Return`, Wawrinka/Henin/Gasquet = `Fantastic Backhand`, Borg/Ferrer = `Solid Defence`).
- **Scientific Prime Stats Calibration (`tools/calibrate_prime_stats.py`, `docs/PRIME_STATS_METHODOLOGY.md`)**: Cohort-standardized (`ATP`/`WTA`) bounded `tanh(z / 1.75)` projection over 13 empirical Prime metrics (Peak Elo, Peak Serve km/h, Ace%, 1st Serve Won%, Return Won%, FH/BH Power, Topspin, Slice, Net/Volley, Dropshot, Speed/Defense) mapped into safe `PlayStyle::LoadInner` bounds for **all 84 IDs (`0..83`)** — re-calibrating even the 26 original SEGA pros to their true Career Prime & real `ServeMax` km/h.

### 3. Fixed Tiny Models, Broken Serve Returns & Crashes for IDs `26..37` (`P0.8`, GitHub `#3`)
- Extended all 16 `hk_PlayerDB_*` hooks, `hk_ModelSdo_GetAuthor`, and `hk_ServeMin_GetFloat` in `xlive.dll` to serve `IDs 26..37` (Alcaraz, Sinner, Sampras, Agassi, Borg, McEnroe, Graf, Serena, Swiatek, Sabalenka, Kuerten, Roddick) directly from RAM with **zero dependency on a custom `fwDataDB_Player.bin`**.
- Eliminated `[PlayerEditLoadInterface.cpp (1002)] height is zero`, `[MOT-FIX] Unloaded motion G[0] ID[0x308]`, tiny characters, inability to return serve, and `0xc0000005` crashes.
- Added `.gitattributes` enforcing strict Unix `LF` on `.txt` / `.sh` and `binary` on `.sto`/`.bin`/`.sdo`/`.dds`, preventing `Keyword[Kin0] is not found!` after `git clone` on Windows.

### 4. Fixed Black Screens, Missing Textures, Alt-Tab Reset & 1440p DPI (`P0.10`)
- Changed default **`AntiAliasing=0`** across `xlive.dll`, `package_release.py`, `recomplauncher.json`, and `launch_linux.sh` *(if upgrading from v1.0/v1.0.1, set `AntiAliasing=0` in your existing `vt4_settings.ini` or delete it so v1.0.2 recreates it cleanly)*. Locked RenderTarget/DepthStencil surfaces to match `g_cfg_antialiasing`.
- Released all `D3DPOOL_DEFAULT` roster HUD textures inside `hk_Reset()` (prevents Alt-Tab / device-reset crashes under `UseD3D9Ex=0`), added per-session `xlive_mod.log` -> `xlive_mod.prev.log` rotation with GPU adapter logging, and improved Unicode folder path support.
- Upgraded DPI awareness to `SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)` with physical `GetMonitorInfoA` monitor rect clamping, fixing `1440p` / 4K DPI overflow.

### 5. Eliminated `"Ordinal not found"` on Retail/Steam Builds (`P0.11`, GitHub `#2`)
- Expanded `xlive.def` + `src/xlive/xlive.c` from **79 to 138 exported GFWL ordinals** (`1`, `7..15`, `18`, `22`, `26`, `28`, `39`, `42..43`, `53..56`, `58`, `63`, `65..68`, `75`, `5000`, `5001`, `5004`, `5006`, `5016..5022`, `5031..5033`, `5250`, `5254..5255`, `5257..5259`, `5261`, `5264`, `5271`, `5274`, `5279`, `5292..5293`, `5305`, `5313`, `5316`, `5331`, `5360`, `5372`, `5377`) and clarified the `VT4.exe` PC v1.0 signature dialog.

### 6. All-in-One Android Wrapper, Winlator `.icp` Profiles & Input/Resolution Fixes (`P0.9`, `P0.12`)
- Fixed `Width=0 / Height=0` (`Auto`) under Wine/Winlator shrinking the BackBuffer to `540p` inside `720p` containers (now matches 1:1 with `SW_SHOWNORMAL` + monitor bounds).
- Combined all active XInput slots (`0..3`) with `winmm.dll!joyGetPosEx` (so an empty slot no longer blocks other inputs) and folded native shot bits into the 20-tick return-of-serve buffer.
- Bundled ready-to-import Winlator touch profiles (**`VT4_Legends_Gamepad.icp`** and **`VT4_Legends_KeyboardTouch.icp`** fallback) with persistent non-toggling D-Pad + tennis diamond, plus **`BUILD_ANDROID_PACKAGE.bat`** to generate a turnkey `VT4_Legends_Android/` folder in 1 click.

---

## Known WIP Priorities (`v1.0.3`)
- Local 2P–4P shared-PC multiplayer pad slot selection (GitHub `#5`) and custom per-player sound/voice packs (`archive/voices/`).

---

## SHA-256 Checksums
Check `SHA256SUMS.txt` attached to the GitHub Release for exact verified hashes of `VT4_Legends-v1.0.2-Windows-x86.zip` and `VT4_Legends-v1.0.2-Android-Launcher.zip`.
