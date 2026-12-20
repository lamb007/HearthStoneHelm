const {
  app,
  BrowserWindow,
  desktopCapturer,
  Menu,
  dialog,
  ipcMain,
  nativeTheme,
  shell,
  systemPreferences,
} = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const http = require('http');
const { spawn, execFileSync } = require('child_process');
const { syncWindowsPilotEngine, windowsBootstrapArgs } = require('./windows-bootstrap.cjs');
const { bindMatchOverlay } = require('./match-overlay.cjs');

const IS_MAC = process.platform === 'darwin';
const IS_WIN = process.platform === 'win32';

function isWindowsAdmin() {
  if (!IS_WIN) return true;
  try {
    execFileSync('net', ['session'], { windowsHide: true, stdio: 'ignore' });
    return true;
  } catch {
    return false;
  }
}

function relaunchElevatedWindows() {
  if (!IS_WIN) return false;
  const portableExe = process.env.PORTABLE_EXECUTABLE_FILE;
  const targetExe = portableExe && fs.existsSync(portableExe) ? portableExe : process.execPath;
  const passArgs = [];
  if (!app.isPackaged && !portableExe) {
    for (const a of process.argv.slice(1)) {
      if (a && a !== '--elevated-retry') passArgs.push(a);
    }
  }
  passArgs.push('--elevated-retry');
  const psQuote = (s) => `'${String(s).replace(/'/g, "''")}'`;
  const argListExpr = `@(${passArgs.map(psQuote).join(', ')})`;
  const psCmd = `Start-Process -FilePath ${psQuote(targetExe)} -ArgumentList ${argListExpr} -Verb RunAs`;
  try {
    execFileSync('powershell.exe', ['-NoProfile', '-WindowStyle', 'Hidden', '-Command', psCmd], {
      windowsHide: true,
      stdio: 'ignore',
    });
    return true;
  } catch {
    return false;
  }
}

function maybeElevateWindowsOnStartup() {
  if (!IS_WIN) return false;
  if (
    process.env.HEARTHSTONEHELM_NO_ELEVATE === '1' ||
    process.argv.includes('--no-elevate') ||
    process.argv.includes('--elevated-retry')
  ) {
    return false;
  }
  if (isWindowsAdmin()) return false;
  return relaunchElevatedWindows();
}

// Ensure Clash / Surge / V2Ray / Windows & macOS system proxies never hijack 127.0.0.1 backend traffic
app.commandLine.appendSwitch('proxy-bypass-list', '<local>;127.0.0.1;localhost;[::1]');

let mainWindow = null;
let backendProc = null;
let backendManaged = false; // True when spawned by Electron OR adopted from projectRoot/log/ui_port.txt
let activeBackendInfo = null; // { url, port, token, pid, projectRoot, isProcessGroup }
let isQuitting = false;
let shutdownInProgress = false;
let envProbeInFlight = null;
let envInstallInFlight = false;
let lastEnvProbeResult = null;

function readJsonSafe(filePath) {
  try {
    if (!fs.existsSync(filePath)) return null;
    return JSON.parse(fs.readFileSync(filePath, 'utf8'));
  } catch {
    return null;
  }
}

function isPidAlive(pid) {
  const num = Number(pid);
  if (!Number.isInteger(num) || num <= 1) return false;
  try {
    process.kill(num, 0);
    return true;
  } catch (err) {
    return Boolean(err && err.code === 'EPERM');
  }
}

function isValidProjectRoot(dir) {
  if (!dir || typeof dir !== 'string') return false;
  try {
    return (
      fs.existsSync(path.join(dir, 'arriver', 'web_ui.py')) ||
      fs.existsSync(path.join(dir, 'web_ui.py'))
    );
  } catch {
    return false;
  }
}

function resolveWebUiScriptRel(projectRoot) {
  return fs.existsSync(path.join(projectRoot, 'arriver', 'web_ui.py'))
    ? path.join('arriver', 'web_ui.py')
    : 'web_ui.py';
}

function resolveBootstrapScriptRel(projectRoot) {
  return fs.existsSync(path.join(projectRoot, 'scripts', 'env_bootstrap.py'))
    ? path.join('scripts', 'env_bootstrap.py')
    : 'env_bootstrap.py';
}

function resolvePortFilePath(projectRoot) {
  const arriverPort = path.join(projectRoot, 'arriver', 'log', 'ui_port.txt');
  if (fs.existsSync(arriverPort)) return arriverPort;
  const rootPort = path.join(projectRoot, 'log', 'ui_port.txt');
  if (fs.existsSync(rootPort)) return rootPort;
  return fs.existsSync(path.join(projectRoot, 'arriver')) ? arriverPort : rootPort;
}

function getUserLocatorPath() {
  return path.join(app.getPath('userData'), 'backend-locator.json');
}

function getUiPreferencesPath() {
  return path.join(app.getPath('userData'), 'ui-preferences.json');
}

function readSavedThemeMode(projectRoot) {
  const prefs = readJsonSafe(getUiPreferencesPath());
  if (prefs && ['light', 'dark', 'system'].includes(prefs.themeMode)) {
    return prefs.themeMode;
  }
  if (projectRoot) {
    const uiCfgCandidates = [
      path.join(projectRoot, 'arriver', 'ui_config.json'),
      path.join(projectRoot, 'ui_config.json'),
    ];
    for (const p of uiCfgCandidates) {
      const cfg = readJsonSafe(p);
      if (cfg && ['light', 'dark', 'system'].includes(cfg.theme_mode)) {
        return cfg.theme_mode;
      }
    }
  }
  return 'dark';
}

function persistThemeModeDisk(mode, projectRoot) {
  const norm = ['light', 'dark', 'system'].includes(mode) ? mode : 'dark';
  try {
    fs.mkdirSync(path.dirname(getUiPreferencesPath()), { recursive: true });
    const prev = readJsonSafe(getUiPreferencesPath()) || {};
    fs.writeFileSync(
      getUiPreferencesPath(),
      JSON.stringify({ ...prev, themeMode: norm }, null, 2),
      'utf8'
    );
  } catch {
    // ignore
  }
  if (projectRoot) {
    const uiCfgPath = fs.existsSync(path.join(projectRoot, 'arriver'))
      ? path.join(projectRoot, 'arriver', 'ui_config.json')
      : path.join(projectRoot, 'ui_config.json');
    try {
      const existing = readJsonSafe(uiCfgPath) || {};
      if (existing.theme_mode !== norm) {
        existing.theme_mode = norm;
        fs.writeFileSync(uiCfgPath, JSON.stringify(existing, null, 2), 'utf8');
      }
    } catch {
      // ignore
    }
  }
  try {
    nativeTheme.themeSource = norm;
  } catch {
    // ignore
  }
}

function resolveBundledReactIndex(projectRoot) {
  const candidates = [
    path.join(__dirname, 'web-dist', 'index.html'),
    projectRoot ? path.join(projectRoot, 'frontend', 'dist', 'index.html') : '',
    path.resolve(__dirname, '..', 'frontend', 'dist', 'index.html'),
  ];
  for (const c of candidates) {
    if (c && fs.existsSync(c)) return c;
  }
  return path.join(__dirname, 'splash.html');
}

