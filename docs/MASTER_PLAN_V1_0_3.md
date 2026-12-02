# Plan Maestro `v1.0.3` — Hacia la "Ominosidad Absoluta"

Documento vivo de seguimiento del proyecto **Virtua Tennis 4: Legends & Next-Gen Edition**. Cada tarea se marca (`- [x]`) únicamente tras su implementación y verificación real.

---

## Fase 1 — Hotfix Crítico P0: Jugabilidad Completa en `IDs 26–83` (Humano + IA)
*Causa raíz identificada en desensamblado de `VT4.exe` y confirmada en `xlive_mod.log`, GitHub Issue #6 y Reddit (`u/TennisGames4Ever`): `PlayerAnimSwing::BuildSwingList` (`0x005495d0`) consultaba el bit `char_id + 45` en la máscara de 96 bits de `SwingData` (vacío para `ID >= 26`, devolviendo `ret=3`), y las tablas de personalidad IA (`0x00825050` / `0x00825b88`) leían fuera de rango para `ID >= 26`.*

- [x] Hook en `PlayerAnimSwing::BuildSwingList` (`0x00549604` / `0x00549615`) para mapear la máscara de swings `char_id + 45` a `anim_proxy` (`0..25`) conservando el revés real 1H/2H (`BackHand2H`) y género de cada jugador custom. *(Verificado 5/5 en `src/xlive/xlive.c`)*
- [x] Hook en las tablas de personalidad IA (`0x005239ee`, `0x00526c1c`, `0x00527661`) para mapear `IDs 26–83` a `playstyle_proxy` (`0..25`). *(Verificado 5/5 en `src/xlive/xlive.c`)*
- [x] Corregir `anim_proxy` de Ferrero (`ID 47 FRR`, 2H) de `10` (Haas 1H) a `2` (Djokovic 2H). *(Verificado en `src/xlive/xlive.c`)*
- [x] Restringir los logs diagnósticos `[VT4-InputDiag]` y `[VT4-SwingDiag]` a `DebugLog=1` o `VT4_INPUT_TEST=1` (cero spam en partidas normales). *(Verificado en `src/xlive/xlive.c`)*
- [x] Verificar en partido real automatizado (Humano custom + IA custom, masculino y femenino 1H/2H, teclado + mando virtual) que ambos devuelven bolas con rallies reales (`rally >= 3`, `ret=1`). *(`tools/tests/test_custom_swing_ai.py`: TC1 Alcaraz vs Sinner `ret=1(6) ret=3(0) max_rally=6`, TC2 Graf 1H vs Serena 2H `ret=1(6) ret=3(0) max_rally=4`, TC3 TouchGamepad `ret=1(3) ret=3(0) max_rally=4`, 0 excepciones, 0 `[MOT-FIX]`)*

---

