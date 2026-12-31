const $ = (s) => document.querySelector(s);
const state = {
  singer: '默认歌手', mode: 'simple', createMode: 'single',
  profile: null, melody: null, title: '鲸落之前',
  recorder: null, chunks: [], timer: null, sec: 0,
  work: null, creationMode: 'fresh', reference: null,
};
const LABEL_KEY = { '舒适': 'green', '可用': 'amber', '吃力': 'coral', '危险': 'red' };
const NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const noteOf = (m) => NOTE_NAMES[((m % 12) + 12) % 12] + (Math.floor(m / 12) - 1);
const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

async function api(path, body) {
  const opt = body === undefined
    ? { method: 'GET' }
    : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}
function toast(msg, ms = 4200) {
  const el = $('#toast'); el.textContent = msg; el.hidden = false;
  clearTimeout(el._t); el._t = setTimeout(() => (el.hidden = true), ms);
}
function goto(step) {
  // 懒人模式会盖住所有面板：点导航时自动退出懒人模式，保证随时能切回完整工作台
  if (document.body.dataset.lazy === 'on') setLazy(false, true);
  document.querySelectorAll('.nav-btn,#mobile-nav button[data-step]').forEach((b) => b.classList.toggle('active', b.dataset.step === step));
  document.querySelectorAll('.panel').forEach((p) => p.classList.toggle('active', p.id === 'step-' + step));
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

/* 设备模式：桌面完整工作台 / 移动精简工作流 */
function setDevice(mode) {
  document.body.dataset.device = mode;
  localStorage.setItem('va_device', mode);
  document.querySelectorAll('#device-toggle button').forEach((b) => b.classList.toggle('active', b.dataset.device === mode));
  $('#mobile-hint').textContent = t('mobile.hint');
  $('#drawer-hint').textContent = t('mobile.hint');
}
function initDevice() {
  const saved = localStorage.getItem('va_device');
  setDevice(saved || (window.innerWidth < 760 ? 'mobile' : 'desktop'));
  $('#device-toggle').addEventListener('click', (e) => {
    const b = e.target.closest('[data-device]'); if (b) setDevice(b.dataset.device);
  });
  $('#mobile-more-btn').onclick = () => ($('#mobile-drawer').hidden = false);
  $('#drawer-close').onclick = () => ($('#mobile-drawer').hidden = true);
  $('#mobile-drawer').onclick = (e) => { if (e.target.id === 'mobile-drawer') $('#mobile-drawer').hidden = true; };
  $('#switch-desktop').onclick = () => { setDevice('desktop'); $('#mobile-drawer').hidden = true; goto('report'); };
  $('#mobile-drawer').addEventListener('click', (e) => {
    const b = e.target.closest('[data-step]');
    if (b) { setDevice('desktop'); $('#mobile-drawer').hidden = true; goto(b.dataset.step); }
  });
}
function esc(s) {
  return String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

/* 主题 */
function setTheme(name) {
  document.documentElement.dataset.theme = name;
  localStorage.setItem('va_theme', name);
  document.querySelectorAll('.swatch').forEach((b) => b.classList.toggle('active', b.dataset.theme === name));
  document.querySelectorAll('.swatch').forEach((b) => {
    b.title = (THEME_NAMES[vaLang] || THEME_NAMES.zh)[b.dataset.theme] || b.dataset.theme;
  });
  if (state.profile) renderReport(state.profile);
}
function initTheme() {
  const saved = localStorage.getItem('va_theme') || 'abyss';
  setTheme(saved);
  $('#theme-picker').addEventListener('click', (e) => {
    const b = e.target.closest('.swatch'); if (b) setTheme(b.dataset.theme);
  });
}

/* 环境状态 */
async function loadEnv() {
  try {
    const info = await api('/api/env/info');
    const badge = $('#env-badge');
    badge.textContent = info.is_dev ? 'DEV' : 'PROD';
    badge.classList.toggle('dev', info.is_dev);
    badge.title = `${info.env} · ${info.data_dir} · :${info.port}`;
    if ($('#app-version')) $('#app-version').textContent = 'v' + (info.version || '1.0.0');
  } catch (e) { /* ignore */ }
}
async function loadCaps() {
  const data = await api('/api/comfy/capabilities');
  const st = $('#comfy-status');
  st.className = 'pill ' + (data.comfy.online ? 'on' : 'off');
  st.querySelector('span:last-child').textContent = data.comfy.online
    ? `${t('status.online')} · ${data.capabilities.filter((c) => c.ready && c.mode === 'local').length} local`
    : t('status.offline');
  $('#cap-list').innerHTML = data.capabilities.map((c) =>
    `<div class="cap"><span class="${c.ready ? 'ok' : 'no'}">${c.ready ? '●' : '○'} ${esc(c.label)}</span>` +
    `<small>${t(c.mode === 'local' ? 'tag.local' : 'tag.partner')}${c.note ? ' · ' + esc(c.note) : ''}</small></div>`
  ).join('');
}
async function loadLyricStatus() {
  try {
    const s = await api('/api/lyric/status');
    const w = s.whisper, sl = s.songlrc;
    $('#lyric-status').textContent = `SongLRC ${sl.core_nodes_ok ? 'OK' : '-'} · small ${w.small_ready ? 'OK' : '-'} · medium ${w.medium_local_ready ? 'OK' : '-'}`;
    $('#align-model').querySelector('option[value="medium"]').disabled = !w.medium_local_ready;
  } catch (e) { $('#lyric-status').textContent = '—'; }
}
async function loadPresets() {
  const { presets } = await api('/api/presets');
  const opts = Object.entries(presets).map(([k, v]) => `<option value="${k}">${esc(v.label)}</option>`).join('');
  $('#style').innerHTML = opts;
  if ($('#arr-style')) $('#arr-style').innerHTML = opts;
}
async function loadProtocol() {
  const p = await api('/api/protocol?mode=' + state.mode);
  const steps = vaLang === 'en' ? p.steps.map(protocolStep) : p.steps;
  $('#protocol-meta').textContent = `${p.total_minutes} min · ${p.steps.length}`;
  $('#protocol-list').innerHTML = steps.map((s, i) =>
    `<li><div class="p-title"><span>${i + 1}. ${esc(s.title)}</span><small>${s.target_sec}s</small></div><p>${esc(s.hint)}</p></li>`
  ).join('') + (vaLang === 'en'
    ? ['Close to the mic, no accompaniment or fan noise.', 'Sing honestly — the point where it gets hard is the most useful data.', 'Record in parts and merge, or use live recording.']
    : p.tips).map((x) => `<li class="dashed"><p>${esc(x)}</p></li>`).join('');
}
async function refreshProfiles() {
  const { profiles } = await api('/api/profiles');
  $('#foot-profiles').textContent = `${t('foot.profiles')}: ${profiles.length ? profiles.join(' / ') : '—'}`;
}

/* 采样 */
function startTimer() {
  state.sec = 0; $('#rec-time').textContent = '00:00';
  state.timer = setInterval(() => {
    state.sec++;
    $('#rec-time').textContent = `${String(Math.floor(state.sec / 60)).padStart(2, '0')}:${String(state.sec % 60).padStart(2, '0')}`;
  }, 1000);
}
async function analyzeFile(file) {
  state.singer = $('#singer').value.trim() || '默认歌手';
  $('#progress').hidden = false;
  try {
    const b64 = await new Promise((resolve, reject) => {
      const rd = new FileReader(); rd.onload = () => resolve(rd.result); rd.onerror = reject;
      rd.readAsDataURL(file);
    });
    const result = await api('/api/analyze', { singer: state.singer, mode: state.mode, filename: file.name, audio_b64: b64 });
    if (!result.analysis.ok) { toast(result.analysis.error || 'Analysis failed'); return; }
    state.profile = result;
    renderReport(result);
    await refreshProfiles();
    toast(vaLang === 'en' ? 'Voice profile ready' : '采样分析完成，已生成声域档案');
    goto('report');
  } catch (e) { toast((vaLang === 'en' ? 'Error: ' : '分析出错：') + e.message, 6500); }
  finally { $('#progress').hidden = true; }
}

/* 报告 */
function renderReport(profile) {
  const a = profile.analysis;
  $('#report-empty').hidden = true; $('#report-body').hidden = false;
  $('#create-empty').hidden = true; $('#create-body').hidden = false;
  $('#metrics').innerHTML = [
    [t('metric.comfort'), a.comfortable_range, t('metric.comfort.sub')],
    [t('metric.usable'), a.usable_range, t('metric.usable.sub')],
    [t('metric.passaggio'), a.passaggio ? a.passaggio.name : '—', t('metric.passaggio.sub')],
    [t('metric.duration'), `${a.duration_sec}s`, `${a.voiced_frames} frames`],
  ].map(([l, v, s]) => `<div class="metric"><label>${l}</label><strong>${esc(v)}</strong><small>${esc(s)}</small></div>`).join('');
  $('#summary').textContent = a.summary + (a.transpose_hint ? ' ' + a.transpose_hint : '');
  $('#keys').innerHTML = '<div class="keys">' + a.recommended_keys.map((k, i) =>
    `<div class="key-row"><span>${i + 1}. ${esc(k.key)}</span><small>${(k.score * 100).toFixed(1)}</small></div>`).join('') + '</div>';
  $('#key-select').innerHTML = `<option value="">${t('opt.autokeys')}</option>`
    + (a.recommended_keys || []).map((k) => `<option value="${esc(k.key)}">${esc(k.key)}</option>`).join('');
  drawHeatmap(a);
  initChart(profile);
}
function drawHeatmap(a) {
  const cv = $('#heatmap'); if (!cv || !cv.clientWidth) return;
  const dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, h = 190;
  cv.width = w * dpr; cv.height = h * dpr;
  const ctx = cv.getContext('2d'); ctx.scale(dpr, dpr);
  const color = {
    green: cssVar('--green') || '#6fd3a8', amber: cssVar('--amber') || '#f0bf75',
    coral: cssVar('--coral') || '#ef8679', red: cssVar('--red') || '#9e4b54',
    grid: cssVar('--grid') || '#223349', muted: cssVar('--muted') || '#8299b1',
    accent: cssVar('--accent') || '#6cc7e8',
  };
  ctx.clearRect(0, 0, w, h);
  const lo = 36, hi = 84, n = hi - lo + 1, pad = 22, bw = (w - pad * 2) / n;
  const maxShare = Math.max(0.02, ...Object.values(a.per_note).map((x) => x.share));
  ctx.strokeStyle = color.grid; ctx.lineWidth = 1;
  [0.25, 0.5, 0.75].forEach((p) => {
    const y = 20 + (h - 52) * p;
    ctx.beginPath(); ctx.moveTo(pad, y); ctx.lineTo(w - pad, y); ctx.stroke();
  });
  for (let m = lo; m <= hi; m++) {
    const info = a.per_note[noteOf(m)], x = pad + (m - lo) * bw;
    if (info) {
      const bh = Math.max(6, (h - 62) * (0.25 + 0.75 * Math.min(1, info.share / maxShare)));
      ctx.globalAlpha = info.label === '危险' ? 0.38 : 0.94;
      ctx.fillStyle = color[LABEL_KEY[info.label]] || color.accent;
      const r = Math.min(3, bw / 2);
      ctx.beginPath(); ctx.roundRect(x + 1, h - 32 - bh, Math.max(2, bw - 2), bh, [r, r, 0, 0]); ctx.fill();
      ctx.globalAlpha = 1;
    }
    if (m % 12 === 0) { ctx.fillStyle = color.muted; ctx.font = '10px ui-monospace,monospace'; ctx.fillText(noteOf(m), x, h - 10); }
  }
  const pm = a.passaggio ? a.passaggio.midi : null;
  if (pm !== null) {
    const x = pad + (pm - lo + 0.5) * bw;
    ctx.strokeStyle = color.amber; ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(x, 8); ctx.lineTo(x, h - 32); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = color.amber; ctx.font = '10px sans-serif';
    ctx.fillText(`${vaLang === 'en' ? 'Break' : '换声点'} ${a.passaggio.name}`, Math.min(x + 4, w - 92), 18);
  }
}
/* 分层图表 + 时间轴 + 渐进加载 */
const chartState = { singer: null, span: 30, start: 0, duration: 0, data: null, cache: {}, timer: null, reqId: 0, bound: false };
function fmtTime(s) { const m = Math.floor(s / 60), x = Math.floor(s % 60); return `${m}:${String(x).padStart(2, '0')}`; }
function setupCanvas(cv, h) {
  if (!cv || !cv.clientWidth) return null;
  const dpr = window.devicePixelRatio || 1, w = cv.clientWidth;
  if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
    cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
  }
  const ctx = cv.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return { ctx, w, h };
}
function bindChartControls() {
  if (chartState.bound) return;
  chartState.bound = true;
  document.querySelectorAll('#chart-span button').forEach((b) => {
    b.onclick = () => {
      document.querySelectorAll('#chart-span button').forEach((x) => x.classList.toggle('active', x === b));
      const v = b.dataset.span;
      chartState.span = v === 'all' ? chartState.duration : Math.min(Number(v), chartState.duration);
      chartState.start = Math.min(chartState.start, Math.max(0, chartState.duration - chartState.span));
      loadChartWindow();
    };
  });
  const slide = $('#chart-slider');
  if (slide) slide.oninput = () => {
    const ratio = Number(slide.value) / 1000;
    chartState.start = ratio * Math.max(0, chartState.duration - chartState.span);
    clearTimeout(chartState.timer);
    chartState.timer = setTimeout(loadChartWindow, 90);
  };
  const mini = $('#chart-mini');
  if (mini) {
    const pick = (e) => {
      if (!chartState.data) return;
      const r = mini.getBoundingClientRect(), ratio = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
      chartState.start = Math.max(0, Math.min(chartState.duration - chartState.span,
        ratio * chartState.duration - chartState.span / 2));
      syncSlider(); loadChartWindow();
    };
    mini.onpointerdown = (e) => { mini.setPointerCapture(e.pointerId); pick(e); };
    mini.onpointermove = (e) => { if (e.buttons === 1) pick(e); };
  }
}
function syncSlider() {
  const maxStart = Math.max(0.001, chartState.duration - chartState.span);
  const s = $('#chart-slider'); if (s) s.value = String(Math.round(chartState.start / maxStart * 1000));
}
function initChart(profile) {
  const a = profile.analysis;
  const curve = (a.timbre && a.timbre.pitch_curve) || [];
  const hasCurve = curve.length > 0;
  $('#curve-note').textContent = hasCurve ? `${curve.length} 原始点 → 分层加载` : (vaLang === 'en' ? 'deep mode only' : '简单采样不含轨迹');
  $('#window-stats').innerHTML = hasCurve ? '<div class="hint">正在按需加载窗口…</div>' : '<div class="hint">做完深度采样后可看时间轴轨迹</div>';
  if (!hasCurve) { const c = $('#curve'); if (c) { const s = setupCanvas(c, 210); if (s) { s.ctx.fillStyle = cssVar('--muted'); s.ctx.font = '12px sans-serif'; s.ctx.fillText('做完深度采样后这里会显示逐帧音高轨迹', 20, s.h / 2); } } return; }
  chartState.singer = profile.singer || state.singer;
  chartState.duration = Number(a.duration_sec) || curve[curve.length - 1].t || 1;
  chartState.span = Math.min(30, chartState.duration);
  chartState.start = 0;
  chartState.cache = {};
  bindChartControls();
  document.querySelectorAll('#chart-span button').forEach((b) => b.classList.toggle('active', b.dataset.span === (chartState.span >= chartState.duration ? 'all' : b.dataset.span === '30' ? '30' : '')));
  syncSlider();
  loadChartWindow();
}
function chartKey(start, span) { return `${chartState.singer}|${start.toFixed(2)}|${span.toFixed(2)}`; }
function loadChartWindow() {
  if (!chartState.singer) return;
  const start = Math.round(chartState.start * 10) / 10, span = Math.round(chartState.span * 10) / 10;
  const key = chartKey(start, span);
  const cv = $('#curve');
  const req = ++chartState.reqId;
  if (chartState.cache[key]) {
    chartState.data = chartState.cache[key];
    drawChartLayered(chartState.data);
    return;
  }
  if (cv) cv.classList.add('loading');
  $('#chart-status').textContent = '加载中…'; $('#chart-status').className = 'tag warn';
  const url = `/api/chart/data?singer=${encodeURIComponent(chartState.singer)}&start=${start}&span=${span}`;
  api(url).then((d) => {
    if (req !== chartState.reqId) return;
    chartState.cache[key] = d;
    chartState.data = d;
    drawChartLayered(d);
    if (cv) { cv.classList.remove('loading'); cv.classList.remove('chart-fade'); void cv.offsetWidth; cv.classList.add('chart-fade'); }
    $('#chart-status').textContent = `已细化 · ${d.window_bucket}s`; $('#chart-status').className = 'tag ok';
  }).catch((e) => {
    if (req !== chartState.reqId) return;
    $('#chart-status').textContent = '加载失败'; $('#chart-status').className = 'tag bad';
    toast(e.message);
  });
}
function drawChartLayered(data) {
  const s = setupCanvas($('#curve'), 210); if (!s) return;
  const { ctx, w, h } = s;
  const accent = cssVar('--accent') || '#6cc7e8', muted = cssVar('--muted') || '#8299b1',
        green = cssVar('--green') || '#6fd3a8', amber = cssVar('--amber') || '#f0bf75';
  const [t0, t1] = data.window, [lo, hi] = data.range, [cLo, cHi] = data.comfortable_midi;
  const pad = 24;
  const X = (t) => pad + (t - t0) / Math.max(0.01, t1 - t0) * (w - pad * 2);
  const Y = (m) => h - pad - (m - lo) / Math.max(1, hi - lo) * (h - pad * 2);
  // 舒适区背景
  ctx.fillStyle = 'rgba(111,211,168,.09)';
  ctx.fillRect(pad, Y(cHi), w - pad * 2, Y(cLo) - Y(cHi));
  ctx.strokeStyle = cssVar('--grid') || '#223349'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const x = pad + i * (w - pad * 2) / 4;
    ctx.beginPath(); ctx.moveTo(x, pad); ctx.lineTo(x, h - pad); ctx.stroke();
    ctx.fillStyle = muted; ctx.font = '10px ui-monospace,monospace';
    ctx.fillText(fmtTime(t0 + i * (t1 - t0) / 4), x - 14, h - 6);
  }
  if (data.passaggio !== null && data.passaggio >= lo && data.passaggio <= hi) {
    ctx.strokeStyle = amber; ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(pad, Y(data.passaggio)); ctx.lineTo(w - pad, Y(data.passaggio)); ctx.stroke();
    ctx.setLineDash([]); ctx.fillStyle = amber; ctx.font = '10px sans-serif';
    ctx.fillText('换声点 ' + noteOf(Math.round(data.passaggio)), pad + 6, Y(data.passaggio) - 5);
  }
  const pts = data.points || [];
  if (pts.length) {
    // min/max 包络带
    ctx.fillStyle = 'rgba(108,199,232,.18)'; ctx.beginPath();
    pts.forEach((p, i) => { const x = X(p.t), y = Y(Math.min(hi, Math.max(lo, p.hi))); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
    for (let i = pts.length - 1; i >= 0; i--) { const p = pts[i]; ctx.lineTo(X(p.t), Y(Math.min(hi, Math.max(lo, p.lo)))); }
    ctx.closePath(); ctx.fill();
    // 中位线
    ctx.strokeStyle = accent; ctx.lineWidth = 1.6; ctx.beginPath();
    pts.forEach((p, i) => { const x = X(p.t), y = Y(Math.min(hi, Math.max(lo, p.midi))); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
    ctx.stroke();
    // 高置信度点
    ctx.fillStyle = green;
    pts.filter((p) => p.conf >= 0.75).forEach((p) => { ctx.fillRect(X(p.t) - 1, Y(Math.min(hi, Math.max(lo, p.midi))) - 1, 2, 2); });
  }
  ctx.fillStyle = muted; ctx.font = '10px ui-monospace,monospace';
  ctx.fillText(noteOf(Math.round(hi)), 4, Y(hi) + 4);
  ctx.fillText(noteOf(Math.round(lo)), 4, Y(lo) + 4);
  // 迷你时间轴
  const sm = setupCanvas($('#chart-mini'), 44);
  if (sm) {
    const ov = data.overview || [], md = sm.w, mh = sm.h;
    const mx = (t) => (t / data.duration) * md;
    const my = (m) => mh - 4 - (m - lo) / Math.max(1, hi - lo) * (mh - 8);
    sm.ctx.fillStyle = 'rgba(111,211,168,.10)';
    sm.ctx.fillRect(0, my(cHi), md, my(cLo) - my(cHi));
    sm.ctx.strokeStyle = accent; sm.ctx.lineWidth = 1; sm.ctx.beginPath();
    ov.forEach((p, i) => { const x = mx(p.t), y = my(Math.min(hi, Math.max(lo, p.midi))); i ? sm.ctx.lineTo(x, y) : sm.ctx.moveTo(x, y); });
    sm.ctx.stroke();
    sm.ctx.strokeStyle = amber; sm.ctx.lineWidth = 2;
    sm.ctx.strokeRect(mx(t0), 1, Math.max(4, mx(t1) - mx(t0)), mh - 2);
  }
  $('#chart-window').textContent = `${fmtTime(t0)} – ${fmtTime(t1)} / ${fmtTime(data.duration)}`;
  const ws = data.window_stats;
  $('#window-stats').innerHTML = ws
    ? `<div class="var-stat"><label>窗口主音</label><strong>${esc(ws.median_note)}</strong></div>
       <div class="var-stat"><label>舒适区占比</label><strong>${Math.round(ws.in_comfort_ratio * 100)}%</strong></div>
       <div class="var-stat"><label>音域跨度</label><strong>${ws.spread_semitones}</strong></div>
       <div class="var-stat"><label>显示点数</label><strong>${ws.points}</strong></div>`
    : '<div class="hint">当前窗口暂无有效人声，拖动时间轴查看其它段落</div>';
  syncSlider();
}

/* 实时演唱分析：帧采集 → 100ms 聚合 → 乐句提示 */
const rtState = { active: false, sid: null, ctx: null, node: null, stream: null, buf: [], last: 0, phrases: [] };
function f32ToPcm16(arr) {
  const out = new Int16Array(arr.length);
  for (let i = 0; i < arr.length; i++) out[i] = Math.max(-32767, Math.min(32767, Math.round(arr[i] * 32767)));
  const bytes = new Uint8Array(out.buffer);
  let bin = '';
  for (let i = 0; i < bytes.length; i += 8192) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
  return btoa(bin);
}
async function rtPush() {
  if (!rtState.active || !rtState.sid || rtState.buf.length < 8000) return;
  const chunk = Float32Array.from(rtState.buf.splice(0));
  try {
    const snap = await api('/api/realtime/feed', { sid: rtState.sid, pcm_b64: f32ToPcm16(chunk), sr: 22050 });
    rtRender(snap);
  } catch (e) { /* 实时偶发失败不打断录音 */ }
}
function rtRender(snap) {
  const cur = snap.current;
  $('#rt-note').textContent = cur ? cur.note : '—';
  $('#rt-hint').textContent = cur ? cur.hint : '还没听到稳定人声，靠近麦克风再唱';
  $('#rt-meta').textContent = `${snap.elapsed.toFixed(1)}s · ${cur ? cur.hz + ' Hz · 置信 ' + cur.conf : '等待'} · ${snap.granularity.aggregate}`;
  const cv = $('#rt-canvas'), s = setupCanvas(cv, 150);
  if (s) {
    const { ctx, w, h } = s, pts = snap.buckets || [], accent = cssVar('--accent'),
          muted = cssVar('--muted'), green = cssVar('--green');
    const [lo, hi] = snap.comfortable, yLo = lo - 8, yHi = hi + 8;
    const tMax = Math.max(20, snap.elapsed);
    const X = (t) => (t / tMax) * w, Y = (m) => h - 10 - (m - yLo) / (yHi - yLo) * (h - 20);
    ctx.fillStyle = 'rgba(111,211,168,.10)'; ctx.fillRect(0, Y(hi), w, Y(lo) - Y(hi));
    if (pts.length) {
      ctx.strokeStyle = accent; ctx.lineWidth = 1.5; ctx.beginPath();
      pts.forEach((p, i) => { const x = X(p.t), y = Y(Math.min(yHi, Math.max(yLo, p.midi))); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
      ctx.stroke();
      const last = pts[pts.length - 1];
      ctx.fillStyle = last.midi >= lo && last.midi <= hi ? green : cssVar('--amber');
      ctx.beginPath(); ctx.arc(X(last.t), Y(Math.min(yHi, Math.max(yLo, last.midi))), 4, 0, Math.PI * 2); ctx.fill();
    }
    ctx.fillStyle = muted; ctx.font = '10px ui-monospace,monospace';
    ctx.fillText(noteOf(Math.round(hi)), 4, Y(hi) + 4); ctx.fillText(noteOf(Math.round(lo)), 4, Y(lo) + 4);
  }
  const phrases = snap.phrases || [];
  if (phrases.length !== rtState.phrases.length) {
    rtState.phrases = phrases;
    $('#rt-phrases').innerHTML = phrases.slice(-3).reverse().map((p) =>
      `<div class="advice ${p.in_comfort_ratio >= 0.7 ? 'ok' : 'mid'}">
        <div class="advice-head"><strong>${fmtTime(p.start)} – ${fmtTime(p.end)} · ${esc(p.median_note || '—')}</strong><span class="tag muted">${esc(p.reason)}</span></div>
        <p>${esc(p.text)}</p></div>`).join('');
  }
}
async function toggleRealtime() {
  const btn = $('#rt-btn');
  if (rtState.active) {
    rtState.active = false; clearInterval(rtState.timer);
    try { const snap = await api('/api/realtime/stop', { sid: rtState.sid }); rtRender(snap); } catch (e) { /* ignore */ }
    if (rtState.node) rtState.node.disconnect();
    if (rtState.stream) rtState.stream.getTracks().forEach((x) => x.stop());
    if (rtState.ctx) rtState.ctx.close();
    btn.textContent = '开始实时分析'; btn.className = 'primary';
    return;
  }
  try {
    const sess = await api('/api/realtime/start', { singer: state.singer });
    rtState.sid = sess.id; rtState.phrases = []; rtState.buf = [];
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = ctx.createMediaStreamSource(stream);
    const node = ctx.createScriptProcessor(1024, 1, 1);
    node.onaudioprocess = (e) => {
      if (!rtState.active) return;
      rtState.buf.push(...e.inputBuffer.getChannelData(0));
    };
    src.connect(node); node.connect(ctx.destination);
    Object.assign(rtState, { active: true, ctx, node, stream });
    rtState.timer = setInterval(rtPush, 500);
    btn.textContent = '停止实时分析'; btn.className = 'secondary';
    toast('实时分析已开启，轻声唱一段试试');
  } catch (e) { toast('麦克风启动失败：' + e.message, 6000); }
}

/* 渲染器（创作 / 方案 / 对照 / 资产库共用） */
function renderCoaching(p) {
  const body = $('#coaching-body'); body.className = '';
  const priorityLabel = { high: 'HIGH', mid: 'MID', low: 'LOW' };
  body.innerHTML = `
    <table class="plan-table"><tbody>
      <tr><th>${t('metric.comfort')}</th><td class="mono">${esc(p.diagnosis.comfortable_range)}</td><th>${t('metric.passaggio')}</th><td class="mono">${esc(p.diagnosis.passaggio)}</td></tr>
      <tr><th>Stability</th><td class="mono">${(p.diagnosis.avg_stability * 100).toFixed(0)}%</td><th>Pitch error</th><td class="mono">~${p.diagnosis.mean_pitch_error_cents} cent</td></tr>
      <tr><th>Endurance</th><td class="mono">${p.diagnosis.endurance_sec ?? '—'} s</td><th>Keys</th><td>${esc((p.diagnosis.recommended_keys || []).join(' / '))}</td></tr>
    </tbody></table>
    <div class="advice-list">${p.actions.map((a) => `
      <div class="advice ${a.priority}"><div class="advice-head"><strong>${esc(a.title)}</strong><span class="tag ${a.priority === 'high' ? 'bad' : a.priority === 'mid' ? 'warn' : 'ok'}">${priorityLabel[a.priority]} · ${esc(a.category)}</span></div>
      <p>${esc(a.detail)}</p><div class="ex">${esc(a.exercise)}</div></div>`).join('')}</div>
    <div class="subblock"><h3>${vaLang === 'en' ? '15-MIN DAILY ROUTINE' : '每天 15 分钟训练表'}</h3>
      <table class="plan-table"><thead><tr><th>${t('col.min')}</th><th>${t('col.stage')}</th><th>${t('col.content')}</th></tr></thead><tbody>
      ${p.daily_plan.map((d) => `<tr><td class="mono">${d.min}</td><td>${esc(d.name)}</td><td>${esc(d.content)}</td></tr>`).join('')}</tbody></table></div>
    <div class="subblock"><h3>${vaLang === 'en' ? 'TARGETS' : '可量化目标'}</h3>${p.targets.map((x) => `<div>· ${esc(x)}</div>`).join('')}</div>`;
  const dl = $('#coach-dl'); dl.hidden = !p.download_url; if (p.download_url) dl.href = p.download_url;
}
function renderMelody(melody, arrangement, lyricsText) {
  state.melody = melody;
  $('#variants-card').hidden = true;
  $('#compose-result').hidden = false;
  $('#melody-meta').textContent = `${melody.key} · ${melody.bpm} BPM · ${melody.estimated_sec}s`;
  $('#abc-out').textContent = melody.abc;
  if (arrangement) renderArrangement(arrangement);
  if (lyricsText !== undefined) $('#lyrics').value = lyricsText;
  updatePartStatus();
}
function renderArrangement(arrangement) {
  $('#chords').innerHTML = (arrangement.chord_progression || []).map((c) => `<span class="chord">${esc(c)}</span>`).join('');
  $('#tracks').innerHTML = (arrangement.tracks || []).map((x) => `<div>${esc(x.name)} <small style="color:var(--muted)">· ${esc(x.role || '')}</small></div>`).join('')
    + (arrangement.mix_notes ? `<p class="hint">${esc(arrangement.mix_notes)}</p>` : '');
  if (arrangement.style_label) $('#arrangement-status').textContent = arrangement.style_label;
}
function updatePartStatus() {
  const w = state.work;
  if (!w) return;
  $('#melody-meta').textContent = `${w.melody.key} · ${w.melody.bpm} BPM · ${w.melody.estimated_sec}s`;
  $('#vocals-status').textContent = w.workflow ? '工作流已就绪' : '待生成';
}
function renderVariants(v) {
  $('#compose-result').hidden = false;
  renderMelody(v.optimized.melody, v.optimized.arrangement);
  const card = (kind, d) => `
    <div class="var-stats">
      <div class="var-stat"><label>${t('var.outside')}</label><strong class="${d.stats.outside_comfort ? 'bad' : 'good'}">${d.stats.outside_comfort}</strong></div>
      <div class="var-stat"><label>${t('var.passrisk')}</label><strong class="${d.stats.passaggio_long_risk ? 'bad' : 'good'}">${d.stats.passaggio_long_risk}</strong></div>
      <div class="var-stat"><label>${t('var.span')}</label><strong>${d.stats.span_semitones}</strong></div>
      <div class="var-stat"><label>${t('var.notes')}</label><strong>${d.stats.note_count}</strong></div>
    </div>
    <p style="font-size:12px;color:var(--muted);margin:0 0 10px">${esc(d.description || '')}</p>
    <pre class="code" style="max-height:120px">${esc(d.arrangement.style_prompt)}</pre>
    <div class="actions"><button class="secondary" data-submit-wf="${kind}">${t('btn.submit')}</button></div>`;
  $('#var-as-is').innerHTML = `<h3>${t('var.as_is')}<span class="tag muted">A</span></h3>` + card('as_is', v.as_is);
  $('#var-optimized').innerHTML = `<h3>${t('var.optimized')}<span class="tag ok">B</span></h3>` + card('optimized', v.optimized);
  $('#var-verdict').textContent = `${t('var.verdict')}：${v.comparison.verdict}`;
  $('#variants-tag').textContent = `comfort ${v.comparison.comfort_zone} · break ${v.comparison.passaggio}`;
  $('#variants-card').hidden = false;
  $('#variants-card').querySelectorAll('[data-submit-wf]').forEach((b) => {
    b.onclick = async () => {
      if (!confirm(vaLang === 'en' ? 'Submit to local ComfyUI?' : '提交到本机 ComfyUI 生成？')) return;
      let wf = v[b.dataset.submitWf].workflow;
      if (!wf) {
        const built = await api('/api/comfy/build', {
          singer: state.singer, title: state.title, style: $('#style').value,
          key: v.optimized.melody.key, bpm: v.optimized.melody.bpm, lyrics: $('#lyrics').value,
        });
        wf = built.workflow;
      }
      const r = await api('/api/comfy/submit', { confirm: true, workflow: wf });
      toast(r.hint, 7000);
    };
  });
}

/* 演唱提升方案 */
async function runCoaching(singer) {
  const body = $('#coaching-body');
  body.className = ''; body.textContent = vaLang === 'en' ? 'Building plan…' : '正在生成演唱提升方案…';
  try {
    const p = await api('/api/coaching/plan', { singer: singer || $('#singer').value.trim() || '默认歌手' });
    renderCoaching(p);
    toast(vaLang === 'en' ? 'Vocal improvement plan ready' : '演唱提升方案已生成');
  } catch (e) { body.className = 'empty'; body.textContent = e.message; toast(e.message); }
}

/* 创作方式：全新 / 原伴奏改词 / 原伴奏重唱 */
const CREATION_HINTS = {
  fresh: '全新创作：四步依次是作曲 → 作词 → 编曲 → 演唱。每一步都能单独重来，改上游会提示下游是否需要跟着更新。',
  original_lyrics: '原伴奏 · 改词：先提取原曲旋律（或粘贴 ABC），旋律固定不动，只重新写歌词。可以只导出歌词/乐谱/工程包；也可以让 YuE2 按原旋律重唱，但新词与原旋律音节不合时会唱糊。',
  original_vocal: '原伴奏 · 重唱：旋律仍用原曲，只重新生成演唱工作流。注意：当前 YuE2 输出整曲（含它自己的伴奏），不能直接把新人声叠回原伴奏；要保留原伴奏需人声分离/歌唱克隆模型，本版本未内置。',
};
function setCreationMode(mode) {
  state.creationMode = mode;
  document.querySelectorAll('#creation-mode .mode-btn').forEach((b) => b.classList.toggle('active', b.dataset.cmode === mode));
  const refPanel = $('#reference-panel');
  if (refPanel) refPanel.hidden = mode === 'fresh';
  if ($('#creation-mode-hint')) $('#creation-mode-hint').textContent = CREATION_HINTS[mode] || CREATION_HINTS.fresh;
  if ($('#regen-melody')) $('#regen-melody').disabled = mode !== 'fresh';
  if (state.work) state.work.mode = mode;
}
async function loadReference() {
  const file = $('#ref-file').files[0];
  const abc = $('#ref-abc').value.trim();
  if (!file && !abc) { toast('请先上传原曲音频，或粘贴 ABC 乐谱'); return; }
  const status = $('#ref-status');
  status.textContent = file ? '正在调用 SheetSage2 提取原曲旋律（可能需要 1–3 分钟）…' : '正在解析 ABC…';
  try {
    let res;
    if (file && !abc) {
      const b64 = await new Promise((resolve) => { const rd = new FileReader(); rd.onload = () => resolve(rd.result); rd.readAsDataURL(file); });
      res = await api('/api/creation/reference', { filename: file.name, audio_b64: b64, title: state.title || '原曲' });
    } else {
      res = await api('/api/creation/reference', { abc, title: state.title || '原曲' });
    }
    state.reference = res;
    $('#ref-abc').value = res.abc || '';
    const m = res.melody;
    const secs = (m.section_map || []).map((s) => `${s.section}×${s.bars}`).join(' / ');
    status.textContent = `原曲旋律已就绪：${m.key} · ${m.bpm} BPM · ${m.notes.length} 个音符位 · ${m.estimated_sec}s · 段落 ${secs}`;
    state.work = state.work || { singer: state.singer, title: state.title, style: $('#style').value, mood: $('#mood').value, lang: 'zh', seed: 42 };
    state.work.mode = state.creationMode;
    state.work.reference = { abc: res.abc, melody: m };
    state.work.melody = m;
    state.work.key = m.key; state.work.bpm = m.bpm;
    renderMelody(m, state.work.arrangement || null, '');
    toast('原曲旋律已载入，旋律将保持原样');
  } catch (e) {
    status.textContent = '提取失败：' + e.message;
    toast(e.message, 7000);
  }
}

/* 一键生成全部：全新模式从零；原伴奏模式保留原旋律，只生成词与编曲 */
async function compose() {
  state.singer = $('#singer').value.trim() || '默认歌手';
  state.title = $('#title').value.trim() || '未命名作品';
  $('#compose-msg').textContent = t('hint.composing');
  try {
    if (state.creationMode !== 'fresh') {
      if (!state.reference || !state.reference.melody) { $('#compose-msg').textContent = ''; toast('请先在「原曲旋律参考」里提取原曲旋律或解析 ABC'); return; }
      state.work = {
        singer: state.singer, title: state.title, style: $('#style').value, mood: $('#mood').value,
        lang: 'zh', seed: 42, mode: state.creationMode, key: state.reference.melody.key,
        bpm: state.reference.melody.bpm, melody: state.reference.melody, arrangement: null, lyrics: '',
        reference: state.reference,
      };
      let r = await api('/api/creation/regenerate', { singer: state.singer, title: state.title, part: 'lyrics', state: state.work, options: { mood: $('#lyric-mood').value || $('#mood').value, seed: Number($('#lyric-seed').value) || 7 } });
      state.work = r.state; $('#lyrics').value = r.lyrics; renderBudget(r.budget);
      r = await api('/api/creation/regenerate', { singer: state.singer, title: state.title, part: 'arrangement', state: state.work, options: { style: $('#style').value } });
      state.work = r.state;
      renderMelody(state.work.melody, state.work.arrangement);
      $('#compose-msg').textContent = '已按原曲旋律生成新歌词与编曲（旋律未改）';
      toast('原曲旋律保留，歌词与编曲已重新生成');
      return;
    }
    const data = await api('/api/compose', {
      singer: state.singer, title: state.title, style: $('#style').value,
      mood: $('#mood').value, key: $('#key-select').value,
      bpm: Number($('#bpm').value) || 0, range_mode: $('#range-mode').value, seed: Number($('#melody-seed').value) || 42,
      theme: $('#mood').value,
    });
    state.work = {
      singer: state.singer, title: state.title, style: $('#style').value, mood: $('#mood').value,
      lang: 'zh', mode: 'fresh', seed: Number($('#melody-seed').value) || 42,
      key: data.melody.key, bpm: data.melody.bpm, melody: data.melody,
      arrangement: data.arrangement, lyrics: data.lyrics,
    };
    renderMelody(data.melody, data.arrangement, data.lyrics);
    renderBudget(data.budget);
    $('#compose-msg').textContent = '已生成旋律、歌词与编曲；可分别点四个部件里的「重新…」单独调整';
    toast(vaLang === 'en' ? 'Melody, lyrics and arrangement generated' : '旋律、歌词、编曲已生成');
  } catch (e) { $('#compose-msg').textContent = ''; toast(e.message, 6000); }
}

/* 单部件重生成 */
async function regenPart(part) {
  if (!state.work) { toast('请先点「一键生成全部」或载入作品'); return; }
  const options = {};
  if (part === 'melody') {
    options.seed = Number($('#melody-seed').value) || 42;
    options.range_mode = $('#melody-range').value;
    options.style = $('#style').value;
    options.key = $('#key-select').value;
    options.bpm = Number($('#bpm').value) || 0;
  } else if (part === 'lyrics') {
    options.mood = $('#lyric-mood').value;
    options.seed = Number($('#lyric-seed').value) || 7;
    options.lang = 'zh';
  } else if (part === 'arrangement') {
    options.style = $('#arr-style').value || $('#style').value;
  } else if (part === 'vocals') {
    options.seed = Number($('#melody-seed').value) || 42;
  }
  try {
    const res = await api('/api/creation/regenerate', {
      singer: state.work.singer, title: state.work.title, part, state: state.work, options,
    });
    state.work = res.state;
    if (part === 'melody') {
      renderMelody(res.melody, res.arrangement);
      if (res.lyrics_budget) renderBudget(res.lyrics_budget);
      $('#melody-msg').textContent = res.message;
    } else if (part === 'lyrics') {
      $('#lyrics').value = res.lyrics;
      renderBudget(res.budget);
      $('#lyrics-status').textContent = (res.engine_label ? res.engine_label + ' · ' : '') + (res.budget.ok ? '预算通过' : '预算需调整');
    } else if (part === 'arrangement') {
      renderArrangement(res.arrangement);
      $('#arrangement-msg').textContent = res.message;
    } else if (part === 'vocals') {
      renderVocal(res.workflow, res.warnings || []);
    }
    toast(res.message, 5000);
  } catch (e) { toast(e.message, 6500); }
}
function renderVocal(workflow, warnings) {
  $('#vocals-status').textContent = '工作流已就绪';
  $('#wf-out').innerHTML = (warnings || []).map((w) => `<div class="row bad"><span>${esc(w)}</span></div>`).join('')
    + `<div class="row"><span>YuE2 工作流已构造（未提交，节点 ${Object.keys(workflow).length} 个）</span><span class="good">OK</span></div>`
    + `<div class="actions"><button class="primary" id="submit-wf">${t('btn.submit')}</button></div>`;
  $('#submit-wf').onclick = async () => {
    if (!confirm(vaLang === 'en' ? 'Submit to local ComfyUI?' : '现在提交给本机 ComfyUI？会占用显存与时间。')) return;
    const r = await api('/api/comfy/submit', { confirm: true, workflow });
    toast(r.hint, 7000);
  };
}

/* 双方案对照 */
async function compareVariants() {
  state.singer = $('#singer').value.trim() || '默认歌手';
  state.title = $('#title').value.trim() || '未命名作品';
  $('#compose-msg').textContent = vaLang === 'en' ? 'Comparing…' : '正在生成双方案对照…';
  try {
    const v = await api('/api/variants/compare', {
      singer: state.singer, title: state.title, style: $('#style').value,
      mood: $('#mood').value, key: $('#key-select').value,
      bpm: Number($('#bpm').value) || 0, seed: 42, lyrics: $('#lyrics').value,
    });
    renderVariants(v);
    $('#compose-msg').textContent = '';
    toast(vaLang === 'en' ? 'Comparison ready' : '双方案对照已生成');
  } catch (e) { $('#compose-msg').textContent = ''; toast(e.message, 6000); }
}

/* 歌词预算 / YuE2 工作流 */
function renderBudget(res) {
  $('#budget-out').innerHTML = res.rows.map((r) =>
    `<div class="row"><span>[${esc(r.tag)}] ${r.lines} lines · ${r.syllables} syl / ${r.note_slots} slots</span>` +
    `<span class="${r.status === 'ok' ? 'good' : 'bad'}">${r.ratio}×</span></div>`).join('')
    + res.issues.map((i) => `<div class="bad">· ${esc(i)}</div>`).join('') + `<p class="hint">${esc(res.hint)}</p>`;
}
async function checkLyrics() {
  if (!state.work) { toast('请先生成旋律或载入作品，再做音节预算检查'); return; }
  try {
    const res = await api('/api/creation/check', {
      singer: state.work ? state.work.singer : ($('#singer').value.trim() || '默认歌手'),
      title: state.work ? state.work.title : state.title,
      state: state.work || {}, lyrics: $('#lyrics').value, lang: 'zh',
    });
    renderBudget(res);
    if (state.work) state.work.lyrics = $('#lyrics').value;
    toast(res.ok ? '音节预算通过' : '有段落需要调整，看红色提示');
  } catch (e) { toast(e.message); }
}
async function buildWorkflow() {
  await regenPart('vocals');
}

/* 克隆 / 对齐 / 导出 */
async function prepareClone() {
  const file = $('#ref-audio').files[0];
  let b64 = null;
  if (file) b64 = await new Promise((resolve) => { const rd = new FileReader(); rd.onload = () => resolve(rd.result); rd.readAsDataURL(file); });
  try {
    const res = await api('/api/clone/prepare', {
      singer: $('#singer').value.trim() || '默认歌手',
      provider: 'spark_tts_local',
      ref_audio: file ? file.name : null, text: $('#clone-text').value,
      allow_partner: $('#allow-partner').checked,
    });
    if (!res.ok) toast(res.reason, 6000);
    const err = $('#clone-prompt');
    const wf = await api('/api/clone/workflow', {
      text: $('#clone-text').value, ref_audio_b64: b64,
      ref_audio_name: file ? file.name : '', ref_text: $('#ref-text').value, speaker: $('#speaker').value,
    });
    err.textContent = res.voice_prompt + `\n\nLocal Spark-TTS workflow: ${Object.keys(wf.workflow).length} nodes`
      + (wf.ref_uploaded ? `\nRef uploaded: ${wf.ref_uploaded}` : `\nPreset voice: ${$('#speaker').value}`);
    err.innerHTML += `\n<button class="primary" id="run-clone">${t('btn.runclone')}</button>`;
    $('#run-clone').onclick = async () => {
      if (!confirm(vaLang === 'en' ? 'Submit local Spark-TTS clone?' : '提交本地 Spark-TTS 克隆？')) return;
      const r = await api('/api/clone/run', { confirm: true, workflow: wf.workflow });
      toast(r.hint, 7000);
    };
  } catch (e) { toast(e.message); }
}
async function runAlign() {
  $('#align-out').textContent = vaLang === 'en' ? 'Transcribing & aligning…' : 'Whisper 转写 + 单调对齐中…';
  try {
    const res = await api('/api/lyric/align', {
      audio_path: $('#align-audio').value.trim(), lyrics: $('#align-lyrics').value,
      model: $('#align-model').value, title: state.title,
    });
    $('#align-out').innerHTML = `<a class="primary" style="display:inline-block;text-decoration:none;margin-bottom:8px" href="${res.download_url}">${t('btn.downloadlrc')}</a>`
      + `\n${esc(res.model)} · ${res.segments} seg / ${res.words} words\n\n` + esc(res.lrc.slice(0, 1200));
    toast('LRC ready');
  } catch (e) { $('#align-out').textContent = e.message; toast(e.message, 6000); }
}
async function buildSongLrcWorkflow() {
  try {
    const res = await api('/api/lyric/songlrc-workflow', { lyrics: $('#align-lyrics').value, title: state.title, seconds: 240 });
    $('#align-out').textContent = `SongLRC workflow: ${Object.keys(res.workflow).length} nodes\n` + res.note;
    toast('SongLRC workflow ready');
  } catch (e) { toast(e.message); }
}
async function exportBundle() {
  const fmts = [...document.querySelectorAll('.fmt:checked')].map((x) => x.value);
  $('#export-out').textContent = vaLang === 'en' ? 'Building bundle…' : '正在打包…';
  try {
    const res = await api('/api/export/bundle', {
      singer: $('#singer').value.trim() || '默认歌手', title: $('#export-title').value.trim() || '未命名作品',
      audio_path: $('#export-audio').value.trim() || null, audio_formats: fmts,
    });
    $('#export-out').innerHTML = `<a class="primary" style="display:inline-block;text-decoration:none" href="${res.download_url}">${t('btn.downloadzip')}</a>`
      + '\n\n' + esc(res.files.join('\n'));
    toast('Bundle ready');
  } catch (e) { $('#export-out').textContent = e.message; toast(e.message, 6000); }
}

/* 懒人模式：零配置单页闭环 */
let lazyToday = null, lazyMood = '温柔', lazyRecorder = null, lazyChunks = [], lazyTimer = null, lazySec = 0;
const LAZY_MOODS = ['温柔', '开心', '难过', '燃', '夜晚', '安静'];
function setLazy(on, silent) {
  document.body.dataset.lazy = on ? 'on' : 'off';
  localStorage.setItem('va_lazy', on ? 'on' : 'off');
  $('#lazy-toggle').classList.toggle('on', on);
  if (on) {
    document.querySelectorAll('.nav-btn,#mobile-nav button[data-step]').forEach((b) => b.classList.remove('active'));
  } else {
    const cur = document.querySelector('.panel.active');
    const step = cur ? cur.id.replace('step-', '') : 'sample';
    document.querySelectorAll('.nav-btn,#mobile-nav button[data-step]').forEach((b) => b.classList.toggle('active', b.dataset.step === step));
  }
  if (on) {
    if (!silent) loadLazyToday();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
}
function initLazy() {
  const saved = localStorage.getItem('va_lazy');
  setLazy(saved ? saved === 'on' : true);  // 零基础默认开启懒人模式
  $('#lazy-toggle').onclick = () => setLazy(document.body.dataset.lazy !== 'on');
  $('#lazy-moods').innerHTML = LAZY_MOODS.map((m) =>
    `<button class="chord${m === lazyMood ? ' active-mood' : ''}" data-mood="${m}">${m}</button>`).join('');
  $('#lazy-moods').addEventListener('click', (e) => {
    const b = e.target.closest('[data-mood]'); if (!b) return;
    lazyMood = b.dataset.mood;
    $('#lazy-moods').querySelectorAll('button').forEach((x) => x.classList.toggle('active-mood', x === b));
  });
  $('#lazy-tone').onclick = () => lazyToday && playPracticeDemo(lazyToday.lesson_id, false, $('#lazy-tone'));
  $('#lazy-demo-slow').onclick = () => lazyToday && playPracticeDemo(lazyToday.lesson_id, true, $('#lazy-demo-slow'));
  if ($('#lazy-voice')) {
    $('#lazy-voice').value = demoVoice;
    $('#lazy-voice').onchange = () => {
      demoVoice = $('#lazy-voice').value;
      localStorage.setItem('va_demo_voice', demoVoice);
      stopDemoPlayback();
    };
  }
  $('#lazy-stop-demo').onclick = () => { stopDemoPlayback(); toast('已停止播放'); };
  $('#lazy-rec-btn').onclick = toggleLazyRecord;
  $('#lazy-file').onchange = (e) => e.target.files[0] && lazySubmitPractice(e.target.files[0]);
  $('#lazy-compose-btn').onclick = lazyCompose;
}
async function loadLazyToday() {
  try {
    lazyToday = await api('/api/lazy/today');
    $('#lazy-progress').textContent = `${lazyToday.completed}/${lazyToday.total} 课`;
    $('#lazy-cheer').textContent = lazyToday.cheer;
    $('#lazy-lesson-title').textContent = lazyToday.title;
    $('#lazy-lesson-meta').textContent = `${lazyToday.level} · ${lazyToday.duration_min} 分钟`;
    $('#lazy-why').textContent = lazyToday.why_short;
    $('#lazy-steps').innerHTML = lazyToday.steps_short.map((s, i) =>
      `<li><div class="p-title"><span>${i + 1}.</span></div><p>${esc(s)}</p></li>`).join('');
    $('#lazy-tone').hidden = false;
    stopDemoPlayback();
    $('#lazy-feedback').innerHTML = '';
  } catch (e) { $('#lazy-cheer').textContent = e.message; }
}
function toggleLazyRecord() {
  const btn = $('#lazy-rec-btn'), label = $('#lazy-rec-label');
  if (lazyRecorder && lazyRecorder.state === 'recording') {
    lazyRecorder.stop(); clearInterval(lazyTimer);
    btn.classList.remove('recording'); label.textContent = t('train.record'); $('#lazy-time').hidden = true;
    return;
  }
  navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
    const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : '';
    lazyRecorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    lazyChunks = [];
    lazyRecorder.ondataavailable = (e) => e.data.size && lazyChunks.push(e.data);
    lazyRecorder.onstop = () => {
      stream.getTracks().forEach((x) => x.stop());
      const blob = new Blob(lazyChunks, { type: lazyRecorder.mimeType || 'audio/webm' });
      lazySubmitPractice(new File([blob], 'lazy_practice.webm', { type: blob.type }));
    };
    lazyRecorder.start();
    lazySec = 0; $('#lazy-time').hidden = false; $('#lazy-time').textContent = '00:00';
    lazyTimer = setInterval(() => { lazySec++; $('#lazy-time').textContent = `${String(Math.floor(lazySec / 60)).padStart(2, '0')}:${String(lazySec % 60).padStart(2, '0')}`; }, 1000);
    btn.classList.add('recording'); label.textContent = t('train.recording');
  }).catch((e) => toast('Mic: ' + e.message, 6000));
}
async function lazySubmitPractice(file) {
  const box = $('#lazy-feedback');
  box.innerHTML = `<div class="progress" style="margin-top:16px"><div class="bar"></div>正在听你唱…</div>`;
  try {
    const b64 = await new Promise((res) => { const rd = new FileReader(); rd.onload = () => res(rd.result); rd.readAsDataURL(file); });
    const r = await api('/api/training/evaluate', { lesson_id: lazyToday.lesson_id, filename: file.name, audio_b64: b64 });
    if (!r.ok) { box.innerHTML = `<div class="advice bad"><p>${esc(r.error)}</p></div>`; return; }
    const ring = `<div class="score-ring" style="--score:${r.score}"><span><b>${r.score}</b><small>分</small></span></div>`;
    const tone = r.metrics.target_note ? `目标 ${r.metrics.target_note}，你唱到 ${r.metrics.detected_note}` : '气息连续性与平稳度';
    box.innerHTML = `<div class="subblock"><h3>${t('train.feedback')}</h3>
      <div class="feedback-head">${ring}<div class="verdict"><strong>${r.passed ? '过关啦！' : '再来一点点就好'}</strong><br>${esc(tone)}<br><small style="color:var(--muted)">${esc(r.recommendation.reason)}</small></div></div>
      <div class="advice-list">${r.advices.map((a) => `<div class="advice ${a.priority}"><p>${esc(a.text)}</p></div>`).join('')}</div>
      <div class="actions">
        <button class="secondary" id="lazy-again">${t('lazy.again')}</button>
        ${r.recommendation.lesson_id && r.recommendation.lesson_id !== lazyToday.lesson_id
          ? `<button class="primary" id="lazy-next">${t('lazy.next')}</button>` : ''}
      </div></div>`;
    $('#lazy-again').onclick = () => { box.innerHTML = ''; $('#lazy-rec-btn').click(); };
    const nb = $('#lazy-next');
    if (nb) nb.onclick = async () => { await loadLazyToday(); window.scrollTo({ top: 0, behavior: 'smooth' }); };
    toast(r.passed ? '过关了！' : '矫正建议已生成');
  } catch (e) { box.innerHTML = `<div class="advice bad"><p>${esc(e.message)}</p></div>`; toast(e.message, 6000); }
}
async function lazyCompose() {
  const out = $('#lazy-song-out');
  out.innerHTML = `<div class="progress" style="margin-top:16px"><div class="bar"></div>正在按你的音域写歌…</div>`;
  try {
    const r = await api('/api/lazy/compose', { singer: $('#lazy-singer').value.trim() || '懒人歌手', mood: lazyMood });
    out.innerHTML = `<div class="verdict" style="margin-top:16px">
        <strong>《${esc(r.title)}》</strong> · ${esc(r.style)} · ${esc(r.key)} · ${r.bpm} BPM<br>
        <small style="color:var(--muted)">${esc(r.profile_source)}｜音域 ${esc(r.range)}｜音节预算 ${r.budget_ok ? '通过' : '需微调'}</small></div>
      <pre class="code" style="margin-top:12px;max-height:200px">${esc(r.lyrics)}</pre>
      <div class="actions">
        <a class="primary" href="${r.download_url}">下载完整工程包（MIDI / 乐谱 / 歌词 / 字幕）</a>
        <button class="secondary" id="lazy-submit-yue">交给本机 YuE2 生成演唱</button>
      </div>`;
    $('#lazy-submit-yue').onclick = async () => {
      if (!confirm(vaLang === 'en' ? 'Submit to local ComfyUI?' : '提交给本机 ComfyUI 生成？会占用显存与时间。')) return;
      const s = await api('/api/comfy/submit', { confirm: true, workflow: r.workflow });
      toast(s.hint, 7000);
    };
    toast('歌写好了，直接下载或交给 YuE2 生成');
  } catch (e) { out.innerHTML = `<div class="advice bad" style="margin-top:14px"><p>${esc(e.message)}</p></div>`; toast(e.message, 6500); }
}
async function renderOfflineCard() {
  try {
    const c = await api('/api/offline/capability');
    $('#lazy-offline-card').innerHTML = `<div class="card-head"><h2>离线 Agent 够用吗？</h2><span class="tag ok">本地优先</span></div>
      <p style="font-size:13px;line-height:1.8">${esc(c.verdict)}</p>
      <div class="subblock"><h3>离线完全够用</h3><div class="chords">${c.ready_offline.map((x) => `<span class="chord">${esc(x)}</span>`).join('')}</div></div>
      <div class="subblock"><h3>需要补强的能力</h3><div class="advice-list">${c.needs_addon.map((x) =>
        `<div class="advice mid"><div class="advice-head"><strong>${esc(x.name)}</strong></div><p>${esc(x.path)}</p></div>`).join('')}</div></div>
      <p class="hint">${esc(c.principle)}｜完整评估见 ${esc(c.detail_doc)}</p>`;
  } catch (e) { /* ignore */ }
}

/* 零基础练声与矫正 */
let audioCtx = null, toneStopTimer = null;
function toneWavUrl(hz, seconds = 2.0) {
  // 兜底：生成一段带淡入淡出的 WAV data URL，用 <audio> 播放，绕开 AudioContext 被挂起的情况
  const sr = 22050, n = Math.floor(sr * seconds), buf = new ArrayBuffer(44 + n * 2), dv = new DataView(buf);
  const w = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
  w(0, 'RIFF'); dv.setUint32(4, 36 + n * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
  dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
  dv.setUint32(24, sr, true); dv.setUint32(28, sr * 2, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
  w(36, 'data'); dv.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) {
    const t = i / sr, env = Math.min(1, t / 0.06) * Math.min(1, (seconds - t) / 0.25);
    const v = (Math.sin(2 * Math.PI * hz * t) * 0.55 + Math.sin(4 * Math.PI * hz * t) * 0.12) * env;
    dv.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 32767, true);
  }
  return URL.createObjectURL(new Blob([buf], { type: 'audio/wav' }));
}
async function playTargetTone(hz) {
  if (!hz) { toast('本课没有固定标准音，按提示唱即可'); return; }
  toast(`标准音 ${hz.toFixed(1)} Hz，听两遍再跟唱`);
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) throw new Error('no AudioContext');
    audioCtx = audioCtx || new AC();
    if (audioCtx.state === 'suspended') await audioCtx.resume();
    const t0 = audioCtx.currentTime + 0.03;
    const osc = audioCtx.createOscillator(), gain = audioCtx.createGain();
    osc.type = 'sine'; osc.frequency.setValueAtTime(hz, t0);
    gain.gain.setValueAtTime(0.0001, t0);
    gain.gain.exponentialRampToValueAtTime(0.26, t0 + 0.06);
    gain.gain.setValueAtTime(0.26, t0 + 1.75);
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + 2.05);
    osc.connect(gain); gain.connect(audioCtx.destination);
    osc.start(t0); osc.stop(t0 + 2.1);
    return;
  } catch (e) {
    try {
      clearTimeout(toneStopTimer);
      const audio = new Audio(toneWavUrl(hz));
      audio.volume = 1;
      await audio.play();
      toneStopTimer = setTimeout(() => audio.pause(), 2300);
    } catch (e2) {
      toast('浏览器拦截了音频播放，请点一下页面空白处再试', 6000);
    }
  }
}
/* 分课发声示范：后端本地合成「嘶/嗯/啊/滑音/唇颤/音阶」音频，支持正常/慢速 */
let demoAudio = null, demoBtn = null, demoObjectUrl = null;
let demoVoice = localStorage.getItem('va_demo_voice') || 'female';
function stopDemoPlayback() {
  if (demoAudio) { try { demoAudio.pause(); } catch (e) { /* ignore */ } demoAudio.currentTime = 0; demoAudio = null; }
  if (demoObjectUrl) { try { URL.revokeObjectURL(demoObjectUrl); } catch (e) { /* ignore */ } demoObjectUrl = null; }
  if (demoBtn) { demoBtn.textContent = demoBtn.dataset.orig || demoBtn.textContent; demoBtn.disabled = false; demoBtn = null; }
  document.querySelectorAll('.demo-stop').forEach((b) => { b.hidden = true; });
}
async function playPracticeDemo(lessonId, slow, btn) {
  // 同一个按钮再点一次 = 停止，而不是重播
  if (demoAudio && demoBtn === btn) { stopDemoPlayback(); toast('已停止播放'); return; }
  stopDemoPlayback();
  const orig = btn ? (btn.dataset.orig || btn.textContent) : '';
  if (btn) { btn.dataset.orig = orig; btn.textContent = '加载示范…'; btn.disabled = true; }
  try {
    const url = `/api/training/demo?lesson_id=${encodeURIComponent(lessonId)}&slow=${slow ? 1 : 0}&voice=${encodeURIComponent(demoVoice)}`;
    const r = await fetch(url);
    if (!r.ok) throw new Error('无法获取示范音频');
    const label = decodeURIComponent(r.headers.get('X-Demo-Label') || '');
    const blob = await r.blob();
    demoObjectUrl = URL.createObjectURL(blob);
    demoAudio = new Audio(demoObjectUrl);
    demoBtn = btn || null;
    if (btn) { btn.disabled = false; btn.textContent = '播放中…（点此停止）'; }
    document.querySelectorAll('.demo-stop').forEach((b) => { b.hidden = false; });
    demoAudio.onended = () => {
      if (demoBtn === btn) { stopDemoPlayback(); toast('示范播放完毕'); }
    };
    demoAudio.onerror = () => { stopDemoPlayback(); toast('示范音频播放失败', 5000); };
    await demoAudio.play();
    toast('正在播放发声示范' + (label ? '：' + label : ''), 4200);
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = orig; }
    toast('示范播放失败：' + e.message, 5500);
  }
}
async function loadTraining() {
  try {
    const st = await api('/api/training/status');
    state.training = st;
    $('#training-progress-tag').textContent = `${st.completed_count}/${st.total_count} 课已过关`;
    $('#training-level-count').textContent = `${st.total_count} 课 · 4 级`;
    $('#training-overview').textContent = st.completed_count === 0
      ? (vaLang === 'en'
          ? 'Never sung before? Start with L0: breathing and relaxation. Each take gives you specific pitch/breath corrections — no music theory needed.'
          : '完全不会唱就从 L0 开始：先练呼吸和放松，不用懂乐理。每段跟唱都会告诉你偏高还是偏低、气够不够、下一步练什么。')
      : (vaLang === 'en'
          ? `Completed ${st.completed_count} lessons. Recommended next: ${st.recommended_lesson}`
          : `已过关 ${st.completed_count} 课，推荐下一课：${st.recommended_lesson}`);
    const best = st.best || {};
    $('#training-lessons').innerHTML = (st.levels || []).map((lv) => `
      <div class="subblock"><h3>${esc(lv.name)}</h3>
        <div class="hint" style="margin:0 0 8px">${esc(lv.desc)}</div>
        ${st.lessons.filter((x) => x.level === lv.id).map((x) => {
          const b = best[x.id];
          const cls = [x.id === st.recommended_lesson ? 'rec' : '', b && b.passed ? 'done' : ''].join(' ');
          return `<button class="lesson-item ${cls}" data-lesson="${x.id}">
            <span>${b && b.passed ? '✓' : (x.id === st.recommended_lesson ? '▸' : '○')} ${esc(x.title)}</span>
            <small>${b ? `${b.score} 分` : `${x.duration_min} min`}</small></button>`;
        }).join('')}
      </div>`).join('');
    $('#training-lessons').querySelectorAll('[data-lesson]').forEach((b) => {
      b.onclick = () => selectLesson(b.dataset.lesson);
    });
    selectLesson(st.recommended_lesson);
  } catch (e) { $('#training-lessons').textContent = e.message; }
}
function selectLesson(id) {
  stopDemoPlayback();
  const st = state.training || {};
  const lesson = (st.lessons || []).find((x) => x.id === id) || (st.lessons || [])[0];
  if (!lesson) return;
  state.lesson = lesson;
  $('#training-lessons').querySelectorAll('[data-lesson]').forEach((b) => b.classList.toggle('active', b.dataset.lesson === lesson.id));
  $('#training-title').textContent = lesson.title;
  $('#training-level').textContent = `${lesson.level} · ${lesson.duration_min} min`;
  const b = (st.best || {})[lesson.id];
  $('#training-detail').innerHTML = `
    <div class="advice" style="border-left-color:var(--amber)"><p>${esc(lesson.why)}</p></div>
    <div class="subblock"><h3>${t('train.steps')}</h3><ol class="protocol">${lesson.steps.map((s) => `<li><p>${esc(s)}</p></li>`).join('')}</ol></div>
    <div class="subblock"><h3>${t('train.mistakes')}</h3><div class="chords">${lesson.mistakes.map((m) => `<span class="chord bad">${esc(m)}</span>`).join('')}</div></div>
    <p class="hint">${esc(lesson.tip || '')}</p>
    <div class="actions">
      <button class="primary" id="play-demo">▶ ${t('train.demo')}</button>
      <button class="secondary" id="play-demo-slow">${t('train.demo_slow')}</button>
      <button class="secondary demo-stop" id="stop-demo" hidden>■ 停止播放</button>
      <select id="demo-voice" style="width:auto;padding:9px 11px;border-radius:10px;border:1px solid var(--line);background:var(--bg2);color:var(--text)">
        <option value="female">女声 · 婷婷</option>
        <option value="male">男声 · 明文（低八度）</option>
        <option value="hum">哼唱 · 婷婷哼唱</option>
      </select>
      ${lesson.target_hz ? `<button class="secondary" id="play-tone">♪ ${t('train.play_tone')} ${esc(lesson.target_note || '')}</button>` : ''}
      <button class="primary" id="train-rec-btn"><span class="rec-dot"></span> ${t('train.record')}</button>
      <label class="upload-btn" style="padding:9px 12px;font-size:12px">${t('train.import')}<input id="train-file" type="file" accept="audio/*" hidden /></label>
    </div>
    <div class="rec-time mono" id="train-time" hidden></div>
    ${b ? `<p class="hint">历史最佳：<strong class="mono">${b.score} 分</strong> ${b.passed ? '✓ 已过关' : '· 继续练'}</p>` : ''}
    <div id="training-feedback"></div>`;
  $('#play-demo').onclick = () => playPracticeDemo(lesson.id, false, $('#play-demo'));
  $('#play-demo-slow').onclick = () => playPracticeDemo(lesson.id, true, $('#play-demo-slow'));
  if ($('#demo-voice')) {
    $('#demo-voice').value = demoVoice;
    $('#demo-voice').onchange = () => {
      demoVoice = $('#demo-voice').value;
      localStorage.setItem('va_demo_voice', demoVoice);
      stopDemoPlayback();
    };
  }
  $('#stop-demo').onclick = () => { stopDemoPlayback(); toast('已停止播放'); };
  if (lesson.target_hz) $('#play-tone').onclick = () => playTargetTone(lesson.target_hz);
  $('#train-rec-btn').onclick = toggleTrainRecord;
  $('#train-file').onchange = (e) => e.target.files[0] && submitPractice(e.target.files[0]);
}
function toggleTrainRecord() {
  const btn = $('#train-rec-btn');
  if (state.trainRecorder && state.trainRecorder.state === 'recording') {
    state.trainRecorder.stop(); clearInterval(state.trainTimer);
    btn.classList.remove('recording'); btn.innerHTML = `<span class="rec-dot"></span> ${t('train.record')}`;
    $('#train-time').hidden = true;
    return;
  }
  navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
    const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : '';
    state.trainRecorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    state.trainChunks = [];
    state.trainRecorder.ondataavailable = (e) => e.data.size && state.trainChunks.push(e.data);
    state.trainRecorder.onstop = () => {
      stream.getTracks().forEach((x) => x.stop());
      const blob = new Blob(state.trainChunks, { type: state.trainRecorder.mimeType || 'audio/webm' });
      submitPractice(new File([blob], 'practice.webm', { type: blob.type }));
    };
    state.trainRecorder.start();
    let sec = 0; $('#train-time').hidden = false; $('#train-time').textContent = '00:00';
    state.trainTimer = setInterval(() => { sec++; $('#train-time').textContent = `${String(Math.floor(sec / 60)).padStart(2, '0')}:${String(sec % 60).padStart(2, '0')}`; }, 1000);
    btn.classList.add('recording'); btn.textContent = t('train.recording');
  }).catch((e) => toast('Mic: ' + e.message, 6000));
}
async function submitPractice(file) {
  const box = $('#training-feedback');
  box.innerHTML = `<div class="progress" style="margin-top:14px"><div class="bar"></div>正在听你唱并逐项矫正…</div>`;
  try {
    const b64 = await new Promise((resolve) => { const rd = new FileReader(); rd.onload = () => resolve(rd.result); rd.readAsDataURL(file); });
    const r = await api('/api/training/evaluate', { lesson_id: state.lesson.id, filename: file.name, audio_b64: b64 });
    if (!r.ok) { box.innerHTML = `<div class="advice bad"><p>${esc(r.error)}</p></div>`; return; }
    const m = r.metrics;
    const items = [
      ['得分', `${r.score}`], ['音准偏差', m.mean_abs_cents !== undefined ? `${m.mean_abs_cents} 音分` : '—'],
      ['音高抖动', m.cents_std !== undefined ? `${m.cents_std} 音分` : '—'],
      ['断音比例', m.break_ratio !== undefined ? `${Math.round(m.break_ratio * 100)}%` : '—'],
      ['最长稳定', `${m.longest_stable_sec ?? '—'} 秒`],
      ['高度', m.detected_note ? `${m.detected_note} (${m.pitch_diff_semitones > 0 ? '+' : ''}${m.pitch_diff_semitones} 半音)` : '气息课'],
    ];
    box.innerHTML = `
      <div class="subblock"><h3>${t('train.feedback')}</h3>
        <div class="var-stats">${items.map(([k, v]) => `<div class="var-stat"><label>${esc(k)}</label><strong>${esc(v)}</strong></div>`).join('')}</div>
        <div class="advice-list">${r.advices.map((a) => `<div class="advice ${a.priority}"><p>${esc(a.text)}</p></div>`).join('')}</div>
        <div class="verdict">${esc(r.recommendation.reason)}</div>
        <div class="actions">
          ${r.recommendation.lesson_id && r.recommendation.lesson_id !== state.lesson.id
            ? `<button class="primary" id="go-next">${t('train.next')}：${esc((state.training.lessons || []).find((x) => x.id === r.recommendation.lesson_id)?.title || r.recommendation.lesson_id)}</button>` : ''}
          ${r.lesson_id === 'l3_song' ? `<button class="secondary" id="go-sample">${t('train.go_sample')}</button>` : ''}
        </div>
      </div>`;
    const nb = $('#go-next'); if (nb) nb.onclick = () => { selectLesson(r.recommendation.lesson_id); goto('sample'); };
    const sb = $('#go-sample'); if (sb) sb.onclick = () => setStartMode('sample');
    await loadTraining();
    toast(r.passed ? '过关了！' : '矫正建议已生成');
  } catch (e) { box.innerHTML = `<div class="advice bad"><p>${esc(e.message)}</p></div>`; toast(e.message, 6000); }
}
function setStartMode(mode) {
  document.querySelectorAll('#start-mode button').forEach((b) => b.classList.toggle('active', b.dataset.smode === mode));
  $('#sample-training').hidden = mode !== 'train';
  $('#sample-formal').hidden = mode !== 'sample';
}

