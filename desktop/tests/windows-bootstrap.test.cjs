const test = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { windowsBootstrapArgs } = require('../windows-bootstrap.cjs');

function runBootstrap(probeCode, installCode) {
  const args = windowsBootstrapArgs(['env_bootstrap.py', '--box-only']);
  // Simulate the Store alias and stop at the uv download boundary without network access.
  args[args.length - 1] = `
    function Get-Command($name) {
      if ($name -eq 'python') { return @{Source='Invoke-FakePython'} }
    }
    function Invoke-FakePython {
      if ($args[0] -eq '-c') { $global:LASTEXITCODE = ${probeCode} }
      else { $global:LASTEXITCODE = ${installCode} }
    }
    function Stop-AtDownload { Write-Host 'uv-fallback'; exit 0 }
    Set-Alias irm Stop-AtDownload -Option AllScope -Force -ErrorAction Stop
    ${args.at(-1)}
  `;
  return spawnSync('powershell', args, { encoding: 'utf8', timeout: 10000 });
}

test('Windows Store Python exit 9009 falls through to uv', {skip: process.platform !== 'win32'}, () => {
  const result = runBootstrap(9009, 9009);
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /uv-fallback/);
});

test('a working Python propagates real installer errors', {skip: process.platform !== 'win32'}, () => {
  const result = runBootstrap(0, 37);
  assert.equal(result.status, 37, result.stderr);
  assert.doesNotMatch(result.stdout, /uv-fallback/);
});
