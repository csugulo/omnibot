"""OmniBot-Pi v3.4 FDM PETG 专用版可打印外壳 (适配拓竹 Bambu 0.4mm 喷嘴 PETG 代打)

与 v3.4 PA12 MJF 版保持 100.00% 相同的 1:1 实拍核验配合尺寸 (倒装 CM3、1/4"-20 三脚架槽、Pi/UPS 开口、GPIO 55mm 窗、
150mm 硬排线自然大拱与 4 条防勾滑轨), 仅做 4 项面向拓竹 FDM PETG 的可打印性外科优化:
  1. [底部三脚架 11.65×6.00mm 滑槽零内部支撑]: 去掉 MJF 底部 1.4mm 悬臂切缝, 保留 100% 完整 1.60mm 实底贴打印板;
     配合切片「仅接触打印板支撑 (On Build Plate Only)」, 6.0mm 螺母滑槽内 0 支撑残留, 11.65mm 顶面 PETG 轻松直桥接!
  2. [45° 免支撑倒角]: CM3 外凸遮光罩底部 (Z=16.3..19.5) + 内壁双 L 型摇篮底面 (Z=8.1..10.6) 增设 45° 斜撑, 彻底免悬空支撑!
  3. [FDM 0.4mm 喷嘴圆孔收缩补偿]: 上盖 4 角 M2.5 直攻底孔 Ø2.20→Ø2.30mm (取消无用的 MJF 排粉横孔增强角柱强度),
     GPIO M2 直攻通孔 Ø1.78→Ø1.86mm, 拧入 M2.5×20 / M2×6 丝滑咬合不劈层!
  4. [FDM 接缝/象脚公差放宽]: 3 点合盖定位榫间隙 & GPIO 防尘盖四周间隙 0.25→0.35mm, 到手免打磨直装!

导出文件 (位于本目录, 全部 3 个直接发给淘宝拓竹 PETG 代打店, 单位 mm):
  - omnibot_v3_bottom_chassis_fdm_petg.stl
  - omnibot_v3_top_shell_fdm_petg.stl
  - omnibot_v3_gpio_cover_fdm_petg.stl
"""

import math
from pathlib import Path
from build123d import (
    Align,
    Axis,
    Box,
    BuildPart,
    BuildSketch,
    Color,
    Compound,
    Cone,
    Cylinder,
    Location,
    Locations,
    Plane,
    Polygon,
    Rectangle,
    RectangleRounded,
    RegularPolygon,
    Rot,
    SlotOverall,
    Vector,
    export_stl,
    extrude,
    fillet,
    loft,
)

# =============================================================================
# 1. 外壳总体参数 (100% 冻结自 v3.4 1:1 实拍核验尺寸)
# =============================================================================
WALL = 2.8
FLOOR_T = 3.0
TOP_T = 2.8
CORNER_R = 4.5

SHELL_X_MIN = -63.0
SHELL_X_MAX = 55.0
OUTER_X = SHELL_X_MAX - SHELL_X_MIN                  # 118.0 mm
SHELL_CX = (SHELL_X_MIN + SHELL_X_MAX) / 2.0         # -4.0 mm

OUTER_Y = 72.0
OUTER_Z = 84.0
Z_SPLIT = 38.5

HALF_Y = OUTER_Y / 2.0
INNER_X = OUTER_X - 2.0 * WALL
INNER_Y = OUTER_Y - 2.0 * WALL
INNER_X_MIN = SHELL_X_MIN + WALL                     # -60.2 mm
INNER_X_MAX = SHELL_X_MAX - WALL                     # +52.2 mm
INNER_TOP_Z = OUTER_Z - TOP_T                        # 81.2 mm
RAIL_H = 2.0
RAIL_W = 2.0
RAIL_YS = (-20.0, -10.0, 0.0, 7.0)