/* 资产库：把已存档的档案、作品、方案全部摆到界面上 */
async function loadLibrary() {
  const lib = await api('/api/library');
  state.library = lib;
  $('#lib-profile-count').textContent = `${lib.profiles.length}`;
  $('#lib-profiles').innerHTML = lib.profiles.length ? lib.profiles.map((p) => `
    <div class="var-card" style="margin-bottom:10px">
      <h3>${esc(p.singer)}<span class="tag muted">${esc(p.mode || '')}</span></h3>
      <div style="font-size:12.5px;color:var(--text2);margin:8px 0">
        ${t('metric.comfort')} <strong class="mono">${esc(p.comfortable_range || '—')}</strong> ·
        ${t('metric.passaggio')} <strong class="mono">${esc(p.passaggio || '—')}</strong>
      </div>
      <div style="font-size:11.5px;color:var(--muted)">${esc((p.keys || []).join(' / '))}</div>
      <div class="actions">
        <button class="secondary" data-act="report" data-name="${esc(p.singer)}">${t('lib.load_report')}</button>
        <button class="secondary" data-act="plan" data-name="${esc(p.singer)}">${t('lib.load_plan')}</button>
        <button class="secondary" data-act="create" data-name="${esc(p.singer)}">${t('lib.load_create')}</button>
      </div>
    </div>`).join('') : `<p class="hint">${t('lib.empty_profiles')}</p>`;
  $('#lib-song-count').textContent = `${lib.songs.length}`;
  $('#lib-songs').innerHTML = lib.songs.length ? lib.songs.map((s) => `
    <div class="var-card" style="margin-bottom:10px">
      <h3>${esc(s.title)}<span class="tag muted">${esc(s.singer)}</span></h3>
      <div class="chords" style="margin:8px 0">
        ${s.has_melody ? '<span class="chord">Measured / Melody</span>' : ''}
        ${s.has_variants ? '<span class="chord">A/B Variants</span>' : ''}
        ${s.has_abc ? '<span class="chord">ABC</span>' : ''}
        ${s.has_midi ? '<span class="chord">MIDI</span>' : ''}
        ${s.has_lrc ? '<span class="chord">LRC</span>' : ''}
      </div>
      <div class="actions">
        <button class="secondary" data-act="song" data-name="${esc(s.id)}">${t('lib.load_create')}</button>
        ${s.has_variants ? `<button class="secondary" data-act="variants" data-name="${esc(s.id)}">${t('lib.load_variants')}</button>` : ''}
        ${s.zip ? `<a class="primary" href="${s.zip}">${t('btn.downloadzip')}</a>` : ''}
      </div>
    </div>`).join('') : `<p class="hint">${t('lib.empty_songs')}</p>`;
  $('#lib-reports').innerHTML = lib.reports.length
    ? lib.reports.map((r) => `<a class="chord" href="${r.url}">${esc(r.name)}</a>`).join('')
    : '<span class="hint">—</span>';
}

