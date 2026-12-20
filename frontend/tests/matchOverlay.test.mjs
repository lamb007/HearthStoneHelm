import assert from 'node:assert/strict';
import test from 'node:test';
import { matchView } from '../src/matchView.ts';

const status = {
  running: true, in_game: true, strategy: { key: 'hearthpilot:克苏恩瞎' },
  match: { id: 'current', turn: 15, our_turn: true, window: { x: 0, y: 0, width: 1512, height: 949 } },
};
const log = (msg) => ({ level: 'INFO', t: '14:06:20', msg, match_id: 'current' });
const route = '[策略推荐] T15 整回合路线（胜率 41.3% · 230ms）：1. 打出「盛宴之角」 → 2. 迅猛龙 → 德雷阿佳丝 ｜ 当前执行：打出8号位盛宴之角';

test('a projected follow-up never becomes the current read-only action', () => {
  const recommendation = '[策略推荐] T15 整回合路线（模型估计胜率 81.4% · 110ms）：1. 幸运币 ｜ 若局面符合推演，可接 海盗 → 攻击 → 敌方英雄 ｜ 当前推荐：幸运币';
  const match = { ...status.match, recommendation };
  const view = (changes = {}) => matchView({
    ...status, running: false, advising: true, match: { ...match, ...changes },
  }, []).plan;
  assert.deepEqual(view().steps, ['幸运币']);
  assert.equal(view().conditional, '若局面符合推演，可接 海盗 → 攻击 → 敌方英雄');
  assert.equal(view().modelEstimate, true);
  assert.equal(view().winProb, 81.4);
  assert.equal(view().lethal, false);
  assert.equal(view({ warning: '场面不完整' }).conditional, '');
  assert.equal(view({ turn: 16 }).conditional, '');
  const summon = view({ recommendation: '[策略推荐] T15 整回合路线（100ms）：1. A → 2. B ｜ 若成功召唤，可接 C → 敌方英雄 ｜ 备选首步：D' });
  assert.deepEqual(summon.steps, ['A', 'B']);
  assert.equal(summon.conditional, '若成功召唤，可接 C → 敌方英雄');
});

test('mulligan shows the completed search budget separately from the two lists', () => {
  const recommendation = '[策略推荐] 换牌决策（前三回合推演 24 组 · 1300ms）：保留 [1号位] ｜ 替换 [2号位]';
  const advisor = { ...status, running: false, advising: true, match: { ...status.match, mulligan: true, recommendation } };
  const { plan } = matchView(advisor, []);
  assert.equal(plan.mulliganSummary, '保留 [1号位] ｜ 替换 [2号位]');
  assert.equal(plan.openingSamples, 24);
  assert.equal(plan.winProb, null);
});

test('a dispatched click needs game confirmation and a retry is a separate attempt', () => {
  const logs = [log(route), log('[执行] 打出8号位法术「盛宴之角」'), log('执行结果：已执行手牌：盛宴之角')];
  assert.equal(matchView(status, logs).operations[0].result, '待确认');
  logs.push(log('动作 2s 未确认，重新执行（第 1 次）'), logs[1]);
  assert.deepEqual(matchView(status, logs).operations.map(x => x.result), ['未确认', '执行中']);
  logs.push(log('[操作确认] 打出8号位盛宴之角'));
  assert.deepEqual(matchView(status, logs).operations.map(x => x.result), ['未确认', '成功']);
});

test('discard old matches, keep arrows inside targets and suppress suggestions on opponent turn', () => {
  const logs = [
    { ...log('[执行] 已过期'), match_id: 'old' },
    log(route),
    log('[推荐] 打出8号位盛宴之角 最佳评分 41.30'),
  ];
  const view = matchView(status, logs);
  assert.equal(view.operations.length, 0);
  assert.deepEqual(view.plan.steps, ['打出「盛宴之角」', '迅猛龙 → 德雷阿佳丝']);
  assert.equal(view.plan.winProb, 41.3);
  const opponent = { ...status, match: { ...status.match, our_turn: false } };
  assert.deepEqual(matchView(opponent, logs).plan.steps, []);
});

test('read-only choices come from live advice even with an empty log buffer', () => {
  const recommendation = '[策略推荐] T15 发现/技能选择（胜率 41.2% · 141ms）：选 2号位「盛宴之角」 ｜ 备选：3号位';
  const advisor = { ...status, running: false, advising: true, match: { ...status.match, recommendation } };
  const view = matchView(advisor, [log('[执行] 旧动作')]);
  assert.deepEqual(view.plan.steps, ['选 2号位「盛宴之角」']);
  assert.equal(view.operations.length, 0);
  assert.equal(view.automatic, false);
  assert.equal(matchView({ ...advisor, in_game: false }, []), null);
});

test('box DOM and OCR modes populate overlay recommendations, deck labels, and dock right', () => {
  const boxDomStatus = {
    ...status,
    strategy: { key: 'hsbox' },
    box_dom: { enabled: true },
  };
  const boxLogs = [
    log('[推荐] 打出2号位随从「机械跃迁者」'),
    log('[执行] 打出2号位随从「机械跃迁者」'),
    log('执行结果：已执行手牌：机械跃迁者'),
  ];
  const domView = matchView(boxDomStatus, boxLogs);
  assert.equal(domView.deck, '盒子 DOM');
  assert.equal(domView.dockRight, true);
  assert.deepEqual(domView.plan.steps, ['打出2号位随从「机械跃迁者」']);
  assert.equal(domView.operations.length, 1);
  assert.equal(domView.operations[0].result, '成功');

  const boxOcrStatus = { ...boxDomStatus, box_dom: { enabled: false } };
  const ocrView = matchView(boxOcrStatus, [log('[推荐] 原文：结束回合')]);
  assert.equal(ocrView.deck, '盒子 OCR');
  assert.equal(ocrView.dockRight, true);
  assert.deepEqual(ocrView.plan.steps, ['结束回合']);
});

test('wild advice keeps the manual deck and clears stale suggestions even without log timestamps', () => {
  const wild = {
    ...status, advising: true, running: false, match_mode: 'wild', strategy: { key: 'hsbox' },
    match: { ...status.match, deck: '自组战', recommendation: route },
  };
  const view = matchView(wild, []);
  assert.equal(view.deck, '自组战');
  assert.equal(view.dockRight, false);
  assert.equal(view.plan.winProb, 41.3);
  wild.match.recommendation = null;
  assert.deepEqual(matchView(wild, [{ ...log(route), t: '' }]).plan.steps, []);
});

test('approximation stays visible without an action and expires with the affected card', () => {
  const warning = '近似推演 · UNKNOWN_41 的效果未实现，仅参考已知属性。胜率和斩杀判断已隐藏。';
  const wild = {
    ...status, advising: true, running: false, match_mode: 'wild',
    match: { ...status.match, recommendation: route, warning },
  };
  assert.equal(matchView(wild, []).plan.winProb, null);
  wild.match.recommendation = null;
  wild.match.our_turn = false;
  const waiting = matchView(wild, [log(route)]);
  assert.equal(waiting.warning, warning);
  assert.deepEqual(waiting.plan.steps, []);
  wild.match.warning = null;
  assert.equal(matchView(wild, []).warning, null);
});
