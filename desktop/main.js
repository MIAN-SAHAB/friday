// Friday desktop app (Electron, MIT).
//
// One launcher for everything: on first run (installed app) it sets Friday up (Python env,
// Ollama, AI models), then on every start it makes sure Ollama and the Friday backend run and
// shows the HUD in a native, frameless window. Native file/folder pickers, a tray icon (Friday
// keeps listening when the window is closed) and the custom title bar live here too.
// The window only ever shows the local HUD; other links open in the default browser.

const { app, BrowserWindow, Menu, Notification, Tray, dialog, ipcMain, nativeImage, shell } = require("electron");
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const https = require("node:https");
const os = require("node:os");
const path = require("node:path");

// ------------------------------------------------------------------ layout
// Development: everything in the repo. Installed: code in <install>/resources/friday, and
// Python, models and personal data in %LOCALAPPDATA%\Friday (kept across updates).
const PACKAGED = app.isPackaged;
const CODE = PACKAGED ? path.join(process.resourcesPath, "friday") : path.resolve(__dirname, "..");
const HOME = PACKAGED ? path.join(process.env.LOCALAPPDATA || os.homedir(), "Friday") : CODE;
const VENV = PACKAGED ? path.join(HOME, "venv") : path.join(CODE, "backend", ".venv");
const UV = PACKAGED ? path.join(CODE, "bin", "uv.exe") : "uv";
const PY = path.join(VENV, "Scripts", "python.exe");
const HUD_URL = "http://127.0.0.1:8765/";
const ICON = path.join(__dirname, "assets", "icon.png");
const LOG_DIR = path.join(HOME, "data", "logs");
const LOG_FILE = path.join(LOG_DIR, "backend.log");
const SETUP_FILE = path.join(HOME, "setup.json");
const MODELS = ["qwen3:4b-q4_K_M", "nomic-embed-text"];

const ENV = {
  ...process.env,
  PYTHONIOENCODING: "utf-8",
  ...(PACKAGED ? {
    FRIDAY_HOME: HOME,
    FRIDAY_CONFIG: path.join(CODE, "config.yaml"),
    UV_PROJECT_ENVIRONMENT: VENV,
    UV_PYTHON_INSTALL_DIR: path.join(HOME, "python"),
    UV_CACHE_DIR: path.join(HOME, "uv-cache"),
  } : {}),
};

let win = null;
let tray = null;
let backend = null;          // child process, only if this app started it
let quitting = false;
let logStart = 0;            // where this launch's part of backend.log begins

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => showWindow());
}

// ------------------------------------------------------------------ helpers
function ping(url, timeoutMs = 1500) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: timeoutMs }, (res) => { res.resume(); resolve(res.statusCode < 500); });
    req.on("error", () => resolve(false));
    req.on("timeout", () => { req.destroy(); resolve(false); });
  });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Run a command; stream its last output line to the splash. Resolves with the exit code. */
function run(cmd, args, opts = {}) {
  return new Promise((resolve) => {
    const p = spawn(cmd, args, { cwd: opts.cwd || CODE, env: ENV, windowsHide: true, shell: !!opts.shell });
    const onData = (buf) => {
      const line = buf.toString("utf8").split(/[\r\n]+/).map((l) => l.trim()).filter(Boolean).pop();
      if (line && opts.progress !== false) setDetail(line.slice(0, 160));
    };
    p.stdout?.on("data", onData);
    p.stderr?.on("data", onData);
    p.on("exit", (code) => resolve(code ?? 1));
    p.on("error", () => resolve(1));
  });
}

function runScript(name) {
  // Development only: same scripts as start.ps1 (hidden, best effort).
  return run("powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
    "-File", path.join(CODE, "scripts", name)], { progress: false });
}