# =============================================================================
# 2. 冻结的实物已验证硬件尺寸 (M1–M8 + 5 张 1:1 A4 实拍核验)
# =============================================================================
PI_L = 85.0
PI_W = 56.0
PI_PCB_T = 1.5
PI_HOLE_DX = 58.0
PI_HOLE_DY = 49.0
PI_HOLE_OX = 3.5
PI_CENTER_X = 3.0
PI_X0 = PI_CENTER_X - PI_L / 2.0                     # -39.5
PI_HOLE_X0 = PI_X0 + PI_HOLE_OX                      # -36.0
PI_HOLE_X1 = PI_HOLE_X0 + PI_HOLE_DX                 # +22.0
PI_HOLE_YS = (-PI_HOLE_DY / 2.0, PI_HOLE_DY / 2.0)

UPS_STANDOFF_BOT_Z = FLOOR_T                         # 3.0
UPS_BAT_BOT_Z = UPS_STANDOFF_BOT_Z + 5.5             # 8.5
UPS_PCB_BOT_Z = UPS_STANDOFF_BOT_Z + 26.5            # 29.5
UPS_PCB_TOP_Z = UPS_STANDOFF_BOT_Z + 28.0            # 31.0
PI_BOT_Z = UPS_STANDOFF_BOT_Z + 35.5                 # 38.5 (= Z_SPLIT)
PI_TOP_Z = UPS_STANDOFF_BOT_Z + 37.0                 # 40.0

UPS_SW_X0, UPS_SW_X1 = PI_X0 + 8.0, PI_X0 + 22.0
UPS_USBA_X0, UPS_USBA_X1 = PI_X0 + 26.0, PI_X0 + 40.0
UPS_USBC_X0, UPS_USBC_X1 = PI_X0 + 45.0, PI_X0 + 54.0
UPS_BOOT_XC = PI_X0 + 73.5

# [M7] 三脚架凸台 (100% 完整 1.60mm 实体底面, FDM "仅接触打印板支撑" 时 6.0mm 滑槽内 0 支撑!)
TRIPOD_BOSS_X = 0.0
TRIPOD_BOSS_Y = 0.0
TRIPOD_BOSS_D = 32.0
TRIPOD_BOSS_ROOT_D = 37.0
TRIPOD_LIP_T = 1.60
TRIPOD_NUT_ACTUAL_AF = 11.05
TRIPOD_NUT_ACTUAL_T = 5.60
TRIPOD_NUT_AF = 11.65
TRIPOD_NUT_T = 6.00
TRIPOD_BOSS_H = TRIPOD_LIP_T + TRIPOD_NUT_T          # 7.60 mm
TRIPOD_NUT_Z0 = -TRIPOD_NUT_T                        # -6.00 mm
TRIPOD_THREAD_D = 6.8

# [M8] 官方 Camera Module 3 标准版 180° 倒装 (1:1 实拍严丝合缝)
CM3_W = 25.0
CM3_H = 23.862
CM3_PCB_T = 1.12
CM3_HOLE_DY = 21.0
CM3_HOLE_DZ = 12.5
CM3_LENS_SZ = 11.8
CM3_LENS_WIN = 13.0
CM3_HOOD_OUTER = 15.8
CM3_HOOD_DEPTH = 3.2
CM3_BOSS_H = 1.5
CM3_PCB_BOT_Z = 13.00
CM3_PCB_TOP_Z = CM3_PCB_BOT_Z + CM3_H                # 36.862
CM3_LENS_CENTER_Z = CM3_PCB_BOT_Z + 14.40            # 27.40
CM3_PCB_CENTER_Z = (CM3_PCB_BOT_Z + CM3_PCB_TOP_Z) / 2.0
CM3_HOLE_Z_BOT = CM3_PCB_BOT_Z + 2.00                # 15.00
CM3_HOLE_Z_TOP = CM3_PCB_BOT_Z + 14.50               # 27.50
CM3_HOLE_ZS = (CM3_HOLE_Z_BOT, CM3_HOLE_Z_TOP)
CM3_PCB_FRONT_X = INNER_X_MIN + CM3_BOSS_H           # -58.70
CM3_PCB_BACK_X = CM3_PCB_FRONT_X + CM3_PCB_T         # -57.58

