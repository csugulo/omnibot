# `enclosure_v3_final` — Agent Engineering Guide

> Shared monorepo policies (4-way sync, staged delivery, hardware pre-order gate, privacy/sanitization) live in root [`../AGENTS.md`](../AGENTS.md). This file covers CAD-specific geometry invariants and verification gates for **v3.4 (DFMA Co-Optimized · PA12 Nylon MJF)**.

## 1. File Map

| Path | Role | Editable? | Notes |
| :--- | :--- | :---: | :--- |
| `omnibot_enclosure_v3_final.py` | Single source of truth (Build123d v3.4) | **Yes** | Pure parametric script; exports 3 printable STLs via `Path(__file__).resolve().parent` |
| `omnibot_v3_bottom_chassis.stl` | Printable part 1/3 | Generated | `121.2 × 72.0 × 48.6 mm` (`Z = -7.6..41.0`), inverted CM3 + L-cradles + PA12 tripod snap-tongue + `2.5 mm` chamfered lugs |
| `omnibot_v3_top_shell.stl` | Printable part 2/3 | Generated | `118.0 × 72.0 × 45.5 mm` (`Z = 38.5..84.0`), bare zero-wire/zero-nut lid + 4 ceiling anti-snag rails + 4 PA12 direct-tap posts |
| `omnibot_v3_gpio_cover.stl` | Printable part 3/3 | Generated | `67.2 × 15.75 × 39.25 mm`, zero-nut direct-tap L-cover |
| `omnibot_v3_assembly.step` | Color-coded 41-solid CAD assembly | Generated | Includes Pi 4B, UPS, 2×21700, inverted CM3, 8 mm stiffeners, rolled 150 mm stiff PET ribbon |
| `omnibot_v3_4_1to1_check_A4.pdf` | Gate 7 physical 1:1 A4 check sheet | Generated | Simplified Chinese, exact 1:1 mm scale, visually verified via `read_file` |
| `omnibot_v3_4_assembly_manual.pdf` | True IKEA-style 3D HLR 4-page manual | Generated | OpenCASCADE HLR 3D isometric exploded vector line-art, visually verified via `read_file` & joint DFMA Red-Team |
| `fdm_petg/omnibot_enclosure_v3_4_fdm_petg.py` | Bambu FDM PETG build source (v3.4) | **Yes** | Pre-oriented `Z=0` STLs (`Ø2.30`/`Ø1.86` PETG pilots, `0.35 mm` gaps, solid `1.60 mm` tripod floor, 45° ramps, flat PEI roof) |
| `fdm_petg/omnibot_v3_*_fdm_petg.stl` | 3 pre-oriented Bambu PETG STLs | Generated | Watertight; `top_shell` `1.3%` & `gpio_cover` `0.0%` FDM overhang (`0` supports); `0.0 mm³` overlap vs. all 38 HW solids |
| `omnibot_v3_assembly*_views.png` | 4-view & `xz` section renders | Generated | Must be re-rendered & visually inspected after any CAD edit |

## 2. Frozen Coordinate System & Physical Datums (v3.4)

