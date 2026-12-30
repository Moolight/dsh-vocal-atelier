/**
 * 声域工坊桌面端（Electron 壳）
 * 启动本地 Python 后端 → 等待健康检查 → 用独立窗口加载界面。
 * 数据目录固定为 resources/app/data（便携版），不写系统盘。
 */
const { app, BrowserWindow, dialog, shell } = require('electron');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const http = require('node:http');

const APP_ROOT = __dirname;
const VERSION = (() => {
  try { return fs.readFileSync(path.join(APP_ROOT, 'VERSION'), 'utf8').trim(); } catch { return '1.0.0'; }
})();

let backend = null;
let win = null;

function log(line) {
  try {
    const dir = path.join(APP_ROOT, 'data');
    fs.mkdirSync(dir, { recursive: true });
    fs.appendFileSync(path.join(dir, 'desktop.log'), `[${new Date().toISOString()}] ${line}\n`, 'utf8');
  } catch { /* ignore */ }
}

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

function findPython() {
  const candidates = [
    process.env.VA_PYTHON,
    path.join(APP_ROOT, 'runtime', 'python.exe'),
    path.join(APP_ROOT, '..', '..', '..', '..', '.venv', 'Scripts', 'python.exe'),
    path.join(process.cwd(), '.venv', 'Scripts', 'python.exe'),
    'python',
  ].filter(Boolean);
  for (const c of candidates) {
    if (c === 'python' || fs.existsSync(c)) return c;
  }
  return 'python';
}

function probe(port) {
  return new Promise((resolve) => {
    const req = http.get({ host: '127.0.0.1', port, path: '/api/health', timeout: 1200 }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => { req.destroy(); resolve(false); });
  });
}

async function startBackend() {
  const port = await freePort();
  const python = findPython();
  const dataDir = path.join(APP_ROOT, 'data');
  fs.mkdirSync(dataDir, { recursive: true });
  const env = {
    ...process.env,
    VA_ENV: 'prod',
    VA_HOST: '127.0.0.1',
    VA_PORT: String(port),
    VA_DATA_DIR: dataDir,
    PYTHONIOENCODING: 'utf-8',
  };
  const script = path.join(APP_ROOT, 'backend', 'app.py');
  log(`start backend: ${python} ${script} port=${port}`);
  backend = spawn(python, [script], { cwd: APP_ROOT, env, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  backend.stdout.on('data', (d) => log('[out] ' + d.toString('utf8').trim()));
  backend.stderr.on('data', (d) => log('[err] ' + d.toString('utf8').trim()));
  backend.on('exit', (code) => log('backend exit ' + code));

  const deadline = Date.now() + 45000;
  while (Date.now() < deadline) {
    if (await probe(port)) { log('backend ready at ' + port); return port; }
    await new Promise((r) => setTimeout(r, 400));
  }
  throw new Error('本地后端启动超时（45 秒）。请检查是否已安装 Python 依赖，日志见 data/desktop.log');
}

async function createWindow() {
  const port = await startBackend();
  win = new BrowserWindow({
    width: 1320,
    height: 900,
    minWidth: 1000,
    minHeight: 680,
    title: `声域工坊 Vocal Atelier v${VERSION}`,
    backgroundColor: '#090e16',
    autoHideMenuBar: true,
    show: false,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });
  win.once('ready-to-show', () => win.show());
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  await win.loadURL(`http://127.0.0.1:${port}/`);
  win.on('closed', () => { win = null; });
}

function stopBackend() {
  if (backend && !backend.killed) {
    try { backend.kill(); } catch { /* ignore */ }
  }
  backend = null;
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (win) { if (win.isMinimized()) win.restore(); win.focus(); }
  });
  app.whenReady().then(async () => {
    try {
      await createWindow();
    } catch (err) {
      log('startup failed: ' + err.message);
      dialog.showErrorBox('声域工坊启动失败', String(err.message || err));
      app.quit();
    }
  });
  app.on('window-all-closed', () => { stopBackend(); app.quit(); });
  app.on('before-quit', stopBackend);
  process.on('exit', stopBackend);
}