async function openReactSetupView(projectRoot, autoStart = false) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const currentUrl = mainWindow.webContents.getURL() || '';
  if (
    !autoStart &&
    (currentUrl.startsWith('http://127.0.0.1:') || currentUrl.includes('index.html'))
  ) {
    try {
      await mainWindow.webContents.executeJavaScript(
        "window.dispatchEvent(new Event('hs-open-setup'));"
      );
      return;
    } catch {
      // fallback to loadFile below
    }
  }
  const indexHtml = resolveBundledReactIndex(projectRoot);
  await mainWindow.loadFile(indexHtml, {
    hash: autoStart ? 'setup=1&auto=1' : 'setup=1',
  });
}

function ensureSeededRuntimeWorkspace(seedDir) {
  if (!isValidProjectRoot(seedDir)) return null;
  const targetDir = path.join(app.getPath('userData'), 'runtime-workspace');
  // Repair a missing or stale worker even if the source stamp still matches.
  if (IS_WIN) syncWindowsPilotEngine(seedDir, targetDir);
  const markerPath = path.join(targetDir, '.seed-meta.json');
  const currentVersion = String(app.getVersion() || '0.0.0');
  const pilotSrcPath = path.join(seedDir, 'hearthpilot', 'exp', 'AutoStoneAdvisor.cs');
  const pilotStamp = (() => {
    try {
      const st = fs.statSync(pilotSrcPath);
      return `${st.size}:${Math.trunc(st.mtimeMs)}`;
    } catch {
      return '0';
    }
  })();
  const seedStat = (() => {
    try {
      const st = fs.statSync(path.join(seedDir, 'arriver', 'web_ui.py'));
      const feIndex = path.join(seedDir, 'frontend', 'dist', 'index.html');
      const feMtime = fs.existsSync(feIndex) ? Math.trunc(fs.statSync(feIndex).mtimeMs) : 0;
      const bootFile = path.join(seedDir, 'scripts', 'env_bootstrap.py');
      const bootStamp = fs.existsSync(bootFile)
        ? `${fs.statSync(bootFile).size}:${Math.trunc(fs.statSync(bootFile).mtimeMs)}`
        : '0';
      const coreStamp = [
        'arriver/log_state.py',
        'arriver/click.py',
        'arriver/screen_regions.py',
        'arriver/config.py',
        'arriver/calibrate_roi.py',
        'arriver/src/box_api/launcher.py',
        'arriver/web_runtime/resident.py',
        'arriver/src/hslegend/adapters/hearthpilot/planner.py',
      ]
        .map((rel) => {
          const p = path.join(seedDir, rel);
          if (!fs.existsSync(p)) return '0';
          const s = fs.statSync(p);
          return `${s.size}:${Math.trunc(s.mtimeMs)}`;
        })
        .join(',');
      return `${currentVersion}:${Math.trunc(st.mtimeMs)}:${feMtime}:${pilotStamp}:${bootStamp}:${coreStamp}`;
    } catch {
      return currentVersion;
    }
  })();

  const existingMeta = readJsonSafe(markerPath);
  const seedHasFrontend = fs.existsSync(path.join(seedDir, 'frontend', 'dist', 'index.html'));
  const targetHasFrontend = fs.existsSync(path.join(targetDir, 'frontend', 'dist', 'index.html'));
  if (
    existingMeta &&
    existingMeta.seedStamp === seedStat &&
    isValidProjectRoot(targetDir) &&
    (!seedHasFrontend || targetHasFrontend)
  ) {
    return targetDir;
  }

  try {
    fs.mkdirSync(targetDir, { recursive: true });
    // Clear stale hashed Vite frontend bundle before copying fresh frontend/dist
    if (seedHasFrontend) {
      fs.rmSync(path.join(targetDir, 'frontend', 'dist'), { recursive: true, force: true });
    }
    // If upstream HearthPilot C# sources changed, invalidate old compiled Experiment.dll so bootstrap rebuilds it
    if (!IS_WIN && existingMeta && existingMeta.pilotStamp && existingMeta.pilotStamp !== pilotStamp) {
      fs.rmSync(path.join(targetDir, 'hearthpilot', 'exp', 'bin'), { recursive: true, force: true });
    }
    // Copy pristine source files from read-only app bundle into writable userData workspace
    // without clobbering user .venv, checkpoints/*.pt, ui_config.json, logs, or compiled bins.
    const preserveNames = new Set([
      '.venv',
      'logs',
      'log',
      'ui_config.json',
      'ui_log_last.txt',
      'data',
      'bin',
      'obj',
    ]);
    const copyTreePreservingUserData = (src, dst) => {
      const entries = fs.readdirSync(src, { withFileTypes: true });
      fs.mkdirSync(dst, { recursive: true });
      for (const entry of entries) {
        if (preserveNames.has(entry.name)) continue;
        const srcPath = path.join(src, entry.name);
        const dstPath = path.join(dst, entry.name);
        if (entry.isDirectory()) {
          copyTreePreservingUserData(srcPath, dstPath);
        } else if (entry.isFile()) {
          if (entry.name.endsWith('.pt') && fs.existsSync(dstPath)) continue;
          fs.copyFileSync(srcPath, dstPath);
        }
      }
    };
    copyTreePreservingUserData(seedDir, targetDir);
    fs.writeFileSync(
      markerPath,
      JSON.stringify(
        { seedStamp: seedStat, pilotStamp, version: currentVersion, syncedAt: new Date().toISOString() },
        null,
        2
      ),
      'utf8'
    );
    return isValidProjectRoot(targetDir) ? targetDir : null;
  } catch (err) {
    console.error('[HearthStoneHelm] Failed to sync bundled backend workspace:', err);
    return isValidProjectRoot(targetDir) ? targetDir : seedDir;
  }
}