function download(url, dest, label) {
  return new Promise((resolve, reject) => {
    const get = (u, hops = 0) => https.get(u, { headers: { "User-Agent": "Friday-Setup" } }, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location && hops < 5) {
        res.resume();
        return get(new URL(res.headers.location, u).toString(), hops + 1);
      }
      if (res.statusCode !== 200) { res.resume(); return reject(new Error(`${label}: HTTP ${res.statusCode}`)); }
      const total = Number(res.headers["content-length"] || 0);
      let done = 0;
      const out = fs.createWriteStream(dest);
      res.on("data", (c) => {
        done += c.length;
        if (total) setDetail(`${label}: ${Math.floor((done / total) * 100)}% (${(done / 1e6).toFixed(0)} / ${(total / 1e6).toFixed(0)} MB)`);
      });
      res.pipe(out);
      out.on("finish", () => out.close(() => resolve(dest)));
      out.on("error", reject);
    }).on("error", reject);
    get(url);
  });
}

// ------------------------------------------------------------------ Ollama (runs the AI model)
function findOllama() {
  const local = path.join(process.env.LOCALAPPDATA || "", "Programs", "Ollama", "ollama.exe");
  if (fs.existsSync(local)) return local;
  const r = spawnSync("where", ["ollama"], { encoding: "utf8", windowsHide: true });
  return r.status === 0 ? r.stdout.split(/\r?\n/)[0].trim() : null;
}

async function ensureOllama({ install }) {
  if (await ping("http://127.0.0.1:11434/")) return;
  let exe = findOllama();
  if (!exe && install) {
    const { response } = await dialog.showMessageBox(win, {
      type: "question", buttons: ["Install Ollama", "Quit"], defaultId: 0, cancelId: 1,
      title: "Friday setup", message: "Friday needs Ollama to run her AI model on this PC.",
      detail: "Ollama is free and open source. Friday will download its official installer from ollama.com (about 1 GB) and open it.",
    });
    if (response !== 0) throw new Error("Friday can't run without Ollama. Open Friday again to install it.");
    setStatus("Downloading Ollama…");
    const file = await download("https://ollama.com/download/OllamaSetup.exe",
      path.join(os.tmpdir(), "OllamaSetup.exe"), "Ollama installer");
    setStatus("Installing Ollama… (follow its installer)");
    await run(file, [], { progress: false });
    exe = findOllama();
  }
  if (!exe) throw new Error("Ollama isn't installed. Install it from https://ollama.com and open Friday again.");
  if (!(await ping("http://127.0.0.1:11434/"))) {
    spawn(exe, ["serve"], { detached: true, stdio: "ignore", windowsHide: true }).unref();
  }
  for (let i = 0; i < 60; i++) {
    if (await ping("http://127.0.0.1:11434/")) return;
    await sleep(500);
  }
  throw new Error("Ollama didn't start. Open the Ollama app once, then start Friday again.");
}

function hasModel(name) {
  return new Promise((resolve) => {
    http.get("http://127.0.0.1:11434/api/tags", (res) => {
      let body = "";
      res.on("data", (c) => (body += c));
      res.on("end", () => {
        try { resolve(JSON.parse(body).models.some((m) => m.name === name || m.name === `${name}:latest`)); }
        catch { resolve(false); }
      });
    }).on("error", () => resolve(false));
  });
}

function pullModel(name) {
  return new Promise((resolve, reject) => {
    const req = http.request("http://127.0.0.1:11434/api/pull", { method: "POST" }, (res) => {
      let buf = "";
      res.on("data", (c) => {
        buf += c;
        const lines = buf.split("\n");
        buf = lines.pop();
        for (const l of lines) {
          try {
            const d = JSON.parse(l);
            if (d.error) return reject(new Error(`${name}: ${d.error}`));
            setDetail(d.total ? `${name}: ${Math.floor((d.completed || 0) / d.total * 100)}% of ${(d.total / 1e9).toFixed(1)} GB`
              : `${name}: ${d.status}`);
          } catch { /* partial line */ }
        }
      });
      res.on("end", resolve);
    });
    req.on("error", reject);
    req.end(JSON.stringify({ model: name, stream: true }));
  });
}

// ------------------------------------------------------------------ first-run setup (installed)
function readSetup() {
  try { return JSON.parse(fs.readFileSync(SETUP_FILE, "utf8")); } catch { return {}; }
}

function saveSetup(s) {
  fs.mkdirSync(HOME, { recursive: true });
  fs.writeFileSync(SETUP_FILE, JSON.stringify(s, null, 2));
}

