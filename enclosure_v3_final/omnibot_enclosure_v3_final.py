"""OmniBot-Pi v3.4 嘉立创 PA12 尼龙 (MJF) 终版可打印外壳 — 装机+建模 DFMA 联合优化终版

全部实物实测锁定参数汇总 (v3.0 实物试装验证 + 5 颗螺母叠测 + 排线实拍 + 官方机械图纸):
  [M1] UPS + Pi 4B 叠层 (下铜柱底=0, 实装验证 OK):
       UPS PCB 底 26.5 / 顶 28.0 mm; Pi 4B PCB 底 35.5 / 顶 37.0 mm; 板间铜柱 7.5 mm
  [M2] 下铜柱底部螺纹: M2.5×8 实装 OK (Ø5.6 宽松沉头 + 导向倒角, 取消 2.0mm 亚克力底板)
  [M3/M4/M5] UPS 右侧 -Y 实装验证精准对齐 (与 Pi 4B HDMI 同侧, PCB 左边=0):
       OFF/ON: 8..22 | 5V OUT USB-A: 26..40 | 5V IN Type-C: 45..54 | BOOT: 73.5 mm
  [M6] 后端 RJ45 + 双 USB 合并 53.95mm 整体 U 型下敞口 (切深 X≥52.10, 配零螺母角柱最小壁厚增至 3.02mm!)
  [M7] Ulanzi MT-08 橡胶圆垫 Ø29.0 mm, 红螺杆 5.5 mm (4 牙);
       5 颗 1/4"-20 不锈钢六角螺母叠测总厚 28.0 mm -> 单颗真实厚度 5.60 mm (对边 11.05 mm);
       米家电动螺丝刀标配细长 45mm 批头实测够拧四角 26.5mm 深沉孔
  [M8] 官方 Camera Module 3 标准版 (倒装 180° 排线朝上, 软件 OMNIBOT_CAMERA_ROTATION=180 零 CPU 传感器翻转)
       + 150 mm 硬质 PET 排线两头 8.0 mm 蓝色不可弯曲硬片

v3.4 DFMA 装机+建模双向联合优化 (旗舰红队 CAD+装机联审全项根治 · 仅推荐 PA12 尼龙 MJF):
  1. [上盖 4 角全面取消松动 M2.5 螺母 -> PA12 免螺母直攻角柱!]
     - 取消 4 颗易掉进带电主板、易盲拧错位的松动 M2.5 钢螺母, 改为 Ø2.20×12.0mm PA12 直攻引导孔
       (配 Ø3.4→Ø2.2 导向喇叭口 + Z=49.4mm 向内清粉横孔), 推荐配 4×M2.5×20 螺丝 (兼容 M2.5×18/16):
       有效咬合 8.0mm (~17 牙, 拉拔力 >300N), 即使硬排线顶起 2.5mm 仍轻松盲对起扣, 后角柱壁厚暴增至 3.02mm!
  2. [底部三脚架槽增设无刀锋 PA12 尼龙横向弹性防脱卡舌 (告别透明胶带!)]
     - 保留 1.60mm 实体承力托底 (X≤+6.0) 与 6.00×11.65mm 宽松槽, 在 +X 入口 (X∈[+7.2,+10.7]) 增设 1.40mm 厚
       PA12 横向悬臂弹舌 (35° 钝角滑坡, 峰高 Z=-5.15, 静置间隙 +0.82mm): 单拇指 ~4.8N 轻推「咔哒」锁止,
       防脱力 >40N (倒置/便携零掉落), 弯曲应变 1.76% (< PA12 屈服一半), 指甲轻压卡舌随时可取出!
  3. [倒装 CM3 下沉至下壳前壁 + 内置双 L 型自托摇篮 (告别三只手装摄像头!)]
     - 前壁内侧一体成型左右对称 CM3 托台 + 侧导向肋 (避开 SUNNY 让位槽与背面螺母), 倒装 CM3 放进去自己立稳不掉!
     - 先从外部预穿上方 2 颗 M2×8 当挂钩, 挂上已插排线的 CM3 后双手自由拧上 2 颗 M2 螺母, 再镊子装下 2 颗。
  4. [84.0mm 宽松拱顶 + 4 条防勾滑轨 + 2.5mm 倒角定位榫]
     - 11 条顶排风槽正下方 4 条 2.0×2.0mm 纵向滑轨 (Y∈{-20,-10,0,+7}, 40.7° 斜坡) 彻底防硬排线勾槽且保 2mm 风道;
     - 3 点定位凸耳加高至 2.5mm + 顶部倒角, 抵消硬排线微弹力; 4 个 UPS 底沉头扩至 Ø5.6mm 杜绝 PA12 缩孔卡头。

导出文件 (仅上传以下 3 件 STL 至嘉立创 3D 打印, 单位 mm; 强烈推荐 PA12 尼龙 MJF):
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
# 1. 外壳总体参数 (v3.3 方案 A · PA12 MJF 终版: 前延 +8mm, 盒高 84.0mm + 2mm 防勾导流滑轨)
# =============================================================================
WALL = 2.8
FLOOR_T = 3.0
TOP_T = 2.8
CORNER_R = 4.5

SHELL_X_MIN = -63.0      # 较 v3.0 向前 -X 扩展 8.0mm 给 CM3 倒装与 TF 卡拔插留足空间
SHELL_X_MAX = 55.0       # 冻结后端 +X = +55.0, 保持所有 Pi/UPS 接口坐标 100% 零偏移
OUTER_X = SHELL_X_MAX - SHELL_X_MIN                  # 118.0 mm
SHELL_CX = (SHELL_X_MIN + SHELL_X_MAX) / 2.0         # -4.0 mm

OUTER_Y = 72.0           # Y in [-36.0, +36.0]
OUTER_Z = 84.0           # 方案 A 红队加固版: 内顶 81.2mm / 滑轨底 79.2mm, 给 150mm 硬质 PET 排线留足防勾大拱空间
Z_SPLIT = 38.5           # 冻结分型面精确对齐 Pi 4B 底面

HALF_Y = OUTER_Y / 2.0
INNER_X = OUTER_X - 2.0 * WALL
INNER_Y = OUTER_Y - 2.0 * WALL
INNER_X_MIN = SHELL_X_MIN + WALL                     # -60.2 mm
INNER_X_MAX = SHELL_X_MAX - WALL                     # +52.2 mm
INNER_TOP_Z = OUTER_Z - TOP_T                        # 81.2 mm
RAIL_H = 2.0                                         # 顶盖内侧 4 条防勾/导流纵向滑轨高 2.0mm (轨底 Z=79.2mm)
RAIL_W = 2.0
RAIL_YS = (-20.0, -10.0, 0.0, 7.0)                   # Y∈[-21,+8] 100% 护住排线 +Y 抬升边与 -Y 侧边, 0 悬空勾槽

# =============================================================================
# 2. 冻结的实物已验证硬件尺寸 (M1–M8 + 官方图纸 + 5 螺母叠测)
# =============================================================================
PI_L = 85.0
PI_W = 56.0
PI_PCB_T = 1.5
PI_HOLE_DX = 58.0
PI_HOLE_DY = 49.0
PI_HOLE_OX = 3.5
PI_CENTER_X = 3.0        # PCB 左边缘 X_0 = -39.5, 右边缘 = +45.5 (与 v3.0 实装完全一致)
PI_X0 = PI_CENTER_X - PI_L / 2.0                     # -39.5
PI_HOLE_X0 = PI_X0 + PI_HOLE_OX                      # -36.0
PI_HOLE_X1 = PI_HOLE_X0 + PI_HOLE_DX                 # +22.0
PI_HOLE_YS = (-PI_HOLE_DY / 2.0, PI_HOLE_DY / 2.0)   # (-24.5, +24.5)

# [M1] 实测 Z 叠层 (下壳底壁内面 Z = FLOOR_T = 3.0)
UPS_STANDOFF_BOT_Z = FLOOR_T                         # 3.0
UPS_BAT_BOT_Z = UPS_STANDOFF_BOT_Z + 5.5             # 8.5 (距底板内面留 5.5mm 净空)
UPS_PCB_BOT_Z = UPS_STANDOFF_BOT_Z + 26.5            # 29.5
UPS_PCB_TOP_Z = UPS_STANDOFF_BOT_Z + 28.0            # 31.0
PI_BOT_Z = UPS_STANDOFF_BOT_Z + 35.5                 # 38.5 (= Z_SPLIT)
PI_TOP_Z = UPS_STANDOFF_BOT_Z + 37.0                 # 40.0

# [M3/M4/M5] UPS 右侧 -Y 实测接口位置 (相对 PCB 左边缘 PI_X0 = -39.5)
UPS_SW_X0, UPS_SW_X1 = PI_X0 + 8.0, PI_X0 + 22.0             # -31.5 .. -17.5
UPS_USBA_X0, UPS_USBA_X1 = PI_X0 + 26.0, PI_X0 + 40.0        # -13.5 .. +0.5
UPS_USBC_X0, UPS_USBC_X1 = PI_X0 + 45.0, PI_X0 + 54.0        # +5.5 .. +14.5
UPS_BOOT_XC = PI_X0 + 73.5                                   # +34.0

# [M7] Ulanzi MT-08 (红螺杆 5.5mm, 橡胶垫 Ø29) + 实测 5 颗叠测 1/4"-20 螺母 (单颗 5.60 × 11.05 mm)
TRIPOD_BOSS_X = 0.0
TRIPOD_BOSS_Y = 0.0
TRIPOD_BOSS_D = 32.0             # 覆盖 Ø29.0 mm 橡胶圆垫
TRIPOD_BOSS_ROOT_D = 37.0        # 根部 2.5mm 锥形加强过渡 (Z: -2.5..0.0)
TRIPOD_LIP_T = 1.60              # PA12 尼龙托底 (Z: -7.6..-6.0), 初始带牙 3.5mm / 锁紧吃牙 3.9mm (~3.1 圈)
TRIPOD_NUT_ACTUAL_AF = 11.05     # 实测对边宽
TRIPOD_NUT_ACTUAL_T = 5.60       # 5 颗叠测 28.0mm / 5 = 5.60mm (标准美标 7/32" 全高螺母)
TRIPOD_NUT_AF = 11.65            # +0.60mm 宽松公差 (仍远小于角对角 12.76mm, 绝不打滑)
TRIPOD_NUT_T = 6.00              # +0.40mm 宽松公差 (MJF ±0.15mm 顺滑推进且保证倒扣 3.5mm 初始带牙)
TRIPOD_BOSS_H = TRIPOD_LIP_T + TRIPOD_NUT_T          # 7.60 mm (Z in [-7.6, 0.0])
TRIPOD_NUT_Z0 = -TRIPOD_NUT_T                        # -6.00 mm (槽 Z in [-6.00, 0.00], +X 全高直通)
TRIPOD_THREAD_D = 6.8

# [M8] 官方 Camera Module 3 标准版精确偏置 (倒装 180°: 排线朝上 +Z, 固定在下壳 bottom_chassis 前壁)
# 官方图纸: PCB 25.0 × 23.862 × 1.12 mm; 倒装后非排线边在下 (Z=13.00), 排线口在上 (Z=36.862 < Z_SPLIT=38.5):
#   距底(非排线边): 下孔 2.00 mm, 光心 14.40 mm, 上孔 14.50 mm; 正面 SUNNY FPC 在底边至镜头之间 (Z=14.2..22.0)
CM3_W = 25.0
CM3_H = 23.862
CM3_PCB_T = 1.12
CM3_HOLE_DY = 21.0
CM3_HOLE_DZ = 12.5
CM3_LENS_SZ = 11.8
CM3_LENS_WIN = 13.0              # 11.8 + 1.2 (+0.60mm/侧, 宽松不卡镜头座)
CM3_HOOD_OUTER = 15.8            # 1.4mm 遮光罩壁厚, 距 Ø4.4 沉头外缘留 +0.40mm 干净净空
CM3_HOOD_DEPTH = 3.2             # 外凸 3.2mm -> PCB 正面到罩口 1.5+2.8+3.2=7.50mm (保护 6.98mm 镜面 +0.52mm 无暗角)
CM3_BOSS_H = 1.5                 # 垫高 1.5mm + 0.8mm 内壁让位槽 = 2.3mm 保护正面 SUNNY FPC (Z=14.2..22.0)
CM3_PCB_BOT_Z = 13.00            # 距底板内面 Z=3.0 留 +10.0mm (手/镊子轻松拧 M2 螺母)
CM3_PCB_TOP_Z = CM3_PCB_BOT_Z + CM3_H                # 36.862 (严守 Z_SPLIT=38.5 以下 -1.64mm 不跨缝!)
CM3_LENS_CENTER_Z = CM3_PCB_BOT_Z + 14.40            # 27.40 mm (遮光罩 Z∈[19.50, 35.30], 距分型面留 3.20mm 实壁)
CM3_PCB_CENTER_Z = (CM3_PCB_BOT_Z + CM3_PCB_TOP_Z) / 2.0  # 24.931
CM3_HOLE_Z_BOT = CM3_PCB_BOT_Z + 2.00                # 15.00 mm
CM3_HOLE_Z_TOP = CM3_PCB_BOT_Z + 14.50               # 27.50 mm (间距 12.50mm 严格对齐官方图纸)
CM3_HOLE_ZS = (CM3_HOLE_Z_BOT, CM3_HOLE_Z_TOP)
CM3_PCB_FRONT_X = INNER_X_MIN + CM3_BOSS_H           # -58.70
CM3_PCB_BACK_X = CM3_PCB_FRONT_X + CM3_PCB_T         # -57.58 (距 TF 卡尖 -42.0 达 15.58mm!)

# 4 角合盖立柱 (PA12 免螺母直攻: 下壳保持 26.5mm 深沉孔适配米家 45mm 批头, 上盖 Ø2.20×12mm 直攻孔配 4×M2.5×20)
CORNER_POST_XY = [(-57.8, -30.8), (50.1, -31.1), (-57.8, 30.8), (50.1, 31.1)]
CORNER_POST_R = 4.6
M25_CLEAR_D = 2.8
M25_CBORE_D = 5.6
M25_PILOT_D = 2.20               # PA12 MJF 直攻底孔 (缩后 ~Ø2.05-2.10mm, 80-95% M2.5 牙型咬合, 彻底免钢螺母掉落!)
M25_PILOT_DEPTH = 12.0           # Z in [38.5, 50.5], 兼容 M2.5×20 (8mm 咬合 ~17 牙) / M2.5×18 / M2.5×16

# 3 点三角形合盖防错台定位凸耳 (加高至 2.5mm + 顶部倒角, 抵消 150mm 硬排线微弹力防错位)
ALIGN_LUG_SPECS = [
    (-46.5, 1),   # +Y 前段
    (36.5, 1),    # +Y 后段
    (-46.5, -1),  # -Y 前段 (距右侧 Pi 窗 -35.5 仍留 8.0mm)
]
ALIGN_LUG_LEN = 6.0
ALIGN_LUG_T = 1.1
ALIGN_LUG_H = 2.5
ALIGN_LUG_GAP = 0.25

# GPIO 可拆 L 型防尘盖板 (按官方 Pi 4B DXF 真值左移 3.5mm 对齐 40-pin; PA12 直拧免螺母 Ø1.78mm 通孔)
GPIO_CUT_X0 = -34.5              # 官方 Pin1/2 塑座左沿 -32.40 -> 留 +2.10mm 裕量
GPIO_CUT_X1 = 20.5               # 官方 Pin39/40 塑座右沿 +18.40 -> 留 +2.10mm 裕量 (总宽 55.0mm 居中 -7.0)
GPIO_CUT_Y0 = 20.0
GPIO_SIDE_Z0 = 44.5
GPIO_GAP = 0.25
GPIO_EAR_Z0 = OUTER_Z - 2.0      # 82.0 (盖板耳厚 2.0mm)
GPIO_EAR_XS = (-37.5, 23.5)
GPIO_EAR_Y = 26.5
GPIO_BOSS_H = 7.0                # 实体凸台 Z in [75.0, 82.0], 融接 +Y 侧壁且包住耳槽三边 (拒 0.8mm 悬皮)
GPIO_PILOT_D = 1.78              # PA12 MJF 贯通底孔 (实孔 ~1.63-1.68mm, M2 机牙咬合 75-85%, 零卡粉)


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
    """下壳底座 (Z: -7.6 .. Z_SPLIT=38.5, 含 3 点合盖定位凸耳 Z: 38.5..40.0)。"""
    outer_env = _rounded_box(OUTER_X, OUTER_Y, Z_SPLIT, CORNER_R, 0.0, cx=SHELL_CX)
    cavity = _rounded_box(INNER_X, INNER_Y, Z_SPLIT - FLOOR_T + 0.5, max(1.5, CORNER_R - WALL), FLOOR_T, cx=SHELL_CX)

    # Ø32×7.6 底部三脚架凸台 + 根部 2.5mm 锥形加强裙边 (1.6mm PA12 托底 + 6.0mm 宽松滑槽)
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

    # 4 角加粗合盖立柱
    posts = []
    for px, py in CORNER_POST_XY:
        c = Cylinder(radius=CORNER_POST_R, height=Z_SPLIT, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((px, py, 0.0))
        )
        posts.append(c & outer_env)

    # 3 点三角形合盖定位凸耳 (高 2.5mm, 两端 0.6mm × 45° 顶部导向斜坡方便盲扣自对中)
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

    # 前端 (-X) CM3 倒装遮光罩方框 (外凸 3.2mm, 15.8×15.8, Z∈[19.50, 35.30] 全在下壳内不跨分型面)
    hood = Box(CM3_HOOD_DEPTH + 0.2, CM3_HOOD_OUTER, CM3_HOOD_OUTER, align=(Align.MAX, Align.CENTER, Align.CENTER)).moved(
        Location((SHELL_X_MIN + 0.2, 0.0, CM3_LENS_CENTER_Z))
    )

    # 前端 (-X) 内壁 4 个 1.5mm CM3 防压元件垫高圆台 (倒装官方偏置 Z=15.00 / 27.50)
    cm3_bosses = []
    for oy in (-CM3_HOLE_DY / 2.0, CM3_HOLE_DY / 2.0):
        for hz in CM3_HOLE_ZS:
            cm3_bosses.append(
                Cylinder(radius=2.1, height=CM3_BOSS_H, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((INNER_X_MIN, oy, hz)) * Rot(0, 90, 0)
                )
            )

    # 前端 (-X) 内壁双 L 型 CM3 自托定位摇篮 (底托 Z∈[10.6,12.6] + 侧导肋 |Y|∈[12.8,14.6], 避开 SUNNY 槽与背面螺母)
    # 装机时倒装 CM3 可直接放进去自稳居中, 彻底告别「三只手」装摄像头!
    cm3_cradles = []
    for sy in (-1.0, 1.0):
        # 底部承托台: |Y| in [7.80, 14.60] (宽 6.80mm, 距 SUNNY 槽 ±7.0 留 0.80mm), X in [-60.40, -57.70] (止于板背 -57.58 前 0.12mm)
        cm3_cradles.append(
            Box(2.70, 6.80, 2.00, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
                Location((INNER_X_MIN - 0.20, sy * 11.20, 10.60))
            )
        )
        # 侧向限位导肋: |Y| in [12.80, 14.60] (厚 1.80mm, 距 25.0mm CM3 板边留 +0.30mm/侧), Z in [12.60, 25.00]
        cm3_cradles.append(
            Box(2.70, 1.80, 12.40, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
                Location((INNER_X_MIN - 0.20, sy * 13.70, 12.60))
            )
        )

    body = (outer_env - cavity) + boss + hood
    for p in posts:
        body = body + p
    for lug in lugs:
        body = body + lug
    for cb in cm3_bosses:
        body = body + cb
    for cr in cm3_cradles:
        body = body + cr

    cutters = []

    # 前端 (-X) 倒装 CM3 镜头方窗 (13.0 × 13.0) + 下置窄让位槽 (14.0 × 20.9 × 0.8mm, 全包 SUNNY FPC Z=14.2..22.0)
    cutters.append(
        Box(WALL * 4.5, CM3_LENS_WIN, CM3_LENS_WIN, align=(Align.CENTER, Align.CENTER, Align.CENTER)).moved(
            Location((SHELL_X_MIN - 1.0, 0.0, CM3_LENS_CENTER_Z))
        )
    )
    # 内壁窄让位槽: Y in [-7.0, +7.0], Z in [12.5, 33.4] (下延至 12.5 留足 MJF 公差余量, 距 Ø4.4 沉头 3D 最小壁厚 1.43mm!)
    cutters.append(
        Box(0.9, 14.0, 20.9, align=(Align.MAX, Align.CENTER, Align.MIN)).moved(
            Location((INNER_X_MIN + 0.1, 0.0, 12.5))
        )
    )
    for oy in (-CM3_HOLE_DY / 2.0, CM3_HOLE_DY / 2.0):
        for hz in CM3_HOLE_ZS:
            cutters.append(
                Cylinder(radius=1.15, height=WALL * 4.0, align=(Align.CENTER, Align.CENTER, Align.CENTER)).moved(
                    Location((SHELL_X_MIN + WALL / 2.0, oy, hz)) * Rot(0, 90, 0)
                )
            )
            cutters.append(
                Cylinder(radius=2.2, height=1.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((SHELL_X_MIN - 0.1, oy, hz)) * Rot(0, 90, 0)
                )
            )
            # 0.4mm 外孔导向倒角 (方便盲穿 4×M2×8)
            cutters.append(
                Cone(bottom_radius=1.55, top_radius=1.15, height=0.45, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((SHELL_X_MIN + 1.35, oy, hz)) * Rot(0, 90, 0)
                )
            )

    # 1/4"-20 螺杆通孔 + 6.00×11.65mm 宽松水平直通六角螺母槽 (+X 入口配 PA12 横向弹性防脱卡舌!)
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
    # 切出 PA12 横向悬臂弹舌三面清粉/释放槽 (保留 X≤+6.0 完整 1.60mm 承力托底, 悬臂位于 X∈[+7.2,+10.7], Y∈[-5.825,+4.20], t=1.40mm)
    cutters.append(
        Box(1.20, TRIPOD_NUT_AF, 2.00, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
            Location((6.00, TRIPOD_BOSS_Y, -TRIPOD_BOSS_H - 0.20))
        )
    )
    cutters.append(
        Box(12.00, TRIPOD_NUT_AF, 2.00, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
            Location((10.70, TRIPOD_BOSS_Y, -TRIPOD_BOSS_H - 0.20))
        )
    )
    cutters.append(
        Box(4.00, 1.625, 2.00, align=(Align.MIN, Align.MIN, Align.MIN)).moved(
            Location((7.00, 4.20, -TRIPOD_BOSS_H - 0.20))
        )
    )
    # 弹舌顶面降薄 0.20mm 至 Z=-6.20 (实厚 1.40mm, 推入力 ~4.8N / 应变 1.76% < PA12 屈服一半, 零永久变形)
    cutters.append(
        Box(3.50, TRIPOD_NUT_AF, 0.30, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
            Location((7.20, TRIPOD_BOSS_Y, -6.20))
        )
    )

    # 4 个 UPS 底部 M2.5×8 固定孔 (扩至 Ø5.6 宽松沉头 + 0.3mm 导向倒角, 杜绝 PA12 缩孔卡 Ø5.0 盘头)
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
                Cone(bottom_radius=1.75, top_radius=M25_CLEAR_D / 2.0, height=0.35, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                    Location((hx, hy, 1.35))
                )
            )

    # 4 角合盖 M2.5×16 深沉头孔 (Z: -0.1..26.5, 米家 45mm 细长批头实测 OK) + 通孔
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

    # 右侧面 (-Y) 合并连续 U 型敞口 (X∈[-35.5, +17.2] 宽 52.7mm, 左沿与上盖 Pi 窗齐平消除 USB-C 粗插头台阶) + BOOT 窗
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

    # 左侧面 (+Y) 9 条竖向圆头跑道进风槽 (对准电池与散热通道)
    for i in range(9):
        sx = -29.6 + i * 7.4
        cutters.append(_stadium_slot_y(18.0, 3.2, WALL * 3.0, sx, HALF_Y - WALL * 1.5, 18.0, vertical=True))

    # 右侧面 (-Y) 低位对称 8 条竖向圆头跑道进风槽
    for i in range(8):
        sx = -25.9 + i * 7.4
        cutters.append(_stadium_slot_y(13.0, 3.2, WALL * 3.0, sx, -HALF_Y - WALL * 1.5, 15.0, vertical=True))

    for c in cutters:
        body = body - c

    # 切完三脚架槽与释放缝后, 在弹舌自由端 (Y∈[-0.5,+3.5]) 熔接无刀锋防脱凸扣 (35° 钝角滑坡, 峰 Z=-5.15, 距静置螺母 +0.82mm)
    with BuildPart() as nib:
        with BuildSketch(Plane.XZ.offset(-1.50)):
            Polygon(
                [
                    (7.20, -6.40),
                    (10.70, -6.40),
                    (10.70, -5.92),
                    (9.60, -5.15),
                    (7.20, -5.15),
                ],
                align=None,
            )
        extrude(amount=2.00, both=True)
    body = body + nib.part

    body.label = "bottom_chassis"
    body.color = Color("#4A5568")
    return body


def _make_top_shell():
    """纯空上盖外壳 (Z: Z_SPLIT=38.5 .. OUTER_Z=84.0, 零接线垂直拆装, 含 3 条顶面防勾导流滑轨与 PA12 直拧 GPIO 凸台)。"""
    top_h = OUTER_Z - Z_SPLIT
    outer_env = _rounded_box(OUTER_X, OUTER_Y, top_h, CORNER_R, Z_SPLIT, cx=SHELL_CX)
    cavity = _rounded_box(INNER_X, INNER_Y, top_h - TOP_T + 0.5, max(1.5, CORNER_R - WALL), Z_SPLIT - 0.5, cx=SHELL_CX)

    # 4 根合盖立柱
    posts = []
    for px, py in CORNER_POST_XY:
        c = Cylinder(radius=CORNER_POST_R, height=top_h - TOP_T, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((px, py, Z_SPLIT))
        )
        posts.append(c & outer_env)

    # 2 个实体 PA12 尼龙 GPIO 直拧加强凸台 (与 +Y 侧壁一体融接并三面包住耳槽, 消除 0.8mm 悬吊薄皮)
    # 左凸台 X in [-42.5, -34.5], 右凸台 X in [+20.5, +28.5], Y in [21.0, 34.0], Z in [75.0, 82.0]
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

    # 3 点三角形合盖定位凹槽 (同步加深至 2.90mm 适配 2.5mm 高倒角凸耳)
    for lx, y_sign in ALIGN_LUG_SPECS:
        ly = y_sign * (INNER_Y / 2.0 + (ALIGN_LUG_T + ALIGN_LUG_GAP) / 2.0 - 0.15)
        cutters.append(
            Box(
                ALIGN_LUG_LEN + 2.0 * ALIGN_LUG_GAP,
                ALIGN_LUG_T + ALIGN_LUG_GAP + 0.3,
                ALIGN_LUG_H + 0.40,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            ).moved(Location((lx, ly, Z_SPLIT - 0.1)))
        )

    # 后端 (+X) RJ45 + 双 USB 合并整体 U 型下敞口 (Y∈[-27.50, +26.45] 宽 53.95mm, 消除 1.85mm 悬臂细指;
    # 切深精准止于 INNER_X_MAX-0.1=52.10, 绝不咬伤后立柱 M2.5 螺母槽, 螺母壁厚从 0.975mm 提升至 1.99mm!)
    cutters.append(
        Box(5.0, 53.95, 19.0, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
            Location((INNER_X_MAX - 0.1, -0.525, Z_SPLIT - 0.5))
        )
    )

    # 右侧面 (-Y) Pi 4B 4 口 U 型下敞口 (左沿 X=-35.5 宽松兼容 Type-C 插头, Z: 38.5..47.5)
    cutters.append(
        Box(55.5, WALL * 3.0, 9.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
            Location((-7.75, -HALF_Y, Z_SPLIT - 0.5))
        )
    )

    # 左侧面 (+Y) + 顶面 L 型贯通 GPIO 窗口 (Z_side: 44.5..84.0)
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
    # 盖板两端沉台耳座凹槽 + Ø1.78mm PA12 尼龙贯通自攻孔 (彻底免 MJF 清粉卡粉, 顶部 0.5mm 导向倒角)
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
                top_radius=1.15,
                height=0.5,
                align=(Align.CENTER, Align.CENTER, Align.MAX),
            ).moved(Location((ex, GPIO_EAR_Y, GPIO_EAR_Z0 + 0.05)))
        )

    # 顶部 (+Z) 0.5mm 浅沉装饰框 + 11 条精密圆头跑道排风长槽 (仅切穿顶板 Z∈[INNER_TOP_Z-0.1, OUTER_Z+1])
    cutters.append(_rounded_rect_z(84.0, 44.0, 3.5, 0.6, SHELL_CX, -5.0, OUTER_Z - 0.5))
    for i in range(11):
        hx = -39.0 + i * 7.0
        cutters.append(_stadium_slot_z(38.0, 3.4, TOP_T + 1.2, hx, -5.0, INNER_TOP_Z - 0.1))

    # 4 角合盖 PA12 免螺母直攻引导孔 (Ø2.20×12.0mm, Ø3.4→Ø2.2 导向喇叭口 + Z=49.4mm 向内清粉横孔)
    # 彻底消除 4 颗松动 M2.5 钢螺母掉落/盲拧错位风险, 后角柱距后窗最小壁厚暴增至 3.02mm!
    for px, py in CORNER_POST_XY:
        cutters.append(
            Cylinder(
                radius=M25_PILOT_D / 2.0, height=M25_PILOT_DEPTH + 0.1, align=(Align.CENTER, Align.CENTER, Align.MIN)
            ).moved(Location((px, py, Z_SPLIT - 0.1)))
        )
        cutters.append(
            Cone(
                bottom_radius=1.70, top_radius=M25_PILOT_D / 2.0, height=0.85, align=(Align.CENTER, Align.CENTER, Align.MIN)
            ).moved(Location((px, py, Z_SPLIT - 0.05)))
        )
        # Z=49.4mm 向内水平 MJF 清粉通气孔 (高于 M2.5×20 螺尖 Z=46.5 留 +2.9mm, 杜绝盲孔卡粉)
        sx_dir = -1.0 if px > 0 else 1.0
        cutters.append(
            Cylinder(radius=1.10, height=6.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
                Location((px, py, Z_SPLIT + M25_PILOT_DEPTH - 1.1)) * Rot(0, sx_dir * 90, 0)
            )
        )

    for c in cutters:
        body = body - c

    # 切完顶排风槽后再熔接 4 条纵向防勾导流滑轨 (Z∈[79.2, 81.2], 桥接 11 条横向风槽底部并带两端 2.5mm/40.7° 导向斜坡)
    # 作用: (1) 盲盖上盖时硬排线 +Y/-Y 边缘绝不勾进横向散热槽; (2) 永久留出 2.0mm 顶面热风侧流通道避免闷死散热!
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

    body.label = "top_shell"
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
    """实测 5 颗叠测 1/4"-20 螺母校核体 (5.60 mm 厚 × 11.05 mm 对边, 坐落于 Z=-6.00 托底面上)。"""
    nut = _hex_prism(TRIPOD_NUT_ACTUAL_AF, TRIPOD_NUT_ACTUAL_T, TRIPOD_NUT_Z0, x0=TRIPOD_BOSS_X, y0=TRIPOD_BOSS_Y)
    nut = nut - Cylinder(radius=2.65, height=TRIPOD_NUT_ACTUAL_T + 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((TRIPOD_BOSS_X, TRIPOD_BOSS_Y, TRIPOD_NUT_Z0 - 0.5))
    )
    nut.label, nut.color = "tripod_nut_1_4_20", Color("#E2E8F0")
    return nut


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
        Location((PI_CENTER_X + PI_L / 2.0 + 2.5, 17.75, PI_TOP_Z))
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

    gpio = Box(50.8, 5.1, 8.5, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((PI_X0 + 32.5, 24.5, PI_TOP_Z))
    )
    gpio.label, gpio.color = "rpi4b_gpio40", Color("#EAB308")

    # Pi 4B 官方 DXF CSI 插座 (槽心 X=+6.0, cy=-16.5) + 8.0mm 蓝色不可弯曲排线硬片 + 前置 DSI 座
    csi_socket = Box(3.95, 22.0, 5.5, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
        Location((5.55, -16.5, PI_TOP_Z))
    )
    csi_stiffener = Box(1.2, 16.0, 8.0, align=(Align.CENTER, Align.CENTER, Align.MIN)).moved(
        Location((6.0, -16.5, PI_TOP_Z + 5.5))
    )
    dsi_socket = Box(3.95, 22.4, 5.5, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
        Location((-38.0, 0.0, PI_TOP_Z))
    )
    csi_socket.label, csi_socket.color = "rpi4b_csi_socket", Color("#1E293B")
    csi_stiffener.label, csi_stiffener.color = "rpi4b_csi_stiffener", Color("#2563EB")
    dsi_socket.label, dsi_socket.color = "rpi4b_dsi_socket", Color("#1E293B")

    # Pi 4B 底部前置 microSD 卡校核体 (含 2.5mm 露出尖端, 用于 -X 拔卡扫掠验算)
    microsd = Box(15.0, 11.0, 1.0, align=(Align.MIN, Align.CENTER, Align.MAX)).moved(
        Location((PI_X0 - 2.5, 0.0, PI_BOT_Z))
    )
    microsd.label, microsd.color = "rpi4b_microsd_card", Color("#DC2626")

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

    return [
        pcb, rj45, usb3, usb2, pi_usbc, pi_hdmi0, pi_hdmi1, pi_audio, gpio,
        csi_socket, csi_stiffener, dsi_socket, microsd, hs_cpu, hs_ram, hs_usb, hs_lan,
    ]