async function resolveProjectRoot(forcePrompt = false) {
  if (!forcePrompt) {
    const candidates = [];
    if (process.env.HEARTHSTONEHELM_ROOT) candidates.push(process.env.HEARTHSTONEHELM_ROOT);
    if (process.env.HEARTHHELM_ROOT) candidates.push(process.env.HEARTHHELM_ROOT);
    if (process.env.HS_PILOT_ROOT) candidates.push(process.env.HS_PILOT_ROOT);

    const userLoc = readJsonSafe(getUserLocatorPath());
    if (typeof userLoc?.projectRoot === 'string' && userLoc.projectRoot && !(app.isPackaged && IS_WIN &&
        path.relative(path.join(app.getPath('userData'), 'runtime-workspace'), userLoc.projectRoot) === '')) {
      candidates.push(userLoc.projectRoot);
    }

    // When running from source (`pnpm --dir desktop start`), prefer the parent checkout directly
    if (!app.isPackaged) {
      candidates.push(path.resolve(__dirname, '..'));
    }

    for (const c of candidates) {
      if (isValidProjectRoot(c)) return c;
    }

    // For packaged GitHub Release builds, sync bundled read-only Resources/backend into writable userData
    if (process.resourcesPath) {
      const bundledSeed = path.join(process.resourcesPath, 'backend');
      if (isValidProjectRoot(bundledSeed)) {
        try {
          const synced = ensureSeededRuntimeWorkspace(bundledSeed);
          if (synced && isValidProjectRoot(synced)) return synced;
        } catch (err) {
          dialog.showErrorBox('HearthPilot 环境更新失败',
            `请完全退出旧版星舵后重新打开。若问题持续，请重新下载安装包。\n${err.message}`);
          return null;
        }
      }
    }

    const fallbackCandidates = [];
    if (process.resourcesPath) {
      fallbackCandidates.push(
        path.resolve(process.resourcesPath, '..', '..'),
        path.resolve(process.resourcesPath, '..')
      );
    }

    if (process.env.PORTABLE_EXECUTABLE_DIR) {
      fallbackCandidates.push(
        process.env.PORTABLE_EXECUTABLE_DIR,
        path.join(process.env.PORTABLE_EXECUTABLE_DIR, 'backend'),
        path.resolve(process.env.PORTABLE_EXECUTABLE_DIR, '..')
      );
    }

    const bundledLoc = readJsonSafe(path.join(__dirname, 'backend-locator.json'));
    if (bundledLoc && bundledLoc.projectRoot) fallbackCandidates.push(bundledLoc.projectRoot);

    fallbackCandidates.push(
      path.resolve(__dirname, '..'),
      path.join(os.homedir(), 'workspace', 'HearthStoneHelm'),
      path.join(os.homedir(), 'HearthStoneHelm'),
      path.join(os.homedir(), 'workspace', 'hs-mac-pilot'),
      path.join(os.homedir(), 'hs-mac-pilot')
    );

    if (IS_WIN) {
      if (process.env.LOCALAPPDATA) {
        fallbackCandidates.push(
          path.join(process.env.LOCALAPPDATA, 'HearthStoneHelm'),
          path.join(process.env.LOCALAPPDATA, 'hs-mac-pilot')
        );
      }
      fallbackCandidates.push(
        'C:\\HearthStoneHelm',
        'D:\\HearthStoneHelm',
        'C:\\hs-mac-pilot',
        'D:\\hs-mac-pilot'
      );
    }

    for (const c of fallbackCandidates) {
      if (isValidProjectRoot(c)) return c;
    }
  }

  const res = await dialog.showOpenDialog({
    title: '定位 HearthStoneHelm 核心引擎目录（包含 arriver 与 hearthpilot）',
    properties: ['openDirectory'],
    message: '请选择包含 arriver/ 与 hearthpilot/ 的项目根目录（仅需首次指定一次）',
  });

  if (!res.canceled && res.filePaths && res.filePaths[0]) {
    const chosen = res.filePaths[0];
    if (isValidProjectRoot(chosen)) {
      fs.mkdirSync(path.dirname(getUserLocatorPath()), { recursive: true });
      fs.writeFileSync(
        getUserLocatorPath(),
        JSON.stringify({ projectRoot: chosen }, null, 2),
        'utf8'
      );
      return chosen;
    }
    await dialog.showErrorBox(
      '目录无效',
      `所选目录中未找到 arriver/web_ui.py：\n${chosen}`
    );
  }
  return null;
}

function httpGetJson(url, timeoutMs = 800) {
  return new Promise((resolve) => {
    try {
      const req = http.get(url, { timeout: timeoutMs }, (res) => {
        if (res.statusCode !== 200) {
          res.resume();
          return resolve(null);
        }
        let raw = '';
        res.setEncoding('utf8');
        res.on('data', (chunk) => {
          raw += chunk;
        });
        res.on('end', () => {
          try {
            resolve(JSON.parse(raw));
          } catch {
            resolve(null);
          }
        });
      });
      req.on('timeout', () => {
        req.destroy();
        resolve(null);
      });
      req.on('error', () => resolve(null));
    } catch {
      resolve(null);
    }
  });
}

function httpPostJson(url, payload, timeoutMs = 1500) {
  return new Promise((resolve) => {
    try {
      const body = Buffer.from(JSON.stringify(payload || {}), 'utf8');
      const u = new URL(url);
      const req = http.request(
        {
          hostname: u.hostname,
          port: u.port,
          path: u.pathname,
          method: 'POST',
          timeout: timeoutMs,
          headers: {
            'Content-Type': 'application/json',
            'Content-Length': body.length,
          },
        },
        (res) => {
          res.resume();
          resolve(res.statusCode === 200);
        }
      );
      req.on('timeout', () => {
        req.destroy();
        resolve(false);
      });
      req.on('error', () => resolve(false));
      req.write(body);
      req.end();
    } catch {
      resolve(false);
    }
  });
}

async function probeExistingBackend(projectRoot) {
  const portFile = resolvePortFilePath(projectRoot);
  const meta = readJsonSafe(portFile);
  if (meta && meta.url) {
    const ver = await httpGetJson(`${meta.url}/api/version`, 700);
    if (ver && (!IS_WIN || ver.name === 'HearthStoneHelm')) {
      return {
        url: meta.url,
        port: meta.port,
        token: meta.token || '',
        pid: Number(meta.pid) || 0,
        projectRoot,
        adoptable: Boolean(meta.token || meta.pid),
      };
    }
  }
  // The old Windows Arriver console may already own port 8765.
  // A Windows backend for this checkout always writes its own port file.
  if (IS_WIN) return null;
  for (let p = 8765; p <= 8768; p++) {
    const url = `http://127.0.0.1:${p}`;
    const ver = await httpGetJson(`${url}/api/version`, 450);
    if (ver) {
      return {
        url,
        port: p,
        token: (meta && Number(meta.port) === p && meta.token) || '',
        pid: (meta && Number(meta.port) === p && Number(meta.pid)) || 0,
        projectRoot,
        adoptable: Boolean(meta && Number(meta.port) === p && (meta.token || meta.pid)),
      };
    }
  }
  return null;
}

function buildBackendEnv() {
  const home = os.homedir();
  const extraPaths = IS_WIN
    ? [
        path.join(home, '.dotnet'),
        process.env.ProgramFiles
          ? path.join(process.env.ProgramFiles, 'dotnet')
          : 'C:\\Program Files\\dotnet',
        path.join(home, '.local', 'bin'),
        path.join(home, '.cargo', 'bin'),
      ].filter(Boolean)
    : [
        path.join(home, '.dotnet'),
        path.join(home, '.local', 'bin'),
        '/opt/homebrew/bin',
        '/opt/homebrew/sbin',
        '/usr/local/bin',
        '/usr/bin',
        '/bin',
        '/usr/sbin',
        '/sbin',
      ];

  const pathKey =
    Object.keys(process.env).find((k) => k.toLowerCase() === 'path') || 'PATH';
  const currentPath = process.env[pathKey]
    ? process.env[pathKey].split(path.delimiter)
    : [];
  const mergedPath = Array.from(new Set([...extraPaths, ...currentPath])).join(
    path.delimiter
  );

  const userDotnet = path.join(home, '.dotnet');
  const winSysDotnet = process.env.ProgramFiles
    ? path.join(process.env.ProgramFiles, 'dotnet')
    : 'C:\\Program Files\\dotnet';
  const defaultDotnetRoot = fs.existsSync(userDotnet)
    ? userDotnet
    : IS_WIN && fs.existsSync(winSysDotnet)
      ? winSysDotnet
      : process.env.DOTNET_ROOT || '';

  return {
    ...process.env,
    [pathKey]: mergedPath,
    DOTNET_ROOT: defaultDotnetRoot,
    HEARTHSTONEHELM_PARENT_PID: String(process.pid),
    PYTHONUNBUFFERED: '1',
    PYTHONIOENCODING: 'utf-8',
  };
}

