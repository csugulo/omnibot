---
name: omnibot
description: >-
  Control a physical target PC out-of-band using OmniBot-Pi (`omnibot` MCP server):
  observe displays or real-world scenes with Camera Module 3 + optional local OCR,
  enter firmware/BIOS menus, and send USB HID keyboard/mouse inputs via CH9329.
---

# OmniBot-Pi 通用操作指南（v3.2）

`omnibot` MCP 暴露 **15 个工具**。无需先翻查外部 Schema 文件，直接按下方速查表调用工具。

## 1. 全量工具速查表（15 / 15）

| 工具 | 作用 | 核心参数 / 默认值 |
| :--- | :--- | :--- |
| `omni_discover` | 局域网探测设备（mDNS / 指定 URL） | `urls?: string[]`, `timeout_s=2.5` |
| `omni_health` | 查询摄像头、HID/LED/E-STOP、UPS、温度 | `{}` |
| `omni_capture` | 抓拍画面（支持高清与本地 OCR） | `highres=false`, `rectify=false`, `ocr=false`, `ocr_mode="general"\|"screen"`, `ocr_roi?: [x,y,w,h]` |
| `omni_focus` | 光学局部/全局单次或连续对焦（防 LCD 抽风箱） | `action="auto"\|"manual"\|"continuous"\|"status"`, `x?, y?`（`[0..1]` 归一化坐标）, `box_ratio=0.16`, `af_range="normal"\|"macro"\|"full"`, `lens_position?` |
| `omni_zoom` | 从缓存高清帧一次裁切 1–6 个局部 ROI | 单框 `x,y,w,h` **或** `boxes:[{x,y,w,h}]`（互斥），`frame_id?`, `ocr=false`, `ocr_mode="general"` |
| `omni_wait_stable` | 轮询等待画面变化并稳定后返回帧 | `timeout_ms=4000`, `poll_interval_ms=120`, `min_wait_ms=0`, `rectify=true`, `ocr=false` |
| `omni_calibrate_screen` | 管理屏幕四角透视标定（Homography） | `action: "status"\|"auto"\|"manual"\|"clear"`, `corners?: [[x,y]×4]` |
| `omni_run_sequence` | **首选**：在树莓派本地一次执行多步键鼠/等待 | `steps: [{op, ...}]`（1–32 步）, `ensure_caps_lock_off=true`, `capture_after=true`, `ocr=false`, `ocr_mode="screen"` |
| `omni_press_keys` | 单步按键 / 组合键（支持别名与 L2 确认） | `keys: string[]`, `modifiers?: string[]`, `hold_ms=50`, `repeat=1`, `confirm_token?`, `wait_after_ms=0`, `capture_after=false`, `ocr=false` |
| `omni_type_text` | US QWERTY 键盘输入 ASCII 文本（≤2048 字） | `text`, `interval_ms=10`, `press_enter=false`, `ensure_caps_lock_off=true`, `wait_after_ms=0`, `capture_after=false`, `ocr=false` |
| `omni_mouse_rel` | 相对鼠标移动（自动分包）、点击/拖动/滚轮 | `dx=0`, `dy=0`, `buttons?: ["left"\|"right"\|"middle"]`, `click?`, `wheel=0`, `wait_after_ms=0`, `capture_after=false`, `ocr=false` |
| `omni_mouse_abs` | 绝对坐标 `[0..1]` 鼠标定位、点击/拖动/滚轮 | `x`, `y`, `buttons?`, `click?`, `wheel=0`, `wait_after_ms=0`, `capture_after=false`, `ocr=false` |
| `omni_spam_key` | 高频交替连按非破坏键抢占 BIOS/UEFI 窗口 | `keys=["f2","delete"]`, `duration_ms=12000`, `stop_on_stable=false`, `capture_after=true` |
| `omni_release_all` | 立即发送全零释放帧（E-STOP 下也可用） | `{}` |
| `omni_estop` | 紧急急停锁定 / 解除（拦截后续写入返 `423`） | `action: "trigger"\|"clear"`, `reason="mcp_estop"` |