# 4 角合盖立柱 (FDM PETG 0.4mm 喷嘴圆孔收缩补偿: Ø2.30mm 直攻孔 -> 实孔 ~Ø2.10-2.15mm 顺滑直攻 M2.5×20)
CORNER_POST_XY = [(-57.8, -30.8), (50.1, -31.1), (-57.8, 30.8), (50.1, 31.1)]
CORNER_POST_R = 4.6
M25_CLEAR_D = 2.9                # FDM 略放宽 +0.1mm 过孔防刮丝
M25_CBORE_D = 5.7                # FDM 略放宽 +0.1mm 沉头孔确保 Ø5.0 十字盘头轻松落底
M25_PILOT_D = 2.30               # FDM 0.4mm PETG 直攻 M2.5 黄金底孔
M25_PILOT_DEPTH = 12.0           # Z in [38.5, 50.5], 无 MJF 排粉横孔, 角柱全环实心更抗裂

# 3 点三角形合盖定位凸耳 (FDM 公差放宽至 0.35mm 免打磨)
ALIGN_LUG_SPECS = [(-46.5, 1), (36.5, 1), (-46.5, -1)]
ALIGN_LUG_LEN = 6.0
ALIGN_LUG_T = 1.1
ALIGN_LUG_H = 2.5
ALIGN_LUG_GAP = 0.35

# GPIO 可拆 L 型防尘盖板 (FDM 公差放宽至 0.35mm + Ø1.86mm PETG 直攻 M2×6 通孔)
GPIO_CUT_X0 = -34.5
GPIO_CUT_X1 = 20.5
GPIO_CUT_Y0 = 20.0
GPIO_SIDE_Z0 = 44.5
GPIO_GAP = 0.35
GPIO_EAR_Z0 = OUTER_Z - 2.0      # 82.0
GPIO_EAR_XS = (-37.5, 23.5)
GPIO_EAR_Y = 26.5
GPIO_BOSS_H = 7.0
GPIO_PILOT_D = 1.86              # FDM 0.4mm PETG 直攻 M2 黄金底孔


def _rounded_box(sx: float, sy: float, sz: float, r: float, z0: float, cx: float = 0.0):
    with BuildPart() as p:
        with Locations((cx, 0.0, z0)):
            Box(sx, sy, sz, align=(Align.CENTER, Align.CENTER, Align.MIN))
        fillet(p.edges().filter_by(Axis.Z), radius=r)
    return p.part


def _hex_prism(af: float, h: float, z0: float, x0: float = 0.0, y0: float = 0.0, rot_deg: float = 0.0):
    r_circ = af / math.sqrt(3.0)
    with BuildPart() as hp:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((x0, y0)):
                RegularPolygon(radius=r_circ, side_count=6, rotation=rot_deg)
        extrude(amount=h)
    return hp.part


def _stadium_slot_z(overall_y: float, width_x: float, depth: float, cx: float, cy: float, z0: float):
    with BuildPart() as sp:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((cx, cy)):
                SlotOverall(width=overall_y, height=width_x, rotation=90)
        extrude(amount=depth)
    return sp.part


def _stadium_slot_y(overall_len: float, slot_w: float, depth: float, cx: float, y0: float, cz: float, vertical: bool = True):
    rot = 90 if vertical else 0
    with BuildPart() as sp:
        with BuildSketch(Plane.XZ.offset(-y0)):
            with Locations((cx, cz)):
                SlotOverall(width=overall_len, height=slot_w, rotation=rot)
        extrude(amount=-depth)
    return sp.part


def _rounded_rect_z(sx: float, sy: float, r: float, depth: float, cx: float, cy: float, z0: float):
    with BuildPart() as rp:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((cx, cy)):
                RectangleRounded(width=sx, height=sy, radius=r)
        extrude(amount=depth)
    return rp.part