function resolvePythonCommand(projectRoot) {
  const webUiRel = resolveWebUiScriptRel(projectRoot);
  if (IS_WIN) {
    const winCandidates = [
      path.join(projectRoot, '.venv', 'Scripts', 'python.exe'),
      path.join(projectRoot, 'runtime', 'python', 'python.exe'),
      path.join(projectRoot, 'python', 'python.exe'),
    ];
    for (const pyExe of winCandidates) {
      if (fs.existsSync(pyExe)) {
        return { cmd: pyExe, args: [webUiRel, '--no-browser'] };
      }
    }
    const winUvCandidates = [
      path.join(os.homedir(), '.local', 'bin', 'uv.exe'),
      path.join(os.homedir(), '.cargo', 'bin', 'uv.exe'),
    ];
    for (const uvExe of winUvCandidates) {
      if (fs.existsSync(uvExe)) {
        return { cmd: uvExe, args: ['run', 'python', webUiRel, '--no-browser'] };
      }
    }
    return { cmd: 'python', args: [webUiRel, '--no-browser'] };
  }

  const venvPy3 = path.join(projectRoot, '.venv', 'bin', 'python3');
  if (fs.existsSync(venvPy3)) {
    return { cmd: venvPy3, args: [webUiRel, '--no-browser'] };
  }
  const venvPy = path.join(projectRoot, '.venv', 'bin', 'python');
  if (fs.existsSync(venvPy)) {
    return { cmd: venvPy, args: [webUiRel, '--no-browser'] };
  }
  const uvPaths = [
    path.join(os.homedir(), '.local', 'bin', 'uv'),
    '/opt/homebrew/bin/uv',
    '/usr/local/bin/uv',
  ];
  for (const uvBin of uvPaths) {
    if (fs.existsSync(uvBin)) {
      return { cmd: uvBin, args: ['run', 'python', webUiRel, '--no-browser'] };
    }
  }
  return { cmd: 'python3', args: [webUiRel, '--no-browser'] };
}

function findExecutableInCandidates(candidates) {
  for (const p of candidates) {
    if (p && fs.existsSync(p)) return p;
  }
  return null;
}

function fastCheckMissingCoreFiles(projectRoot) {
  const venvPy = IS_WIN
    ? findExecutableInCandidates([
        path.join(projectRoot, '.venv', 'Scripts', 'python.exe'),
        path.join(projectRoot, 'runtime', 'python', 'python.exe'),
      ])
    : findExecutableInCandidates([
        path.join(projectRoot, '.venv', 'bin', 'python3'),
        path.join(projectRoot, '.venv', 'bin', 'python'),
      ]);
  if (IS_WIN) return !venvPy;
  const expDll = path.join(
    projectRoot,
    'hearthpilot',
    'exp',
    'bin',
    'Release',
    'net10.0',
    'Experiment.dll'
  );
  const ckptDir = path.join(projectRoot, 'hearthpilot', 'checkpoints');
  let hasCkpt = false;
  try {
    if (fs.existsSync(ckptDir)) {
      hasCkpt = fs.readdirSync(ckptDir).some((f) => f.endsWith('.pt'));
    }
  } catch {
    hasCkpt = false;
  }
  return !venvPy || !fs.existsSync(expDll) || !hasCkpt;
}

function probeRuntimeEnvNode(projectRoot) {
  if (envProbeInFlight) return envProbeInFlight;
  envProbeInFlight = new Promise((resolve) => {
    const env = buildBackendEnv();
    const pyCandidates = IS_WIN
      ? [
          path.join(projectRoot, '.venv', 'Scripts', 'python.exe'),
          process.env.LOCALAPPDATA &&
            path.join(process.env.LOCALAPPDATA, 'Programs', 'Python', 'Python312', 'python.exe'),
          'python',
        ].filter(Boolean)
      : [
          path.join(projectRoot, '.venv', 'bin', 'python3'),
          '/opt/homebrew/bin/python3',
          '/usr/bin/python3',
          'python3',
        ];
    let pyCmd = pyCandidates.find((c) => !c.includes(path.sep) || fs.existsSync(c)) || 'python3';
    const bootRel = resolveBootstrapScriptRel(projectRoot);
    const child = spawn(pyCmd, [bootRel, '--probe-json'], {
      cwd: projectRoot,
      env,
      windowsHide: true,
    });
    let settled = false;
    let out = '';
    const finish = (result) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (result && result.ok) {
        lastEnvProbeResult = result;
      }
      resolve(result);
    };
    const timer = setTimeout(() => {
      try {
        forceKillProcessTree(child.pid, false);
      } catch {
        // ignore
      }
      finish({
        ok: true,
        ready: !fastCheckMissingCoreFiles(projectRoot),
        summary: '环境检测超时，请点击「重新检测状态」重试',
        components: lastEnvProbeResult?.components || [],
      });
    }, 15000);
    child.stdout.on('data', (d) => {
      out += d.toString('utf8');
    });
    if (child.stderr) {
      child.stderr.resume();
    }
    child.on('error', () => {
      finish({
        ok: true,
        ready: false,
        summary: '未检测到本地 Python 环境，点击下方按钮将自动安装 uv、Python 3.12 及所需依赖',
        components: [
          { key: 'uv', label: 'uv 包管理器', ready: false, detail: '待自动下载安装' },
          { key: 'op_python', label: '操作层 Python 3.12 环境 (pyproject.toml)', ready: false, detail: '待自动下载安装' },
          { key: 'dotnet', label: 'HearthPilot .NET 10 SDK (>= 10.0.402)', ready: false, optional: IS_WIN, detail: '待自动检测与安装' },
          { key: 'simulator', label: 'FasterStone C# 模拟引擎 (Experiment.dll)', ready: false, optional: IS_WIN, detail: '待编译' },
        ],
      });
    });
    child.on('close', (code) => {
      if (code === 0 && out.trim()) {
        try {
          return finish(JSON.parse(out.trim()));
        } catch {
          // fallback below
        }
      }
      finish({
        ok: true,
        ready: !fastCheckMissingCoreFiles(projectRoot),
        summary: '部分运行组件尚未配置，请选择镜像源后点击安装',
        components: [],
      });
    });
  }).finally(() => {
    envProbeInFlight = null;
  });
  return envProbeInFlight;
}

