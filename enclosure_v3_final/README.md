# OmniBot-Pi Enclosure v3.1 (`enclosure_v3_final`)

Parametric 3-piece **passive-cooling** 3D-printable enclosure for **OmniBot-Pi** (Raspberry Pi 4B + Waveshare UPS HAT (D) 2× 21700 + Official Camera Module 3 Standard + 1/4"-20 tripod mount), built in [Build123d](https://github.com/gumyr/build123d) / OpenCASCADE.

> Full system architecture and design rationale: [OmniBot-Pi Technical Design Doc (Feishu Wiki)](https://my.feishu.cn/wiki/RBqVw1BNGirLrmkZ3RTcCQoJnkd)

| Assembly 4-View (`omnibot_v3_assembly_views.png`) | XZ Cross-Section (`omnibot_v3_assembly_section_views.png`) |
| :---: | :---: |
| ![Enclosure v3.1 4-View](omnibot_v3_assembly_views.png) | ![Enclosure v3.1 XZ Section](omnibot_v3_assembly_section_views.png) |

---

## 1. Files to Upload for 3D Printing

Upload **ONLY the 3 printable STL files** below (unit: `mm`). Do **not** upload `omnibot_v3_assembly.stl` or `omnibot_v3_assembly_section.stl` (those are full reference mockups containing the PCB/battery solids).

| File | Upload to Print? | Dimensions (mm) | Volume (mm³) | Triangles | Watertight | Purpose |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| [`omnibot_v3_bottom_chassis.stl`](omnibot_v3_bottom_chassis.stl) | **YES** | `110.0 × 72.0 × 46.5` | `61,120.4` | `19,360` | Yes | Lower housing (`Z = -6.5..40.0`), UPS/21700 bay, horizontal `1/4"-20` tripod nut slot, 3 alignment lugs |
| [`omnibot_v3_top_shell.stl`](omnibot_v3_top_shell.stl) | **YES** | `113.0 × 72.0 × 27.0` | `35,448.5` | `20,020` | Yes | Upper lid (`Z = 38.5..65.5`), CM3 official offset mount + hood, 10 passive chimney vents, sealed-bottom GPIO M2 nut pockets |
| [`omnibot_v3_gpio_cover.stl`](omnibot_v3_gpio_cover.stl) | **YES** | `67.2 × 15.75 × 20.75` | `5,344.5` | `1,068` | Yes | Removable L-shaped 40-pin GPIO dust cover |
| [`omnibot_v3_assembly.step`](omnibot_v3_assembly.step) | No (CAD) | `113.0 × 72.0 × 72.0` | `187,909.9` | 36 B-Rep solids | Valid | Color-coded full assembly STEP for CAD/DFM inspection |
| [`omnibot_enclosure_v3_final.py`](omnibot_enclosure_v3_final.py) | No (Source) | — | — | — | — | Parametric Build123d source generating all STL/STEP outputs |

### Recommended Printing Process & Material

| Process / Material | Heat Deflection (HDT) | Supports Needed | Recommendation |
| :--- | :---: | :---: | :--- |
| **PA12 Nylon (MJF / SLS)** | `~175 °C` | **None** | **Strongly Recommended** — ideal for passive cooling (`50–65 °C` continuous Pi 4B + UPS load), zero support marks inside hex nut slots, impact-resistant |
| High-Temp SLA Resin (e.g. `9000HE` / `8228` / `HT`) | `~55–80 °C` | Yes (internal ceiling/boss) | Acceptable for prototype/bench use — clean internal resin/supports thoroughly from nut slots and M2.5 deep counterbores before assembly |
| FDM (`PETG` / `ASA` / `ABS`) | `~75–100 °C` | Tree supports (boss & vents) | Viable on well-tuned printers; avoid `PLA` (`Tg ≈ 55 °C`) for enclosed passive operation |

---

## 2. Compatible Electronics & Fastener BOM

### Electronics Stack

| Component | Spec / Notes |
| :--- | :--- |
| SBC | Raspberry Pi 4B (`85 × 56 mm`) with low-profile passive heatsinks (`≤ 6 mm` tall) |
| UPS | Waveshare **UPS HAT (D)** with 2× `21700` Li-ion cells (`26.5 mm` lower standoffs, `7.5 mm` inter-board standoffs; **remove the 2.0 mm bottom acrylic plate**) |
| Camera | Official **Raspberry Pi Camera Module 3 (Standard)** (`25.0 × 23.862 mm`) + stock `150 mm` 15-pin CSI ribbon |
| HID Dongle | `CH340 + CH9329` USB-A plug (`≤ 15.0 × 8.5 mm` boot fits the `35.0 mm` merged dual-USB rear window) |
| Tripod | Standard `1/4"-20` desktop tripod (e.g. Ulanzi MT-08, `Ø29 mm` rubber pad, `5.5 mm` exposed thread) |

### Fasteners & Tools

| Item | Spec | Qty | Installation Point |
| :--- | :--- | :---: | :--- |
| Bottom UPS mounting screws | `M2.5 × 8 mm` pan/socket head | 4 | Through bottom counterbores into UPS lower brass standoffs |
| Shell clamping screws | `M2.5 × 16 mm` socket/pan head (`head Ø ≤ 4.8 mm`) | 4 | Through 4 corner `26.5 mm` deep `Ø5.6 mm` counterbores |
| Shell clamping hex nuts | `M2.5` standard hex nut (`AF 5.0 mm`, `T 2.0 mm`) | 4 | Slide into `top_shell` 4 corner side pockets (`Z = 40.1..42.5`) |
| Camera & GPIO cover screws | `M2 × 6 mm` pan/socket head (`head Ø ≤ 4.0 mm`) | 6 | 4× CM3 front counterbores + 2× GPIO cover ears |
| Camera & GPIO hex nuts | `M2` standard hex nut (`AF 4.0 mm`, `T 1.6 mm`) | 6 | 4× behind CM3 PCB + 2× inside `top_shell` sealed-bottom `-Y` pockets |
| Tripod captive nut | `1/4"-20` stainless hex nut (`AF 11.05 mm`, `T 4.76 mm`) | 1 | Slide horizontally into `+X` tripod boss channel (`Z = -5.0..0.0`) |
| **Required Screwdriver Bit** | **Slim `Ø4.0 mm` shaft, exposed length `≥ 30 mm`** (e.g., `C4 × 45 mm` extended bit) | 1 | Standard `C4 × 28 mm` short bits (`~17 mm` reach) and `6.35 mm` C6.3 bits **cannot** reach the bottom of the `26.5 mm` deep `Ø5.6 mm` corner counterbores! |

---

## 3. Step-by-Step Assembly SOP

1. **Pre-load captive nuts (before installing PCBs)**:
   - Slide the `1/4"-20` hex nut horizontally from the rear (`+X`) into the `bottom_chassis` tripod boss until centered over the bottom thread hole.
   - Slide 4× `M2.5` hex nuts into the 4 corner pockets of `top_shell` and 2× `M2` hex nuts into the 2 sealed-bottom GPIO pockets along `+Y` (slide in from the `-Y` inside opening).
2. **Mount Camera Module 3 (`0°` upright, ribbon DOWN)**:
   - Seat CM3 inside the front (`-X`) wall of `top_shell` with the **CSI ribbon connector facing DOWN (`-Z`)** so the lens centers at `Z = 48.15 mm` and the PCB sits inside `Z = 38.69..62.55 mm` (`OMNIBOT_CAMERA_ROTATION=0`, zero software flip).
   - Fasten from the outside with 4× `M2 × 6 mm` screws + 4× `M2` nuts behind the PCB (the built-in `1.0 mm` standoffs protect SMD components).
3. **Install UPS + Pi 4B stack in `bottom_chassis`**:
   - Remove the bottom acrylic plate from the UPS HAT (D) so the 4 lower `26.5 mm` brass standoffs rest directly on the `bottom_chassis` inner floor (`Z = 3.0 mm`).
   - Fasten from underneath with 4× `M2.5 × 8 mm` screws.
4. **Connect CSI ribbon & route neatly**:
   - Plug the `150 mm` CSI ribbon into both CM3 and Pi 4B (`CAMERA` port), gently folding the slack in the `10.58 mm` front gap between the CM3 PCB (`X = -50.08`) and Pi 4B left edge (`X = -39.5`).
5. **Close `top_shell` onto `bottom_chassis`**:
   - Engage the 3-point triangle alignment lugs (`(-40.5, ±Y)`, `(36.5, +Y)`) along `Z_SPLIT = 38.5 mm` until flush.
   - Tighten 4× `M2.5 × 16 mm` corner screws from the bottom using a `≥ 45 mm` slim bit (`Ø4.0 mm`). If using an electric driver on resin/plastic, use the lowest torque setting (`≤ 0.05 N·m`) and hand-snug the final half-turn.
6. **Attach GPIO dust cover**:
   - Drop `gpio_cover` into the `+Y` L-notch and secure with 2× `M2 × 6 mm` screws (remove anytime for UART/I2C/GPIO debugging).

---

## 4. What Changed in v3.1 & OpenCASCADE Verification

| Fix / Feature | v3.0 Issue | v3.1 Engineering Fix | OpenCASCADE Verification |
| :--- | :--- | :--- | :--- |
| **CM3 Official Offset** | Symmetrical `±6.25 mm` holes shifted lens `6.15 mm` off center | Matched official Raspberry Pi CM3 Standard drawing (`Z_lens = 48.15`, `Z_holes = 48.05 / 60.55`, PCB `38.69..62.55`, hood `16.2 × 16.2` clears `Ø4.2` counterbores by `0.30 mm`) | `0.0 mm³` interference; `+X` insertion unobstructed |
| **Tripod `1/4"-20` Nut Slot** | `3.0 mm` throat blocked `4.76 mm` nut insertion | Raised tripod boss to `6.5 mm` (`1.5 mm` lip + `5.0 mm` full-open `+X` slot `Z = -5.0..0.0`), removed internal `roof_block` (solid `3.0 mm` floor shields cells with `5.50 mm` clearance) | `+X` 24-step sweep: `0.0 mm³` overlap; `5.50 mm` cell clearance |
| **Rear Corner Posts** | Tight clearance to Pi 4B USB2 metal shroud | Shifted rear posts to `(50.1, ±31.1)`, `R = 4.6 mm` | Exact clearance `top_shell ↔ rpi4b_usb2 = 1.15 mm` |
| **Shell Alignment Lugs** | No split-line shear registration | Added 3-point triangle lugs (`1.1 × 6.0 × 1.5 mm`) with `0.25 mm` mating pockets | `+Z` 16-step `top_shell` sweep: `0.0 mm³` overlap |
| **Right `-Y` Window** | Fragile `2.5 mm` cantilever strip + tight Pi USB-C left edge | Merged continuous `49.7 mm` window (`OFF/ON + 5V OUT + 5V IN`) + widened Pi cutout left edge to `X = -35.5` | `min_wall = 1.10 mm` (`bottom_chassis`), `0` slivers |
| **GPIO M2 Nut Pockets** | Open-bottom pockets risked metal nut falling onto live Pi 4B | Added `1.2 mm` solid bottom floor (`Z = 58.3..59.5`) + `30°`-aligned `-Y` side-slide hex pockets | `0.0 mm³` overlap across `0..-15 mm` `-Y` slide |

### Verification Summary (`gemcad_check_step` + `trimesh`, OpenCASCADE 7.9.3)

- **B-Rep validity**: `36 / 36` valid closed solids (`0` open shells, `0` invalid solids).
- **Interference & connectivity**: `0 / 630` colliding pairs (`max_interference = 0.0 mm³`), `1` single mechanically connected component.
- **DFM (`process="mjf"`, `min_wall ≥ 0.8 mm`)**: **PASS** (`bottom_chassis` min `1.10 mm`, `top_shell` min `1.20 mm`, `gpio_cover` min `2.00 mm`, `0` sharp slivers / knife edges).
- **Printable STLs**: All 3 printable STLs verified `is_watertight = True` & `is_volume = True`.

---

## 5. Regenerating STL / STEP Files

Requires Python 3.10+ with `build123d` (and `cadquery-ocp`):

```bash
cd enclosure_v3_final
python3 omnibot_enclosure_v3_final.py
```

Running the script regenerates the 3 printable STL files in the same directory using relative paths (`Path(__file__).resolve().parent`). To also export the color-coded `.step` assembly and orthogonal/section renders, execute via GemCAD MCP (`cadquery_or_build123d_execute`) or call `export_step(result, "omnibot_v3_assembly.step")`.