> `omni_run_sequence` 的 `steps[]` 支持 `op`：`keys`、`type_text`、`mouse_rel`、`mouse_abs`、`sleep`（`ms`）、`wait_stable`、`release_all`。按键名支持 `win/left_gui`、`ctrl/left_ctrl`、`alt/left_alt`、`shift/left_shift`、`equal/=`、`minus/-`、`spacebar/space`、`caps_lock/capslock` 等常见别名。

## 2. 跨场景通用操作原则

1. **按场景选视觉与 OCR 模式（真实世界 vs 电脑屏幕）**
   - **真实世界 / 通用场景**：`ocr: false` 获取自然原图；需识别纸张、标牌、白板等自然文字时传 `ocr: true, ocr_mode: "general"`（不做屏幕拉直与强制反色）。
   - **电脑屏幕 / 终端 / 固件界面**：导航/粗确认用 `highres: false`；读密集文字直接用 `highres: true, ocr: true, ocr_mode: "screen"`（仅对内部 OCR 灰度副本反色与屏幕检测，原始彩图不篡改）。`ocr.text` 已清晰可靠时直接采信，仅在字符存疑或需要局部细节时结合 `omni_zoom`（可复用返回的 `ocr.screen_box`）二次核验。
   - **景深切换 / 明显虚焦**：若画面失焦或在前景实物与屏幕间切换景深，先在有纹理目标区域调用 `omni_focus(x, y)`，再执行 `omni_capture(highres=true)`。
2. **合并确定性动作序列，压低往返轮次**
   - 把因果确定的连续键鼠与等待合并到单次 `omni_run_sequence`，不要在 `omni_run_sequence(capture_after=true)` 后立刻冗余调 `omni_capture`。
   - 填写输入框/命令行直接带 `press_enter: true` 提交；已知需要读字时直接一次 `highres: true` 抓拍；`interval_ms: 10` 为最快稳定串口节奏，无需人为放慢。
3. **跨系统输入法（IME）与串口卫生**
   - USB HID 仅能读 CapsLock/NumLock 等指示灯，**无法探测 OS 当前中/英输入法**。
   - 不要专门发探测字符浪费轮次；若怀疑处于非 ASCII 输入法，可在同一批处理前先发取消/切换键，或仅在画面出现候选框/乱码时单次恢复重发；通过 `9600 bps` 物理串口发送命令时保持文本简洁。
4. **避免 `sleep` + `wait_stable` 叠睡**：需要异步启动缓冲时直接使用 `wait_stable.min_wait_ms`，不要在前面再叠数秒固定 `sleep`。
5. **固件 / 启动窗口抓取**：使用 `omni_spam_key` 搭配非破坏性按键与 `stop_on_stable: true`。
6. **高频闭环调度**：支持子代理的宿主可将多轮“观察-键鼠”执行闭环委派给轻量低延迟模型，同时严格遵守下方安全红线。
7. **非幂等异常排查克制**：单次键鼠写请求若异常断开/超时，先观察画面或查 `omni_health` 判断是否已生效，避免盲目重放造成双倍输入。

## 3. 安全红线

1. **L2 二次确认**：`F10` / `Ctrl+Alt+Del` / `Alt+F4` 会被设备端拦截（批处理预检直接返回 `409`，零按键发出）；必须向人类展示当前画面与动作摘要并获明确同意后，才可单独调用 `omni_press_keys`（携带 `confirm_token`）。
2. **禁止代过人机验证**：遇到滑块、点选、拼图、长按或 Turnstile/reCAPTCHA，立即停止交由人工完成。
3. **收尾与急停**：任务结束前调用 `omni_release_all`；发生失控风险立刻 `omni_estop(action="trigger")`。
4. **隐私卫生**：绝不把明文密码、PIN 或 AuthKey 写入仓库、文档、记忆或总结。