function runEnvInstallNode(projectRoot, mirror, emitLine, boxOnly = false) {
  return new Promise((resolve) => {
    const env = buildBackendEnv();
    const safeMirror = ['tuna', 'ustc', 'official'].includes(mirror) ? mirror : 'tuna';
    const bootRel = resolveBootstrapScriptRel(projectRoot);
    const scriptArgs = [bootRel, '--mirror', safeMirror, '--force-sync'];
    if (IS_WIN && boxOnly) scriptArgs.push('--box-only');

    const home = os.homedir();
    const uvCandidate = findExecutableInCandidates(
      IS_WIN
        ? [path.join(home, '.local', 'bin', 'uv.exe'), path.join(home, '.cargo', 'bin', 'uv.exe')]
        : [
            path.join(home, '.local', 'bin', 'uv'),
            path.join(home, '.cargo', 'bin', 'uv'),
            '/opt/homebrew/bin/uv',
            '/usr/local/bin/uv',
          ]
    );
    const venvPy = findExecutableInCandidates(
      IS_WIN
        ? [path.join(projectRoot, '.venv', 'Scripts', 'python.exe')]
        : [path.join(projectRoot, '.venv', 'bin', 'python3')]
    );
    const sysPy = findExecutableInCandidates(
      IS_WIN
        ? [process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, 'Programs', 'Python', 'Python312', 'python.exe')]
        : ['/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3']
    );

    let cmd;
    let args;
    if (venvPy) {
      cmd = venvPy;
      args = scriptArgs;
    } else if (sysPy) {
      cmd = sysPy;
      args = scriptArgs;
    } else if (uvCandidate) {
      cmd = uvCandidate;
      args = ['run', '--no-project', '--python', '3.12', 'python', ...scriptArgs];
    } else if (IS_WIN) {
      cmd = 'powershell';
      args = windowsBootstrapArgs(scriptArgs);
    } else {
      cmd = '/bin/sh';
      args = [
        '-c',
        `if command -v python3 >/dev/null 2>&1; then python3 ${bootRel} --mirror ${safeMirror} --force-sync; else curl -LsSf https://astral.sh/uv/install.sh | sh && "$HOME/.local/bin/uv" run --python 3.12 python ${bootRel} --mirror ${safeMirror} --force-sync; fi`,
      ];
    }

    const child = spawn(cmd, args, {
      cwd: projectRoot,
      env,
      windowsHide: true,
    });
    const pushLines = (chunk) => {
      const text = chunk.toString('utf8');
      for (const line of text.split(/\r?\n/)) {
        if (line.trim()) emitLine(line);
      }
    };
    child.stdout.on('data', pushLines);
    child.stderr.on('data', pushLines);
    child.on('error', (err) => {
      resolve({ ok: false, ready: false, error: err.message });
    });
    child.on('close', async (code) => {
      const st = await probeRuntimeEnvNode(projectRoot);
      const ready = Boolean(IS_WIN && !boxOnly ? st?.pilot_ready : st?.ready);
      resolve({
        ok: code === 0 && ready,
        ready,
        status: st,
        error: code === 0 ? null : `安装脚本退出码 ${code}`,
      });
    });
  });
}