def _make_bottom_chassis():
    outer_env = _rounded_box(OUTER_X, OUTER_Y, Z_SPLIT, CORNER_R, 0.0, cx=SHELL_CX)
    cavity = _rounded_box(INNER_X, INNER_Y, Z_SPLIT - FLOOR_T + 0.5, max(1.5, CORNER_R - WALL), FLOOR_T, cx=SHELL_CX)

    boss_cyl = Cylinder(
        radius=TRIPOD_BOSS_D / 2.0, height=TRIPOD_BOSS_H, align=(Align.CENTER, Align.CENTER, Align.MAX)
    ).moved(Location((TRIPOD_BOSS_X, TRIPOD_BOSS_Y, 0.0)))
    boss_gusset = Cone(
        bottom_radius=TRIPOD_BOSS_D / 2.0,
        top_radius=TRIPOD_BOSS_ROOT_D / 2.0,
        height=2.5,
        align=(Align.CENTER, Align.CENTER, Align.MAX),
    ).moved(Location((TRIPOD_BOSS_X, TRIPOD_BOSS_Y, 0.0)))
    boss = boss_cyl + boss_gusset

    posts = []
    for px, py in CORNER_POST_XY:
        c = Cylinder(radius=CORNER_POST_R, height=Z_SPLIT, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((px, py, 0.0))
        )
        posts.append(c & outer_env)

    lugs = []
    for lx, y_sign in ALIGN_LUG_SPECS:
        ly = y_sign * (INNER_Y / 2.0 + ALIGN_LUG_T / 2.0)
        hl = ALIGN_LUG_LEN / 2.0
        with BuildPart() as lp:
            with BuildSketch(Plane.XZ.offset(-ly)):
                Polygon(
                    [
                        (lx - hl, Z_SPLIT - 0.1),
                        (lx + hl, Z_SPLIT - 0.1),
                        (lx + hl, Z_SPLIT + ALIGN_LUG_H - 0.6),
                        (lx + hl - 0.6, Z_SPLIT + ALIGN_LUG_H),
                        (lx - hl + 0.6, Z_SPLIT + ALIGN_LUG_H),
                        (lx - hl, Z_SPLIT + ALIGN_LUG_H - 0.6),
                    ],
                    align=None,
                )
            extrude(amount=ALIGN_LUG_T / 2.0, both=True)
        lugs.append(lp.part)

    # 前端 (-X) CM3 倒装遮光罩方框 + 底部 45° FDM 免支撑斜撑 (Z=16.30..19.50, 宽度 15.8mm 避开下两孔 Ø4.4 沉头)
    hood = Box(CM3_HOOD_DEPTH + 0.2, CM3_HOOD_OUTER, CM3_HOOD_OUTER, align=(Align.MAX, Align.CENTER, Align.CENTER)).moved(
        Location((SHELL_X_MIN + 0.2, 0.0, CM3_LENS_CENTER_Z))
    )
    hood_bot_z = CM3_LENS_CENTER_Z - CM3_HOOD_OUTER / 2.0  # 19.50
    with BuildPart() as hood_ramp:
        with BuildSketch(Plane.XZ):
            Polygon(
                [
                    (SHELL_X_MIN + 0.2, hood_bot_z + 0.1),
                    (SHELL_X_MIN - CM3_HOOD_DEPTH, hood_bot_z + 0.1),
                    (SHELL_X_MIN - CM3_HOOD_DEPTH, hood_bot_z),
                    (SHELL_X_MIN + 0.2, hood_bot_z - CM3_HOOD_DEPTH),
                ],
                align=None,
            )
        extrude(amount=CM3_HOOD_OUTER / 2.0, both=True)

    # 前端 (-X) 内壁 4 个 1.5mm CM3 垫高圆台
    cm3_bosses = []
    for oy in (-CM3_HOLE_DY / 2.0, CM3_HOLE_DY / 2.0):
        for hz in CM3_HOLE_ZS:
            cm3_bosses.append(
                Cylinder(radius=2.1, height=CM3_BOSS_H, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((INNER_X_MIN, oy, hz)) * Rot(0, 90, 0)
                )
            )

    # 前端 (-X) 内壁双 L 型 CM3 自托定位摇篮 + 底部 45° FDM 免支撑斜撑 (Z=8.10..10.60)
    cm3_cradles = []
    for sy in (-1.0, 1.0):
        cm3_cradles.append(
            Box(2.70, 6.80, 2.00, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
                Location((INNER_X_MIN - 0.20, sy * 11.20, 10.60))
            )
        )
        with BuildPart() as cr_ramp:
            with BuildSketch(Plane.XZ.offset(-sy * 11.20)):
                Polygon(
                    [
                        (INNER_X_MIN - 0.20, 10.65),
                        (INNER_X_MIN + 2.50, 10.65),
                        (INNER_X_MIN + 2.50, 10.60),
                        (INNER_X_MIN - 0.20, 10.60 - 2.50),
                    ],
                    align=None,
                )
            extrude(amount=6.80 / 2.0, both=True)
        cm3_cradles.append(cr_ramp.part)
        cm3_cradles.append(
            Box(2.70, 1.80, 12.40, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
                Location((INNER_X_MIN - 0.20, sy * 13.70, 12.60))
            )
        )

    body = (outer_env - cavity) + boss + hood + hood_ramp.part
    for p in posts:
        body = body + p
    for lug in lugs:
        body = body + lug
    for cb in cm3_bosses:
        body = body + cb
    for cr in cm3_cradles:
        body = body + cr

    cutters = []

    # 前端 (-X) 倒装 CM3 镜头方窗 + 下置窄让位槽 + 4 螺丝沉头孔
    cutters.append(
        Box(WALL * 4.5, CM3_LENS_WIN, CM3_LENS_WIN, align=(Align.CENTER, Align.CENTER, Align.CENTER)).moved(
            Location((SHELL_X_MIN - 1.0, 0.0, CM3_LENS_CENTER_Z))
        )
    )
    cutters.append(
        Box(0.9, 14.0, 20.9, align=(Align.MAX, Align.CENTER, Align.MIN)).moved(
            Location((INNER_X_MIN + 0.1, 0.0, 12.5))
        )
    )
    for oy in (-CM3_HOLE_DY / 2.0, CM3_HOLE_DY / 2.0):
        for hz in CM3_HOLE_ZS:
            cutters.append(
                Cylinder(radius=1.20, height=WALL * 4.0, align=(Align.CENTER, Align.CENTER, Align.CENTER)).moved(
                    Location((SHELL_X_MIN + WALL / 2.0, oy, hz)) * Rot(0, 90, 0)
                )
            )
            cutters.append(
                Cylinder(radius=2.25, height=1.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((SHELL_X_MIN - 0.1, oy, hz)) * Rot(0, 90, 0)
                )
            )
            cutters.append(
                Cone(bottom_radius=1.60, top_radius=1.20, height=0.45, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((SHELL_X_MIN + 1.35, oy, hz)) * Rot(0, 90, 0)
                )
            )

    # 1/4"-20 螺杆通孔 + 6.00×11.65mm 纯顺滑水平直通六角螺母槽 (底面 1.60mm 100% 完整贴床 -> FDM 零内部支撑!)
    cutters.append(
        Cylinder(radius=TRIPOD_THREAD_D / 2.0, height=TRIPOD_LIP_T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((TRIPOD_BOSS_X, TRIPOD_BOSS_Y, -TRIPOD_BOSS_H - 0.1))
        )
    )
    cutters.append(_hex_prism(TRIPOD_NUT_AF, TRIPOD_NUT_T, TRIPOD_NUT_Z0, x0=TRIPOD_BOSS_X, y0=TRIPOD_BOSS_Y))
    cutters.append(
        Box(22.0, TRIPOD_NUT_AF, TRIPOD_NUT_T, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
            Location((TRIPOD_BOSS_X, TRIPOD_BOSS_Y, TRIPOD_NUT_Z0))
        )
    )

    # 4 个 UPS 底部 M2.5×8 固定孔
    for hx in (PI_HOLE_X0, PI_HOLE_X1):
        for hy in PI_HOLE_YS:
            cutters.append(
                Cylinder(radius=M25_CLEAR_D / 2.0, height=FLOOR_T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((hx, hy, -0.1))
                )
            )
            cutters.append(
                Cylinder(radius=M25_CBORE_D / 2.0, height=1.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((hx, hy, -0.1))
                )
            )
            cutters.append(
                Cone(bottom_radius=1.80, top_radius=M25_CLEAR_D / 2.0, height=0.35, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((hx, hy, 1.35))
                )
            )

    # 4 角合盖 M2.5×20 深沉头孔 (Z: -0.1..26.5) + 通孔
    for px, py in CORNER_POST_XY:
        cutters.append(
            Cylinder(radius=M25_CBORE_D / 2.0, height=26.6, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((px, py, -0.1))
            )
        )
        cutters.append(
            Cylinder(radius=M25_CLEAR_D / 2.0, height=13.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((px, py, 26.0))
            )
        )

    # 右侧面 (-Y) 合并连续 U 型敞口 + BOOT 窗
    cutters.append(
        Box(52.7, WALL * 3.0, Z_SPLIT - 28.2 + 0.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((-9.15, -HALF_Y, 28.2))
        )
    )
    cutters.append(
        Box(8.0, WALL * 3.0, Z_SPLIT - 30.2 + 0.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((34.0, -HALF_Y, 30.2))
        )
    )

    # 左侧 (+Y) 9 条 + 右侧 (-Y) 8 条竖向跑道进风槽
    for i in range(9):
        sx = -29.6 + i * 7.4
        cutters.append(_stadium_slot_y(18.0, 3.2, WALL * 3.0, sx, HALF_Y - WALL * 1.5, 18.0, vertical=True))
    for i in range(8):
        sx = -25.9 + i * 7.4
        cutters.append(_stadium_slot_y(13.0, 3.2, WALL * 3.0, sx, -HALF_Y - WALL * 1.5, 15.0, vertical=True))

    for c in cutters:
        body = body - c

    body.label = "bottom_chassis_fdm_petg"
    body.color = Color("#4A5568")
    return body


