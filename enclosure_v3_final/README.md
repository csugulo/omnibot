# OmniBot-Pi Enclosure v3.4 (`enclosure_v3_final`)

Parametric 3-piece **passive-cooling** 3D-printable enclosure for **OmniBot-Pi** (Raspberry Pi 4B + Waveshare UPS HAT (D) 2× 21700 + **180° Inverted** Official Camera Module 3 Standard + stock `150 mm` stiff PET CSI ribbon + real-measured `5.60 mm` `1/4"-20` tripod nut), **DFMA co-optimized across CAD + Human Assembly + IKEA 3D Manual** in [Build123d](https://github.com/gumyr/build123d) / OpenCASCADE (`PA12 Nylon MJF` strongly recommended).

> Full system architecture and design rationale: [OmniBot-Pi Technical Design Doc (Feishu Wiki)](https://my.feishu.cn/wiki/RBqVw1BNGirLrmkZ3RTcCQoJnkd)

| Assembly 4-View (`omnibot_v3_assembly_views.png`) | XZ Cross-Section (`omnibot_v3_assembly_section_views.png`) |
| :---: | :---: |
| ![Enclosure v3.4 4-View](omnibot_v3_assembly_views.png) | ![Enclosure v3.4 XZ Section](omnibot_v3_assembly_section_views.png) |

---

## 1. Files to Upload for 3D Printing & Companion Guides

Two production-verified print packages are provided (identical 1:1 verified mating dimensions across both):
- **Primary Industrial Nylon (`PA12 MJF` / `SLS 3201PA-F`)**: upload **ONLY the 3 STL files** in this root directory (unit: `mm`). Do **not** upload `omnibot_v3_assembly.step`.
- **Budget Bambu FDM (`PETG`, ~¥30–¥45 shipped)**: send **ONLY the 3 pre-oriented (`Z=0`) STL files** in [`fdm_petg/`](fdm_petg/) — see §1.2 below.

| File | Upload to Print? | Dimensions (mm) | Volume (cm³) | Triangles | Watertight | Purpose |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| [`omnibot_v3_bottom_chassis.stl`](omnibot_v3_bottom_chassis.stl) | **YES** | `121.2 × 72.0 × 48.6` | `64.94` | `29,920` | Yes | Lower housing (`Z = -7.6..41.0`), **180° inverted CM3 front mount + dual L-cradles**, UPS/21700 bay (`Ø5.6` counterbores), `6.00 × 11.65 mm` tripod slot + **PA12 cantilever snap-tongue** (zero tape!), 3× `2.5 mm` chamfered alignment lugs |
| [`omnibot_v3_top_shell.stl`](omnibot_v3_top_shell.stl) | **YES** | `118.0 × 72.0 × 45.5` | `58.90` | `17,822` | Yes | **100% bare zero-wire / zero-nut upper dome** (`Z = 38.5..84.0`), 11 top vents + **4 anti-snag ceiling rails**, **4 PA12 direct-tap corner posts** (`Ø2.20 × 12 mm` + funnel cone + depowder cross-vent), merged `53.95 mm` rear U-window, direct-tap GPIO bosses (`Ø1.78 mm`) |
| [`omnibot_v3_gpio_cover.stl`](omnibot_v3_gpio_cover.stl) | **YES** | `67.2 × 15.75 × 39.25` | `8.17` | `1,068` | Yes | Removable L-shaped 40-pin GPIO dust cover (zero nuts — direct-tap `2× M2×6`) |
| [`omnibot_v3_4_assembly_manual.pdf`](omnibot_v3_4_assembly_manual.pdf) | **Read First** | A4 (4 pages) | — | — | — | **True IKEA-style 3D OpenCASCADE HLR exploded technical line-art assembly manual** (6 streamlined steps) |
| [`omnibot_v3_4_1to1_check_A4.pdf`](omnibot_v3_4_1to1_check_A4.pdf) | **Print 100%** | A4 (1 page) | — | — | — | **1:1 physical verification sheet** (inverted CM3 + L-cradles, tripod PA12 snap-tongue, GPIO 40-pin, full `118 × 84 mm` cutaway) |
| [`omnibot_v3_assembly.step`](omnibot_v3_assembly.step) | No (CAD) | `121.2 × 72.0 × 91.6` | `220.57` | 41 B-Rep solids | Valid | Color-coded full assembly STEP (incl. Pi 4B, UPS, 2×21700, inverted CM3 & rolled 150 mm stiff PET ribbon) |
| [`omnibot_enclosure_v3_final.py`](omnibot_enclosure_v3_final.py) | No (Source) | — | — | — | — | Parametric Build123d source generating all STL/STEP outputs |

### 1.2 Budget Bambu FDM PETG Edition (`fdm_petg/` — Pre-Oriented `Z = 0`)

All 3 STLs in [`fdm_petg/`](fdm_petg/) are exported from [`omnibot_enclosure_v3_4_fdm_petg.py`](fdm_petg/omnibot_enclosure_v3_4_fdm_petg.py) in their optimal Bambu PEI build-plate orientation (do **not** rotate in Bambu Studio):

| File | Pre-Oriented Bed Pose | Volume (cm³) | FDM DFM Overhang | Key FDM PETG Adaptation vs. PA12 MJF |
| :--- | :--- | :---: | :---: | :--- |
| [`fdm_petg/omnibot_v3_bottom_chassis_fdm_petg.stl`](fdm_petg/omnibot_v3_bottom_chassis_fdm_petg.stl) | Upright (`Z=0` tripod boss flat on bed) | `65.04` | Outer floor only (**0 supports inside nut chute**) | Solid `1.60 mm` tripod floor (removes MJF snap-tongue cuts so `On Build Plate Only` puts 0 support inside `11.65×6.00` chute) + 45° support-free ramps under CM3 hood & L-cradles |
| [`fdm_petg/omnibot_v3_top_shell_fdm_petg.stl`](fdm_petg/omnibot_v3_top_shell_fdm_petg.stl) | Inverted (`Z=0` dead-flat roof on bed) | `60.07` | **`1.3%` · PASS (no supports)** | Flat roof (`0.5 mm` recess removed for dead-flat PEI finish), `Ø2.30` M2.5 & `Ø1.86` M2 PETG pilot holes (no cross-vents), `0.35 mm` lug/GPIO gaps |
| [`fdm_petg/omnibot_v3_gpio_cover_fdm_petg.stl`](fdm_petg/omnibot_v3_gpio_cover_fdm_petg.stl) | Inverted (`Z=0` top+ears on bed) | `8.10` | **`0.0%` · PASS (no supports)** | `0.35 mm` FDM clearance; `Ø2.4 mm` M2 through-holes |

- **Recommended Bambu Slicer Settings (P1S / A1 / H2D)**: Black PETG (`0.4 mm` nozzle), `0.16` or `0.20 mm` layer height, **`4 wall loops`**, **`25% Gyroid`** infill, **`On Build Plate Only` support on `bottom_chassis` only** (`top_shell` & `gpio_cover` zero supports; add `5 mm` outer brim on open-frame A1 in cold rooms).

### Recommended Printing Process & Material

| Process / Material | Heat Deflection (HDT) | Supports Needed | Recommendation |
| :--- | :---: | :---: | :--- |
| **FDM `PETG` (`fdm_petg/` on Bambu P1S / A1 / H2D)** | `~75–80 °C` | Outer bottom pad only (`top_shell`/`gpio` **0 supports**) | **Best Value (~¥30 shipped)** — strong, ductile, zero warping under Pi 4B passive heat; use the 3 pre-oriented STLs in `fdm_petg/` |
| **SLS `3201PA-F` / MJF `PA12` Nylon (root STLs)** | `147–175 °C` | **None** | **Best Industrial Finish** — includes zero-tape PA12 tripod snap-tongue & isotropic powder strength; `3201PA-F` (dark gray) is ~28% cheaper than HP MJF `PA12` |
| Standard SLA Resin (`9000HE` / `9600`) | `~59–60 °C` | Yes | **Not recommended** for v3.4 (brittle for direct-tap threads & thin snap-tongue; tight thermal margin) |
| FDM `PLA` | `~52–55 °C` | — | **Avoid** (creeps under sustained screw/tripod tension & softens near passive-cooled electronics) |

---

## 2. Compatible Electronics, Fasteners & Tools (Streamlined — Zero M2.5 Nuts!)

| Item | Spec | Qty | Installation Point / Notes |
| :--- | :--- | :---: | :--- |
| SBC + UPS | Raspberry Pi 4B + Waveshare **UPS HAT (D)** (2× `21700`, low heatsinks `≤ 6 mm`) | 1 set | **Remove 2.0 mm bottom acrylic plate**; set `OMNIBOT_CAMERA_ROTATION=180` (zero-CPU hardware `hflip+vflip`) |
| Camera & Ribbon | Official **Camera Module 3 Standard** + stock `150 mm` stiff PET CSI ribbon | 1 set | Keep ribbon **pre-plugged** into CM3; mounted **180° inverted (ribbon UP `+Z`)** in built-in L-cradles |
| Bottom UPS screws (`F1`) | `M2.5 × 8 mm` pan/socket head (**no nuts**) | 4 | Through `Ø5.6 mm` bottom inner shallow counterbores into UPS lower brass standoffs |
| Shell clamping (`F2`) | **`M2.5 × 20 mm`** (`head Ø ≤ 4.8 mm`, **no nuts!**) | 4 | Direct-tap into `top_shell` `Ø2.20 × 12 mm` PA12 posts (`8.0 mm` = ~17 threads; `M2.5×18` also ideal, `M2.5×16` works as fallback) |
| Camera mounting (`F3`) | **`M2 × 8 mm`** (`head Ø ≤ 4.0 mm`) + `M2` hex nut (`AF 4.0`, `T 1.6`) | 4 sets | Pre-insert top 2 as hanging studs, finger-start top 2 nuts, tweezers for bottom 2 nuts |
| GPIO cover (`F4`) | `M2 × 6 mm` (`head Ø ≤ 4.0 mm`, **no nuts!**) | 2 | Direct-tap vertically into PA12 `Ø1.78 mm` through-holes on `top_shell` |
| Tripod captive nut (`F5`) | `1/4"-20` stainless hex nut (**`5.60 mm` thick × `11.05 mm` AF**) | 1 | One-thumb push from `+X` until **"CLICK"** past PA12 snap-tongue (`>4 kgf` retention, zero tape!) |
| Required Tools (`T1`) | **Slim `Ø4.0 × ≥ 45 mm` Phillips bit** (MiJia C4 45 mm) + **pointed tweezers** | 1 each | Long slim bit reaches `26.5 mm` corner counterbores; tweezers assist lower CM3 M2 nuts & `microSD` removal |

---

## 3. Streamlined 6-Step Assembly Overview (3D Diagrams in `omnibot_v3_4_assembly_manual.pdf`)

1. **Mount 180° inverted CM3 in built-in L-cradles** (ribbon pre-plugged UP `+Z`): Pre-insert top `2× M2×8` as studs, rest CM3 in L-cradles, finger-start top `2× M2` nuts, then tweezers for bottom `2× M2` nuts.
2. **Install Pi 4B + UPS HAT (D)**: Confirm `UPS=OFF`, `microSD` seated, acrylic bottom plate removed; drop stack straight into `bottom_chassis`, **tilt `90°` onto the flat `+Y` wall** (brace fingers on RJ45/USB metal cages), drive `4× M2.5×8` diagonal-first.
3. **Plug stock `150 mm` stiff PET ribbon into natural `∩` arch (ZERO creases)**: Blue backing faces Ethernet/USB (`+X`); optionally flip `ON` to bench-test live camera, then **flip back `OFF` before closing**.
4. **Drop bare `top_shell` straight down & direct-tap `4× M2.5×20`**: Peek through the **open `55 mm` GPIO window** to verify ribbon tracks under the 4 ceiling rails; flip onto the **dead-flat `top_shell` roof**, press gently, drive `4× M2.5×20` diagonal-first (low torque, hand-snug last half-turn; on future reassembly, reverse half-turn until you feel the click into existing threads).
5. **Attach `gpio_cover` (`2× M2×6`, zero nuts)**: Drive straight down into `Ø1.78 mm` PA12 through-holes.
6. **Click-in `1/4"-20` tripod nut, mount MT-08 & verify**: One-thumb push nut until **CLICK**; thread MT-08 (~3.1 turns); plug `UPS 5V IN` Type-C (lower-right) + rear `CH340/CH9329` USB-A; confirm `OMNIBOT_CAMERA_ROTATION=180` on `http://raspi.local:8765/debug`.

---

## 4. Verification Summary (`OpenCASCADE 7.9.3` + `trimesh` + Joint DFMA Flagship Red-Team)

- **B-Rep validity & full assembly**: `41 / 41` valid closed solids (`0` open shells), `0 / 820` colliding pairs (`0.0 mm³`), `1` mechanically connected component, `spatial_audit_passed = True`.
- **High-density 400-ray Printable MJF DFM**: **`passed = True`, `0` findings, `0` knife edges** (`bottom_chassis` `p01 = 1.40 mm`, `min_wedge = 67.22°`; `top_shell` `min = 1.45 mm`, `p01 = 2.00 mm`, rear post wall **`3.02 mm`**, `0` acute edges; `gpio_cover` `min = 2.00 mm`).
- **Dynamic sweeps**: `5 / 5` rigid linear sweeps (`top_shell +z`, `gpio_cover +z`, `rpi4b/ups/21700 +z`) + 2-stage CM3 sweep (`+x 10 mm → +z 40 mm`) all **`0.0000 mm³`**; seated `tripod_nut` **`0.0000 mm³`** (`+0.82 mm` behind snap-tongue; `~4.8 N` click-in, `>40 N` retention, `1.76%` PA12 elastic strain).
- **Printable STLs**: All 3 STLs independently verified `is_watertight = True` & `is_volume = True`.

---

## 5. Regenerating STL / STEP Files

```bash
cd enclosure_v3_final
python3 omnibot_enclosure_v3_final.py
```