async function firstRunSetup() {
  const s = readSetup();
  if (s.version === app.getVersion() && s.done) return;
  setStatus("Setting up Friday… (first start, this takes a while)");

  setStatus("Installing Friday's Python environment…");
  if (await run(UV, ["sync", "--frozen", "--no-dev"], { cwd: path.join(CODE, "backend") }) !== 0) {
    throw new Error("Setting up Python failed. Check your internet connection and open Friday again.");
  }

  await ensureOllama({ install: true });
  for (const m of MODELS) {
    if (await hasModel(m)) continue;
    setStatus(`Downloading Friday's AI model (${m})…`);
    await pullModel(m);
  }

  setStatus("Downloading voice models…");
  if (await run(PY, ["-m", "friday.audio.download"], { cwd: path.join(CODE, "backend") }) !== 0) {
    throw new Error("Downloading the voice models failed. Open Friday again to retry.");
  }

  if (!s.imageAsked) {
    const { response } = await dialog.showMessageBox(win, {
      type: "question", buttons: ["Yes, download it", "Not now"], defaultId: 1, cancelId: 1,
      title: "Friday setup", message: "Also set up picture generation?",
      detail: "Lets Friday draw images locally with FLUX.1-schnell. About 10 GB more to download; needs an NVIDIA GPU. You can skip it.",
    });
    s.imageAsked = true;
    saveSetup(s);
    if (response === 0) {
      setStatus("Downloading picture generation (about 10 GB)…");
      await run(PY, ["-m", "friday.imagegen.download"], { cwd: path.join(CODE, "backend") });
    }
  }
  saveSetup({ ...s, version: app.getVersion(), done: true, at: new Date().toISOString() });
}

// ------------------------------------------------------------------ backend
function startBackend() {
  const exe = path.join(VENV, "Scripts", "friday.exe");
  if (!fs.existsSync(exe)) {
    throw new Error(PACKAGED ? "Friday isn't set up yet. Open Friday again to finish setup."
      : `Backend not installed (${exe}). Run scripts\\setup.ps1 first.`);
  }
  fs.mkdirSync(LOG_DIR, { recursive: true });
  logStart = fs.existsSync(LOG_FILE) ? fs.statSync(LOG_FILE).size : 0;
  const log = fs.openSync(LOG_FILE, "a");
  backend = spawn(exe, [], { cwd: path.join(CODE, "backend"), env: ENV, windowsHide: true, stdio: ["ignore", log, log] });
  backend.on("exit", (code) => {
    backend = null;
    if (!quitting && win && !win.isDestroyed() && !win.webContents.getURL().startsWith("data:")) {
      win.loadURL(splashHtml(`Friday's backend stopped (code ${code}).`, diagnose().detail));
    }
  });
}

/** What went wrong this launch, from the new part of backend.log, with a plain-language fix. */
function diagnose() {
  let text = "";
  try { text = fs.readFileSync(LOG_FILE).subarray(logStart).toString("utf8"); } catch { /* no log */ }
  const lines = text.split(/\r?\n/).filter((l) => l.trim() && !l.includes("GET /api"));
  const tail = lines.slice(-6).join("\n");
  let fix = `See ${LOG_FILE} for details.`;
  let repairable = false;
  if (/No module named|No Python at|ModuleNotFoundError|DLL load failed/.test(text)) {
    fix = "Friday's Python packages are missing or broken. Repairing them usually fixes it.";
    repairable = true;
  } else if (/address already in use|10048|Only one usage of each socket/i.test(text)) {
    fix = "Port 8765 is already used by another program. Close it (or an old Friday) and try again.";
  }
  return { fix, detail: `${fix}\n\n${tail}`, repairable };
}

async function waitForBackend(seconds) {
  for (let i = 0; i < seconds * 2; i++) {
    if (await ping(`${HUD_URL}api/health`)) return true;
    if (!backend) return false; // it exited: no point waiting the full time
    await sleep(500);
  }
  return false;
}

/** Right after an update the previous version's backend can still be running: stop it (only
 *  processes from Friday's own Python environment) so the new code and packages are used. */
function stopStaleBackend() {
  const ps = `Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '${VENV.replace(/'/g, "''")}\\*' } | ` +
    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }";
  spawnSync("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command", ps], { windowsHide: true, timeout: 20000 });
}