async function loadProfileIntoUI(name, go) {
  const r = await api('/api/library/load?kind=profile&name=' + encodeURIComponent(name));
  localStorage.setItem('va_last_profile', name);
  state.singer = name; $('#singer').value = name;
  renderReport(r.profile);
  $('#report-body').hidden = false; $('#create-body').hidden = false;
  $('#report-empty').hidden = true; $('#create-empty').hidden = true;
  await runCoaching(name);
  if (go) goto(go);
}
async function loadSongIntoUI(name, go) {
  const d = await api('/api/library/load?kind=song&name=' + encodeURIComponent(name));
  localStorage.setItem('va_last_song', name);
  state.singer = d.singer; state.title = d.title;
  $('#singer').value = d.singer; $('#title').value = d.title; $('#export-title').value = d.title;
  $('#report-body').hidden = false; $('#create-body').hidden = false;
  $('#report-empty').hidden = true; $('#create-empty').hidden = true;
  const baseMelody = d.melody || (d.variants && d.variants.optimized && d.variants.optimized.melody);
  const baseArr = d.arrangement || (d.variants && d.variants.optimized && d.variants.optimized.arrangement);
  const lyrics = d.lyrics || '';
  if (baseMelody) {
    state.work = {
      singer: d.singer, title: d.title, style: $('#style').value || 'pop', mood: $('#mood').value || '温柔',
      lang: 'zh', mode: 'fresh', seed: 42, key: baseMelody.key, bpm: baseMelody.bpm,
      melody: baseMelody, arrangement: baseArr, lyrics,
    };
  }
  setCreationMode('fresh');
  if (d.variants) renderVariants(d.variants);
  else if (baseMelody) {
    renderMelody(baseMelody, baseArr || {}, lyrics || d.abc || '');
    if (lyrics) $('#lyrics').value = lyrics;
  }
  if (go) goto(go);
}
/* 环境与 Agent 配置 */
async function loadSetup() {
  try {
    const st = await api('/api/setup/status');
    $('#setup-list').innerHTML = st.components.map((c) => `
      <div class="advice ${c.ready ? 'low' : 'mid'}">
        <div class="advice-head"><strong>${esc(c.label)}</strong>
          <span class="tag ${c.ready ? 'ok' : 'warn'}">${c.ready ? 'READY' : (vaLang === 'en' ? 'Downloadable' : '可按需下载')}</span></div>
        <p>${esc(c.detail)}</p>
        ${c.installable ? `<div class="actions"><button class="secondary" data-install="${c.key}">${vaLang === 'en' ? 'Check / Download' : '校验 / 按需下载'}${c.size_mb ? ` (${c.size_mb} MB)` : ''}</button></div>` : ''}
        ${c.hint ? `<div class="ex">${esc(c.hint)}</div>` : ''}
      </div>`).join('');
    $('#setup-note').textContent = st.note;
    $('#setup-list').querySelectorAll('[data-install]').forEach((b) => {
      b.onclick = async () => {
        b.disabled = true; b.textContent = vaLang === 'en' ? 'Downloading…' : '下载中…';
        try {
          const r = await api('/api/setup/install', { component: b.dataset.install });
          toast(r.detail, 6000);
          await loadSetup();
        } catch (e) { toast(e.message, 6500); b.disabled = false; }
      };
    });
  } catch (e) { $('#setup-list').textContent = e.message; }
}
function fillStepOverride() {
  const sid = $('#ag_s_step').value;
  const ov = (state.agents && state.agents.sampling_agent.step_overrides || {})[sid] || {};
  $('#ag_s_title').value = ov.title || '';
  $('#ag_s_hint').value = ov.hint || '';
}
async function loadAgents() {
  try {
    const r = await api('/api/agent/config');
    state.agents = r.config;
    const s = state.agents.sampling_agent, a = state.agents.analysis_agent;
    $('#ag_s_mode').value = s.mode; $('#ag_s_tone').value = s.tone;
    $('#ag_s_lang').value = s.language; $('#ag_s_gap').checked = !!s.auto_gap_detect;
    $('#ag_a_algo').value = a.algorithm;
    $('#ag_a_fmin').value = a.fmin; $('#ag_a_fmax').value = a.fmax;
    $('#ag_a_yth').value = a.yin_threshold; $('#ag_a_conf').value = a.min_conf;
    $('#ag_a_psearch').value = a.passaggio_search; $('#ag_a_lo').value = a.comfort_low_q;
    $('#ag_a_hi').value = a.comfort_high_q; $('#ag_a_psens').value = a.passaggio_sensitivity;
    $('#ag_a_timbre').checked = !!a.extract_timbre;
    const proto = await api('/api/protocol?mode=deep');
    const cur = $('#ag_s_step').value;
    $('#ag_s_step').innerHTML = proto.steps.map((x) => `<option value="${x.id}">${esc(x.title)}</option>`).join('');
    if (cur) $('#ag_s_step').value = cur;
    fillStepOverride();
  } catch (e) { $('#agent-msg').textContent = e.message; }
}
async function saveAgents(reset = false) {
  if (reset) {
    const r = await api('/api/agent/config', { config: {} });
    state.agents = r.config;
    await loadAgents();
    $('#agent-msg').textContent = vaLang === 'en' ? 'Defaults restored' : '已恢复默认';
    return;
  }
  const sid = $('#ag_s_step').value;
  const ov = Object.assign({}, (state.agents.sampling_agent.step_overrides || {}));
  const title = $('#ag_s_title').value.trim(), hint = $('#ag_s_hint').value.trim();
  if (title || hint) ov[sid] = Object.assign({}, ov[sid] || {}, ...(title ? [{ title }] : []), ...(hint ? [{ hint }] : []));
  else delete ov[sid];
  const config = {
    sampling_agent: {
      mode: $('#ag_s_mode').value, tone: $('#ag_s_tone').value, language: $('#ag_s_lang').value,
      auto_gap_detect: $('#ag_s_gap').checked, step_overrides: ov,
    },
    analysis_agent: {
      algorithm: $('#ag_a_algo').value,
      fmin: Number($('#ag_a_fmin').value) || 60, fmax: Number($('#ag_a_fmax').value) || 1100,
      yin_threshold: Number($('#ag_a_yth').value) || 0.15, min_conf: Number($('#ag_a_conf').value) || 0.6,
      passaggio_search: Number($('#ag_a_psearch').value) || 5,
      comfort_low_q: Number($('#ag_a_lo').value) || 0.08, comfort_high_q: Number($('#ag_a_hi').value) || 0.88,
      passaggio_sensitivity: Number($('#ag_a_psens').value) || 1.0,
      extract_timbre: $('#ag_a_timbre').checked,
    },
  };
  const r = await api('/api/agent/config', { config });
  state.agents = r.config;
  await loadProtocol();
  $('#agent-msg').textContent = vaLang === 'en' ? 'Saved & applied to next sampling/analysis' : '已保存，下次采样与分析立即生效';
  toast($('#agent-msg').textContent);
}

