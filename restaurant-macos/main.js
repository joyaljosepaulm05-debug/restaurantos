const fixPath = require('fix-path');
fixPath();
const { app, BrowserWindow, dialog, Tray, Menu, nativeImage } = require('electron');
const { spawn } = require('child_process');
const path  = require('path');
const http  = require('http');
const net   = require('net');
const fs    = require('fs');
const log   = require('electron-log');

log.transports.file.level = 'info';

// ── Paths ──────────────────────────────────────────────────────────────────────
const isDev = !app.isPackaged;

const DJANGO_BIN = isDev
  ? path.join(__dirname, '..', 'restaurant_os', 'dist', 'django_server', 'django_server')
  : path.join(process.resourcesPath, 'django-server', 'django_server');

const NEXTJS_DIR = isDev
  ? path.join(__dirname, '..', 'restaurant-pos', '.next', 'standalone')
  : path.join(process.resourcesPath, 'nextjs-server');

const DJANGO_PORT = 8000;
const NEXTJS_PORT = 3000;

let djangoProcess = null;
let nextProcess   = null;
let mainWindow    = null;
let splashWindow  = null;
let tray          = null;

// ── Check if a port is already in use ─────────────────────────────────────────
function isPortInUse(port) {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once('error', () => resolve(true));   // port busy
    server.once('listening', () => {
      server.close();
      resolve(false);                             // port free
    });
    server.listen(port, '127.0.0.1');
  });
}

// ── Wait for a port to accept HTTP connections ─────────────────────────────────
// maxRetries × interval = total wait time
// Django needs ~60s on first run (migrations) so we wait up to 120s
function waitForPort(port, maxRetries = 120, interval = 1000) {
  return new Promise((resolve, reject) => {
    let attempts = 0;

    log.info(`Waiting for port ${port} (max ${maxRetries}s)...`);

    const check = () => {
      const req = http.get(
        { hostname: '127.0.0.1', port, path: '/', timeout: 800 },
        (res) => {
          log.info(`Port ${port} responded with status ${res.statusCode} ✓`);
          resolve();
        }
      );

      req.on('error', () => {
        attempts++;
        if (attempts >= maxRetries) {
          reject(new Error(
            `Port ${port} never became available after ${maxRetries} seconds.\n` +
            `Check ~/Library/Logs/RestaurantOS/main.log for details.`
          ));
        } else {
          // Log progress every 10 seconds
          if (attempts % 10 === 0) {
            log.info(`Still waiting for port ${port}... (${attempts}s elapsed)`);
          }
          setTimeout(check, interval);
        }
      });

      req.on('timeout', () => req.destroy());
    };

    check();
  });
}

// ── Splash screen ──────────────────────────────────────────────────────────────
function createSplash() {
  splashWindow = new BrowserWindow({
    width:       420,
    height:      300,
    frame:       false,
    transparent: true,
    alwaysOnTop: true,
    resizable:   false,
    webPreferences: { nodeIntegration: false },
  });
  splashWindow.loadFile(path.join(__dirname, 'splash.html'));
  splashWindow.center();
}

// ── Main window ────────────────────────────────────────────────────────────────
function createMainWindow() {
  mainWindow = new BrowserWindow({
    width:     1400,
    height:    900,
    minWidth:  1024,
    minHeight: 700,
    show:      false,
    titleBarStyle: 'hiddenInset',
    backgroundColor: '#f9fafb',
    webPreferences: {
      nodeIntegration:  false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.js'),
    },
  });

  mainWindow.loadURL(`http://127.0.0.1:${NEXTJS_PORT}`);

  mainWindow.once('ready-to-show', () => {
    if (splashWindow && !splashWindow.isDestroyed()) {
      splashWindow.close();
      splashWindow = null;
    }
    mainWindow.show();
    mainWindow.focus();
  });

  mainWindow.on('closed', () => { mainWindow = null; });

  if (isDev) {
    mainWindow.webContents.openDevTools({ mode: 'detach' });
  }
}

// ── Start Django ───────────────────────────────────────────────────────────────
async function startDjango() {
  log.info(`Django binary path: ${DJANGO_BIN}`);

  if (!fs.existsSync(DJANGO_BIN)) {
    throw new Error(
      `Django binary not found at:\n${DJANGO_BIN}\n\n` +
      `Run: cd restaurant_os && pyinstaller django_server.spec --clean`
    );
  }

  // Kill anything already on port 8000
  const busy = await isPortInUse(DJANGO_PORT);
  if (busy) {
    log.warn(`Port ${DJANGO_PORT} already in use — will try to connect to existing server`);
    // Maybe it's already running — just wait for it
    return waitForPort(DJANGO_PORT, 10, 500);
  }

  return new Promise((resolve, reject) => {
    djangoProcess = spawn(DJANGO_BIN, [], {
      env: {
        ...process.env,
        DJANGO_PORT:            String(DJANGO_PORT),
        DJANGO_SETTINGS_MODULE: 'config.settings.standalone',
      },
      stdio: ['ignore', 'pipe', 'pipe'],
    });

    // Stream Django logs
    djangoProcess.stdout.on('data', (d) => {
      const msg = d.toString().trim();
      log.info(`[Django] ${msg}`);
    });

    djangoProcess.stderr.on('data', (d) => {
      const msg = d.toString().trim();
      // Django prints normal logs to stderr too — don't treat as error
      log.info(`[Django] ${msg}`);
    });

    djangoProcess.on('exit', (code, signal) => {
      log.warn(`[Django] Process exited — code: ${code}, signal: ${signal}`);
      // If it exits before we resolve, that's a problem
      if (code !== 0 && code !== null) {
        reject(new Error(`Django exited unexpectedly with code ${code}`));
      }
    });

    djangoProcess.on('error', (err) => {
      log.error(`[Django] Spawn error: ${err.message}`);
      reject(err);
    });

    // Wait up to 120 seconds (migrations on first run can take a while)
    waitForPort(DJANGO_PORT, 120, 1000)
      .then(resolve)
      .catch(reject);
  });
}

