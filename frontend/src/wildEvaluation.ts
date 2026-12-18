const percent = (rate: unknown) =>
  typeof rate === 'number' && rate >= 0 && rate <= 1 ? (rate * 100).toFixed(1) + '%' : '—';

function interval(ci: unknown) {
  if (!Array.isArray(ci) || ci.length !== 2 || ci.some(x => percent(x) === '—')) return '—';
  return ci.map(percent).join(' 至 ');
}

export function evaluationRows(report: Record<string, unknown>): string[] {
  const decision = report.decision;
  if (report.cross === true && decision && typeof decision === 'object' && 'rows' in decision) {
    const rows = decision.rows;
    if (Array.isArray(rows) && rows.every(row => typeof row === 'string')) return rows;
  }
  if (report.native && typeof report.native === 'object') {
    const summary = report.native as Record<string, unknown>;
    const { valid, games, wins, draws, errors, paired_seeds: pairs } = summary;
    if (typeof valid !== 'number' || typeof games !== 'number' || typeof pairs !== 'number'
        || typeof wins !== 'number' || typeof draws !== 'number' || typeof errors !== 'number'
        || typeof report.losses !== 'number') return ['原生评测摘要不完整，请展开报告核对。'];
    const ci = summary.seed_wr_ci95;
    const perSeed = report.cross === true ? 4 : 2;
    const uncertain = typeof summary.winrate === 'number' && summary.winrate > 0.5
      && Array.isArray(ci) && interval(ci) !== '—' && ci[0] <= 0.5 && ci[1] >= 0.5;
    return [
      `有效 ${valid} / ${games} 局 · ${wins} 胜 · ${report.losses} 负 · ${draws} 平 · 异常 ${errors} 局（异常率 ${percent(report.error_rate ?? errors / games)}）`,
      `有效局胜率 ${percent(summary.winrate)}（分母含平局）· 95% 区间 ${interval(summary.wilson_ci95)}`,
      `完整配对 ${pairs} 组（${perSeed * pairs} 局）· 每组平均胜率 ${percent(summary.mean_seed_wr)} · 95% 区间 ${interval(summary.seed_wr_ci95)}`,
      ...(uncertain ? ['配对区间包含 50%，优势尚不确定。'] : []),
      ...(report.complete === false ? ['评测未完成，请查看报告中的异常记录。'] : []),
      ...(pairs < 200 ? ['样本不足 200 组，仅用于验证流程。'] : []),
      '留出套牌尚未验证。模拟对战胜率不能直接推算天梯胜率。',
    ];
  }

  const rows = [];
  for (const [key, name] of Object.entries({ overall: '总体', fixed: '固定集', holdout: '留出集' })) {
    const group = report[key];
    if (!group || typeof group !== 'object' || !('scored' in group) || typeof group.scored !== 'number'
        || !('candidate_win_rate' in group) || !('error_rate' in group)) continue;
    rows.push(`${name} · 计分 ${group.scored} 局 · 胜率 ${percent(group.candidate_win_rate)} · 异常率 ${percent(group.error_rate)}`);
  }
  return rows;
}