def _make_top_shell():
    top_h = OUTER_Z - Z_SPLIT
    outer_env = _rounded_box(OUTER_X, OUTER_Y, top_h, CORNER_R, Z_SPLIT, cx=SHELL_CX)
    cavity = _rounded_box(INNER_X, INNER_Y, top_h - TOP_T + 0.5, max(1.5, CORNER_R - WALL), Z_SPLIT - 0.5, cx=SHELL_CX)

    posts = []
    for px, py in CORNER_POST_XY:
        c = Cylinder(radius=CORNER_POST_R, height=top_h - TOP_T, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((px, py, Z_SPLIT))
        )
        posts.append(c & outer_env)

    gpio_bosses = [
        Box(8.0, 13.0, GPIO_BOSS_H, align=(Align.MAX, Align.MIN, Align.MIN)).moved(
            Location((GPIO_CUT_X0, 21.0, GPIO_EAR_Z0 - GPIO_BOSS_H))
        ),
        Box(8.0, 13.0, GPIO_BOSS_H, align=(Align.MIN, Align.MIN, Align.MIN)).moved(
            Location((GPIO_CUT_X1, 21.0, GPIO_EAR_Z0 - GPIO_BOSS_H))
        ),
    ]

    body = outer_env - cavity
    for p in posts:
        body = body + p
    for b in gpio_bosses:
        body = body + b

    cutters = []

    # 3 点合盖定位凹槽 (FDM 0.35mm 宽松间隙)
    for lx, y_sign in ALIGN_LUG_SPECS:
        ly = y_sign * (INNER_Y / 2.0 + (ALIGN_LUG_T + ALIGN_LUG_GAP) / 2.0 - 0.15)
        cutters.append(
            Box(
                ALIGN_LUG_LEN + 2.0 * ALIGN_LUG_GAP,
                ALIGN_LUG_T + ALIGN_LUG_GAP + 0.3,
                ALIGN_LUG_H + 0.45,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            ).moved(Location((lx, ly, Z_SPLIT - 0.1)))
        )

    # 后端 (+X) RJ45 + 双 USB 合并 U 型下敞口
    cutters.append(
        Box(5.0, 53.95, 19.0, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
            Location((INNER_X_MAX - 0.1, -0.525, Z_SPLIT - 0.5))
        )
    )

    # 右侧面 (-Y) Pi 4B 4 口 U 型下敞口
    cutters.append(
        Box(55.5, WALL * 3.0, 9.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((-7.75, -HALF_Y, Z_SPLIT - 0.5))
        )
    )

    # 左侧面 (+Y) + 顶面 L 型贯通 GPIO 窗口
    cutters.append(
        Box(GPIO_CUT_X1 - GPIO_CUT_X0, 20.0, 5.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location(((GPIO_CUT_X0 + GPIO_CUT_X1) / 2.0, 30.0, INNER_TOP_Z - 0.5))
        )
    )
    cutters.append(
        Box(GPIO_CUT_X1 - GPIO_CUT_X0, WALL * 3.0, OUTER_Z - GPIO_SIDE_Z0 + 0.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location(((GPIO_CUT_X0 + GPIO_CUT_X1) / 2.0, HALF_Y, GPIO_SIDE_Z0))
        )
    )
    # GPIO 沉台耳槽 + Ø1.86mm FDM PETG 直攻通孔
    for ex in GPIO_EAR_XS:
        cutters.append(
            Box(6.8, 9.5, 2.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((ex, GPIO_EAR_Y, GPIO_EAR_Z0))
            )
        )
        cutters.append(
            Cylinder(
                radius=GPIO_PILOT_D / 2.0, height=GPIO_BOSS_H + 1.0, align=(Align.CENTER, Align.CENTER, Align.MAX)
            ).moved(Location((ex, GPIO_EAR_Y, GPIO_EAR_Z0 + 0.5)))
        )
        cutters.append(
            Cone(
                bottom_radius=GPIO_PILOT_D / 2.0,
                top_radius=1.20,
                height=0.5,
                align=(Align.CENTER, Align.CENTER, Align.MAX),
            ).moved(Location((ex, GPIO_EAR_Y, GPIO_EAR_Z0 + 0.05)))
        )

    # 顶面 11 条排风长槽 (FDM 版取消 0.5mm 顶面装饰浅凹, 确保倒扣打印时整张 118×72 顶面 100% 死平紧贴拓竹 PEI 打印板!)
    for i in range(11):
        hx = -39.0 + i * 7.0
        cutters.append(_stadium_slot_z(38.0, 3.4, TOP_T + 1.2, hx, -5.0, INNER_TOP_Z - 0.1))

    # 4 角合盖 FDM PETG 直攻孔 (Ø2.30×12.0mm + 喇叭导向口, 实心全环无清粉横孔)
    for px, py in CORNER_POST_XY:
        cutters.append(
            Cylinder(
                radius=M25_PILOT_D / 2.0, height=M25_PILOT_DEPTH + 0.1, align=(Align.CENTER, Align.CENTER, Align.MIN)
            ).moved(Location((px, py, Z_SPLIT - 0.1)))
        )
        cutters.append(
            Cone(
                bottom_radius=1.75, top_radius=M25_PILOT_D / 2.0, height=0.85, align=(Align.CENTER, Align.CENTER, Align.MIN)
            ).moved(Location((px, py, Z_SPLIT - 0.05)))
        )

    for c in cutters:
        body = body - c

    # 4 条纵向防勾导流滑轨 (倒扣打印时由顶板向上自支撑成型, 0 支撑!)
    for ry in RAIL_YS:
        with BuildPart() as rail:
            with BuildSketch(Plane.XZ.offset(-ry)):
                Polygon(
                    [
                        (-53.5, INNER_TOP_Z + 0.15),
                        (37.5, INNER_TOP_Z + 0.15),
                        (35.0, INNER_TOP_Z - RAIL_H),
                        (-51.0, INNER_TOP_Z - RAIL_H),
                    ],
                    align=None,
                )
            extrude(amount=RAIL_W / 2.0, both=True)
        body = body + rail.part

    body.label = "top_shell_fdm_petg"
    body.color = Color("#64748B")
    return body