async function ensureServices() {
  const updated = PACKAGED && readSetup().version !== app.getVersion();
  if (updated && await ping(`${HUD_URL}api/health`)) {
    setStatus("Finishing the update…");
    stopStaleBackend();
    for (let i = 0; i < 20 && await ping(`${HUD_URL}api/health`); i++) await sleep(500);
  }
  if (await ping(`${HUD_URL}api/health`)) return; // already running (e.g. scripts\start.ps1)
  if (PACKAGED) {
    await firstRunSetup();
    setStatus("Starting Ollama…");
    await ensureOllama({ install: false });
  } else {
    setStatus("Starting Ollama and private search…");
    await Promise.all([
      ping("http://127.0.0.1:11434/").then((up) => (up ? null : runScript("start-ollama.ps1"))),
      ping("http://127.0.0.1:8888/healthz").then((up) => (up ? null : runScript("start-searxng.ps1"))),
    ]);
  }
  for (let attempt = 0; attempt < 2; attempt++) {
    setStatus(attempt ? "Starting Friday again…" : "Starting Friday…");
    setDetail("");
    startBackend();
    if (await waitForBackend(120)) return;
    const d = diagnose();
    stopBackend();
    if (attempt === 0 && d.repairable) {  // self-repair once (uv sync), then retry
      setStatus("Repairing Friday's Python packages… this can take a minute.");
      const args = PACKAGED ? ["sync", "--frozen", "--no-dev"] : ["sync"];
      if (await run(UV, args, { cwd: path.join(CODE, "backend"), shell: !PACKAGED }) === 0) continue;
    }
    const err = new Error("Friday's backend didn't start.");
    err.detail = d.detail;
    throw err;
  }
}

// ------------------------------------------------------------------ window
const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

function splashHtml(msg, detail = "") {
  return `data:text/html;charset=utf-8,${encodeURIComponent(`<!doctype html><html><body style="margin:0;height:100vh;
    display:grid;place-items:center;background:#0d0b12;color:#c4b5fd;font:15px 'Segoe UI',system-ui,sans-serif;
    -webkit-app-region:drag">
    <div style="text-align:center;max-width:760px;padding:24px"><div style="font-size:26px;font-weight:600;letter-spacing:.04em;background:linear-gradient(135deg,#a78bfa,#f472b6);
    -webkit-background-clip:text;color:transparent">Friday</div>
    <p id="s" style="color:#8f87a0;margin-top:14px">${esc(msg)}</p>
    <pre id="d" style="display:${detail ? "block" : "none"};text-align:left;white-space:pre-wrap;color:#fbbf24;
      background:#16131d;border:1px solid #2c2638;border-radius:12px;padding:14px;font:12px Consolas,monospace;
      -webkit-app-region:no-drag;user-select:text">${esc(detail)}</pre></div></body></html>`)}`;
}

function onSplash() {
  return win && !win.isDestroyed() && win.webContents.getURL().startsWith("data:");
}

function setStatus(msg) {
  if (onSplash()) {
    win.webContents.executeJavaScript(`document.getElementById("s").textContent=${JSON.stringify(msg)}`).catch(() => {});
  }
}

function setDetail(text) {
  if (onSplash()) {
    win.webContents.executeJavaScript(`(()=>{const d=document.getElementById("d");d.textContent=${JSON.stringify(text)};
      d.style.display=${text ? "'block'" : "'none'"};d.style.color="#8f87a0"})()`).catch(() => {});
  }
}