async function ensureBackendRunning(projectRoot) {
  const existing = await probeExistingBackend(projectRoot);
  if (existing) {
    activeBackendInfo = {
      ...existing,
      isProcessGroup: false,
    };
    backendManaged = Boolean(existing.adoptable);
    return activeBackendInfo;
  }

  const { cmd, args } = resolvePythonCommand(projectRoot);
  let stderrBuf = '';

  // On POSIX (macOS/Linux), spawn in its own process group (`detached: true`)
  // so `process.kill(-pid, ...)` cleans up web_ui.py + PyTorch bridge + .NET 10 worker together!
  // CRITICAL: Do NOT leave stdout as an undrained `'pipe'`! On macOS/Linux/Windows,
  // once web_ui.py prints >64KB (e.g. a 10+ turn control match), an undrained stdout
  // pipe blocks every print() inside write(1) permanently and freezes the FSM thread.
  // web_ui.py already writes structured logs to disk + /api/logs, so ignore stdout
  // and keep only stderr piped (and actively drained) for crash diagnostics.
  const bundledFrontendDist = (() => {
    const candidates = [
      path.join(projectRoot, 'frontend', 'dist'),
      process.resourcesPath ? path.join(process.resourcesPath, 'backend', 'frontend', 'dist') : '',
      path.join(projectRoot, 'desktop', 'web-dist'),
    ];
    for (const c of candidates) {
      if (c && fs.existsSync(path.join(c, 'index.html'))) return c;
    }
    return '';
  })();

  backendProc = spawn(cmd, args, {
    cwd: projectRoot,
    env: {
      ...buildBackendEnv(),
      HEARTHSTONEHELM_NO_STDOUT_ECHO: '1',
      ...(bundledFrontendDist ? { HEARTHSTONEHELM_FRONTEND_DIST: bundledFrontendDist } : {}),
    },
    windowsHide: true,
    detached: !IS_WIN,
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  backendManaged = true;
  const spawnedGroupPid = backendProc.pid || 0;

  backendProc.stderr.on('data', (chunk) => {
    stderrBuf += chunk.toString('utf8');
    if (stderrBuf.length > 4000) stderrBuf = stderrBuf.slice(-4000);
  });

  backendProc.on('exit', (code) => {
    backendProc = null;
    if (!isQuitting && code && code !== 0) {
      console.error('[HearthStoneHelm] Backend exited unexpectedly:', code, stderrBuf);
    }
  });

  const deadline = Date.now() + 25000;
  while (Date.now() < deadline) {
    const found = await probeExistingBackend(projectRoot);
    if (found) {
      activeBackendInfo = {
        ...found,
        groupPid: spawnedGroupPid,
        isProcessGroup: !IS_WIN && spawnedGroupPid > 1,
      };
      return activeBackendInfo;
    }
    if (!backendProc) break;
    await new Promise((r) => setTimeout(r, 180));
  }

  throw new Error(
    `启动本地 Python 控制台超时或异常。\n命令: ${cmd} ${args.join(' ')}\n${stderrBuf}`
  );
}

function forceKillProcessTree(targetPid, isProcessGroup = false) {
  const pid = Number(targetPid);
  if (!Number.isInteger(pid) || pid <= 1) return;

  if (IS_WIN) {
    try {
      execFileSync('taskkill', ['/PID', String(pid), '/T', '/F'], {
        windowsHide: true,
        stdio: 'ignore',
      });
    } catch {
      // already exited
    }
    return;
  }

  if (isProcessGroup) {
    try {
      process.kill(-pid, 'SIGTERM');
    } catch {
      // fallback to direct pid
    }
  }
  try {
    process.kill(pid, 'SIGTERM');
  } catch {
    // already exited
  }
}

function hardKillIfStillAlive(targetPid, isProcessGroup = false) {
  const pid = Number(targetPid);
  if (!Number.isInteger(pid) || pid <= 1 || IS_WIN) return;
  if (!isPidAlive(pid)) return;
  if (isProcessGroup) {
    try {
      process.kill(-pid, 'SIGKILL');
    } catch {
      // ignore
    }
  }
  try {
    process.kill(pid, 'SIGKILL');
  } catch {
    // ignore
  }
}

async function stopManagedBackend() {
  if (!backendManaged && !backendProc) return;
  const info = activeBackendInfo;
  const targetPid =
    (info && (info.groupPid || info.pid)) || (backendProc && backendProc.pid) || 0;
  const serverPid = (info && info.pid) || targetPid;
  const isGroup = Boolean(info && info.isProcessGroup);

  // 1) Immediately cancel any in-flight mouse action, then request graceful self-shutdown
  if (info && info.url) {
    try {
      await httpPostJson(`${info.url}/api/cancel`, {}, 600);
    } catch {
      // ignore
    }
    if (info.token) {
      try {
        await httpPostJson(
          `${info.url}/api/serve/stop`,
          { token: info.token },
          1200
        );
      } catch {
        // fallback kill below
      }
    }
  }

  // 2) Wait up to 2.0s for web_ui.py (_self_shutdown) to terminate its child inference tree & exit
  const waitDeadline = Date.now() + 2000;
  while (Date.now() < waitDeadline) {
    const alive =
      isPidAlive(serverPid) ||
      (targetPid !== serverPid && isPidAlive(targetPid));
    if (!alive) break;
    await new Promise((r) => setTimeout(r, 100));
  }

  // 3) Hard fallback: terminate process group / tree if anything survived
  if (isPidAlive(serverPid) || isPidAlive(targetPid)) {
    forceKillProcessTree(targetPid || serverPid, isGroup);
    if (serverPid && serverPid !== targetPid) {
      forceKillProcessTree(serverPid, false);
    }
    await new Promise((r) => setTimeout(r, 350));
    hardKillIfStillAlive(targetPid || serverPid, isGroup);
    if (serverPid && serverPid !== targetPid) {
      hardKillIfStillAlive(serverPid, false);
    }
  }

  // 4) Ensure stale ui_port.txt is cleaned up if process had to be force-killed
  if (info && info.projectRoot) {
    const portFile = resolvePortFilePath(info.projectRoot);
    const meta = readJsonSafe(portFile);
    if (meta && (!meta.pid || !isPidAlive(meta.pid))) {
      try {
        fs.unlinkSync(portFile);
      } catch {
        // ignore
      }
    }
  }

  backendProc = null;
  backendManaged = false;
  activeBackendInfo = null;
}

function getWinTitleBarOverlay(isDark) {
  return {
    color: '#00000000',
    symbolColor: isDark ? '#e2e8f0' : '#0f172a',
    height: 55,
  };
}

function configureAboutPanel() {
  try {
    app.setAboutPanelOptions({
      applicationName: '炉石星舵 · HearthStoneHelm',
      applicationVersion: `v${app.getVersion()}`,
      version: process.platform === 'darwin' ? 'macOS Apple Silicon (arm64)' : 'Windows (x64)',
      copyright: 'AGPL-3.0 · 仅供离线博弈 AI 与桌面工程学习研究',
      credits:
        '支持 macOS Apple Silicon 与 Windows x64 双端：内置 HearthPilot 神经搜索推理层、Windows 炉石盒子 DOM/OCR 模式、浮窗与拟人化交互。',
      website: 'https://github.com/lamb007/HearthStoneHelm',
    });
  } catch {
    // ignore on platforms without native about panel
  }
}

function buildAppMenu() {
  configureAboutPanel();
  const brandLabel = '炉石星舵';
  const fileManagerLabel = IS_MAC
    ? '在 Finder 中打开项目目录'
    : '在文件资源管理器中打开项目目录';

  const appOrFileSubmenu = [
    ...(IS_MAC
      ? [{ role: 'about', label: `关于 ${brandLabel} (HearthStoneHelm)` }, { type: 'separator' }]
      : []),
    {
      label: '紧急停止一切动作',
      accelerator: 'Ctrl+Q',
      click: async () => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.webContents.executeJavaScript(
            "window.dispatchEvent(new Event('hs-emergency-cancel'));"
          );
        } else if (activeBackendInfo?.url) {
          try {
            await httpPostJson(`${activeBackendInfo.url}/api/cancel`, { source: 'hotkey' }, 900);
          } catch {
            // ignore
          }
        }
      },
    },
    { type: 'separator' },
    {
      label: '重新连接后台服务 (:8765)',
      accelerator: 'Ctrl+Shift+R',
      click: async () => {
        if (!mainWindow) return;
        const root = await resolveProjectRoot(false);
        if (!root) return;
        const info = await ensureBackendRunning(root);
        await mainWindow.loadURL(info.url);
      },
    },
    {
      label: '初始化环境与系统权限检测向导…',
      click: async () => {
        const root = activeBackendInfo?.projectRoot || (await resolveProjectRoot(false));
        await openReactSetupView(root, false);
      },
    },
    {
      label: '定位策略与操作层目录…',
      click: async () => {
        const root = await resolveProjectRoot(true);
        if (root && mainWindow) {
          await stopManagedBackend();
          const info = await ensureBackendRunning(root);
          await mainWindow.loadURL(info.url);
        }
      },
    },
    {
      label: fileManagerLabel,
      click: () => {
        if (activeBackendInfo?.projectRoot) {
          shell.openPath(activeBackendInfo.projectRoot);
        }
      },
    },
    { type: 'separator' },
    ...(IS_MAC
      ? [
          { role: 'hide', label: `隐藏 ${brandLabel}` },
          { role: 'hideOthers', label: '隐藏其他' },
          { role: 'unhide', label: '全部显示' },
          { type: 'separator' },
        ]
      : []),
    { role: 'quit', label: `退出 ${brandLabel}` },
  ];

  const template = [
    {
      label: IS_MAC ? brandLabel : '文件',
      submenu: appOrFileSubmenu,
    },
    {
      label: '编辑',
      submenu: [
        { role: 'undo', label: '撤销' },
        { role: 'redo', label: '重做' },
        { type: 'separator' },
        { role: 'cut', label: '剪切' },
        { role: 'copy', label: '拷贝' },
        { role: 'paste', label: '粘贴' },
        { role: 'selectAll', label: '全选' },
      ],
    },
    {
      label: '视图',
      submenu: [
        {
          label: '切换亮色 / 暗色主题',
          accelerator: 'Ctrl+Shift+L',
          click: () => {
            if (mainWindow && !mainWindow.isDestroyed()) {
              mainWindow.webContents.executeJavaScript(
                "window.dispatchEvent(new Event('hs-toggle-theme'));"
              );
            }
          },
        },
        { type: 'separator' },
        { role: 'reload', label: '刷新界面' },
        { role: 'forceReload', label: '强制刷新界面' },
        { role: 'resetZoom', label: '实际大小' },
        { role: 'zoomIn', label: '放大' },
        { role: 'zoomOut', label: '缩小' },
        { type: 'separator' },
        { role: 'togglefullscreen', label: '进入全屏幕' },
        { role: 'toggleDevTools', label: '开发者工具' },
      ],
    },
    {
      label: '窗口',
      submenu: [
        { role: 'minimize', label: '最小化' },
        ...(IS_MAC
          ? [
              { role: 'zoom', label: '缩放' },
              { type: 'separator' },
              { role: 'front', label: '前置全部窗口' },
            ]
          : [{ role: 'close', label: '关闭窗口' }]),
      ],
    },
    ...(!IS_MAC
      ? [
          {
            label: '帮助',
            submenu: [
              {
                label: `关于 ${brandLabel} (HearthStoneHelm)`,
                click: () => {
                  dialog.showMessageBox(mainWindow || undefined, {
                    type: 'info',
                    title: `关于 ${brandLabel} (HearthStoneHelm)`,
                    message: `${brandLabel} · HearthStoneHelm v${app.getVersion()}`,
                    detail:
                      '面向 macOS Apple Silicon 与 Windows x64 双端的《炉石传说》决策与智能自动化桌面客户端。\n\n' +
                      '• macOS Apple Silicon：HearthPilot 本地神经搜索（.NET 10 + PyTorch Metal MPS）\n' +
                      '• Windows x64：支持 HearthPilot、炉石盒子 DOM（9222 直读）与盒子 OCR 三模式\n' +
                      '• 协议：AGPL-3.0（仅供技术学习与离线 AI 研究）\n' +
                      '• 仓库：https://github.com/lamb007/HearthStoneHelm',
                  });
                },
              },
            ],
          },
        ]
      : []),
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

async function createMainWindow() {
  const projectRoot = await resolveProjectRoot(false);
  if (!projectRoot) {
    isQuitting = true;
    app.quit();
    return;
  }

  const savedThemeMode = readSavedThemeMode(projectRoot);
  try {
    nativeTheme.themeSource = savedThemeMode;
  } catch {
    // ignore
  }
  const initialDark =
    savedThemeMode === 'dark'
      ? true
      : savedThemeMode === 'light'
        ? false
        : nativeTheme.shouldUseDarkColors;

  const platformChromeOpts = IS_MAC
    ? {
        titleBarStyle: 'hiddenInset',
        trafficLightPosition: { x: 18, y: 20 },
      }
    : IS_WIN
      ? {
          titleBarStyle: 'hidden',
          autoHideMenuBar: true,
          titleBarOverlay: getWinTitleBarOverlay(initialDark),
        }
      : {
          autoHideMenuBar: true,
        };

  mainWindow = new BrowserWindow({
    width: 1380,
    height: 880,
    minWidth: 1020,
    minHeight: 700,
    title: '炉石星舵 · HearthStoneHelm',
    icon: path.join(__dirname, 'logo.png'),
    backgroundColor: initialDark ? '#090c12' : '#f4f6fa',
    show: false,
    ...platformChromeOpts,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
      additionalArguments: [`--hs-theme-mode=${savedThemeMode}`],
    },
  });

  bindMatchOverlay(mainWindow, () => activeBackendInfo?.url);

  mainWindow.once('ready-to-show', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.show();
    }
  });

  // On macOS: if user clicks red 'X' while automation is actively running, hide to Dock
  // so the match isn't interrupted; if idle (or on Cmd+Q), quit cleanly and free :8765!
  mainWindow.on('close', (e) => {
    if (!IS_MAC || isQuitting) return;
    e.preventDefault();
    (async () => {
      let busy = false;
      if (activeBackendInfo?.url) {
        const st = await httpGetJson(`${activeBackendInfo.url}/api/status`, 450);
        busy = Boolean(st && (st.running || st.advising || st.phase === 'waiting'));
      }
      if (busy && mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.hide();
      } else {
        app.quit();
      }
    })();
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  try {
    await mainWindow.webContents.session.setProxy({
      proxyBypassRules: '<local>,127.0.0.1,localhost,[::1]',
    });
  } catch {
    // ignore
  }

  const checkMacPermissionsSync = () => {
    if (!IS_MAC) return { accessibility: true, screen: true };
    let accessibility = false;
    let screen = false;
    try {
      accessibility = Boolean(systemPreferences.isTrustedAccessibilityClient(false));
    } catch {
      accessibility = false;
    }
    try {
      screen = systemPreferences.getMediaAccessStatus('screen') === 'granted';
    } catch {
      screen = false;
    }
    return { accessibility, screen };
  };

  const initialPerms = checkMacPermissionsSync();
  const needsMacPerms = IS_MAC && (!initialPerms.accessibility || !initialPerms.screen);
  const missingCoreDeps = fastCheckMissingCoreFiles(projectRoot);

  // First-run onboarding gate:
  // If macOS permissions (Accessibility / Screen Recording) OR core dependencies (.venv /
  // Experiment.dll / .pt) are missing, ALWAYS land directly on the React Onboarding Guide
  // (Step 1: Grant Permissions -> Step 2: Install Dependencies -> Step 3: Enter Cockpit)!
  if (needsMacPerms || missingCoreDeps) {
    await openReactSetupView(projectRoot, false);
    return;
  }

  const fastExisting = await probeExistingBackend(projectRoot);
  if (fastExisting) {
    activeBackendInfo = {
      ...fastExisting,
      isProcessGroup: false,
    };
    backendManaged = Boolean(fastExisting.adoptable);
    await mainWindow.loadURL(fastExisting.url);
    return;
  }

  await mainWindow.loadFile(path.join(__dirname, 'splash.html'));

  try {
    const info = await ensureBackendRunning(projectRoot);
    if (mainWindow && !mainWindow.isDestroyed()) {
      await mainWindow.loadURL(info.url);
    }
  } catch (err) {
    console.warn('[HearthStoneHelm] Falling back to React environment setup wizard:', err);
    await openReactSetupView(projectRoot, false);
  }
}

ipcMain.handle('hs:env-probe', async () => {
  const root = activeBackendInfo?.projectRoot || (await resolveProjectRoot(false));
  if (!root) return { ok: false, ready: false, summary: '未找到项目根目录', components: [] };
  if (envInstallInFlight && lastEnvProbeResult) {
    return { ...lastEnvProbeResult, installer: { running: true } };
  }
  return probeRuntimeEnvNode(root);
});

ipcMain.handle('hs:env-install', async (_event, mirror, boxOnly) => {
  const root = activeBackendInfo?.projectRoot || (await resolveProjectRoot(false));
  if (!root) return { ok: false, ready: false, error: '未找到项目根目录' };
  if (envInstallInFlight) {
    return { ok: false, ready: false, error: '环境安装任务正在进行中，请稍候' };
  }
  envInstallInFlight = true;
  try {
    return await runEnvInstallNode(root, String(mirror || 'tuna'), (line) => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send('hs:env-log', line);
      }
    }, boxOnly === true);
  } finally {
    envInstallInFlight = false;
  }
});