def _make_gpio_cover():
    cw = (GPIO_CUT_X1 - GPIO_CUT_X0) - 2.0 * GPIO_GAP
    cx = (GPIO_CUT_X0 + GPIO_CUT_X1) / 2.0
    top_plate = Box(cw, HALF_Y - (GPIO_CUT_Y0 + GPIO_GAP), TOP_T, align=(Align.CENTER, Align.MIN, Align.MIN)).moved(
        Location((cx, GPIO_CUT_Y0 + GPIO_GAP, INNER_TOP_Z))
    )
    side_leg_h = INNER_TOP_Z - (GPIO_SIDE_Z0 + GPIO_GAP)
    side_leg = Box(cw, WALL, side_leg_h, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location((cx, HALF_Y, GPIO_SIDE_Z0 + GPIO_GAP))
    )
    cover = top_plate + side_leg
    for ex in GPIO_EAR_XS:
        ear_x0 = min(ex - 3.0, cx + cw / 2.0 - 0.5) if ex > 0 else ex - 3.0
        ear_x1 = max(ex + 3.0, cx - cw / 2.0 + 0.5) if ex < 0 else ex + 3.0
        cover = cover + Box(ear_x1 - ear_x0, 8.4, OUTER_Z - GPIO_EAR_Z0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location(((ear_x0 + ear_x1) / 2.0, GPIO_EAR_Y, GPIO_EAR_Z0))
        )
    for ex in GPIO_EAR_XS:
        cover = cover - Cylinder(radius=1.20, height=4.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((ex, GPIO_EAR_Y, GPIO_EAR_Z0 - 0.5))
        )

    cover.label = "gpio_cover_fdm_petg"
    cover.color = Color("#38BDF8")
    return cover