function createWindow(url) {
  win = new BrowserWindow({
    width: 1400, height: 900, minWidth: 900, minHeight: 600,
    backgroundColor: "#0d0b12", title: "Friday", icon: ICON, autoHideMenuBar: true, show: false,
    frame: false, // Friday draws her own title bar (drag area + window buttons) in the HUD
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true, nodeIntegration: false, sandbox: true,
    },
  });
  win.once("ready-to-show", () => win.show());
  win.on("closed", () => { win = null; });
  const sendMax = () => win && !win.isDestroyed() && win.webContents.send("window:maximized", win.isMaximized());
  win.on("maximize", sendMax);
  win.on("unmaximize", sendMax);
  win.loadURL(url || splashHtml("Starting…"));

  // Only the local HUD may load in this window; any other link opens in the default browser
  // (that's also how "Sign in" reaches the Friday account website).
  const allowed = (u) => u.startsWith(HUD_URL) || u.startsWith("data:");
  win.webContents.on("will-navigate", (e, u) => {
    if (!allowed(u)) {
      e.preventDefault();
      if (/^https?:\/\//.test(u)) shell.openExternal(u);
    }
  });
  win.webContents.setWindowOpenHandler(({ url: u }) => {
    if (/^https?:\/\//.test(u) && !u.startsWith(HUD_URL)) shell.openExternal(u);
    return { action: "deny" };
  });
  // The backend owns the microphone; the page never needs camera/mic/location.
  win.webContents.session.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));

  win.on("close", (e) => {
    if (!quitting) { // keep running in the tray: Friday still listens for "Friday, …"
      e.preventDefault();
      win.hide();
    }
  });
}

function showWindow() {
  if (!win || win.isDestroyed()) { // e.g. the page closed itself: build a fresh one
    createWindow(HUD_URL);
    return;
  }
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

function createTrayMenu() {
  const updateItem = update.state === "ready"
    ? { label: `Restart to update to ${update.available}`, click: installUpdate }
    : update.state === "downloading"
      ? { label: `Downloading update… ${update.percent}%`, enabled: false }
      : { label: "Check for updates", enabled: PACKAGED && update.state !== "checking",
          click: () => updater?.checkForUpdates().catch(() => {}) };
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: "Open Friday", click: showWindow },
    { label: "Open data folder", click: () => shell.openPath(HOME) },
    { type: "separator" },
    updateItem,
    { label: `Version ${app.getVersion()}`, enabled: false },
    { type: "separator" },
    { label: "Quit Friday", click: () => { quitting = true; app.quit(); } },
  ]));
}

function createTray() {
  tray = new Tray(nativeImage.createFromPath(path.join(__dirname, "assets", "tray.png")));
  tray.setToolTip("Friday");
  createTrayMenu();
  tray.on("click", showWindow);
}

// ------------------------------------------------------------------ updates (installed app only)
// New versions are published as GitHub Releases (with latest.yml). Friday checks on start and
// every few hours, downloads in the background, and asks to restart; personal data, Python and
// models live in %LOCALAPPDATA%\Friday and are untouched. After the update, firstRunSetup sees
// the new version and refreshes the Python packages (models already present are skipped).
const UPDATE_EVERY_MS = 4 * 60 * 60 * 1000;
let updater = null;
let update = { state: PACKAGED ? "idle" : "dev", version: app.getVersion(), available: null, percent: 0, error: "" };

function setUpdate(patch) {
  const before = update.state;
  update = { ...update, ...patch };
  if (update.state !== before) {
    logUpdate(`${update.state}${update.available ? ` ${update.available}` : ""}${update.error ? ` ${update.error}` : ""}`);
  }
  if (win && !win.isDestroyed()) win.webContents.send("update:status", update);
  if (tray) createTrayMenu();
}

function logUpdate(line) {
  try {
    fs.mkdirSync(LOG_DIR, { recursive: true });
    fs.appendFileSync(path.join(LOG_DIR, "updates.log"), `${new Date().toISOString()} ${line}\n`);
  } catch { /* logging is best effort */ }
}