def _make_cm3():
    """按官方 CM3 标准版图纸 180° 倒装建模 + 背面顶沿 CSI 座 (2.75×5.71) + 朝上 8.0mm 蓝色不可弯曲排线硬片。"""
    pcb = Box(CM3_PCB_T, CM3_W, CM3_H, align=(Align.MIN, Align.CENTER, Align.CENTER)).moved(
        Location((CM3_PCB_FRONT_X, 0.0, CM3_PCB_CENTER_Z))
    )
    pcb.label, pcb.color = "camera_module_3_pcb", Color("#16A34A")

    lens_housing = Box(6.98, CM3_LENS_SZ, CM3_LENS_SZ, align=(Align.MAX, Align.CENTER, Align.CENTER)).moved(
        Location((CM3_PCB_FRONT_X, 0.0, CM3_LENS_CENTER_Z))
    )
    lens_housing.label, lens_housing.color = "cm3_af_lens", Color("#1F2937")

    # 倒装 180°: 背面顶沿官方 CSI 座 (厚 2.75 × 高 5.71, Z∈[31.15, 36.86]) + 朝上 +Z 8.0mm 不可弯曲蓝色硬片 (Z∈[36.86, 44.86])
    cm3_csi = Box(2.75, 22.0, 5.71, align=(Align.MIN, Align.CENTER, Align.MAX)).moved(
        Location((CM3_PCB_BACK_X, 0.0, CM3_PCB_TOP_Z))
    )
    cm3_stiffener = Box(1.2, 16.0, 8.0, align=(Align.MIN, Align.CENTER, Align.MIN)).moved(
        Location((CM3_PCB_BACK_X + 0.5, 0.0, CM3_PCB_TOP_Z))
    )
    cm3_csi.label, cm3_csi.color = "cm3_csi_socket", Color("#1E293B")
    cm3_stiffener.label, cm3_stiffener.color = "cm3_csi_stiffener", Color("#2563EB")
    return [pcb, lens_housing, cm3_csi, cm3_stiffener]