| Datum / Axis | Exact Value (mm) | Physical Reference (M1–M8 Measured + Official Drawings + DFMA Co-Review) |
| :--- | :--- | :--- |
| Coordinate origin `(0, 0, 0)` | Center of v3.0 footprint (`X ∈ [-63, +55]`, `SHELL_CX = -4.0`), bottom face of main shell | `-X` = camera front; `+X` = Pi RJ45/USB rear; `+Y` = GPIO left; `-Y` = HDMI/UPS right; `+Z` = up |
| Outer envelope | `118.0 × 72.0 × 84.0` (`121.2 × 72.0 × 91.6` incl. hood & boss) | `WALL = 2.8`, `FLOOR_T = 3.0`, `TOP_T = 2.8`, `CORNER_R = 4.5`, `INNER_TOP_Z = 81.2` |
| Split plane `Z_SPLIT` | `38.5` | Flush with Pi 4B PCB bottom (`UPS_STANDOFF_BOT_Z = 3.0` + `35.5` measured stack); 3 lugs `2.5 mm` tall + `0.6 mm` chamfer |
| Pi 4B / UPS PCB footprint | `X = -39.5..+45.5`, `Y = -28.0..+28.0` | `PI_CENTER_X = 3.0`; bottom `4× M2.5×8` counterbores `Ø5.6 mm` + `0.35 mm` lead-in cone |
| Inverted `180°` CM3 + Dual L-Cradles | PCB `Z = 13.00..36.862`, lens `Z = 27.40`, holes `Z ∈ {15.00, 27.50}`, `Y = ±10.5`, SUNNY pocket `Z = 12.5..33.4`; L-cradles `X ∈ [-60.2, -57.7]`, bottom `|Y| ∈ [7.8, 14.6], Z ∈ [10.6, 12.6]`, side `|Y| ∈ [12.8, 14.6], Z ∈ [12.6, 25.0]` | Ribbon pre-plugged UP (`+Z`), software `OMNIBOT_CAMERA_ROTATION=180` (zero-CPU hardware flip); `4× M2×8` recommended |
| 4 Top Ceiling Anti-Snag Skid Rails | `RAIL_YS = (-20.0, -10.0, 0.0, 7.0)`, `2.0 × 2.0 mm`, `Z = 79.2..81.35`, `X = -53.5..+37.5` (`40.7°` ramps) | Fused AFTER cutting 11 top vents (`Z = 81.1..85.0`); prevents stiff PET ribbon snagging & preserves `2.0 mm` thermal plenum |
| Tripod `1/4"-20` boss + PA12 Snap-Tongue | `Ø32.0` (`Ø37→Ø32` gusset), `Z = -7.6..0.0`, slot `6.00 × 11.65`; transverse PA12 cantilever tongue `X ∈ [7.2, 10.7], Y ∈ [-5.825, +4.20], t = 1.40 mm`, crest `Z = -5.15`, `35°` blunt ramp | Real 5-nut stack measured `5.60 × 11.05 mm`; `~4.8 N` click-in, `>40 N` retention, `1.76%` PA12 elastic strain, `+0.82 mm` static clearance |
| Corner Clamping Posts (Zero-Nut PA12 Direct-Tap) | `(-57.8, ±30.8)` & `(50.1, ±31.1)`, `R = 4.6`; `bottom_chassis` `Ø5.6 × 26.5 mm` counterbore (frozen for MiJia `45 mm` bit); `top_shell` `Ø2.20 × 12.0 mm` pilot (`Z = 38.5..50.5`) + `Ø3.4→Ø2.2` funnel + `Ø2.2` inward depowder cross-vent at `Z = 49.4` | Zero loose `M2.5` steel nuts over live 21700 electronics; `4× M2.5×20` (`M2.5×18/16` also fit); rear `-Y` post min wall **`3.02 mm`** |
| Rear & Right U-Windows | Rear merged `Y ∈ [-27.50, +26.45], X ≥ 52.10, Z = 38.5..57.0`; Right flush `X ∈ [-35.5, +17.2]` (`bottom`) / `[-35.5, +20.0]` (`top`) | Rear cut strictly stops at `X = 52.10` (`align=Align.MIN`) |
| GPIO Zero-Nut PA12 Direct-Tap | Window `X ∈ [-34.5, +20.5]` (aligned to Pin 1–40), bosses fused to `+Y` wall, `Ø1.78 mm` through-holes (`2× M2×6`) | Zero loose metal M2 nuts; through-holes drain MJF powder cleanly |

## 3. Do-Not-Regress Invariants

1. **Zero loose metal nuts in `top_shell`**: Never reintroduce unretained `M2.5` or `M2` hex nut pockets in `top_shell` above the live Pi 4B / 21700 stack; keep PA12 direct-tap pilot holes with inward MJF depowder cross-vents.
2. **Freeze `bottom_chassis` `26.5 mm` corner counterbore depth**: Never deepen past `26.5 mm` (MiJia 45 mm C4 bit magnetic chuck nose clearance verified at `26.5 mm`).
3. **Cooling & anti-snag policy**: Keep pure passive cooling (11 top chimney slots + 9 `+Y` + 8 `-Y` intake slots) AND all **4 ceiling anti-snag skid rails** (`Y ∈ {-20, -10, 0, +7}`) fused **after** cutting the top vent slots.
4. **Knife-edge-free PA12 snap-tongue & CM3 L-cradles**: Preserve `≥ 1.20 mm` MJF depowder gaps around the cantilever tongue, blunt `0.28 mm` entry face (`0` acute knife edges), and `X ≤ -57.70` termination on CM3 L-cradles (`0.12 mm` short of CM3 back face).
5. **No hardcoded local paths or personal/vendor notes**: Always resolve STL export paths via `Path(__file__).resolve().parent`.

## 4. Mandatory Verification Gates After Any CAD or Manual Edit

1. **OpenCASCADE full assembly** (`cadquery_or_build123d_execute`): `41/41` valid solids, `0/820` overlaps, `spatial_audit_passed = True`.
2. **400-ray Printable-Only MJF DFM (`gemcad_check_step`)** on `[bottom_chassis, top_shell, gpio_cover]`: `passed = True`, `findings = []`, `knife_edge_count = 0`.
3. **Dynamic insertion sweeps**: `5/5` rigid linear sweeps + 2-stage CM3 sweep `0.0000 mm³`; seated `tripod_nut` `0.0000 mm³` static overlap (`+0.82 mm` behind snap-tongue).
4. **Printable STL watertight & FDM PETG parity check**: Verify via `trimesh` that all 3 PA12 MJF STLs AND all 3 pre-oriented `fdm_petg/` STLs have `is_watertight == True` and `is_volume == True`, and `fdm_petg` has `0.0 mm³` overlap vs. all 38 hardware solids + `top_shell ≤ 5%` / `gpio_cover == 0%` FDM overhang.
5. **Joint Flagship XHigh DFMA Red-Team Gate (`hardware-preorder-gate.md`)**: Any CAD or assembly change requires independent `Gemini Neon (XHigh)` **joint review of CAD + human assembly process + true 3D HLR IKEA manual PDF** (`0 P0 / 0 P1 · PASS`), plus high-res `read_file` visual verification of every PDF page and 4-way sync (`README.md`, `AGENTS.md`, Feishu Wiki 3.3).