// ── Start Next.js ──────────────────────────────────────────────────────────────
async function startNextJS() {
  const serverJs = path.join(NEXTJS_DIR, 'server.js');
  log.info(`Next.js server.js path: ${serverJs}`);

  if (!fs.existsSync(serverJs)) {
    throw new Error(
      `Next.js server.js not found at:\n${serverJs}\n\n` +
      `Run: cd restaurant-pos && npm run build`
    );
  }

  // Kill anything on port 3000
  const busy = await isPortInUse(NEXTJS_PORT);
  if (busy) {
    log.warn(`Port ${NEXTJS_PORT} already in use — connecting to existing server`);
    return waitForPort(NEXTJS_PORT, 10, 500);
  }

  return new Promise((resolve, reject) => {
    nextProcess = spawn('node', ['server.js'], {
      cwd: NEXTJS_DIR,
      env: {
        ...process.env,
        PORT:                String(NEXTJS_PORT),
        HOSTNAME:            '127.0.0.1',
        NEXT_PUBLIC_API_URL: `http://127.0.0.1:${DJANGO_PORT}`,
        NODE_ENV:            'production',
      },
      stdio: ['ignore', 'pipe', 'pipe'],
    });

    nextProcess.stdout.on('data', (d) => log.info(`[Next.js] ${d.toString().trim()}`));
    nextProcess.stderr.on('data', (d) => log.info(`[Next.js] ${d.toString().trim()}`));

    nextProcess.on('exit', (code, signal) => {
      log.warn(`[Next.js] Exited — code: ${code}, signal: ${signal}`);
    });

    nextProcess.on('error', (err) => {
      log.error(`[Next.js] Spawn error: ${err.message}`);
      reject(err);
    });

    // Next.js is fast — 30 seconds is plenty
    waitForPort(NEXTJS_PORT, 30, 1000)
      .then(resolve)
      .catch(reject);
  });
}

// ── Kill all processes ─────────────────────────────────────────────────────────
function killAll() {
  log.info('Shutting down child processes...');
  try { if (djangoProcess) { djangoProcess.kill('SIGTERM'); djangoProcess = null; } } catch {}
  try { if (nextProcess)   { nextProcess.kill('SIGTERM');   nextProcess   = null; } } catch {}
}

// ── System tray ────────────────────────────────────────────────────────────────
function createTray() {
  try {
    const iconPath = path.join(__dirname, 'assets', 'tray-icon.png');
    if (!fs.existsSync(iconPath)) return;

    const icon = nativeImage.createFromPath(iconPath);
    tray = new Tray(icon.resize({ width: 16, height: 16 }));
    tray.setToolTip('Restaurant OS');
    tray.setContextMenu(Menu.buildFromTemplate([
      { label: 'Open Restaurant OS', click: () => { if (mainWindow) mainWindow.show(); } },
      { type: 'separator' },
      { label: 'Quit', click: () => app.quit() },
    ]));
  } catch (e) {
    log.warn('Could not create tray:', e.message);
  }
}

// ── App ready ─────────────────────────────────────────────────────────────────
app.whenReady().then(async () => {
  createSplash();
  createTray();

  try {
    log.info('=== Restaurant OS Starting ===');
    log.info(`Mode: ${isDev ? 'development' : 'production'}`);
    log.info(`Django binary: ${DJANGO_BIN}`);
    log.info(`Next.js dir:   ${NEXTJS_DIR}`);

    log.info('Step 1/2: Starting Django backend...');
    await startDjango();
    log.info('Step 1/2: Django is ready ✓');

    log.info('Step 2/2: Starting Next.js frontend...');
    await startNextJS();
    log.info('Step 2/2: Next.js is ready ✓');

    log.info('Opening main window...');
    createMainWindow();

  } catch (err) {
    log.error('=== STARTUP FAILED ===');
    log.error(err.message);

    if (splashWindow && !splashWindow.isDestroyed()) {
      splashWindow.close();
    }

    const logPath = log.transports.file.getFile().path;

    dialog.showErrorBox(
      'Restaurant OS — Failed to Start',
      `${err.message}\n\nLog file:\n${logPath}`
    );

    app.quit();
  }
});

app.on('window-all-closed', (e) => {
  e.preventDefault();   // keep alive in tray on macOS
});

app.on('activate', () => {
  if (mainWindow === null) {
    createMainWindow();
  } else {
    mainWindow.show();
  }
});

app.on('before-quit', killAll);

// ── macOS native menu ──────────────────────────────────────────────────────────
app.on('ready', () => {
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    {
      label: app.name,
      submenu: [
        { label: 'About Restaurant OS', role: 'about' },
        { type: 'separator' },
        { label: 'Hide',  role: 'hide' },
        { label: 'Quit',  accelerator: 'Cmd+Q', click: () => app.quit() },
      ],
    },
    {
      label: 'Edit',
      submenu: [
        { role: 'undo' }, { role: 'redo' }, { type: 'separator' },
        { role: 'cut' }, { role: 'copy' }, { role: 'paste' }, { role: 'selectAll' },
      ],
    },
    {
      label: 'View',
      submenu: [
        { role: 'reload' },
        { role: 'toggleDevTools' },
        { type: 'separator' },
        { role: 'togglefullscreen' },
      ],
    },
  ]));
});