import assert from 'node:assert/strict';
import test from 'node:test';
import { evaluationRows } from '../src/wildEvaluation.ts';

test('native summary distinguishes all valid games from complete seed pairs', () => {
  const rows = evaluationRows({
    complete: false, losses: 1,
    native: {
      games: 4, valid: 3, errors: 1, wins: 1, draws: 1, winrate: 1 / 3,
      paired_seeds: 1, mean_seed_wr: 0.5, seed_wr_ci95: [null, null],
    },
  }).join('\n');
  assert.match(rows, /有效 3 \/ 4 局.*1 胜.*1 负.*1 平.*异常 1/);
  assert.match(rows, /异常率 25\.0%/);
  assert.match(rows, /有效局胜率 33.3%.*含平局/);
  assert.match(rows, /完整配对 1 组.*2 局.*平均胜率 50.0%.*95% 区间 —/);
  assert.match(rows, /未完成/);
  assert.match(rows, /仅用于验证流程/);
  assert.match(rows, /留出套牌尚未验证/);
});

test('a paired interval covering 50% leaves a lead uncertain', () => {
  const rows = evaluationRows({
    complete: true, losses: 194,
    native: {
      games: 400, valid: 400, errors: 0, wins: 206, draws: 0, winrate: 0.515,
      paired_seeds: 200, mean_seed_wr: 0.515, seed_wr_ci95: [0.46, 0.57],
    },
  }).join('\n');
  assert.match(rows, /完整配对 200 组.*400 局.*51.5%.*46.0% 至 57.0%/);
  assert.match(rows, /优势尚不确定/);
  assert.doesNotMatch(rows, /仅用于验证流程|未完成/);
});

test('missing observations do not become zero win rates', () => {
  const rows = evaluationRows({
    complete: false, losses: 0,
    native: {
      games: 2, valid: 0, errors: 2, wins: 0, draws: 0, winrate: null,
      paired_seeds: 0, mean_seed_wr: null, seed_wr_ci95: [null, null],
    },
  }).join('\n');
  assert.match(rows, /有效局胜率 —/);
  assert.match(rows, /完整配对 0 组.*平均胜率 —/);
});

test('legacy summaries retain the scored-game denominator', () => {
  assert.deepEqual(evaluationRows({
    overall: { scored: 8, candidate_win_rate: 0.625, error_rate: 0.2 },
  }), ['总体 · 计分 8 局 · 胜率 62.5% · 异常率 20.0%']);
});
