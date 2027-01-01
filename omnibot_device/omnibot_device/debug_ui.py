"""Zero-CDN embedded web debug, live parameter tuning & screen calibration console served at /debug."""

LOGIN_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>OmniBot-Pi 调试台登录</title>
<style>
  :root { color-scheme: dark; }
  body {
    margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
    background: #0b1120; color: #e2e8f0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  }
  form {
    width: 100%; max-width: 360px; background: #0f172a; border: 1px solid #1e293b;
    border-radius: 12px; padding: 24px;
  }
  h1 { margin: 0 0 8px; font-size: 18px; }
  p { margin: 0 0 16px; font-size: 13px; color: #94a3b8; }
  input {
    width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: 8px;
    border: 1px solid #334155; background: #020617; color: #f8fafc; font-size: 14px;
    margin-bottom: 12px;
  }
  button {
    width: 100%; padding: 10px; border: 0; border-radius: 8px; cursor: pointer;
    background: #0284c7; color: #fff; font-size: 14px; font-weight: 600;
  }
  .err { color: #f87171; font-size: 12px; margin-bottom: 10px; display: none; }
</style>
</head>
<body>
  <form onsubmit="return doLogin(event)">
    <h1>OmniBot-Pi 调试台</h1>
    <p>请输入设备 AuthKey（也可直接通过 URL <code>?token=...</code> 打开）。</p>
    <div id="err" class="err">AuthKey 错误，请重试。</div>
    <input id="key" type="password" placeholder="输入 AuthKey" autofocus required/>
    <button type="submit">进入调试台</button>
  </form>
<script>
async function doLogin(e) {
  e.preventDefault();
  const token = document.getElementById("key").value.trim();
  const r = await fetch("/debug/login", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({token})
  });
  if (r.ok) {
    location.href = "/debug";
  } else {
    document.getElementById("err").style.display = "block";
  }
  return false;
}
</script>
</body>
</html>
"""

DEBUG_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>OmniBot-Pi · Daemon 调试台</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: #0b1120; color: #e2e8f0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    display: flex; flex-direction: column; align-items: center; padding: 14px;
  }
  header, .settings-panel, .alert, .warn-banner, .viewer, .calib-bar, .metrics, .hint { width: 100%; max-width: 1280px; }
  header {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 10px; margin-bottom: 10px;
  }
  h1 { margin: 0; font-size: 16px; font-weight: 600; }
  .controls { display: flex; flex-wrap: wrap; gap: 8px; }
  button, a.btn {
    background: #1e293b; color: #f1f5f9; border: 1px solid #334155;
    padding: 7px 12px; border-radius: 8px; cursor: pointer; font-size: 13px;
    text-decoration: none;
  }
  button:hover, a.btn:hover { background: #334155; }
  button.active { background: #0284c7; border-color: #38bdf8; color: #fff; }
  button.warn { background: #0f766e; border-color: #2dd4bf; color: #fff; }
  button.danger { background: #991b1b; border-color: #ef4444; color: #fff; font-weight: 600; }
  button.danger:hover { background: #b91c1c; }
  button:disabled { opacity: 0.55; cursor: not-allowed; }
  .settings-panel {
    background: #0f172a; border: 1px solid #1e293b; border-radius: 10px;
    padding: 12px 14px; margin-bottom: 10px;
  }
  .settings-grid {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 10px 14px;
    align-items: end;
  }
  .field label {
    display: flex; justify-content: space-between; font-size: 11px; color: #94a3b8; margin-bottom: 4px;
  }
  .field label span { color: #e2e8f0; font-variant-numeric: tabular-nums; }
  .field select, .field input[type="range"] { width: 100%; }
  .field select {
    background: #020617; color: #f8fafc; border: 1px solid #334155;
    border-radius: 6px; padding: 6px 8px; font-size: 13px;
  }
  .settings-actions {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    margin-top: 10px; padding-top: 8px; border-top: 1px solid #1e293b; flex-wrap: wrap;
  }
  .settings-msg { font-size: 12px; color: #38bdf8; }
  .alert {
    display: none; background: #7f1d1d; border: 1px solid #ef4444; color: #fecaca;
    padding: 10px 14px; border-radius: 8px; margin-bottom: 10px; font-size: 13px;
  }
  .warn-banner {
    display: none; background: #78350f; border: 1px solid #f59e0b; color: #fef3c7;
    padding: 10px 14px; border-radius: 8px; margin-bottom: 10px; font-size: 13px;
  }
  .calib-bar {
    display: none; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px;
    background: #0c4a6e; border: 1px solid #38bdf8; color: #e0f2fe;
    padding: 8px 12px; border-radius: 8px; margin-bottom: 10px; font-size: 13px;
  }
  .viewer {
    position: relative; background: #020617; border: 1px solid #1e293b;
    border-radius: 10px; overflow: hidden;
  }
  .viewer img { width: 100%; height: auto; display: block; }
  .viewer canvas {
    position: absolute; inset: 0; width: 100%; height: 100%;
    pointer-events: auto; cursor: pointer;
  }
  .viewer.calibrating canvas { cursor: crosshair; }
  .metrics {
    margin-top: 10px; display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px;
  }
  .card {
    background: #0f172a; border: 1px solid #1e293b; border-radius: 8px; padding: 8px 12px;
  }
  .label { font-size: 11px; color: #94a3b8; margin-bottom: 2px; }
  .val { font-size: 15px; font-weight: 600; color: #f8fafc; font-variant-numeric: tabular-nums; }
  .hint { margin-top: 8px; font-size: 12px; color: #64748b; }
  .modal {
    position: fixed; inset: 0; background: rgba(2, 6, 23, 0.85);
    display: none; align-items: center; justify-content: center; padding: 20px; z-index: 20;
  }
  .modal-box {
    max-width: 1100px; width: 100%; background: #0f172a; border: 1px solid #334155;
    border-radius: 12px; padding: 14px;
  }
  .modal-box img { width: 100%; height: auto; border-radius: 8px; margin-top: 8px; }
  .modal-head { display: flex; justify-content: space-between; align-items: center; font-size: 13px; }
</style>
</head>
<body>
  <header>
    <h1>OmniBot-Pi · omnibot-daemon 调试台（Stage 3）</h1>
    <div class="controls">
      <button id="btnRotate" onclick="cycleRotate()">旋转: 0°</button>
      <button id="btnGrid" class="active" onclick="toggleGrid()">对齐框: 开</button>
      <button id="btnAF" onclick="runAF()">全画幅 AF</button>
      <button id="btnCalib" onclick="toggleCalibMode()">标定屏幕四角</button>
      <button id="btnClearCalib" onclick="clearCalib()" style="display:none">清除标定</button>
      <button id="btnStill" class="warn" onclick="testCapture12MP()">高清试拍</button>
      <button id="btnReleaseAll" onclick="hidReleaseAll()">释放全键</button>
      <button id="btnEstop" class="danger" onclick="toggleEstop()">紧急急停 E-STOP</button>
      <a class="btn" id="btnSnap" href="/debug/snapshot.jpg" download="omnibot_snapshot.jpg">下载帧</a>
      <button onclick="logout()">登出</button>
    </div>
  </header>

  <section class="settings-panel">
    <div class="settings-grid">
      <div class="field">
        <label>预览分辨率</label>
        <select id="selPreviewSize" onchange="onPreviewSizeChange()">
          <option value="640x360">640 × 360 (满画幅 ≤56fps)</option>
          <option value="1280x720">1280 × 720 (满画幅 ≤56fps)</option>
          <option value="1920x1080" selected>1920 × 1080 (满画幅 ≤30fps)</option>
        </select>
      </div>
      <div class="field">
        <label>高清抓拍分辨率</label>
        <select id="selStillSize">
          <option value="2304x1296">2304 × 1296 (3MP)</option>
          <option value="4608x2592" selected>4608 × 2592 (12MP)</option>
        </select>
      </div>
      <div class="field">
        <label>预览帧率 <span id="lblFps">30 / 30 fps</span></label>
        <input id="rngFps" type="range" min="1" max="30" step="1" value="30" oninput="updateFpsLabel()"/>
      </div>
      <div class="field">
        <label>流画质 (JPEG) <span id="lblQ">80</span></label>
        <input id="rngQ" type="range" min="40" max="95" step="1" value="80" oninput="document.getElementById('lblQ').textContent=this.value"/>
      </div>
      <div class="field">
        <label>对焦模式</label>
        <select id="selAfMode" onchange="onAfModeChange()">
          <option value="continuous">智能防风箱连续 (continuous)</option>
          <option value="auto">单次定点锁焦 (auto)</option>
          <option value="manual">手动锁焦 (manual)</option>
        </select>
      </div>
      <div class="field">
        <label>对焦范围</label>
        <select id="selAfRange">
          <option value="normal" selected>常规 (normal · 12cm–∞)</option>
          <option value="macro">微距 (macro · 10–40cm)</option>
          <option value="full">全范围 (full · 10cm–∞)</option>
        </select>
      </div>
      <div class="field">
        <label>手动焦距（拖动实时生效） <span id="lblLp">2.50 D (≈40 cm)</span></label>
        <input id="rngLp" type="range" min="0" max="10" step="0.05" value="2.5" disabled oninput="onManualLpInput(this.value)"/>
      </div>
    </div>
    <div class="settings-actions">
      <span id="settingsMsg" class="settings-msg">点击画面任意位置可直接区域对焦（Tap-to-Focus）；切到 manual 后拖动焦距滑块实时生效。</span>
      <div class="controls">
        <button onclick="resetDefaults()">恢复默认</button>
        <button class="active" id="btnApply" onclick="applyCameraSettings()">应用参数</button>
      </div>
    </div>
  </section>

  <div id="alertBox" class="alert"></div>
  <div id="warnBox" class="warn-banner"></div>

  <div id="calibBar" class="calib-bar">
    <span id="calibText">请按顺序点击显示器四角：1 左上 → 2 右上 → 3 右下 → 4 左下（已选 0/4）</span>
    <div class="controls">
      <button onclick="autoCalib()">自动检测四角</button>
      <button onclick="clearCalib()">清除标定</button>
      <button onclick="undoPoint()">撤销</button>
      <button onclick="clearPoints()">清空</button>
      <button class="active" onclick="saveCalib()">保存标定</button>
    </div>
  </div>

  <div id="viewer" class="viewer">
    <img id="streamImg" src="/debug/stream.mjpg" alt="OmniBot live stream"/>
    <canvas id="overlay"></canvas>
  </div>

  <div class="metrics">
    <div class="card"><div class="label">预览帧率 / 编码</div><div class="val" id="mFps">--</div></div>
    <div class="card"><div class="label">当前分辨率</div><div class="val" id="mRes">--</div></div>
    <div class="card"><div class="label">对焦距离</div><div class="val" id="mDist">--</div></div>
    <div class="card"><div class="label">锐度 FocusFoM</div><div class="val" id="mFom">--</div></div>
    <div class="card"><div class="label">AF 状态</div><div class="val" id="mAf">--</div></div>
    <div class="card"><div class="label">UPS 电量 / 状态</div><div class="val" id="mBat">--</div></div>
    <div class="card"><div class="label">UPS 电压 / 电流</div><div class="val" id="mPower">--</div></div>
    <div class="card"><div class="label">SoC 温度 / 欠压</div><div class="val" id="mTemp">--</div></div>
    <div class="card"><div class="label">CH9329 HID</div><div class="val" id="mHid">--</div></div>
    <div class="card"><div class="label">屏幕标定</div><div class="val" id="mCalib">--</div></div>
  </div>

  <div class="hint">蓝框 = 90% 安全区（仅构图辅助），黄十字 = 画面中心，绿框 = 可选屏幕标定四边形（点「清除标定」可随时恢复完整视野），点击画面出现黄色对焦方框 `[ ]` = 区域自动对焦。</div>

  <div id="modal" class="modal" onclick="if(event.target===this)this.style.display='none'">
    <div class="modal-box">
      <div class="modal-head">
        <span id="modalMeta">高清试拍</span>
        <button onclick="document.getElementById('modal').style.display='none'">关闭</button>
      </div>
      <img id="modalImg" alt="capture preview"/>
    </div>
  </div>

<script>
const AF_MAP = {0: "Idle", 1: "对焦中...", 2: "已合焦", 3: "失焦"};
const ROTATES = [0, 90, 180, 270];
// Defense-in-depth: strip any residual ?token= from address bar; session uses HttpOnly cookie.
if (new URLSearchParams(location.search).has("token") && window.history && history.replaceState) {
  history.replaceState(null, "", location.pathname);
}

let state = {rotate: 0, rotateLocked: false, grid: true, lastLp: 2.5, afWindow: null, calibration: null, maxFpsBySize: {"640x360": 56, "1280x720": 56, "1920x1080": 30}};
let formInitialized = false;
let calibMode = false;
let points = [];
let lpTimer = null;
let lpInFlight = false;
let lpPending = null;
let streamNeedReload = false;
let lastReloadTs = 0;
let pollFailed = false;
let pollTimer = null;
let pollInFlight = false;

function reloadStream(force) {
  const now = Date.now();
  if (!force && now - lastReloadTs < 3000) return;
  lastReloadTs = now;
  document.getElementById("streamImg").src = "/debug/stream.mjpg?t=" + now;
}

document.getElementById("streamImg").addEventListener("error", () => {
  streamNeedReload = true;
  setTimeout(() => reloadStream(false), 2000);
});

function api(path, opts) {
  return fetch(path, opts);
}

function getMaxFpsForCurrentSize() {
  const key = document.getElementById("selPreviewSize").value;
  return state.maxFpsBySize[key] || 30;
}

function updateFpsLabel() {
  const rng = document.getElementById("rngFps");
  const maxFps = getMaxFpsForCurrentSize();
  document.getElementById("lblFps").textContent = rng.value + " / " + maxFps + " fps";
}

function onPreviewSizeChange() {
  const maxFps = getMaxFpsForCurrentSize();
  const rng = document.getElementById("rngFps");
  rng.max = String(maxFps);
  if (Number(rng.value) > maxFps) {
    rng.value = String(maxFps);
  }
  updateFpsLabel();
}

function updateLpLabel(val) {
  const v = parseFloat(val);
  const dist = v > 0.05 ? ("≈" + (100 / v).toFixed(0) + " cm") : "∞";
  document.getElementById("lblLp").textContent = v.toFixed(2) + " D (" + dist + ")";
}

async function pushManualLp(val) {
  if (lpInFlight) {
    lpPending = val;
    return;
  }
  lpInFlight = true;
  const msg = document.getElementById("settingsMsg");
  try {
    const r = await api("/debug/config", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({af_mode: "manual", lens_position: Number(val)}),
    });
    if (r.ok) {
      const v = Number(val);
      const dist = v > 0.05 ? ("≈" + (100 / v).toFixed(0) + " cm") : "∞";
      msg.textContent = `手动对焦实时生效：${v.toFixed(2)} D (${dist})`;
    }
  } finally {
    lpInFlight = false;
    if (lpPending !== null) {
      const next = lpPending;
      lpPending = null;
      pushManualLp(next);
    }
  }
}

function onManualLpInput(val) {
  updateLpLabel(val);
  clearTimeout(lpTimer);
  lpTimer = setTimeout(() => pushManualLp(val), 100);
}

function onAfModeChange() {
  const mode = document.getElementById("selAfMode").value;
  const lpEl = document.getElementById("rngLp");
  const isManual = (mode === "manual");
  lpEl.disabled = !isManual;
  if (isManual) {
    if (state.lastLp > 0.05) {
      lpEl.value = state.lastLp.toFixed(2);
      updateLpLabel(lpEl.value);
    }
    pushManualLp(lpEl.value);
  }
}

function syncFormFromCam(cam) {
  if (cam.presets && cam.presets.preview_max_fps) {
    state.maxFpsBySize = cam.presets.preview_max_fps;
  }
  if (cam.preview_size) {
    document.getElementById("selPreviewSize").value = cam.preview_size[0] + "x" + cam.preview_size[1];
  }
  if (cam.still_size) {
    document.getElementById("selStillSize").value = cam.still_size[0] + "x" + cam.still_size[1];
  }
  const maxFps = cam.max_fps || getMaxFpsForCurrentSize();
  const rngFps = document.getElementById("rngFps");
  rngFps.max = String(maxFps);
  rngFps.value = cam.target_fps;
  updateFpsLabel();
  document.getElementById("rngQ").value = cam.preview_quality;
  document.getElementById("lblQ").textContent = String(cam.preview_quality);
  document.getElementById("selAfMode").value = cam.af_mode;
  document.getElementById("selAfRange").value = cam.af_range;
  const lpVal = (cam.af_mode === "manual") ? cam.manual_lens_position : (cam.lens_position || cam.manual_lens_position || 2.5);
  document.getElementById("rngLp").value = lpVal;
  document.getElementById("rngLp").disabled = (cam.af_mode !== "manual");
  updateLpLabel(lpVal);
  formInitialized = true;
}

async function applyCameraSettings() {
  const btn = document.getElementById("btnApply");
  const msg = document.getElementById("settingsMsg");
  const [pw, ph] = document.getElementById("selPreviewSize").value.split("x").map(Number);
  const [sw, sh] = document.getElementById("selStillSize").value.split("x").map(Number);
  const payload = {
    preview_size: [pw, ph],
    still_size: [sw, sh],
    preview_fps: Number(document.getElementById("rngFps").value),
    preview_quality: Number(document.getElementById("rngQ").value),
    af_mode: document.getElementById("selAfMode").value,
    af_range: document.getElementById("selAfRange").value,
    lens_position: Number(document.getElementById("rngLp").value),
  };
  btn.disabled = true;
  msg.textContent = "正在应用参数...";
  try {
    const r = await api("/debug/config", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
    });
    const d = await r.json();
    if (!r.ok) {
      msg.textContent = "应用失败: " + (d.detail || JSON.stringify(d));
      return;
    }
    syncFormFromCam(d);
    msg.textContent = `已生效：${pw}×${ph} @ ${d.target_fps}fps · 画质 ${d.preview_quality} · 对焦 ${d.af_mode}/${d.af_range}`;
  } catch (e) {
    msg.textContent = "请求失败: " + e;
  } finally {
    btn.disabled = false;
    poll();
  }
}

async function resetDefaults() {
  document.getElementById("selPreviewSize").value = "1920x1080";
  document.getElementById("selStillSize").value = "4608x2592";
  document.getElementById("rngFps").max = "30";
  document.getElementById("rngFps").value = 30;
  updateFpsLabel();
  document.getElementById("rngQ").value = 80;
  document.getElementById("lblQ").textContent = "80";
  document.getElementById("selAfMode").value = "continuous";
  document.getElementById("selAfRange").value = "normal";
  document.getElementById("rngLp").disabled = true;
  await applyCameraSettings();
}

function renderButtons() {
  const rb = document.getElementById("btnRotate");
  rb.textContent = "旋转: " + state.rotate + "°" + (state.rotateLocked ? " (ENV)" : "");
  rb.title = state.rotateLocked
    ? "当前旋转角由环境变量 OMNIBOT_CAMERA_ROTATE 锁定，容器重启后将恢复环境变量值"
    : "点击切换旋转角（自动持久化至 /data/camera_config.json）";
  const g = document.getElementById("btnGrid");
  g.textContent = "对齐框: " + (state.grid ? "开" : "关");
  g.classList.toggle("active", state.grid);
}

function redrawCanvas() {
  const cv = document.getElementById("overlay");
  const rect = cv.getBoundingClientRect();
  cv.width = Math.max(1, Math.round(rect.width));
  cv.height = Math.max(1, Math.round(rect.height));
  const ctx = cv.getContext("2d");
  ctx.clearRect(0, 0, cv.width, cv.height);

  // Client-side alignment grid (zero backend CPU copy)
  if (state.grid) {
    ctx.strokeStyle = "rgba(186, 230, 253, 0.55)";
    ctx.lineWidth = 1;
    for (const f of [1/3, 2/3]) {
      ctx.beginPath(); ctx.moveTo(cv.width * f, 0); ctx.lineTo(cv.width * f, cv.height); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, cv.height * f); ctx.lineTo(cv.width, cv.height * f); ctx.stroke();
    }
    const mx = cv.width * 0.05, my = cv.height * 0.05;
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    ctx.strokeRect(mx, my, cv.width - 2 * mx, cv.height - 2 * my);
    const bl = 24;
    ctx.strokeStyle = "#4ade80";
    ctx.lineWidth = 3;
    for (const [cx, cy, sx, sy] of [
      [mx, my, 1, 1], [cv.width - mx, my, -1, 1],
      [mx, cv.height - my, 1, -1], [cv.width - mx, cv.height - my, -1, -1]
    ]) {
      ctx.beginPath();
      ctx.moveTo(cx + sx * bl, cy); ctx.lineTo(cx, cy); ctx.lineTo(cx, cy + sy * bl);
      ctx.stroke();
    }
    const cx = cv.width / 2, cy = cv.height / 2;
    ctx.strokeStyle = "#facc15";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx - 14, cy); ctx.lineTo(cx + 14, cy);
    ctx.moveTo(cx, cy - 14); ctx.lineTo(cx, cy + 14);
    ctx.stroke();
  }

  // Saved screen calibration quad (optional)
  if (!calibMode && state.calibration && state.calibration.corners_norm && state.calibration.corners_norm.length === 4) {
    const cn = state.calibration.corners_norm;
    ctx.strokeStyle = "#22c55e";
    ctx.lineWidth = 2;
    ctx.beginPath();
    cn.forEach((p, i) => {
      const x = p[0] * cv.width, y = p[1] * cv.height;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.closePath();
    ctx.stroke();
    cn.forEach((p, i) => {
      const x = p[0] * cv.width, y = p[1] * cv.height;
      ctx.fillStyle = "#22c55e";
      ctx.beginPath(); ctx.arc(x, y, 5, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#0b1120";
      ctx.font = "bold 10px sans-serif";
      ctx.fillText(String(i + 1), x - 3, y + 3);
    });
  }

  // Draw Tap-to-Focus reticle when active and not calibrating
  if (!calibMode && state.afWindow && state.afWindow.length === 2) {
    const fx = state.afWindow[0] * cv.width;
    const fy = state.afWindow[1] * cv.height;
    const bw = Math.max(44, Math.round(cv.width * 0.16));
    const bh = Math.max(44, Math.round(cv.height * 0.16));
    const x0 = fx - bw / 2, y0 = fy - bh / 2;
    const bl = 12;
    ctx.strokeStyle = "#facc15";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(x0, y0 + bl); ctx.lineTo(x0, y0); ctx.lineTo(x0 + bl, y0);
    ctx.moveTo(x0 + bw - bl, y0); ctx.lineTo(x0 + bw, y0); ctx.lineTo(x0 + bw, y0 + bl);
    ctx.moveTo(x0 + bw, y0 + bh - bl); ctx.lineTo(x0 + bw, y0 + bh); ctx.lineTo(x0 + bw - bl, y0 + bh);
    ctx.moveTo(x0 + bl, y0 + bh); ctx.lineTo(x0, y0 + bh); ctx.lineTo(x0, y0 + bh - bl);
    ctx.stroke();
    ctx.fillStyle = "rgba(250, 204, 21, 0.9)";
    ctx.beginPath();
    ctx.arc(fx, fy, 3, 0, Math.PI * 2);
    ctx.fill();
  }

  if (!points.length) return;
  ctx.strokeStyle = "#facc15";
  ctx.lineWidth = 2;
  ctx.beginPath();
  points.forEach((p, i) => {
    const x = p[0] * cv.width, y = p[1] * cv.height;
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  });
  if (points.length === 4) ctx.closePath();
  ctx.stroke();
  points.forEach((p, i) => {
    const x = p[0] * cv.width, y = p[1] * cv.height;
    ctx.fillStyle = "#facc15";
    ctx.beginPath();
    ctx.arc(x, y, 6, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#0b1120";
    ctx.font = "bold 11px sans-serif";
    ctx.fillText(String(i + 1), x - 3, y + 4);
  });
}

document.getElementById("overlay").addEventListener("click", async (e) => {
  const r = e.target.getBoundingClientRect();
  const x = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
  const y = Math.max(0, Math.min(1, (e.clientY - r.top) / r.height));
  if (calibMode) {
    if (points.length >= 4) return;
    points.push([x, y]);
    updateCalibText();
    redrawCanvas();
    return;
  }
  // Tap-to-Focus on any point in the live view
  state.afWindow = [x, y];
  redrawCanvas();
  const msg = document.getElementById("settingsMsg");
  msg.textContent = `区域对焦中... (${(x * 100).toFixed(0)}%, ${(y * 100).toFixed(0)}%)`;
  const resp = await api("/debug/af", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({x, y}),
  });
  if (resp.ok) {
    const cam = await resp.json();
    const dStr = cam.dist_cm ? (cam.dist_cm + " cm") : "∞";
    const msStr = (typeof cam.af_elapsed_ms === "number") ? ` · ${cam.af_elapsed_ms}ms` : "";
    const shStr = (typeof cam.sharpness === "number") ? ` · 锐度=${Math.round(cam.sharpness).toLocaleString()}` : "";
    const fbStr = cam.roi_fallback ? ` [${cam.roi_fallback}]` : "";
    if (cam.low_texture) {
      msg.textContent = `⚠ 低纹理区域（白墙/纯色），保持 ${cam.lens_position} D (≈${dStr})${msStr}`;
    } else {
      msg.textContent = `已智能对焦：${cam.lens_position} D (≈${dStr})${shStr} · FoM=${(cam.focus_fom || 0).toLocaleString()}${msStr}${fbStr}`;
    }
    if (cam.af_mode === "manual") syncFormFromCam(cam);
    poll();
  } else {
    msg.textContent = "区域对焦失败";
  }
});

function updateCalibText() {
  document.getElementById("calibText").textContent =
    "请按顺序点击显示器四角：1 左上 → 2 右上 → 3 右下 → 4 左下（已选 " + points.length + "/4）";
}

function toggleCalibMode() {
  calibMode = !calibMode;
  document.getElementById("btnCalib").classList.toggle("active", calibMode);
  document.getElementById("viewer").classList.toggle("calibrating", calibMode);
  document.getElementById("calibBar").style.display = calibMode ? "flex" : "none";
  redrawCanvas();
}

function undoPoint() { points.pop(); updateCalibText(); redrawCanvas(); }
function clearPoints() { points = []; updateCalibText(); redrawCanvas(); }

async function saveCalib() {
  if (points.length !== 4) { alert("请先点满 4 个角"); return; }
  const r = await api("/v1/vision/calibrate", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({mode: "manual", corners: points})
  });
  const d = await r.json();
  if (!r.ok) { alert("保存失败: " + JSON.stringify(d)); return; }
  points = [];
  toggleCalibMode();
  poll();
}

async function clearCalib() {
  const r = await api("/v1/vision/calibration", {method: "DELETE"});
  if (!r.ok) { alert("清除标定失败"); return; }
  points = [];
  redrawCanvas();
  document.getElementById("settingsMsg").textContent = "已清除屏幕标定，恢复完整物理视野输出。";
  poll();
}

async function autoCalib() {
  const r = await api("/v1/vision/calibrate", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({mode: "auto"})
  });
  const d = await r.json();
  if (!r.ok) { alert("自动检测未找到清晰屏幕四角，请手动点选 4 角。"); return; }
  points = d.calibration.corners_norm;
  updateCalibText();
  redrawCanvas();
  poll();
}

async function cycleRotate() {
  const idx = ROTATES.indexOf(state.rotate);
  const next = ROTATES[(idx + 1) % ROTATES.length];
  await api("/debug/config", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({rotate: next})});
  const msg = document.getElementById("settingsMsg");
  msg.textContent = state.rotateLocked
    ? "已临时切换旋转；注意环境变量 OMNIBOT_CAMERA_ROTATE 已设置，容器重启后将按环境变量恢复。"
    : "旋转角度已保存至 /data/camera_config.json（重启后自动保留）。";
  poll();
}

async function toggleGrid() {
  await api("/debug/config", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({grid: !state.grid})});
  poll();
}

async function runAF() {
  const b = document.getElementById("btnAF");
  b.disabled = true; b.textContent = "对焦中...";
  state.afWindow = null;
  redrawCanvas();
  try {
    const r = await api("/debug/af", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({})});
    if (r.ok) {
      const cam = await r.json();
      const dStr = cam.dist_cm ? (cam.dist_cm + " cm") : "∞";
      const msStr = (typeof cam.af_elapsed_ms === "number") ? ` · ${cam.af_elapsed_ms}ms` : "";
      const shStr = (typeof cam.sharpness === "number") ? ` · 锐度=${Math.round(cam.sharpness).toLocaleString()}` : "";
      document.getElementById("settingsMsg").textContent = cam.low_texture
        ? `⚠ 低纹理画面，保持 ${cam.lens_position} D (≈${dStr})${msStr}`
        : `已全画幅智能对焦：${cam.lens_position} D (≈${dStr})${shStr}${msStr}`;
      if (cam.af_mode === "manual") syncFormFromCam(cam);
    }
  } finally {
    b.disabled = false; b.textContent = "全画幅 AF"; poll();
  }
}

async function testCapture12MP() {
  const b = document.getElementById("btnStill");
  b.disabled = true; b.textContent = "抓拍中...";
  try {
    const r = await api("/v1/vision/capture", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({rectify: true, highres: true, max_width: 1280})
    });
    const d = await r.json();
    if (!r.ok) { alert("抓拍失败: " + JSON.stringify(d)); return; }
    document.getElementById("modalImg").src = "data:image/jpeg;base64," + d.image_b64;
    document.getElementById("modalMeta").textContent =
      `frame_id=${d.frame_id} · 原图 ${d.orig_width}×${d.orig_height} · 矫正=${d.rectified ? "是" : "否"} · 耗时 ${d.elapsed_ms}ms`;
    document.getElementById("modal").style.display = "flex";
  } finally {
    b.disabled = false; b.textContent = "高清试拍"; poll();
  }
}

async function logout() {
  await api("/debug/logout", {method: "POST"});
  location.href = "/debug";
}

let estopActive = false;

async function hidReleaseAll() {
  const r = await api("/v1/hid/release_all", {method: "POST"});
  const msg = document.getElementById("settingsMsg");
  msg.textContent = r.ok ? "已发送键鼠全零释放帧。" : "释放全键失败。";
  poll();
}

async function toggleEstop() {
  const msg = document.getElementById("settingsMsg");
  if (!estopActive) {
    const r = await api("/v1/system/estop", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({reason: "debug_ui_button"}),
    });
    msg.textContent = r.ok ? "已触发紧急急停 E-STOP：全部键鼠已释放并锁定写入。" : "触发急停失败。";
  } else {
    const r = await api("/v1/system/estop/clear", {method: "POST"});
    msg.textContent = r.ok ? "已解除 E-STOP 锁定，HID 控制恢复正常。" : "解除急停失败。";
  }
  poll();
}

async function poll() {
  try {
    const r = await api("/debug/status");
    if (r.status === 401) { location.href = "/debug"; return; }
    const d = await r.json();
    const cam = d.camera;
    if (pollFailed || streamNeedReload || (cam.online && cam.stream_clients === 0)) {
      reloadStream(false);
      pollFailed = false;
      streamNeedReload = false;
    }
    state.rotate = cam.rotate;
    state.rotateLocked = Boolean(cam.rotate_locked_by_env);
    state.grid = cam.grid;
    state.afWindow = cam.af_window_norm || null;
    state.calibration = cam.calibration || null;
    if (cam.lens_position > 0.05) state.lastLp = cam.lens_position;
    if (!formInitialized) syncFormFromCam(cam);
    renderButtons();
    redrawCanvas();
    document.getElementById("btnClearCalib").style.display = cam.calibrated ? "inline-block" : "none";

    const hid = d.hid || {};
    estopActive = Boolean(hid.estop_active);
    const estopBtn = document.getElementById("btnEstop");
    if (estopActive) {
      estopBtn.textContent = "解除 E-STOP";
      estopBtn.classList.remove("danger");
      estopBtn.classList.add("warn");
    } else {
      estopBtn.textContent = "紧急急停 E-STOP";
      estopBtn.classList.remove("warn");
      estopBtn.classList.add("danger");
    }

    const ab = document.getElementById("alertBox");
    if (estopActive) {
      ab.style.display = "block";
      ab.textContent = "⛔ E-STOP 急停已激活（原因: " + (hid.estop_reason || "manual") + "），所有 HID 写入已被锁定，请点击右上角「解除 E-STOP」恢复。";
    } else if (cam.watchdog_alert) {
      ab.style.display = "block";
      ab.textContent = "⚠ 摄像头告警: " + cam.watchdog_alert;
    } else {
      ab.style.display = "none";
    }

    const wb = document.getElementById("warnBox");
    if (cam.calibration_rotate_mismatch && cam.calibration) {
      wb.style.display = "block";
      wb.textContent = "⚠ 当前旋转角 (" + cam.rotate + "°) 与屏幕标定时的旋转角 (" + cam.calibration.rotate + "°) 不一致，透视矫正框已错位。请重新标定或点「清除标定」。";
    } else {
      wb.style.display = "none";
    }

    const encTag = cam.encoder_mode === "hw_v4l2_mjpeg" ? "HW" : (cam.encoder_mode || "--");
    document.getElementById("mFps").textContent = cam.fps + "/" + cam.target_fps + " · " + encTag;
    document.getElementById("mRes").textContent = cam.preview_size[0] + "×" + cam.preview_size[1];
    document.getElementById("mDist").textContent = cam.dist_cm ? (cam.dist_cm + " cm") : "∞";
    document.getElementById("mFom").textContent = (cam.focus_fom || 0).toLocaleString();
    document.getElementById("mAf").textContent = (AF_MAP[cam.af_state] || String(cam.af_state)) + " (" + cam.af_mode + ")";

    const ups = d.ups || {};
    const stMap = {charging: "充电中", discharging: "放电中", full_or_idle: "满电"};
    document.getElementById("mBat").textContent = ups.online
      ? (ups.battery_pct + "% · " + (stMap[ups.state] || ups.state))
      : "离线";
    document.getElementById("mPower").textContent = ups.online
      ? (ups.bus_v + "V / " + (ups.current_a >= 0 ? "+" : "") + ups.current_a + "A")
      : "--";

    const th = d.thermals || {};
    document.getElementById("mTemp").textContent =
      (th.soc_temp_c != null ? th.soc_temp_c + "°C" : "--") + " / " + (th.throttled || "--");

    const mHidEl = document.getElementById("mHid");
    if (estopActive) {
      mHidEl.textContent = "E-STOP 锁定";
      mHidEl.style.color = "#f87171";
    } else {
      mHidEl.textContent = hid.online
        ? (hid.usb_connected ? "已连目标机 (" + hid.chip_version + ")" : "未插目标机")
        : "离线";
      mHidEl.style.color = "";
    }

    const mc = document.getElementById("mCalib");
    if (cam.calibrated) {
      if (cam.calibration_rotate_mismatch) {
        mc.textContent = "已标定 (" + cam.calibration.source + " · ⚠ 旋转失配)";
        mc.style.color = "#fbbf24";
      } else {
        mc.textContent = "已标定 (" + cam.calibration.source + ")";
        mc.style.color = "";
      }
    } else {
      mc.textContent = "未标定";
      mc.style.color = "";
    }
  } catch (e) {
    pollFailed = true;
    streamNeedReload = true;
  } finally {
    pollInFlight = false;
  }
}

async function schedulePoll() {
  if (!pollInFlight) {
    pollInFlight = true;
    await poll();
  }
  pollTimer = setTimeout(schedulePoll, 1500);
}

window.addEventListener("resize", redrawCanvas);
schedulePoll();
</script>
</body>
</html>
"""