bottom_chassis = _make_bottom_chassis()
top_shell = _make_top_shell()
gpio_cover = _make_gpio_cover()

# 按拓竹 Bambu FDM 最优摆放姿态预旋转导出 (拖进 Bambu Studio 直接全贴 PEI 打印板, 防代打师傅摆错方向!):
# - bottom_chassis: 正放贴床 (底面 Z=-7.6 平移至 Z=0; 切片选「仅接触打印板支撑」即保证三脚架 6mm 槽内 0 支撑)
# - top_shell:      180° 倒扣 (纯平 118×72 顶面完全贴死 Z=0 PEI 板, 4 条防勾滑轨与 11 槽 0 支撑!)
# - gpio_cover:     180° 倒扣 (顶板+双耳完全贴死 Z=0 PEI 板, 侧腿垂直向上, 全件 0.0% 悬垂、0 支撑!)
bottom_print = bottom_chassis.moved(Location((0.0, 0.0, TRIPOD_BOSS_H)))
top_print = top_shell.moved(Location((0.0, 0.0, OUTER_Z)) * Rot(180, 0, 0))
gpio_print = gpio_cover.moved(Location((0.0, 0.0, OUTER_Z)) * Rot(180, 0, 0))

_out_dir = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
_out_dir.mkdir(parents=True, exist_ok=True)
export_stl(bottom_print, str(_out_dir / "omnibot_v3_bottom_chassis_fdm_petg.stl"), tolerance=0.05, angular_tolerance=0.1)
export_stl(top_print, str(_out_dir / "omnibot_v3_top_shell_fdm_petg.stl"), tolerance=0.05, angular_tolerance=0.1)
export_stl(gpio_print, str(_out_dir / "omnibot_v3_gpio_cover_fdm_petg.stl"), tolerance=0.05, angular_tolerance=0.1)

# 排布在同一打印板平铺 (仅用于 FDM 悬垂核验 STEP, 避免 3 件在原点重叠)
bottom_bed = bottom_print.moved(Location((0.0, 0.0, 0.0)))
top_bed = top_print.moved(Location((0.0, 90.0, 0.0)))
gpio_bed = gpio_print.moved(Location((95.0, 45.0, 0.0)))
bottom_bed.label = "bottom_chassis_fdm_petg"
top_bed.label = "top_shell_fdm_petg"
gpio_bed.label = "gpio_cover_fdm_petg"
result = Compound(children=[bottom_bed, top_bed, gpio_bed])
result.label = "omnibot_v3_4_fdm_petg_buildplate"