ipcMain.handle('hs:open-env-wizard', async () => {
  const root = activeBackendInfo?.projectRoot || (await resolveProjectRoot(false));
  await openReactSetupView(root, false);
  return { ok: true };
});

ipcMain.handle('hs:check-mac-permissions', async () => {
  if (!IS_MAC) {
    return { platform: process.platform, accessibility: true, screen: true };
  }
  let accessibility = false;
  let screen = false;
  try {
    accessibility = Boolean(systemPreferences.isTrustedAccessibilityClient(false));
  } catch {
    accessibility = false;
  }
  try {
    screen = systemPreferences.getMediaAccessStatus('screen') === 'granted';
  } catch {
    screen = false;
  }
  return { platform: process.platform, accessibility, screen };
});

ipcMain.handle('hs:request-mac-permission', async (_event, kind) => {
  if (!IS_MAC) {
    return { ok: true, accessibility: true, screen: true };
  }
  const target = String(kind || 'all');
  if (target === 'accessibility' || target === 'all') {
    try {
      systemPreferences.isTrustedAccessibilityClient(true);
    } catch {
      // ignore
    }
    try {
      await shell.openExternal(
        'x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility'
      );
    } catch {
      // ignore
    }
  }
  if (target === 'screen' || target === 'all') {
    try {
      await desktopCapturer.getSources({
        types: ['screen'],
        thumbnailSize: { width: 1, height: 1 },
      });
    } catch {
      // Triggers macOS registration of HearthStoneHelm in Screen Recording list if not yet granted
    }
    try {
      await shell.openExternal(
        'x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture'
      );
    } catch {
      // ignore
    }
  }
  return {
    ok: true,
    accessibility: Boolean(systemPreferences.isTrustedAccessibilityClient(false)),
    screen: systemPreferences.getMediaAccessStatus('screen') === 'granted',
  };
});