function bind() {
  if ($('#rt-btn')) $('#rt-btn').onclick = toggleRealtime;
  // 局域网访问（手机/平板）
  if ($('#lan-toggle')) {
    $('#lan-toggle').onclick = async () => {
      const turningOn = !(state.lan && state.lan.enabled);
      const btn = $('#lan-toggle');
      btn.disabled = true;
      try {
        const st = await api('/api/lan/toggle', { enabled: turningOn });
        renderLan(st);
        toast(turningOn ? '局域网访问已开启' : '局域网访问已关闭');
      } catch (e) { toast(e.message, 6500); }
      finally { btn.disabled = false; }
    };
  }
  if ($('#llm-mode')) {
    $('#llm-mode').addEventListener('click', (e) => {
      const b = e.target.closest('[data-llmmode]'); if (!b) return;
      llmMode = b.dataset.llmmode;
      document.querySelectorAll('#llm-mode button').forEach((x) => x.classList.toggle('active', x === b));
      $('#llm-local-panel').hidden = llmMode !== 'local';
      $('#llm-api-panel').hidden = llmMode !== 'api';
    });
    $('#llm-save').onclick = saveLLM;
    $('#llm-test').onclick = testLLM;
    $('#llm-balance-refresh').onclick = refreshLLMBalance;
    $('#llm-dl-runtime').onclick = () => downloadLLM('runtime');
  }
  $('#start-mode').addEventListener('click', (e) => { const b = e.target.closest('[data-smode]'); if (b) setStartMode(b.dataset.smode); });
  $('#nav').addEventListener('click', (e) => { const b = e.target.closest('.nav-btn'); if (b) goto(b.dataset.step); });
  $('#mobile-nav').addEventListener('click', (e) => { const b = e.target.closest('button[data-step]'); if (b) goto(b.dataset.step); });
  $('#setup-refresh').onclick = loadSetup;
  $('#agent-save').onclick = () => saveAgents(false);
  $('#agent-reset').onclick = () => saveAgents(true);
  $('#ag_s_step').onchange = fillStepOverride;
  document.querySelectorAll('[data-goto]').forEach((b) => b.onclick = () => goto(b.dataset.goto));
  $('#mode-row').addEventListener('click', (e) => {
    const b = e.target.closest('.mode-btn'); if (!b) return;
    document.querySelectorAll('.mode-btn').forEach((x) => x.classList.remove('active'));
    b.classList.add('active'); state.mode = b.dataset.mode; loadProtocol();
  });
  $('#create-mode').addEventListener('click', (e) => {
    const b = e.target.closest('[data-vmode]'); if (!b) return;
    document.querySelectorAll('#create-mode button').forEach((x) => x.classList.remove('active'));
    b.classList.add('active'); state.createMode = b.dataset.vmode;
    $('#compose-btn').textContent = t(state.createMode === 'dual' ? 'btn.compare' : 'btn.compose');
  });
  $('#creation-mode').addEventListener('click', (e) => {
    const b = e.target.closest('[data-cmode]'); if (b) setCreationMode(b.dataset.cmode);
  });
  $('#ref-extract').onclick = loadReference;
  $('#ref-parse').onclick = loadReference;
  $('#regen-melody').onclick = () => regenPart('melody');
  $('#regen-lyrics').onclick = () => regenPart('lyrics');
  $('#regen-arrangement').onclick = () => regenPart('arrangement');
  $('#regen-vocals').onclick = () => regenPart('vocals');
  $('#style').onchange = () => { if ($('#arr-style')) $('#arr-style').value = $('#style').value; };
  $('#arr-style').onchange = () => { if ($('#style')) $('#style').value = $('#arr-style').value; };
  document.querySelectorAll('.lang-toggle:not(.device-toggle) button[data-lang]').forEach((b) => b.onclick = async () => {
    setLang(b.dataset.lang); setTheme(document.documentElement.dataset.theme); setDevice(document.body.dataset.device);
    await Promise.all([loadProtocol(), loadCaps(), refreshProfiles(), loadEnv(), loadSetup(), loadTraining(), loadLazyToday(), renderOfflineCard()]);
    if (state.profile) renderReport(state.profile);
  });
  $('#rec-btn').onclick = async () => {
    if (state.recorder && state.recorder.state === 'recording') {
      state.recorder.stop(); clearInterval(state.timer);
      $('#rec-btn').classList.remove('recording'); $('#rec-label').textContent = t('btn.record');
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? 'audio/webm;codecs=opus' : '';
      state.recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      state.chunks = [];
      state.recorder.ondataavailable = (e) => e.data.size && state.chunks.push(e.data);
      state.recorder.onstop = () => {
        stream.getTracks().forEach((x) => x.stop());
        const blob = new Blob(state.chunks, { type: state.recorder.mimeType || 'audio/webm' });
        analyzeFile(new File([blob], 'live-recording.webm', { type: blob.type }));
      };
      state.recorder.start(); startTimer();
      $('#rec-btn').classList.add('recording'); $('#rec-label').textContent = t('btn.recording');
    } catch (e) { toast('Mic: ' + e.message, 6500); }
  };
  $('#file-input').onchange = (e) => e.target.files[0] && analyzeFile(e.target.files[0]);
  $('#coach-btn').onclick = () => runCoaching();
  $('#lib-profiles').addEventListener('click', (e) => {
    const b = e.target.closest('[data-act]'); if (!b) return;
    const name = b.dataset.name, act = b.dataset.act;
    if (act === 'report') loadProfileIntoUI(name, 'report');
    else if (act === 'plan') loadProfileIntoUI(name, 'report');
    else if (act === 'create') loadProfileIntoUI(name, 'create');
  });
  $('#lib-songs').addEventListener('click', (e) => {
    const b = e.target.closest('[data-act]'); if (!b) return;
    loadSongIntoUI(b.dataset.name, 'create');
  });
  $('#compose-btn').onclick = () => state.createMode === 'dual' ? compareVariants() : compose();
  $('#check-btn').onclick = checkLyrics;
  $('#build-wf-btn').onclick = buildWorkflow;
  $('#clone-btn').onclick = prepareClone;
  $('#align-btn').onclick = runAlign;
  $('#songlrc-wf-btn').onclick = buildSongLrcWorkflow;
  $('#export-btn').onclick = exportBundle;
  let resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (!state.profile) return;
      drawHeatmap(state.profile.analysis);
      if (chartState.data) drawChartLayered(chartState.data);
    }, 180);
  });
}

