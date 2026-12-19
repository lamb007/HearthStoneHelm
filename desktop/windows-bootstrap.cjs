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