## Fase 2 — Fixes de Comunidad y Estabilidad (`v1.0.3`, GitHub Issues #5 y #6 + Reddit)
- [x] Alinear `g_custom_bone_proxy` y `g_extra_players[].bone_proxy` 1:1 con el `.sdo` base real de los 59 modelos + eliminar el escalado no uniforme en `scale_sdo_bones()` (solo altura uniforme `Reference`) para corregir cuerpos deformados. *(59 `.sdo` reconstruidos en `tools/build_all_sdo_models.py` con `bones=1/1` y escalado uniforme `Reference` `[0.94, 1.06]`)*
- [x] Mejorar defaults gráficos de `vt4_settings.ini` (autodetección de resolución nativa con `Width=0`/`Height=0`, `AntiAliasing=4` con fallback seguro, `CleanPostFX=2` suave 35 % para conservar la iluminación original con nitidez). *(Verificado en `src/xlive/xlive.c` y `TEST B`: `Width=0`, `Height=0`, `AntiAliasing=4` c/ fallback `4->2->0`, `CleanPostFX=2`, `BroadcastHUD=0`)*
- [x] Corregir solapamiento de `BroadcastHUD` con el marcador original de VT4 (ocultar marcador nativo cuando `BroadcastHUD=1`, o `BroadcastHUD=0` por defecto con indicación clara `[F7]`). *(Verificado en `src/xlive/broadcast_hud.h` + `TEST B` captura `1920x1080`: anclaje abajo-izquierda compacto `290px` con `0px` de solapamiento respecto al marcador nativo y `BroadcastHUD=0` por defecto con tecla `[F7]`)*
- [x] Empaquetar texturas faciales custom + `sculpt_sdo_head.py` en el instalador de 1 clic (`install_full_84.py` + `package_release.py`) para que todos los usuarios tengan las caras custom y no clones de SEGA. *(57 WebPs en `assets/face_uv_pack/` [4.61 MB] + `sculpt_sdo_head.py --all --game-dir game` `57/57`, `fails=0`, `max_neck=0.0000mm`, integrado en `install_full_84.py` y `package_release.py` + `TEST D PASSED`)*
- [x] Multijugador local 2P–4P en PC compartido (GitHub Issue #5: `FPPlayerEntry::IsReady` + enrutado multi-mando/teclado en `xinput_get_p1`). *(Hooks `hk_InputMgr_IsDeviceConnected` `0x004545e0`, `hk_FPPlayerEntry_IsReady`/`IsFinished` `0x005f62d0`/`0x005f6320`, `local_mp_get_user_input`, `sample_local_slot_input` y banner `render_player_entry_hud`; verificado con `TEST C PASSED`: `LocalMP ready: 2 human(s) (users=[1,0,-1,-1], max=2)` y transición a `FPCharaSelect`)*

---

## Fase 3 — Salto Visual Next-Gen de Rostros, Pelo y Cuerpos (Blender LTS + Blender MCP, 100 % local gratuito)
*Sin servicios de pago ni APIs cerradas; todo el pipeline corre en local sobre Blender 4.2+ LTS.*

- [x] Instalar Blender 4.2+ LTS y conectar Blender MCP en Antigravity. *(Blender `4.2.23 LTS` portátil en `tools/blender/` con `portable/` aislado + `mcp-for-blender==2.4.1` en `tools/blender-mcp/.venv/` + plugin `.agents/plugins/blender-local/`, 0 archivos globales en `%APPDATA%`)*
- [x] Ampliar el puente `.sdo <-> .obj` (cabeza + cabello + cuerpo) preservando pesos de huesos y recalculando normales/tangentes. *(Implementado `tools/sdo_blender_bridge.py` + `tools/blender_scripts/vt4_mesh_io.py`; verificado round-trip en `P_M_ALC_NG.sdo`, `P_W_GRA_LG.sdo`, `P_W_AND_NG.sdo` y prueba headless en Blender 4.2.23: `max_disp=3.00mm`, `neck=0.0000mm`, `0` pesos dañados, `|N|,|T|≈1.0`)*
- [x] Pipeline `Shrinkwrap + Bake` en Blender para generar **Albedo (`_B_face`) + Normal Map (`_N_face`) + Specular (`_S_face`)** reales (Top 12 primero, luego los 59). *(59/59 horneados en RTX 3070 CUDA con Cycles 24 spp, reproyección MediaPipe 478 affine+TPS en 23 rostros + limpieza de banda `P_M_DEL_SN`, `neck=0.0000mm`, verificados en `turntable_audit_top12.png` y `turntable_audit_mismatches.png`)*
- [x] Esculpido de siluetas/cuerpos reales en vértices y peinados 3D en Blender, validado con capturas in-game. *(`blender_body_hair_sculpt.py --all`: `59/59`, `split=0.0000mm`, `max_disp<=9.50mm`; `assets/blender_pbr_pack/`: `236` archivos / `3.14 MB`, `0` extensiones SEGA; `test_custom_swing_ai.py` PASSED `ret=3(0)`, `mot_err=0`; capturas DX9 verificadas en `scratch/fase3_verify/`)*

---

## Fase 4 — Acabado "Ominosidad Absoluta" y Peticiones de Comunidad
- [ ] NextGenFX v2 (perfiles de iluminación/color por superficie, reescalado HD 2x/4x de pistas/público, modo 4:3 para cabinas arcade `u/nstern2`).
- [ ] Gradas verdes en Roland Garros + equipaciones alternativas (`[F]` en CharaSelect, petición de `u/TennisGames4Ever`).
- [ ] Packs de voces custom (`voice_packs.h`), vídeo tutorial de instalación (`u/Rooney-90`, `u/Outrageous_Course_31`) y prueba real en Android/Winlator.
- [ ] Pulido iterativo de modelos 3D: armonizar tono de piel cuello/cuerpo en Nick Kyrgios (`43_KYR`, moreno claro coherente) y regenerar rostros UV de identidad completa sobre su base real para el lote heredado de `P_M_DEL_SN` (`39_MED`, `45_SAF`, `62_FRI`, `70_SOD`, `71_BER`).

---

## Fase 5 — Publicación `v1.0.3` y Respuestas en GitHub/Reddit
- [x] Construir y verificar Release `v1.0.3` en instalación limpia externa (`test_clean_portable.py`). *(`package_release.py` -> `VT4_Legends-v1.0.3-Windows-x86.zip` `434` archivos / `13,716,243` B + `VT4_Legends-v1.0.3-Android-Launcher.zip` `10` archivos / `265,021` B; `test_clean_portable.py` PASSED Test A+B+C, `install_full_84.py --verify-only` VERIFIED)*
- [x] Publicar Release `v1.0.3` en GitHub (ZIPs + `SHA256SUMS.txt`) y responder Issues #6 y #5. *(Publicada en `releases/tag/v1.0.3` con 3 adjuntos; respondidos Issues `#6` y `#5`)*
- [x] Responder comentarios nuevos y chat en Reddit (`u/Rooney-90`, `u/Red_Kenny`, `u/Silent-Run-7739`, `u/TennisGames4Ever`, `u/nstern2`, `u/Outrageous_Course_31`, y chats de `u/TennisGames4Ever`, `u/Silent-Run-7739`, `u/Like_a_Dodo`, sin duplicados). *(Verificado en `https://www.reddit.com`)*