ipcMain.handle('hs:relaunch-app', async () => {
  app.relaunch();
  app.exit(0);
  return { ok: true };
});

ipcMain.handle('hs:relaunch-as-admin', async () => {
  if (!IS_WIN) return { ok: true };
  if (isWindowsAdmin()) return { ok: true };
  const launched = relaunchElevatedWindows();
  if (!launched) {
    return { ok: false, error: '已取消管理员授权，或未能弹出系统 UAC 提权窗口。' };
  }
  isQuitting = true;
  await stopManagedBackend().catch(() => {});
  app.exit(0);
  return { ok: true };
});

let forceResetPromise = null;

ipcMain.handle('hs:force-stop-backend', async () => {
  if (forceResetPromise) return forceResetPromise;
  forceResetPromise = (async () => {
    const root = activeBackendInfo?.projectRoot || (await resolveProjectRoot(false));
    const targetPid =
      (activeBackendInfo && activeBackendInfo.groupPid) ||
      (backendProc && backendProc.pid) ||
      (activeBackendInfo && activeBackendInfo.pid) ||
      0;
    const isGroup = Boolean(
      (activeBackendInfo && activeBackendInfo.isProcessGroup) ||
      (!IS_WIN && backendProc && backendProc.pid)
    );
    const prevUrl = activeBackendInfo?.url || '';

    // 1) Best-effort graceful stop signal with tight 400ms timeout
    if (prevUrl) {
      await Promise.race([
        httpPostJson(`${prevUrl}/api/cancel`, { source: 'force_stop' }, 350),
        new Promise((r) => setTimeout(r, 400)),
      ]).catch(() => {});
    }

    // 2) Force-kill the entire backend process tree (web_ui + bridge + .NET worker)
    if (targetPid > 1) {
      forceKillProcessTree(targetPid, isGroup);
      await new Promise((r) => setTimeout(r, 450));
      hardKillIfStillAlive(targetPid, isGroup);
      if (activeBackendInfo?.pid && activeBackendInfo.pid !== targetPid) {
        hardKillIfStillAlive(activeBackendInfo.pid, false);
      }
    }

    backendProc = null;
    backendManaged = false;
    activeBackendInfo = null;

    // Clear stale port file so ensureBackendRunning never adopts a dead PID
    if (root) {
      try {
        const portFile = resolvePortFilePath(root);
        if (fs.existsSync(portFile)) fs.unlinkSync(portFile);
      } catch {
        // ignore
      }
    }

    if (!root) {
      return { ok: false, error: '未找到项目根目录，无法重启引擎' };
    }

    try {
      const info = await ensureBackendRunning(root);
      if (mainWindow && !mainWindow.isDestroyed() && info?.url) {
        const cur = mainWindow.webContents.getURL() || '';
        if (!cur.startsWith(info.url)) {
          await mainWindow.loadURL(info.url);
        }
      }
      return { ok: true, restarted: true, url: info?.url || '' };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : String(err),
      };
    }
  })().finally(() => {
    forceResetPromise = null;
  });
  return forceResetPromise;
});

ipcMain.handle('hs:enter-cockpit', async () => {
  if (!mainWindow || mainWindow.isDestroyed()) return { ok: false };
  const root = activeBackendInfo?.projectRoot || (await resolveProjectRoot(false));
  if (!root) return { ok: false };
  await mainWindow.loadFile(path.join(__dirname, 'splash.html'));
  try {
    const info = await ensureBackendRunning(root);
    if (mainWindow && !mainWindow.isDestroyed()) {
      await mainWindow.loadURL(info.url);
    }
    return { ok: true };
  } catch (err) {
    dialog.showErrorBox(
      '后台服务启动失败',
      err instanceof Error ? err.message : String(err)
    );
    await openReactSetupView(root, false);
    return { ok: false };
  }
});

ipcMain.on('hs:save-theme-mode', async (_event, mode, isDark) => {
  const root = activeBackendInfo?.projectRoot || null;
  persistThemeModeDisk(String(mode || 'dark'), root);
  if (IS_WIN && mainWindow && !mainWindow.isDestroyed() && mainWindow.setTitleBarOverlay) {
    try {
      mainWindow.setTitleBarOverlay(getWinTitleBarOverlay(Boolean(isDark)));
    } catch {
      // ignore
    }
  }
});

ipcMain.on('hs:theme-changed', (_event, isDark) => {
  if (IS_WIN && mainWindow && !mainWindow.isDestroyed() && mainWindow.setTitleBarOverlay) {
    try {
      mainWindow.setTitleBarOverlay(getWinTitleBarOverlay(Boolean(isDark)));
    } catch {
      // ignore on older OS builds
    }
  }
});

if (maybeElevateWindowsOnStartup()) {
  process.exit(0);
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    buildAppMenu();
    await createMainWindow();

    app.on('activate', async () => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.show();
        mainWindow.focus();
      } else if (BrowserWindow.getAllWindows().length === 0) {
        await createMainWindow();
      }
    });
  });

  app.on('window-all-closed', () => {
    app.quit();
  });

  app.on('before-quit', (e) => {
    isQuitting = true;
    if (shutdownInProgress) return;
    if (backendManaged || backendProc) {
      e.preventDefault();
      shutdownInProgress = true;
      stopManagedBackend().finally(() => {
        app.exit(0);
      });
    }
  });
}