function initUpdater() {
  if (!PACKAGED) return;
  logUpdate(`start ${app.getVersion()}${process.argv.includes("--updated") ? " (just updated)" : ""}`);
  try {
    ({ autoUpdater: updater } = require("electron-updater"));
  } catch (err) {
    setUpdate({ state: "error", error: `Updater unavailable: ${err.message}` });
    return;
  }
  updater.autoDownload = true;
  updater.autoInstallOnAppQuit = true;   // also installs when Friday is quit normally
  updater.logger = null;
  // Testing only: point the updater at a local folder served over HTTP instead of GitHub.
  if (process.env.FRIDAY_UPDATE_URL) updater.setFeedURL({ provider: "generic", url: process.env.FRIDAY_UPDATE_URL });
  updater.on("checking-for-update", () => setUpdate({ state: "checking", error: "" }));
  updater.on("update-not-available", () => setUpdate({ state: "none" }));
  updater.on("update-available", (i) => setUpdate({ state: "downloading", available: i.version, percent: 0 }));
  updater.on("download-progress", (p) => setUpdate({ state: "downloading", percent: Math.round(p.percent) }));
  updater.on("update-downloaded", (i) => {
    setUpdate({ state: "ready", available: i.version, percent: 100 });
    // Testing only: install straight away, exactly like clicking "Restart to update".
    if (process.env.FRIDAY_UPDATE_TEST_INSTALL === "1") return void setTimeout(installUpdate, 3000);
    if (Notification.isSupported()) {
      const n = new Notification({ title: `Friday ${i.version} is ready`, body: "Restart Friday to update.", icon: ICON });
      n.on("click", showWindow);
      n.show();
    }
  });
  updater.on("error", (err) => setUpdate({ state: "error", error: String(err?.message || err).split("\n")[0].slice(0, 200) }));
  const check = () => updater.checkForUpdates().catch(() => { /* reported by the error event */ });
  setTimeout(check, 15_000);           // let Friday finish starting first
  setInterval(check, UPDATE_EVERY_MS);
}

/** The backend runs as friday.exe -> python.exe: stop the whole tree so files and the port are free. */
function stopBackend() {
  if (!backend) return;
  const pid = backend.pid;
  backend = null;
  try { spawnSync("taskkill", ["/PID", String(pid), "/T", "/F"], { windowsHide: true }); } catch { /* gone */ }
}

function installUpdate() {
  if (!updater || update.state !== "ready") return false;
  quitting = true;
  stopBackend();
  setImmediate(() => updater.quitAndInstall(true, true)); // silent install, then reopen Friday
  return true;
}

ipcMain.handle("update", async (_e, action) => {
  if (action === "install") return installUpdate();
  if (action === "check" && updater && !["checking", "downloading", "ready"].includes(update.state)) {
    await updater.checkForUpdates().catch(() => {});
  }
  return update;
});

// ------------------------------------------------------------------ window buttons (custom title bar)
ipcMain.handle("window", (e, action) => {
  const w = BrowserWindow.fromWebContents(e.sender);
  if (!w) return false;
  if (action === "minimize") w.minimize();
  else if (action === "toggle-maximize") (w.isMaximized() ? w.unmaximize() : w.maximize());
  else if (action === "close") w.close(); // hides to the tray (see the close handler)
  return w.isMaximized();
});

// ------------------------------------------------------------------ native pickers
ipcMain.handle("pick", async (_e, kind) => {
  const folder = kind === "folder";
  const r = await dialog.showOpenDialog(win, {
    title: folder ? "Choose a folder for Friday" : "Choose files for Friday",
    properties: folder ? ["openDirectory"] : ["openFile", "multiSelections"],
  });
  return r.canceled ? [] : r.filePaths;
});

// ------------------------------------------------------------------ lifecycle
// Startup problems in the main process otherwise vanish silently (no console when installed).
function logMain(what, err) {
  try {
    fs.mkdirSync(LOG_DIR, { recursive: true });
    fs.appendFileSync(path.join(LOG_DIR, "desktop.log"),
      `${new Date().toISOString()} ${app.getVersion()} ${what}: ${err?.stack || err}\n`);
  } catch { /* nothing else to do */ }
}
process.on("uncaughtException", (err) => logMain("uncaught", err));
process.on("unhandledRejection", (err) => logMain("unhandled rejection", err));

app.whenReady().then(async () => {
  app.setAppUserModelId("com.friday.desktop");
  createWindow();
  try { createTray(); } catch (err) { logMain("tray", err); }  // never let the tray block startup
  try { initUpdater(); } catch (err) { logMain("updater", err); }
  // Progress messages go into the splash page, so wait until it has loaded.
  await new Promise((r) => (win.webContents.isLoading() ? win.webContents.once("did-finish-load", r) : r()));
  try {
    await ensureServices();
    await win.loadURL(HUD_URL);
  } catch (err) {
    await win.loadURL(splashHtml(String(err.message || err), err.detail || ""));
  }
});

app.on("before-quit", () => {
  quitting = true;
  stopBackend(); // only the backend this app started
});

app.on("window-all-closed", () => { /* stay in the tray */ });
