# Contributing to Virtua Tennis 4: Legends & Next-Gen Edition

Thank you for helping improve **Virtua Tennis 4: Legends & Next-Gen Edition**!

## Legal Rules (Strictly Enforced)
- **Never** commit or attach SEGA executables, DLLs, ISOs, raw archives, or derived binary/data assets (`VT4.exe`, `vt4.dll`, `resource*.bin`, `.sdo`, `.dds`, `.zml`, `.apz`, `.sto`, `fwDataDB_Stage.txt`, etc.).
- Every PR modifying C code (`src/`) or Python generators (`tools/`) must pass the automated CI legal/binary scan and build with **zero warnings**.

## Building `xlive.dll` and `PLAY_VT4_LEGENDS.exe`
Dependencies:
- Zig `0.13.0` (`tools/zig/zig.exe` on Windows, or `zig` in `PATH` on Linux/macOS)
- Python `3.10+` with packages in `tools/requirements.txt` (`pip install -r tools/requirements.txt`)

```powershell
# Compile game/xlive.dll with strict warnings
powershell -ExecutionPolicy Bypass -File src/xlive/build.ps1

# Compile PLAY_VT4_LEGENDS.exe launcher (optional)
tools/zig/zig.exe cc -target x86-windows-gnu -Os -nostdlib -Wl,--subsystem,windows -Wl,-e,WinMainCRTStartup src/launcher/play_vt4_legends.c -o dist/android/VT4_Legends_Android/PLAY_VT4_LEGENDS.exe -lkernel32 -luser32
```

## Coding Guidelines
- **C (`src/xlive/*.c`, `src/xlive/*.h`, `src/launcher/*.c`)**: Must compile cleanly under `zig cc -target x86-windows-gnu -Wall -Wextra -Wno-unused-parameter -Wno-unused-function -Werror`. Always release any `D3DPOOL_DEFAULT` resources inside `hk_Reset()`.
- **Python (`tools/*.py`)**: Parameterize output directories via `--game-dir` / `vt4_archive.set_game_dir()`, avoid hardcoded OS paths, and stick to `Pillow` + `numpy` for runtime user-facing generators.
- **Line Endings**: Unix `LF` (`\n`) for `.c`, `.h`, `.py`, `.sh`, `.md`, and `.txt` files (enforced by `.gitattributes`).

## Verification Before Opening a PR
If you own the unpacked PC v1.0 retail files under `game/`, please run:
```powershell
py -u tools/tests/test_clean_portable.py
py -u tools/install_full_84.py --diagnose
```
