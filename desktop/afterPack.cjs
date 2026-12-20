const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const { syncWindowsPilotEngine } = require('./windows-bootstrap.cjs');

function findRceditWin() {
  const localAppData = process.env.LOCALAPPDATA || '';
  const cacheRoot = path.join(localAppData, 'electron-builder', 'Cache', 'winCodeSign');
  if (fs.existsSync(cacheRoot)) {
    for (const entry of fs.readdirSync(cacheRoot)) {
      const cand = path.join(cacheRoot, entry, 'rcedit-x64.exe');
      if (fs.existsSync(cand)) return cand;
    }
  }
  return null;
}

function patchWindowsExecutableManifest(context) {
  const exePath = path.join(context.appOutDir, `${context.packager.appInfo.productFilename}.exe`);
  if (!fs.existsSync(exePath)) return;
  try {
    const raw = fs.readFileSync(exePath);
    if (raw.includes(Buffer.from('requireAdministrator', 'ascii'))) {
      console.log(`[afterPack] requireAdministrator already present -> ${exePath}`);
      return;
    }
  } catch {
    // Fall through to rcedit patch
  }
  const rcedit = findRceditWin();
  if (!rcedit) {
    console.warn('[afterPack] rcedit-x64.exe not found; skipping manifest/icon patch');
    return;
  }
  const iconPath = path.join(__dirname, 'build', 'icon.ico');
  const args = [exePath, '--set-requested-execution-level', 'requireAdministrator'];
  if (fs.existsSync(iconPath)) {
    args.push('--set-icon', iconPath);
  }
  console.log(`[afterPack] rcedit requireAdministrator -> ${exePath}`);
  execFileSync(rcedit, args, { stdio: 'inherit' });
}

function detectDefaultLocalIdentity() {
  try {
    const out = execFileSync('security', ['find-identity', '-v', '-p', 'codesigning'], {
      encoding: 'utf8',
    });
    for (const line of out.split(/\r?\n/)) {
      const m = line.match(/"(Apple Development:[^"]+)"/);
      if (m && m[1]) return m[1];
    }
  } catch {
    // Fall back to ad-hoc signing on machines without a local Apple Development cert
  }
  return '-';
}

exports.default = async function afterPack(context) {
  if (context.electronPlatformName === 'win32') {
    syncWindowsPilotEngine(path.resolve(__dirname, '..'), path.join(context.appOutDir, 'resources', 'backend'));
    if (process.platform === 'win32') patchWindowsExecutableManifest(context);
    return;
  }
  if (process.platform !== 'darwin') return;
  const appName = context.packager.appInfo.productFilename;
  const appPath = path.join(context.appOutDir, `${appName}.app`);

  const identity = (
    process.env.CODE_SIGN_IDENTITY ||
    process.env.HS_SIGN_IDENTITY ||
    detectDefaultLocalIdentity()
  ).trim();
  const keychain = (process.env.RELEASE_KEYCHAIN_PATH || '').trim();
  const useHardenedRuntime =
    process.env.CODE_SIGN_HARDENED_RUNTIME === '1' ||
    identity.startsWith('Developer ID Application:');

  const args = ['--force', '--deep', '--sign', identity];
  if (keychain) {
    args.push('--keychain', keychain);
  }
  if (useHardenedRuntime) {
    args.push('--options', 'runtime', '--timestamp');
  }
  args.push(appPath);

  console.log(`[afterPack] codesign (${identity}) -> ${appPath}`);
  execFileSync('codesign', args, { stdio: 'inherit' });
  execFileSync('codesign', ['--verify', '--deep', '--strict', appPath], {
    stdio: 'inherit',
  });
};
