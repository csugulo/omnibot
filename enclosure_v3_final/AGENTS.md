# `enclosure_v3_final` — Agent Engineering Guide

> Shared monorepo policies (4-way sync, staged delivery, privacy/sanitization) live in root [`../AGENTS.md`](../AGENTS.md). This file covers CAD-specific geometry invariants and verification gates only.

## 1. File Map

| Path | Role | Editable? | Notes |
| :--- | :--- | :---: | :--- |
| `omnibot_enclosure_v3_final.py` | Single source of truth (Build123d v3.1) | **Yes** | Pure parametric script; exports 3 printable STLs via `Path(__file__).resolve().parent` |
| `omnibot_v3_bottom_chassis.stl` | Printable part 1/3 | Generated | `Z = -6.5..40.0`, must remain watertight manifold |
| `omnibot_v3_top_shell.stl` | Printable part 2/3 | Generated | `Z = 38.5..65.5`, must remain watertight manifold |
| `omnibot_v3_gpio_cover.stl` | Printable part 3/3 | Generated | Removable L-cover, must remain watertight manifold |
| `omnibot_v3_assembly.step` | Color-coded 36-solid CAD assembly | Generated | Used by OpenCASCADE interference, DFM & insertion checks |
| `omnibot_v3_assembly*.stl` | Reference mockups (non-printable) | Generated | Git-ignored; never instruct users to print these |
| `omnibot_v3_assembly*_views.png` | 4-view & `xz` section renders | Generated | Must be re-rendered & visually inspected after any CAD edit |

## 2. Frozen Coordinate System & Physical Datums (v3.1)

| Datum / Axis | Exact Value (mm) | Physical Reference (M1–M8 Measured + Official Drawings) |
| :--- | :--- | :--- |
| Coordinate origin `(0, 0, 0)` | Center of outer box footprint, bottom face of main shell | `-X` = camera front; `+X` = Pi RJ45/USB rear; `+Y` = GPIO left; `-Y` = HDMI/UPS ports right; `+Z` = up |
| Outer envelope | `110.0 × 72.0 × 65.5` (`113.0 × 72.0 × 72.0` incl. hood & boss) | `WALL = 2.8`, `FLOOR_T = 3.0`, `TOP_T = 2.8`, `CORNER_R = 4.5` |
| Split plane `Z_SPLIT` | `38.5` | Flush with Pi 4B PCB bottom (`UPS_STANDOFF_BOT_Z=3.0` + `35.5` measured stack) |
| Pi 4B / UPS PCB footprint | `X = -39.5..+45.5`, `Y = -28.0..+28.0` | `PI_CENTER_X = 3.0`; M2.5 holes at `X ∈ {-36.0, +22.0}`, `Y ∈ {-24.5, +24.5}` |
| CM3 Standard (`0°` ribbon-down) | Lens `Z = 48.15`, PCB `Z = 38.688..62.550`, holes `Z ∈ {48.05, 60.55}`, `Y = ±10.5` | Official `camera-module-3-standard-mechanical-drawing.pdf` offset (`14.40 / 14.50 / 2.00 mm` from top edge) |
| Tripod `1/4"-20` boss | `Ø32.0`, `Z = -6.5..0.0`, slot `Z = -5.0..0.0`, `AF = 11.40` | Open `+X` horizontal slide-in; `1.5 mm` bottom lip; solid `3.0 mm` floor above (`5.5 mm` to 21700 cells) |
| Corner clamping posts | `(-49.8, ±30.8)` & `(50.1, ±31.1)`, `R = 4.6`, `M2.5×16` | Counterbore `Ø5.6 × 26.5 mm` deep; `top_shell` side nut slot `Z = 40.1..42.5` |
| GPIO M2 nut pockets | `X ∈ {-34.0, +27.0}`, `Y = 26.5`, `Z = 59.5..61.5`, `rot_deg = 30.0` | `1.2 mm` closed floor (`Z = 58.3..59.5`) + `-Y` slide-in channel |

## 3. Do-Not-Regress Invariants

1. **Cooling policy**: Keep **pure passive cooling** (10 top chimney slots + 9 `+Y` + 8 `-Y` intake slots) unless the user explicitly authorizes a fan redesign.
2. **CM3 offset**: Never restore symmetrical `±6.25 mm` mounting holes around lens center — official CM3 holes are asymmetric (`+12.40 mm` up, `-0.10 mm` down from lens center).
3. **Hex nut flat alignment**: Slide-in channels along `±X` (`tripod_nut`, `M2.5` corner nuts) use `_hex_prism(..., rot_deg=0.0)` (flats at `±Y`). Slide-in channels along `±Y` (`GPIO M2` nuts) MUST use `_hex_prism(..., rot_deg=30.0)` (flats at `±X`).
4. **No conductive drop hazards**: Never open the bottom face (`Z = 58.3..59.5`) of the GPIO M2 nut bosses above the live Pi 4B PCB.
5. **No hardcoded local paths or personal/vendor notes**: Always resolve export paths via `Path(__file__).resolve().parent`.

## 4. Mandatory Verification Gates After Any CAD Edit

1. **Execute via real OpenCASCADE kernel** (`cadquery_or_build123d_execute` with `engine="build123d"`, `render_views=True`, `section_plane="xz"`, `run_interference_audit=True`).
2. **STEP & DFM sign-off** (`gemcad_check_step` with `checks=["dfm"]`, `process="mjf"`, and `insertion_checks_json` covering `tripod_nut_1_4_20` `+x`, `camera_module_3_pcb` `+x`, `cm3_af_lens` `+x`, `gpio_cover` `+z`, `top_shell` `+z`):
   - `valid_solid_count == solid_count`, `open_shell_count == 0`
   - `interference_free == True`, `colliding_pair_count == 0`, `mechanically_connected == True`
   - `dfm.passed == True` (`min_wall >= 0.8 mm`, `knife_edge_count == 0`)
   - `insertion_path.passed == True` (`blocked_count == 0`, `max_overlap_volume_mm3 == 0.0`)
3. **Printable STL watertight check**: Verify via `trimesh` that `omnibot_v3_{bottom_chassis,top_shell,gpio_cover}.stl` all have `is_watertight == True` and `is_volume == True`.
4. **Visual inspection**: Inspect both fresh `omnibot_v3_assembly_views.png` and `omnibot_v3_assembly_section_views.png` via high-res image read before reporting completion.
5. **4-way sync**: If outer dimensions, port positions, or hardware BOM change, update `enclosure_v3_final/README.md`, root `README.md`, and Feishu Wiki Section 3.3.