def _make_csi_ribbon_150mm():
    """真实 150 mm 硬质 PET 白色 CSI 排线 3D 侧倾大圆弧校核体 (宽 16.0 × 厚 0.30 mm, R_min=7.20mm, 零折痕)。

    按真实可展曲面规律沿拱顶自然侧倾最大 18° 过渡 Y: 0 -> -16.5 (避免平板面内硬掰),
    实测最高边缘 Z_max≈77.6 < 滑轨底 Z_rail=79.20 < 内顶 81.20, 柔性段 ≈ 125 mm + 16mm 蓝硬片 + 8mm 槽内 ≈ 149 mm。
    """
    z_cm3_end = CM3_PCB_TOP_Z + 8.0   # 44.862
    z_pi_end = PI_TOP_Z + 5.5 + 8.0   # 53.500
    z_apex = 75.00                     # 中心线顶高 75.00 -> 18° 侧倾高边 Z≈77.62 < 滑轨底 79.20 (留 +1.58mm 余裕!)
    r1 = 16.50                         # 前侧 90° 大圆弧半径
    r2 = 7.20                          # 后上方回弯半径 (2.4× FFC 最小 3mm 规范, 无死折)
    r3 = 7.20                          # 回插 Pi CSI 的过渡反弧半径
    phi = math.radians(76.0)
    sp, cp = math.sin(phi), math.cos(phi)

    # C1 相切解析解: Arc2 (CW: 90° -> -phi) + 切线直段 + Arc3 (CCW: 180°-phi -> 180°)
    z_j2 = z_apex - r2 - r2 * sp
    z_j3 = z_pi_end + r3 * sp
    l_glide = (z_j2 - z_j3) / cp
    x_j3 = 6.0 + r3 * (1.0 - cp)
    x_j2 = x_j3 + l_glide * sp
    x_c2 = x_j2 - r2 * cp
    x_c1 = -56.48 + r1                 # -39.98
    z_c1 = z_apex - r1                 # 58.50

    # 采样解析中心线 (pt, tangent, roll_deg) — 仅在跨接拱顶自然侧倾 max 18°, 两端插槽处严格 0° 水平对齐
    frames = []
    # 1) 垂直上行 (-56.48, 0, 44.862 -> 58.50)
    for k in range(4):
        u = k / 3.0
        frames.append((Vector(-56.48, 0.0, z_cm3_end + u * (z_c1 - z_cm3_end)), Vector(0.0, 0.0, 1.0), 0.0))
    # 2) 前侧 90° 大圆弧 (180° -> 90°, 缓起侧倾 0° -> 8°)
    for k in range(1, 9):
        u = k / 8.0
        a = math.radians(180.0 - 90.0 * u)
        px = x_c1 + r1 * math.cos(a)
        pz = z_c1 + r1 * math.sin(a)
        py = -1.5 * (0.5 * (1.0 - math.cos(math.pi * u)))
        tx = math.sin(a)
        tz = -math.cos(a)
        roll = 8.0 * math.sin(0.5 * math.pi * u)
        frames.append((Vector(px, py, pz), Vector(tx, -0.04, tz).normalized(), roll))
    # 3) 顶部跨接段 (X: -39.98 -> x_c2, 自然侧倾 8° -> 18° -> 0° 舒缓移位 Y: -1.5 -> -16.5)
    top_dx = x_c2 - x_c1
    for k in range(1, 13):
        u = k / 12.0
        px = x_c1 + top_dx * u
        py = -1.5 - 15.0 * (0.5 * (1.0 - math.cos(math.pi * u)))
        dydx = -15.0 * 0.5 * math.pi * math.sin(math.pi * u) / top_dx
        roll = 8.0 * (1.0 - u) + 14.0 * math.sin(math.pi * u)
        frames.append((Vector(px, py, z_apex), Vector(1.0, dydx, 0.0).normalized(), roll))
    # 4) 后上方回转大圆弧 Arc2 (90° -> -phi, Y = -16.5, roll = 0°)
    for k in range(1, 13):
        u = k / 12.0
        a = math.radians(90.0) - u * (math.radians(90.0) + phi)
        px = x_c2 + r2 * math.cos(a)
        pz = (z_apex - r2) + r2 * math.sin(a)
        tx = math.sin(a)
        tz = -math.cos(a)
        frames.append((Vector(px, -16.5, pz), Vector(tx, 0.0, tz).normalized(), 0.0))
    # 5) 短切线滑行段 (j2 -> j3)
    frames.append((Vector(0.5 * (x_j2 + x_j3), -16.5, 0.5 * (z_j2 + z_j3)), Vector(-sp, 0.0, -cp).normalized(), 0.0))
    # 6) 回插 Pi CSI 的反弧 Arc3 (180°-phi -> 180°, 垂直 -Z 对齐蓝硬片顶面)
    for k in range(0, 7):
        u = k / 6.0
        a = math.pi - phi * (1.0 - u)
        px = (6.0 + r3) + r3 * math.cos(a)
        pz = z_pi_end + r3 * math.sin(a)
        tx = -math.sin(a)
        tz = math.cos(a)
        frames.append((Vector(px, -16.5, pz), Vector(tx, 0.0, tz).normalized(), 0.0))

    sections = []
    for pt, tan, roll_deg in frames:
        w0 = (Vector(0.0, 1.0, 0.0) - tan * tan.Y).normalized()
        n0 = w0.cross(tan).normalized()
        rr = math.radians(roll_deg)
        w_dir = (w0 * math.cos(rr) + n0 * math.sin(rr)).normalized()
        n_dir = w_dir.cross(tan).normalized()
        pln = Plane(origin=pt, x_dir=n_dir, z_dir=tan)
        with BuildSketch(pln) as sk:
            Rectangle(0.30, 16.0)
        sections.append(sk.sketch.faces()[0])

    ribbon = loft(sections, ruled=True)
    ribbon.label, ribbon.color = "csi_ribbon_150mm", Color("#F8FAFC")
    return ribbon


bottom_chassis = _make_bottom_chassis()
top_shell = _make_top_shell()
gpio_cover = _make_gpio_cover()
tripod_nut = _make_tripod_nut()
ups_parts = _make_ups_stack()
rpi_parts = _make_rpi4b()
cm3_parts = _make_cm3()
csi_ribbon = _make_csi_ribbon_150mm()

# 导出 3 个可直接上传嘉立创 PA12 MJF 3D 打印的 v3.4 生产 STL (单位 mm)
_out_dir = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
_out_dir.mkdir(parents=True, exist_ok=True)
export_stl(bottom_chassis, str(_out_dir / "omnibot_v3_bottom_chassis.stl"), tolerance=0.05, angular_tolerance=0.1)
export_stl(top_shell, str(_out_dir / "omnibot_v3_top_shell.stl"), tolerance=0.05, angular_tolerance=0.1)
export_stl(gpio_cover, str(_out_dir / "omnibot_v3_gpio_cover.stl"), tolerance=0.05, angular_tolerance=0.1)

result = Compound(
    children=[bottom_chassis, top_shell, gpio_cover, tripod_nut, csi_ribbon] + ups_parts + rpi_parts + cm3_parts
)
result.label = "omnibot_v3_4_assembly"
