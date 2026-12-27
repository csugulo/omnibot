"""OmniBot-Pi v3.1 嘉立创可打印外壳 — M1–M8 实测参数锁定 + v3.1 装配缺陷修复版

全部已实测锁定参数汇总 (v3.0 实测 + v3.1 官方图纸校核修复):
  [M1] UPS + Pi 4B 叠层 (下铜柱底=0):
       UPS PCB 底 26.5 / 顶 28.0 mm; Pi 4B PCB 底 35.5 / 顶 37.0 mm; 板间铜柱 7.5 mm
  [M2] 下铜柱底部螺纹: M2.5 (标准 M2.5×8 实测顺滑拧紧, 取消 2.0mm 亚克力底板)
  [M3/M4/M5] UPS 右侧 -Y 实际排布 (与 Pi 4B HDMI 同侧, PCB 左边=0):
       OFF/ON 开关: 8..22 mm | 5V OUT USB-A: 26..40 mm | 5V IN Type-C: 45..54 mm | BOOT: 73.5 mm
       常见 Type-C 充电头: 宽 12.5 × 厚 7.0 mm; 电量由 I2C INA219 读取, 无需单独开 LED 窗
  [M6] CH9329+CH340 端 USB-A 插头: 黑护套 15.0 × 8.5 × 15.0 mm (全长 31.0 mm) -> 后端合并双 USB 宽窗
  [M7] Ulanzi MT-08 橡胶圆垫 Ø29.0 mm, 外露 1/4" 红螺杆 5.5 mm; M2.5×16 螺帽 Ø4.5 mm
  [M8] 官方 CM3 附赠白色 15-pin 排线总长 150 mm

v3.1 核心结构修复 (纯被动散热, 复用全部已购五金):
  1. [top_shell] CM3 按官方标准版机械图纸精确偏置 (正装排线朝下 0°: 窗心 Z=48.15, 孔 Z=48.05/60.55,
     PCB 完整落于 Z=38.69..62.55, 遮光罩 16.2×16.2 避让 Ø4.2 沉头, 校核模型同步按官方偏置建模)
  2. [bottom_chassis] 三脚架凸台增高至 6.5 mm, 5.0 mm 螺母槽全落于 Z=-5.0..0.0 实现 +X 100% 水平直通;
     取消突出电池腔的 roof_block, 完整 3.0 mm 底板作防顶穿隔板, 21700 电池净空增至 5.5 mm
  3. [立柱/止口/侧窗/GPIO] 后立柱微调 (50.1, ±31.1, R=4.6) 避让 Pi 4B USB2 金属框 (+0.41 mm 净空);
     增加 3 点三角形合盖定位凸耳防错台; 合并右侧 OFF/ON + 5V 连续窗消除 2.5 mm 脆细柱并拓宽 Pi USB-C 左沿;
     GPIO 盖板 2 处 M2 螺母改为 1.2 mm 实体封底侧滑槽, 彻底根除掉螺母短路风险

导出文件 (仅上传以下 3 件 STL 至嘉立创 3D 打印, 单位 mm; 推荐 PA12 尼龙 MJF):
  - omnibot_v3_bottom_chassis.stl
  - omnibot_v3_top_shell.stl
  - omnibot_v3_gpio_cover.stl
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
    Cylinder,
    Location,
    Locations,
    Plane,
    RectangleRounded,
    RegularPolygon,
    Rot,
    SlotOverall,
    export_stl,
    extrude,
    fillet,
)

# =============================================================================
# 1. 外壳总体参数 (v3.1 工程修复版, 纯被动散热)
# =============================================================================
WALL = 2.8
FLOOR_T = 3.0
TOP_T = 2.8
CORNER_R = 4.5

OUTER_X = 110.0          # X in [-55.0, +55.0]
OUTER_Y = 72.0           # Y in [-36.0, +36.0]
OUTER_Z = 65.5           # Z in [0.0, 65.5] (含 6.5mm 底凸台总高 72.0 mm)
Z_SPLIT = 38.5           # 分型面精确对齐 Pi 4B 底面 (UPS 在下壳, Pi+CM3 在上盖)

# =============================================================================
# 2. 已实测锁定硬件尺寸 (M1–M8 + 官方机械图纸)
# =============================================================================
PI_L = 85.0
PI_W = 56.0
PI_PCB_T = 1.5
PI_HOLE_DX = 58.0
PI_HOLE_DY = 49.0
PI_HOLE_OX = 3.5
PI_CENTER_X = 3.0        # PCB 左边缘 X_0 = -39.5, 右边缘 = +45.5
PI_X0 = PI_CENTER_X - PI_L / 2.0                     # -39.5
PI_HOLE_X0 = PI_X0 + PI_HOLE_OX                      # -36.0
PI_HOLE_X1 = PI_HOLE_X0 + PI_HOLE_DX                 # +22.0
PI_HOLE_YS = (-PI_HOLE_DY / 2.0, PI_HOLE_DY / 2.0)   # (-24.5, +24.5)

# [M1] 实测 Z 叠层 (下壳底壁内面 Z = FLOOR_T = 3.0)
UPS_STANDOFF_BOT_Z = FLOOR_T                         # 3.0 (M2.5×8 从底面锁入)
UPS_BAT_BOT_Z = UPS_STANDOFF_BOT_Z + 5.5             # 8.5 (实测黄电池悬空底面 ~5.5mm, 距 Z=3.0 留 5.5mm)
UPS_PCB_BOT_Z = UPS_STANDOFF_BOT_Z + 26.5            # 29.5
UPS_PCB_TOP_Z = UPS_STANDOFF_BOT_Z + 28.0            # 31.0
PI_BOT_Z = UPS_STANDOFF_BOT_Z + 35.5                 # 38.5 (= Z_SPLIT)
PI_TOP_Z = UPS_STANDOFF_BOT_Z + 37.0                 # 40.0

# [M3/M4/M5] UPS 右侧 -Y 实测接口位置 (相对 PCB 左边缘 PI_X0 = -39.5)
UPS_SW_X0, UPS_SW_X1 = PI_X0 + 8.0, PI_X0 + 22.0             # -31.5 .. -17.5
UPS_USBA_X0, UPS_USBA_X1 = PI_X0 + 26.0, PI_X0 + 40.0        # -13.5 .. +0.5
UPS_USBC_X0, UPS_USBC_X1 = PI_X0 + 45.0, PI_X0 + 54.0        # +5.5 .. +14.5
UPS_BOOT_XC = PI_X0 + 73.5                                   # +34.0
USBC_PLUG_W = 12.5
USBC_PLUG_H = 7.0

# [M6] CH340 端黑色塑料护套实测 15.0 × 8.5 × 15.0 (全长 31.0)
CH340_PLUG_W = 15.0
CH340_PLUG_H = 8.5

# [M7] Ulanzi MT-08 + 1/4"-20 不锈钢六角螺母 (v3.1 水平直通槽)
TRIPOD_BOSS_D = 32.0     # 覆盖 Ø29.0 mm 橡胶圆垫
TRIPOD_BOSS_H = 6.5      # Z in [-6.5, 0.0] (1.5mm 底沿 + 5.0mm 水平直通槽)
TRIPOD_NUT_AF = 11.40    # 11.05 + 0.35 (兼容 SLA/MJF ±0.2mm 公差且防转)
TRIPOD_NUT_T = 5.0       # 4.76 + 0.24
TRIPOD_NUT_Z0 = -5.0     # 底沿 1.5mm (-6.5..-5.0), 槽 Z in [-5.0, 0.0], 顶面即完整 3.0mm 实体底板 (Z=0..3.0)
TRIPOD_NUT_ACTUAL_AF = 11.05
TRIPOD_NUT_ACTUAL_T = 4.76
TRIPOD_THREAD_D = 6.8

# [M8] 官方 Camera Module 3 标准版精确尺寸与偏置 (正装: 排线朝下 -Z, 0° 零软件翻转)
# 官方图纸 (camera-module-3-standard-mechanical-drawing.pdf):
#   PCB 25.0 × 23.862 × 1.12 mm; 距非排线顶边: 上孔 2.00 mm, 光心 14.40 mm, 下孔 14.50 mm
CM3_W = 25.0
CM3_H = 23.862
CM3_PCB_T = 1.12
CM3_HOLE_DY = 21.0
CM3_HOLE_DZ = 12.5
CM3_LENS_SZ = 11.8
CM3_LENS_CENTER_Z = 48.15
CM3_PCB_TOP_Z = CM3_LENS_CENTER_Z + 14.40            # 62.55 (距内顶 62.70 留 0.15mm)
CM3_PCB_BOT_Z = CM3_PCB_TOP_Z - CM3_H                # 38.688 (距分型面 38.50 留 0.188mm)
CM3_PCB_CENTER_Z = (CM3_PCB_BOT_Z + CM3_PCB_TOP_Z) / 2.0  # 50.619
CM3_HOLE_Z_BOT = CM3_PCB_TOP_Z - 14.50               # 48.05 (与光心仅差 -0.10mm)
CM3_HOLE_Z_TOP = CM3_PCB_TOP_Z - 2.00                # 60.55 (与下孔距 12.50mm 精确对齐)
CM3_HOLE_ZS = (CM3_HOLE_Z_BOT, CM3_HOLE_Z_TOP)
CM3_HOOD_OUTER = 16.2                                # 环绕 12.6 窗壁厚 1.8mm, 距 Ø4.2 沉头外缘留 0.3mm 净空

# 4 角合盖立柱 (M2.5×16, 后两柱微移避让 Pi 4B USB2 金属翻沿 +0.41mm)
CORNER_POST_XY = [(-49.8, -30.8), (50.1, -31.1), (-49.8, 30.8), (50.1, 31.1)]
CORNER_POST_R = 4.6
M25_CLEAR_D = 2.8
M25_CBORE_D = 5.6
M25_NUT_AF = 5.2
M25_NUT_T = 2.4

# 3 点三角形合盖防错台定位凸耳 (落于壁厚内侧 1.1mm, 零干涉 Pi/端口/立柱)
ALIGN_LUG_SPECS = [
    (-40.5, 1),   # +Y 前段
    (36.5, 1),    # +Y 后段
    (-40.5, -1),  # -Y 前段 (位于 Pi USB-C 左沿 -35.5 以左)
]
ALIGN_LUG_LEN = 6.0
ALIGN_LUG_T = 1.1
ALIGN_LUG_H = 1.5
ALIGN_LUG_GAP = 0.25

# GPIO 可拆 L 型防尘盖板 (2× M2×6 + 实体封底侧滑 M2 六角螺母槽, 杜绝掉落短路)
GPIO_CUT_X0 = -31.0
GPIO_CUT_X1 = 24.0
GPIO_CUT_Y0 = 20.0
GPIO_SIDE_Z0 = 44.5
GPIO_GAP = 0.25
GPIO_EAR_Z0 = OUTER_Z - 2.0      # 63.5 (耳厚 2.0mm)
GPIO_EAR_XS = (-34.0, 27.0)
GPIO_EAR_Y = 26.5
GPIO_BOSS_H = 5.2                # Z in [58.3, 63.5]
GPIO_NUT_Z0 = 59.5               # 螺母槽 Z in [59.5, 61.5], 下方 Z=58.3..59.5 为 1.2mm 实体封底

HALF_X = OUTER_X / 2.0
HALF_Y = OUTER_Y / 2.0
INNER_X = OUTER_X - 2.0 * WALL
INNER_Y = OUTER_Y - 2.0 * WALL


def _rounded_box(sx: float, sy: float, sz: float, r: float, z0: float):
    with BuildPart() as p:
        with Locations((0.0, 0.0, z0)):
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
    """下壳底座 (Z: -6.5 .. Z_SPLIT=38.5, 含 3 点合盖定位凸耳 Z: 38.5..40.0)。"""
    outer_env = _rounded_box(OUTER_X, OUTER_Y, Z_SPLIT, CORNER_R, 0.0)
    cavity = _rounded_box(INNER_X, INNER_Y, Z_SPLIT - FLOOR_T + 0.5, max(1.5, CORNER_R - WALL), FLOOR_T)

    # Ø32×6.5 底部三脚架凸台 (5.0mm 螺母槽全落于 Z=-5.0..0.0, 完整 3.0mm 底板即为防顶穿隔板)
    boss = Cylinder(radius=TRIPOD_BOSS_D / 2.0, height=TRIPOD_BOSS_H, align=(Align.CENTER, Align.CENTER, Align.MAX))

    # 4 角加粗合盖立柱
    posts = []
    for px, py in CORNER_POST_XY:
        c = Cylinder(radius=CORNER_POST_R, height=Z_SPLIT, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((px, py, 0.0))
        )
        posts.append(c & outer_env)

    # 3 点三角形合盖定位凸耳 (坐落于壁厚内侧 1.1mm, 向上伸出 1.5mm)
    lugs = []
    for lx, y_sign in ALIGN_LUG_SPECS:
        ly = y_sign * (INNER_Y / 2.0 + ALIGN_LUG_T / 2.0)
        lugs.append(
            Box(ALIGN_LUG_LEN, ALIGN_LUG_T, ALIGN_LUG_H, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((lx, ly, Z_SPLIT))
            )
        )

    body = (outer_env - cavity) + boss
    for p in posts:
        body = body + p
    for lug in lugs:
        body = body + lug

    cutters = []

    # 1/4"-20 螺杆通孔 + 水平直通六角螺母槽 + +X 贯通滑入道 (Z: -5.0..0.0 全高敞开!)
    cutters.append(
        Cylinder(radius=TRIPOD_THREAD_D / 2.0, height=2.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((0.0, 0.0, -TRIPOD_BOSS_H - 0.1))
        )
    )
    cutters.append(_hex_prism(TRIPOD_NUT_AF, TRIPOD_NUT_T, TRIPOD_NUT_Z0))
    cutters.append(
        Box(18.0, TRIPOD_NUT_AF, TRIPOD_NUT_T, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
            Location((0.0, 0.0, TRIPOD_NUT_Z0))
        )
    )

    # 4 个 UPS 底部 M2.5×8 固定孔 (沉头 1.4mm, 锁入下铜柱)
    for hx in (PI_HOLE_X0, PI_HOLE_X1):
        for hy in PI_HOLE_YS:
            cutters.append(
                Cylinder(radius=M25_CLEAR_D / 2.0, height=FLOOR_T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((hx, hy, -0.1))
                )
            )
            cutters.append(
                Cylinder(radius=2.6, height=1.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((hx, hy, -0.1))
                )
            )

    # 4 角合盖 M2.5×16 深沉头孔 (Z: -0.1..26.5) + 通孔 (Z: 26.0..38.6)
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

    # 右侧面 (-Y) 合并连续 U 型敞口 (OFF/ON + 5V OUT + 5V IN, 消除原 2.5mm 易断悬臂细柱) + BOOT 独立窗
    cutters.append(
        Box(49.7, WALL * 3.0, Z_SPLIT - 28.2 + 0.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((-7.65, -HALF_Y, 28.2))
        )
    )
    cutters.append(
        Box(8.0, WALL * 3.0, Z_SPLIT - 30.2 + 0.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((34.0, -HALF_Y, 30.2))
        )
    )

    # 左侧面 (+Y) 9 条竖向圆头跑道进风槽 (Z: 9.0..27.0)
    for i in range(9):
        sx = -29.6 + i * 7.4
        cutters.append(_stadium_slot_y(18.0, 3.2, WALL * 3.0, sx, HALF_Y - WALL * 1.5, 18.0, vertical=True))

    # 右侧面 (-Y) 低位对称 8 条竖向圆头跑道进风槽 (Z: 8.5..21.5, 距上方连续窗底留 6.7mm 实筋)
    for i in range(8):
        sx = -25.9 + i * 7.4
        cutters.append(_stadium_slot_y(13.0, 3.2, WALL * 3.0, sx, -HALF_Y - WALL * 1.5, 15.0, vertical=True))

    for c in cutters:
        body = body - c

    body.label = "bottom_chassis"
    body.color = Color("#4A5568")
    return body


def _make_top_shell():
    """上盖外壳 (Z: Z_SPLIT=38.5 .. OUTER_Z=65.5)。"""
    top_h = OUTER_Z - Z_SPLIT
    outer_env = _rounded_box(OUTER_X, OUTER_Y, top_h, CORNER_R, Z_SPLIT)
    cavity = _rounded_box(INNER_X, INNER_Y, top_h - TOP_T + 0.5, max(1.5, CORNER_R - WALL), Z_SPLIT - 0.5)

    # 前端 (-X) CM3 遮光罩方框 (向外凸出 3.0mm, 16.2×16.2 避让四颗 Ø4.2 沉头且高于 Z_SPLIT)
    hood = Box(3.2, CM3_HOOD_OUTER, CM3_HOOD_OUTER, align=(Align.MAX, Align.CENTER, Align.CENTER)).moved(
        Location((-HALF_X + 0.2, 0.0, CM3_LENS_CENTER_Z))
    )

    # 4 根合盖立柱
    posts = []
    for px, py in CORNER_POST_XY:
        c = Cylinder(radius=CORNER_POST_R, height=top_h - TOP_T, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((px, py, Z_SPLIT))
        )
        posts.append(c & outer_env)

    # 2 个 L 型 GPIO 盖板闭底 M2 螺母凸台 (Z: 58.3..63.5, 底部 1.2mm 实体封底防掉落短路)
    gpio_bosses = []
    for ex in GPIO_EAR_XS:
        gpio_bosses.append(
            Box(8.0, 9.0, GPIO_BOSS_H, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((ex, GPIO_EAR_Y, GPIO_EAR_Z0 - GPIO_BOSS_H))
            )
        )

    # 前端 (-X) 内壁 4 个 1.0mm CM3 防压元件垫高圆台 (按官方偏置坐标 Z=48.05 / 60.55)
    cm3_bosses = []
    for oy in (-CM3_HOLE_DY / 2.0, CM3_HOLE_DY / 2.0):
        for hz in CM3_HOLE_ZS:
            cm3_bosses.append(
                Cylinder(radius=2.1, height=1.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((-HALF_X + WALL, oy, hz)) * Rot(0, 90, 0)
                )
            )

    body = (outer_env - cavity) + hood
    for p in posts:
        body = body + p
    for b in gpio_bosses:
        body = body + b
    for cb in cm3_bosses:
        body = body + cb

    cutters = []

    # 前端 (-X) 镜头方窗 (12.6 × 12.6) + 4× 官方偏置 M2×6 孔 + 外侧 Ø4.2 × 1.4mm 沉头
    cutters.append(
        Box(WALL * 4.5, CM3_LENS_SZ + 0.8, CM3_LENS_SZ + 0.8, align=(Align.CENTER, Align.CENTER, Align.CENTER)).moved(
            Location((-HALF_X - 1.0, 0.0, CM3_LENS_CENTER_Z))
        )
    )
    for oy in (-CM3_HOLE_DY / 2.0, CM3_HOLE_DY / 2.0):
        for hz in CM3_HOLE_ZS:
            cutters.append(
                Cylinder(radius=1.15, height=WALL * 4.0, align=(Align.CENTER, Align.CENTER, Align.CENTER)).moved(
                    Location((-HALF_X + WALL / 2.0, oy, hz)) * Rot(0, 90, 0)
                )
            )
            cutters.append(
                Cylinder(radius=2.1, height=1.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((-HALF_X - 0.1, oy, hz)) * Rot(0, 90, 0)
                )
            )

    # 3 点三角形合盖定位凹槽 (单边余量 0.25mm, 外侧留 1.45mm 实体外壁)
    for lx, y_sign in ALIGN_LUG_SPECS:
        ly = y_sign * (INNER_Y / 2.0 + (ALIGN_LUG_T + ALIGN_LUG_GAP) / 2.0 - 0.15)
        cutters.append(
            Box(
                ALIGN_LUG_LEN + 2.0 * ALIGN_LUG_GAP,
                ALIGN_LUG_T + ALIGN_LUG_GAP + 0.3,
                ALIGN_LUG_H + ALIGN_LUG_GAP + 0.1,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            ).moved(Location((lx, ly, Z_SPLIT - 0.1)))
        )

    # 后端 (+X) RJ45 窗 + 合并双 USB 宽窗 (35.0mm 宽, 适配实测 M6 15.0×8.5mm 黑护套不卡壳)
    cutters.append(
        Box(WALL * 3.0, 17.4, 15.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((HALF_X, 18.2, 39.5))
        )
    )
    cutters.append(
        Box(WALL * 3.0, 35.0, 17.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((HALF_X, -10.0, 39.5))
        )
    )

    # 右侧面 (-Y) Pi 4B 4 口 U 型下敞口 (左沿拓宽至 X=-35.5 兼容 Type-C 插头, Z: 38.5..47.5)
    cutters.append(
        Box(55.5, WALL * 3.0, 9.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((-7.75, -HALF_Y, Z_SPLIT - 0.5))
        )
    )

    # 左侧面 (+Y) + 顶面 L 型贯通 GPIO 窗口 (Z_side: 44.5..65.5)
    cutters.append(
        Box(GPIO_CUT_X1 - GPIO_CUT_X0, 20.0, 5.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location(((GPIO_CUT_X0 + GPIO_CUT_X1) / 2.0, 30.0, OUTER_Z - TOP_T - 0.5))
        )
    )
    cutters.append(
        Box(GPIO_CUT_X1 - GPIO_CUT_X0, WALL * 3.0, OUTER_Z - GPIO_SIDE_Z0 + 0.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location(((GPIO_CUT_X0 + GPIO_CUT_X1) / 2.0, HALF_Y, GPIO_SIDE_Z0))
        )
    )
    # 盖板两端沉台耳座凹槽 + M2 过孔 (止于 Z=59.4 保留底部封底) + 向内(-Y)侧滑闭底 M2 螺母槽
    for ex in GPIO_EAR_XS:
        cutters.append(
            Box(6.8, 9.5, 2.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((ex, GPIO_EAR_Y, GPIO_EAR_Z0))
            )
        )
        cutters.append(
            Cylinder(radius=1.15, height=4.4, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((ex, GPIO_EAR_Y, GPIO_NUT_Z0 - 0.1))
            )
        )
        cutters.append(_hex_prism(4.25, 2.0, GPIO_NUT_Z0, x0=ex, y0=GPIO_EAR_Y, rot_deg=30.0))
        cutters.append(
            Box(4.25, 5.5, 2.0, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
                Location((ex, GPIO_EAR_Y, GPIO_NUT_Z0))
            )
        )

    # 顶部 (+Z) 0.5mm 浅沉装饰框 + 10 条精密圆头跑道排风长槽 (总面积 ~1,267 mm², 纯被动散热)
    cutters.append(_rounded_rect_z(76.0, 44.0, 3.5, 0.6, 0.0, -5.0, OUTER_Z - 0.5))
    for i in range(10):
        hx = -31.5 + i * 7.0
        cutters.append(_stadium_slot_z(38.0, 3.4, TOP_T * 2.5, hx, -5.0, OUTER_Z - TOP_T - 1.0))

    # 4 角合盖 M2.5 通孔 + 朝内侧滑 M2.5 螺母槽 (Z: 40.1..42.5)
    for px, py in CORNER_POST_XY:
        cutters.append(
            Cylinder(radius=M25_CLEAR_D / 2.0, height=7.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((px, py, Z_SPLIT - 0.2))
            )
        )
        cutters.append(_hex_prism(M25_NUT_AF, M25_NUT_T, Z_SPLIT + 1.6, x0=px, y0=py))
        sx_dir = -1.0 if px > 0 else 1.0
        cutters.append(
            Box(6.5, M25_NUT_AF, M25_NUT_T, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((px + sx_dir * 3.2, py, Z_SPLIT + 1.6))
            )
        )

    for c in cutters:
        body = body - c

    body.label = "top_shell"
    body.color = Color("#64748B")
    return body


def _make_gpio_cover():
    cw = (GPIO_CUT_X1 - GPIO_CUT_X0) - 2.0 * GPIO_GAP
    cx = (GPIO_CUT_X0 + GPIO_CUT_X1) / 2.0
    top_plate = Box(cw, HALF_Y - (GPIO_CUT_Y0 + GPIO_GAP), TOP_T, align=(Align.CENTER, Align.MIN, Align.MIN)).moved(
        Location((cx, GPIO_CUT_Y0 + GPIO_GAP, OUTER_Z - TOP_T))
    )
    side_leg_h = (OUTER_Z - TOP_T) - (GPIO_SIDE_Z0 + GPIO_GAP)
    side_leg = Box(cw, WALL, side_leg_h, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location((cx, HALF_Y, GPIO_SIDE_Z0 + GPIO_GAP))
    )
    cover = top_plate + side_leg
    for ex in GPIO_EAR_XS:
        ear_x0 = min(ex - 3.1, cx + cw / 2.0 - 0.5) if ex > 0 else ex - 3.1
        ear_x1 = max(ex + 3.1, cx - cw / 2.0 + 0.5) if ex < 0 else ex + 3.1
        cover = cover + Box(ear_x1 - ear_x0, 8.6, OUTER_Z - GPIO_EAR_Z0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location(((ear_x0 + ear_x1) / 2.0, GPIO_EAR_Y, GPIO_EAR_Z0))
        )
    for ex in GPIO_EAR_XS:
        cover = cover - Cylinder(radius=1.15, height=4.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((ex, GPIO_EAR_Y, GPIO_EAR_Z0 - 0.5))
        )

    cover.label = "gpio_cover"
    cover.color = Color("#38BDF8")
    return cover


def _make_tripod_nut():
    nut = _hex_prism(TRIPOD_NUT_ACTUAL_AF, TRIPOD_NUT_ACTUAL_T, TRIPOD_NUT_Z0)
    nut = nut - Cylinder(radius=2.65, height=TRIPOD_NUT_ACTUAL_T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((0.0, 0.0, TRIPOD_NUT_Z0 - 0.5))
    )
    nut.label, nut.color = "tripod_nut_1_4_20", Color("#E2E8F0")
    return nut


def _make_gpio_m2_nuts():
    """2× 标准 M2 六角螺母校核体 (AF=4.0, T=1.6, 30° 对齐 -Y 侧滑槽, 坐落于 1.2mm 封底上)。"""
    nuts = []
    for idx, ex in enumerate(GPIO_EAR_XS):
        n = _hex_prism(4.0, 1.6, GPIO_NUT_Z0, x0=ex, y0=GPIO_EAR_Y, rot_deg=30.0)
        n = n - Cylinder(radius=0.8, height=2.6, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((ex, GPIO_EAR_Y, GPIO_NUT_Z0 - 0.5))
        )
        n.label, n.color = f"gpio_m2_nut_{idx + 1}", Color("#E2E8F0")
        nuts.append(n)
    return nuts


def _make_ups_stack():
    """实测尺寸 Waveshare UPS HAT (D) 总成 (黄 21700 + 真实顺序右侧 4 口)。"""
    lower_standoffs = []
    for idx, (hx, hy) in enumerate([(x, y) for x in (PI_HOLE_X0, PI_HOLE_X1) for y in PI_HOLE_YS]):
        s = Cylinder(radius=2.4, height=UPS_PCB_BOT_Z - UPS_STANDOFF_BOT_Z, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((hx, hy, UPS_STANDOFF_BOT_Z))
        )
        s.label, s.color = f"ups_lower_standoff_{idx + 1}", Color("#D99A26")
        lower_standoffs.append(s)

    cell_l = Cylinder(radius=10.5, height=70.0, align=(Align.CENTER, Align.CENTER, Align.CENTER)).moved(
        Location((PI_CENTER_X, -11.2, UPS_BAT_BOT_Z + 10.5)) * Rot(0, 90, 0)
    )
    cell_r = Cylinder(radius=10.5, height=70.0, align=(Align.CENTER, Align.CENTER, Align.CENTER)).moved(
        Location((PI_CENTER_X, 11.2, UPS_BAT_BOT_Z + 10.5)) * Rot(0, 90, 0)
    )
    cell_l.label, cell_l.color = "battery_21700_1", Color("#EAB308")
    cell_r.label, cell_r.color = "battery_21700_2", Color("#EAB308")

    ups_pcb = Box(PI_L, PI_W, UPS_PCB_TOP_Z - UPS_PCB_BOT_Z, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X, 0.0, UPS_PCB_BOT_Z))
    )
    ups_pcb.label, ups_pcb.color = "ups_hat_d_pcb", Color("#1E4273")

    ups_sw = Box(13.5, 6.0, 5.2, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location(((UPS_SW_X0 + UPS_SW_X1) / 2.0, -22.0, UPS_PCB_TOP_Z))
    )
    ups_usba = Box(13.8, 10.0, 6.8, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location(((UPS_USBA_X0 + UPS_USBA_X1) / 2.0, -18.0, UPS_PCB_TOP_Z))
    )
    ups_usbc = Box(9.0, 6.8, 3.2, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location(((UPS_USBC_X0 + UPS_USBC_X1) / 2.0, -21.2, UPS_PCB_TOP_Z))
    )
    ups_boot = Box(4.6, 4.2, 3.0, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location((UPS_BOOT_XC, -23.8, UPS_PCB_TOP_Z))
    )
    ups_sw.label, ups_sw.color = "ups_off_on_switch", Color("#F97316")
    ups_usba.label, ups_usba.color = "ups_5v_out_usba", Color("#1E293B")
    ups_usbc.label, ups_usbc.color = "ups_5v_in_usbc", Color("#CBD5E1")
    ups_boot.label, ups_boot.color = "ups_boot_btn", Color("#F8FAFC")

    upper_standoffs = []
    for idx, (hx, hy) in enumerate([(x, y) for x in (PI_HOLE_X0, PI_HOLE_X1) for y in PI_HOLE_YS]):
        s = Cylinder(radius=2.4, height=PI_BOT_Z - UPS_PCB_TOP_Z, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((hx, hy, UPS_PCB_TOP_Z))
        )
        s.label, s.color = f"ups_upper_standoff_{idx + 1}", Color("#D99A26")
        upper_standoffs.append(s)

    return lower_standoffs + [cell_l, cell_r, ups_pcb, ups_sw, ups_usba, ups_usbc, ups_boot] + upper_standoffs


def _make_rpi4b():
    pcb = Box(PI_L, PI_W, PI_TOP_Z - PI_BOT_Z, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X, 0.0, PI_BOT_Z))
    )
    pcb.label, pcb.color = "rpi4b_pcb", Color("#2A8552")

    rj45 = Box(21.0, 16.0, 13.5, align=(Align.MAX, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X + PI_L / 2.0 + 2.5, 18.2, PI_TOP_Z))
    )
    usb3 = Box(17.5, 13.5, 15.8, align=(Align.MAX, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X + PI_L / 2.0 + 2.5, -1.0, PI_TOP_Z))
    )
    usb2 = Box(17.5, 13.5, 15.8, align=(Align.MAX, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X + PI_L / 2.0 + 2.5, -19.0, PI_TOP_Z))
    )
    rj45.label, rj45.color = "rpi4b_rj45", Color("#CBD5E1")
    usb3.label, usb3.color = "rpi4b_usb3", Color("#1D4ED8")
    usb2.label, usb2.color = "rpi4b_usb2", Color("#94A3B8")

    pi_usbc = Box(9.0, 6.2, 3.2, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location((PI_CENTER_X - 31.3, -21.8, PI_TOP_Z))
    )
    pi_hdmi0 = Box(7.2, 6.0, 3.0, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location((PI_CENTER_X - 16.5, -22.0, PI_TOP_Z))
    )
    pi_hdmi1 = Box(7.2, 6.0, 3.0, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location((PI_CENTER_X - 3.0, -22.0, PI_TOP_Z))
    )
    pi_audio = Box(6.5, 7.8, 5.6, align=(Align.CENTER, Align.MAX, Align.MIN)).moved(
        Location((PI_CENTER_X + 11.0, -20.2, PI_TOP_Z))
    )
    pi_usbc.label, pi_usbc.color = "rpi4b_usbc", Color("#E2E8F0")
    pi_hdmi0.label, pi_hdmi0.color = "rpi4b_hdmi0", Color("#CBD5E1")
    pi_hdmi1.label, pi_hdmi1.color = "rpi4b_hdmi1", Color("#CBD5E1")
    pi_audio.label, pi_audio.color = "rpi4b_audio35", Color("#1E293B")

    gpio = Box(51.0, 5.1, 8.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X - 6.5, 24.5, PI_TOP_Z))
    )
    gpio.label, gpio.color = "rpi4b_gpio40", Color("#EAB308")

    hs_cpu = Box(13.5, 12.5, 5.2, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X - 11.5, 2.0, PI_TOP_Z))
    )
    hs_ram = Box(14.0, 9.5, 5.2, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X + 3.5, 2.5, PI_TOP_Z))
    )
    hs_usb = Box(9.0, 9.0, 5.2, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X + 13.5, -9.0, PI_TOP_Z))
    )
    hs_lan = Box(7.2, 7.2, 6.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((PI_CENTER_X + 16.0, 6.0, PI_TOP_Z))
    )
    hs_cpu.label, hs_cpu.color = "heatsink_cpu", Color("#E2E8F0")
    hs_ram.label, hs_ram.color = "heatsink_ram", Color("#D97706")
    hs_usb.label, hs_usb.color = "heatsink_usb", Color("#E2E8F0")
    hs_lan.label, hs_lan.color = "heatsink_lan", Color("#CBD5E1")

    return [pcb, rj45, usb3, usb2, pi_usbc, pi_hdmi0, pi_hdmi1, pi_audio, gpio, hs_cpu, hs_ram, hs_usb, hs_lan]


def _make_cm3():
    """按官方 CM3 标准版图纸真实偏置建模 (正装排线朝下: 镜头居中于 48.15, PCB 占 38.688..62.550)。"""
    pcb = Box(CM3_PCB_T, CM3_W, CM3_H, align=(Align.MIN, Align.CENTER, Align.CENTER)).moved(
        Location((-HALF_X + WALL + 1.0, 0.0, CM3_PCB_CENTER_Z))
    )
    pcb.label, pcb.color = "camera_module_3_pcb", Color("#16A34A")

    lens_housing = Box(5.8, CM3_LENS_SZ, CM3_LENS_SZ, align=(Align.MAX, Align.CENTER, Align.CENTER)).moved(
        Location((-HALF_X + WALL + 1.0, 0.0, CM3_LENS_CENTER_Z))
    )
    lens_housing.label, lens_housing.color = "cm3_af_lens", Color("#1F2937")
    return [pcb, lens_housing]


bottom_chassis = _make_bottom_chassis()
top_shell = _make_top_shell()
gpio_cover = _make_gpio_cover()
tripod_nut = _make_tripod_nut()
gpio_nuts = _make_gpio_m2_nuts()
ups_parts = _make_ups_stack()
rpi_parts = _make_rpi4b()
cm3_parts = _make_cm3()

# 导出 3 个可直接上传嘉立创 3D 打印的 v3.1 生产 STL (单位 mm; 相对当前脚本目录, 无个人路径)
_out_dir = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
_out_dir.mkdir(parents=True, exist_ok=True)
export_stl(bottom_chassis, str(_out_dir / "omnibot_v3_bottom_chassis.stl"), tolerance=0.05, angular_tolerance=0.1)
export_stl(top_shell, str(_out_dir / "omnibot_v3_top_shell.stl"), tolerance=0.05, angular_tolerance=0.1)
export_stl(gpio_cover, str(_out_dir / "omnibot_v3_gpio_cover.stl"), tolerance=0.05, angular_tolerance=0.1)

result = Compound(children=[bottom_chassis, top_shell, gpio_cover, tripod_nut] + gpio_nuts + ups_parts + rpi_parts + cm3_parts)
result.label = "omnibot_v3_1_assembly"
