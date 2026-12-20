const test = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { syncWindowsPilotEngine, windowsBootstrapArgs } = require('../windows-bootstrap.cjs');

test('Windows upgrades replace the engine and repair missing files without touching user data', (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'helm-seed-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const bundled = path.join(root, 'backend');
  const runtime = path.join(root, 'runtime-workspace');
  const bin = 'hearthpilot/exp/bin/Release/net10.0';
  const files = ['Experiment.dll', 'Experiment.deps.json', 'Experiment.runtimeconfig.json',
    'HsSim.dll', 'SabberStoneCore.dll'];
  const write = (file, data) => {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, data);
  };
  const installed = (name) => path.join(runtime, bin, name);
  const bundledFile = (name) => path.join(bundled, bin, name);
  for (const name of files) write(bundledFile(name), 'new-' + name);
  const scan = 'tools/WildScan/bin/Release/net10.0';
  for (const name of files) write(path.join(bundled, scan, name), 'scan-' + name);
  write(bundledFile('private.pt'), 'must never ship');
  const model = path.join(runtime, 'hearthpilot/data/wild/models/user/model.pt');
  write(model, 'mine');
  write(installed('Experiment.dll'), 'old');
  write(installed('local.txt'), 'keep');

  syncWindowsPilotEngine(bundled, runtime);
  for (const name of files) assert.equal(fs.readFileSync(installed(name), 'utf8'), 'new-' + name);
  assert.equal(fs.readFileSync(path.join(runtime, scan, 'Experiment.dll'), 'utf8'), 'scan-Experiment.dll');
  assert.ok(!fs.existsSync(installed('private.pt')));
  assert.equal(fs.readFileSync(model, 'utf8'), 'mine');
  assert.equal(fs.readFileSync(installed('local.txt'), 'utf8'), 'keep');

  const worker = installed('Experiment.dll');
  fs.utimesSync(worker, 10, 10);
  fs.unlinkSync(installed('HsSim.dll'));
  write(installed('SabberStoneCore.dll'), 'bad-SabberStoneCore.dll');
  syncWindowsPilotEngine(bundled, runtime);
  assert.equal(fs.statSync(worker).mtimeMs, 10000);
  assert.equal(fs.readFileSync(installed('HsSim.dll'), 'utf8'), 'new-HsSim.dll');
  assert.equal(fs.readFileSync(installed('SabberStoneCore.dll'), 'utf8'), 'new-SabberStoneCore.dll');

  write(bundledFile('HsSim.dll'), 'partial');
  fs.unlinkSync(bundledFile('Experiment.dll'));
  assert.throws(() => syncWindowsPilotEngine(bundled, runtime), /Experiment\.dll/);
  assert.equal(fs.readFileSync(installed('HsSim.dll'), 'utf8'), 'new-HsSim.dll');
});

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