function renderLan(st) {
  state.lan = st;
  const tag = $('#lan-tag'), btn = $('#lan-toggle'), urls = $('#lan-urls');
  tag.textContent = st.enabled ? `已开启 · 端口 ${st.port}` : '未开启';
  tag.className = 'tag ' + (st.enabled ? 'ok' : 'muted');
  btn.textContent = st.enabled ? '关闭局域网访问' : '开启局域网访问';
  btn.className = st.enabled ? 'secondary' : 'primary';
  const list = st.enabled ? st.urls : st.potential_urls;
  urls.innerHTML = list && list.length
    ? `<div class="hint" style="margin:0 0 6px">${st.enabled ? '手机/平板浏览器打开：' : '开启后可用的地址：'}</div>`
      + list.map((u) => `<div class="key-row" style="margin-bottom:6px"><span class="mono">${esc(u)}</span><button class="ghost" data-copy="${esc(u)}">复制</button></div>`).join('')
    : '<div class="hint">没有检测到局域网 IP（可能未连接 Wi‑Fi/网线）。</div>';
  urls.querySelectorAll('[data-copy]').forEach((b) => {
    b.onclick = async () => {
      try { await navigator.clipboard.writeText(b.dataset.copy); toast('地址已复制'); }
      catch { toast(b.dataset.copy, 6000); }
    };
  });
  $('#lan-warning').textContent = st.warning || '';
}
async function loadLanStatus() {
  try { renderLan(await api('/api/lan/status')); }
  catch (e) { if ($('#lan-tag')) $('#lan-tag').textContent = '状态未知'; }
}

