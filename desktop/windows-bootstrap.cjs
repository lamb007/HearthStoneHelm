const fs = require('node:fs');
const path = require('node:path');

// Both projects produce an Experiment.dll with a different entry point. Ship
// only their managed runtime files, never a developer's entire build tree.
const engineFiles = ['Experiment.deps.json', 'Experiment.runtimeconfig.json',
  'HsSim.dll', 'SabberStoneCore.dll', 'Experiment.dll'];

exports.syncWindowsPilotEngine = function syncWindowsPilotEngine(source, target) {
  const files = ['hearthpilot/exp', 'tools/WildScan'].flatMap((project) =>
    engineFiles.map((name) => path.join(project, 'bin', 'Release', 'net10.0', name)));
  // Check the complete bundle before replacing any installed file.
  for (const file of files) {
    const stat = fs.statSync(path.join(source, file));
    if (!stat.isFile() || !stat.size) throw new Error(`无效的 HearthPilot 文件 ${file}`);
  }
  for (const file of files) {
    const dest = path.join(target, file);
    const bytes = fs.readFileSync(path.join(source, file));
    if (fs.existsSync(dest) && fs.readFileSync(dest).equals(bytes)) continue;
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    const temp = `${dest}.${process.pid}.tmp`;
    try {
      fs.writeFileSync(temp, bytes);
      fs.renameSync(temp, dest);
    } finally {
      fs.rmSync(temp, { force: true });
    }
  }
};

exports.windowsBootstrapArgs = function windowsBootstrapArgs(scriptArgs) {
  const joinedArgs = scriptArgs.map((a) => `'${String(a).replace(/'/g, "''")}'`).join(' ');
  return [
    '-NoProfile',
    '-ExecutionPolicy',
    'Bypass',
    '-Command',
    `$uv = Get-Command uv -ErrorAction SilentlyContinue; ` +
      `if ($uv) { & $uv.Source run --no-project --python 3.12 python ${joinedArgs}; exit $LASTEXITCODE } ` +
      `$py = Get-Command py -ErrorAction SilentlyContinue; ` +
      `if ($py) { & $py.Source -3.12 -c 'import sys' 2>$null; ` +
      `if ($LASTEXITCODE -eq 0) { & $py.Source -3.12 ${joinedArgs}; exit $LASTEXITCODE } } ` +
      `$py3 = Get-Command python -ErrorAction SilentlyContinue; ` +
      // WindowsApps can resolve python.exe even when no interpreter is installed (9009).
      `if ($py3) { & $py3.Source -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' 2>$null; ` +
      `if ($LASTEXITCODE -eq 0) { & $py3.Source ${joinedArgs}; exit $LASTEXITCODE } } ` +
      `irm https://astral.sh/uv/install.ps1 | iex; ` +
      `$uvBin = Join-Path $env:USERPROFILE '.local\\bin\\uv.exe'; ` +
      `if (Test-Path $uvBin) { & $uvBin run --no-project --python 3.12 python ${joinedArgs}; exit $LASTEXITCODE } ` +
      `Write-Error '未能自动准备 uv 或 Python 3.12，请检查网络后重试。'; exit 1`,
  ];
};
