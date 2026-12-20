import type { LogEntry, StatusSnapshot } from './types';

export interface Operation {
  time: string;
  action: string;
  result: '执行中' | '待确认' | '成功' | '未确认' | '失败' | '已跳过';
}

function textOf(entry: LogEntry) {
  return (entry.clean || entry.msg || entry.text || '').trim();
}

function timeOf(entry: LogEntry) {
  return entry.t || entry.time || entry.ts || '';
}

export function parseLatestStrategy(
  logs: LogEntry[],
  options?: { allowBoxFallback?: boolean },
) {
  const allowBoxFallback = Boolean(options?.allowBoxFallback);
  const plan = {
    turn: null as number | null,
    winProb: null as number | null,
    modelEstimate: false,
    lethal: false,
    steps: [] as string[],
    conditional: '',
    openingSamples: null as number | null,
    mulliganSummary: '',
    timestamp: '',
  };
  for (let i = logs.length - 1; i >= 0; i--) {
    const line = textOf(logs[i]);
    if (/The last game last for|自动化结束|正在匹配对手|等待对手操作|对手回合开始/.test(line)) break;
    if (/\[(策略换牌|换牌推荐)\]/.test(line)) {
      plan.mulliganSummary = line.replace(/^.*\[(策略换牌|换牌推荐)\]\s*/, '');
      break;
    }
    const isPilotStrategy = line.includes('[策略推荐]');
    const isBoxRecommendation = allowBoxFallback && line.includes('[推荐]') && !isPilotStrategy;
    if (!isPilotStrategy && !isBoxRecommendation) continue;
    if (isBoxRecommendation) {
      const boxBody = line.replace(/^.*?\[推荐\]\s*/, '').replace(/^原文[：:]\s*/, '').trim();
      if (!boxBody) continue;
      plan.timestamp = timeOf(logs[i]);
      plan.steps = [boxBody];
      break;
    }
    const turn = line.match(/(?:\]\s*T|回合\s*)(\d+)/);
    const prob = line.match(/胜率\s*([\d.]+)%/);
    plan.turn = turn ? Number(turn[1]) : null;
    plan.winProb = prob ? Number(prob[1]) : null;
    plan.modelEstimate = line.includes('模型估计胜率');
    plan.timestamp = timeOf(logs[i]);
    plan.lethal = line.includes('斩杀');
    const content = line.replace(/^.*?\[策略推荐\]\s*(?:T\d+\s*)?/, '');
    const body = content.replace(/^[^：:]+[：:]\s*/, '').trim();
    if (content.startsWith('换牌决策')) {
      const samples = content.match(/前三回合推演\s*(\d+)\s*组/);
      if (samples) plan.openingSamples = Number(samples[1]);
      plan.mulliganSummary = body;
      break;
    }
    const actions = body.split(/\s*[|｜]\s*(?:当前执行|当前推荐|备选)/)[0];
    // The advisor marks continuations that need a summon or a changed
    // board. Keep them out of the current step, including after the Coin.
    const [route, conditional] = actions.split(/\s*[|｜]\s*(?=若(?:成功召唤|局面符合推演)，可接)/, 2);
    plan.conditional = conditional || '';
    if (plan.conditional || plan.modelEstimate) plan.lethal = false;
    // A target arrow belongs to its action. Only a numbered arrow starts another step.
    plan.steps = route.split(/\s*(?:→|->)\s*(?=\d+\.\s)/)
      .map(step => step.replace(/^\d+\.\s*/, '').trim()).filter(Boolean);
    break;
  }
  return plan;
}

function operationRows(logs: LogEntry[], options?: { isBoxMode?: boolean }) {
  const isBoxMode = Boolean(options?.isBoxMode);
  const rows: Operation[] = [];
  for (const entry of logs) {
    const line = textOf(entry);
    const start = line.match(/\[执行\]\s*(.+)/);
    const last = rows.at(-1);
    const pending = last && (last.result === '执行中' || last.result === '待确认');
    if (start) {
      if (pending) last.result = '未确认';
      const retry = last?.result === '未确认' && last.action.replace(/^重试 · /, '') === start[1];
      rows.push({ time: timeOf(entry), action: (retry ? '重试 · ' : '') + start[1], result: '执行中' });
    } else if (pending) {
      if (line.includes('[操作确认]')) last.result = '成功';
      else if (line.includes('[操作失败]')) last.result = '失败';
      else if (line.includes('拉黑跳过')) last.result = '已跳过';
      else if (line.includes('未确认')) last.result = '未确认';
      else if (line.includes('执行结果：')) {
        if (isBoxMode && /执行结果：已(?:执行|选择|请求|使用|攻击|结束|点击|提交|交易)/.test(line)) {
          last.result = '成功';
        } else {
          last.result = '待确认';
        }
      }
    }
  }
  return rows.slice(-5);
}

export function matchView(status: StatusSnapshot | null, logs: LogEntry[]) {
  const match = status?.match;
  if (!status?.in_game || !match || (!status.running && !status.advising)) return null;
  const current = logs.filter(entry => entry.match_id === match.id);
  const automatic = Boolean(status.running && !status.advising);
  const opponent = !match.mulligan && match.our_turn === false;
  const isBoxMode = automatic && status.strategy.key === 'hsbox';
  let plan = parseLatestStrategy(current, { allowBoxFallback: isBoxMode });
  if (!automatic && !match.recommendation) plan = parseLatestStrategy([]);
  if (!automatic && match.recommendation) {
    plan = parseLatestStrategy(
      [{ level: 'INFO', t: plan.timestamp, msg: match.recommendation }],
      { allowBoxFallback: isBoxMode },
    );
  }
  if (opponent || (match.turn && plan.turn && plan.turn !== match.turn)) plan = parseLatestStrategy([]);
  const warning = automatic ? null : match.warning ?? null;
  if (warning) {
    plan.winProb = null;
    plan.lethal = false;
    plan.conditional = '';
    plan.openingSamples = null;
  }
  const events: { time: string; text: string }[] = [];
  for (const entry of current) {
    const line = textOf(entry);
    if (/\[执行\]|\[操作确认\]|\[操作失败\]|执行结果：|未确认/.test(line)) continue;
    let text = '';
    if (/发现\/技能选择/.test(line)) text = '触发发现或技能选择';
    else if (/等待对手操作|对手回合开始/.test(line)) text = '对手回合开始';
    else if (/轮到己方操作|我方回合开始|我方出牌阶段/.test(line)) text = '我方回合开始';
    else if (/换牌决策|起手换牌|策略换牌/.test(line)) text = '起手换牌';
    else if (/抽到 \d+ 张牌/.test(line)) text = line.split('，')[0];
    else if (['WARN', 'ERROR'].includes(entry.eff_level || entry.level)) text = line;
    if (text && events.at(-1)?.text !== text) events.push({ time: timeOf(entry), text });
  }
  const deckLabel = isBoxMode
    ? status.box_dom?.enabled === false
      ? '盒子 OCR'
      : '盒子 DOM'
    : status.strategy.key.replace(/^hearthpilot:/, '');
  return {
    id: match.id,
    automatic,
    deck: match.deck ?? deckLabel,
    dockRight: isBoxMode,
    turn: match.turn || plan.turn,
    phase: match.mulligan ? '起手换牌' : opponent ? '对手回合' : '我方回合',
    plan,
    warning,
    operations: automatic ? operationRows(current, { isBoxMode }) : [],
    events: events.slice(automatic ? -2 : -3),
    window: match.window,
  };
}

export type OverlayData = NonNullable<ReturnType<typeof matchView>> & { dark: boolean };