/* 大模型：本地 Qwen / 网络 API、token 用量与余额 */
let llmState = null, llmPoll = null, llmMode = 'off';
function fmtNum(n) { return Number(n || 0).toLocaleString('zh-CN'); }
function llmProgressText(p) {
  if (!p) return '';
  if (p.status === 'running') {
    const t = p.total ? ` ${(p.done / 1048576).toFixed(0)}/${(p.total / 1048576).toFixed(0)} MB` : '';
    return `下载中…${t}`;
  }
  if (p.status === 'error') return '下载失败：' + (p.error || '未知错误');
  if (p.status === 'done') return '已完成';
  return '';
}
function renderLLM(st) {
  llmState = st;
  const cfg = st.config;
  llmMode = cfg.mode || 'off';
  document.querySelectorAll('#llm-mode button').forEach((b) => b.classList.toggle('active', b.dataset.llmmode === llmMode));
  $('#llm-tag').textContent = llmMode === 'off' ? '未启用（离线模板）' : llmMode === 'local' ? '本地 Qwen' : '网络 API';
  $('#llm-tag').className = 'tag ' + (llmMode === 'off' ? 'muted' : 'ok');
  $('#llm-device').textContent = '本机检测：' + st.device.reason;
  $('#llm-local-panel').hidden = llmMode !== 'local';
  $('#llm-api-panel').hidden = llmMode !== 'api';
  const selected = cfg.local.model || st.device.recommended;
  $('#llm-models').innerHTML = st.models.map((m) => {
    const p = m.progress;
    return `<div class="advice ${m.recommended ? 'low' : 'mid'}">
      <div class="advice-head"><label style="display:flex;gap:8px;align-items:center;cursor:pointer">
        <input type="radio" name="llm-local-model" value="${m.id}" ${m.id === selected ? 'checked' : ''} ${m.installed ? '' : 'disabled'} />
        <strong>${esc(m.label)}</strong></label>
        <span class="tag ${m.installed ? 'ok' : m.downloading ? 'warn' : 'muted'}">${m.recommended ? '推荐 · ' : ''}${m.installed ? '已下载' : m.downloading ? '下载中' : '未下载'}</span></div>
      <div class="actions">
        ${m.installed ? '' : `<button class="secondary" data-dl-model="${m.id}" ${m.downloading ? 'disabled' : ''}>下载 ${m.size_gb} GB</button>`}
        <span class="hint">${esc(llmProgressText(p))}</span>
      </div></div>`;
  }).join('');
  $('#llm-models').querySelectorAll('[data-dl-model]').forEach((b) => {
    b.onclick = () => downloadLLM(b.dataset.dlModel);
  });
  const rt = st.runtime;
  $('#llm-runtime-status').textContent = rt.installed ? '运行时已就绪' : (rt.downloading ? llmProgressText(rt.progress) : '运行时未下载（约 30 MB）');
  $('#llm-dl-runtime').textContent = rt.installed ? '重新校验运行时' : '下载 llama.cpp 运行时';
  // API 配置回填
  if (document.activeElement !== $('#llm-base')) $('#llm-base').value = cfg.api.base_url || '';
  if (document.activeElement !== $('#llm-model')) $('#llm-model').value = cfg.api.model || '';
  if (document.activeElement !== $('#llm-balance-path')) $('#llm-balance-path').value = cfg.api.balance_path || '';
  if (document.activeElement !== $('#llm-temp')) $('#llm-temp').value = cfg.api.temperature ?? 0.8;
  if (document.activeElement !== $('#llm-max')) $('#llm-max').value = cfg.api.max_tokens ?? 1200;
  $('#llm-key').placeholder = cfg.api.key_set ? `已保存（尾号 ${cfg.api.key_tail}），留空不修改` : 'sk-...';
  $('#llm-key-hint').textContent = cfg.api.key_set ? `当前已保存 API key（尾号 ${cfg.api.key_tail}）；留空保存不会覆盖。` : '尚未保存 API key。';
  const u = st.usage || {};
  $('#llm-calls').textContent = fmtNum(u.calls);
  $('#llm-pt').textContent = fmtNum(u.prompt_tokens);
  $('#llm-ct').textContent = fmtNum(u.completion_tokens);
  $('#llm-tt').textContent = fmtNum(u.total_tokens);
  renderLLMBalance(st.balance);
  const busy = st.models.some((m) => m.downloading) || rt.downloading;
  if (busy && !llmPoll) {
    llmPoll = setTimeout(async () => { llmPoll = null; try { await loadLLMStatus(); } catch (e) { /* ignore */ } }, 2500);
  }
}
function renderLLMBalance(b) {
  const el = $('#llm-balance');
  if (!b) { el.textContent = '尚未查询余额'; return; }
  if (!b.supported) { el.textContent = b.message || '暂无余额信息'; return; }
  const cur = b.currency || '';
  const total = b.total_balance ?? b.raw?.total_balance ?? '—';
  el.innerHTML = `账户余额：<strong class="mono">${esc(total)} ${esc(cur)}</strong>`
    + (b.granted_balance !== undefined ? ` · 赠金 ${esc(b.granted_balance)} / 充值 ${esc(b.topped_up_balance)}` : '');
}
async function loadLLMStatus() {
  try { renderLLM(await api('/api/llm/status')); }
  catch (e) { if ($('#llm-tag')) $('#llm-tag').textContent = '状态未知'; }
}
async function saveLLM() {
  const patch = {
    mode: llmMode,
    api: {
      base_url: $('#llm-base').value.trim(), model: $('#llm-model').value.trim(),
      balance_path: $('#llm-balance-path').value.trim(),
      temperature: Number($('#llm-temp').value) || 0.8,
      max_tokens: Number($('#llm-max').value) || 1200,
    },
    local: {},
  };
  const sel = document.querySelector('input[name="llm-local-model"]:checked');
  if (sel) patch.local.model = sel.value;
  const key = $('#llm-key').value.trim();
  if (key) patch.api.api_key = key;
  try {
    const r = await api('/api/llm/config', { config: patch });
    renderLLM(r.status);
    if (key) $('#llm-key').value = '';
    toast('大模型配置已保存（仅存本机）');
  } catch (e) { toast(e.message, 6000); }
}
async function testLLM() {
  const out = $('#llm-test-out');
  out.textContent = llmMode === 'local' ? '正在测试本地 Qwen（首次加载模型可能需要几十秒）…' : '正在测试 API 连接…';
  try {
    await saveLLM();
    const r = await api('/api/llm/test', { mode: llmMode });
    out.textContent = '连接成功：' + (r.reply || '').trim().slice(0, 80);
    if (r.status) renderLLM(r.status);
    toast('大模型连接测试通过');
  } catch (e) { out.textContent = '测试失败：' + e.message; toast(e.message, 6500); }
}
async function refreshLLMBalance() {
  try {
    const b = await api('/api/llm/balance');
    renderLLMBalance(b);
    if (llmState) llmState.balance = b;
    toast(b.supported ? '余额已刷新' : (b.message || '该服务商不支持余额查询'));
  } catch (e) { toast(e.message, 6000); }
}
async function downloadLLM(component) {
  try {
    await api('/api/llm/download', { component });
    toast('已开始下载：' + component, 4000);
    await loadLLMStatus();
  } catch (e) { toast(e.message, 6000); }
}

async function init() {
  initTheme(); applyI18n(); bind(); initDevice(); initLazy();
  await Promise.all([loadProtocol(), loadPresets(), loadCaps(), loadLyricStatus(), loadEnv(), refreshProfiles(), loadLibrary(), loadSetup(), loadAgents(), loadTraining(), renderOfflineCard()]);
  loadLanStatus();
  loadLLMStatus();
  setStartMode(state.library && state.library.profiles.length ? 'sample' : 'train');
  // 通用体验：自动载入上次打开的档案；若本地只有一个档案则直接载入它
  if (state.library && state.library.profiles.length) {
    const savedP = localStorage.getItem('va_last_profile');
    const p = state.library.profiles.find((x) => x.singer === savedP)
      || (state.library.profiles.length === 1 ? state.library.profiles[0] : null);
    if (p) {
      try {
        await loadProfileIntoUI(p.singer);
        const savedS = localStorage.getItem('va_last_song');
        const s = state.library.songs.find((x) => x.id === savedS && x.singer === p.singer)
          || state.library.songs.find((x) => x.singer === p.singer);
        if (s) await loadSongIntoUI(s.id);
      } catch (e) { /* 自动载入失败不阻断界面 */ }
    }
  }
}
init().catch((e) => toast('Init: ' + e.message));
