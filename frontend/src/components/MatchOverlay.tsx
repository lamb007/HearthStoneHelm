import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Button, ConfigProvider, theme } from 'antd';
import {
  Check, CircleNotch, FileText, Sparkle, Stop, TerminalWindow, Warning,
} from '@phosphor-icons/react';
import { forceStopAutomation } from '../api';
import type { Operation, OverlayData } from '../matchView';
import './matchOverlay.css';

function Result({ value }: { value: Operation['result'] }) {
  const active = value === '执行中' || value === '待确认';
  const Icon = active ? CircleNotch : value === '成功' ? Check : Warning;
  return (
    <span className="hud-result" data-result={value}>
      <Icon size={14} weight={active || value === '成功' ? 'bold' : 'fill'} />
      {value}
    </span>
  );
}

function MatchPanel({ data }: { data: OverlayData }) {
  const panel = useRef<HTMLElement>(null);
  const [stopping, setStopping] = useState(false);
  const [error, setError] = useState('');
  const { dark, automatic, phase, turn, deck, plan, operations, events } = data;
  const [first, ...next] = plan.steps;
  const rawAdvice = first || plan.mulliganSummary || (phase === '对手回合' ? '等待对手操作' : '等待推荐…');
  // Respect explicit newlines; also split structured "保留 [...] ｜ 替换 [...]" lines cleanly.
  const adviceLines = rawAdvice
    .split(/\r?\n/)
    .flatMap((part) => (part.includes('｜') || part.includes(' | ') ? part.split(/\s*[｜|]\s*/) : [part]))
    .map((line) => line.trim())
    .filter(Boolean);
  const isLongAdvice = rawAdvice.length > 14 || adviceLines.length > 1;

  useLayoutEffect(() => {
    const element = panel.current!;
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    const measure = () => {
      const rect = element.querySelector('button')?.getBoundingClientRect();
      window.hsDesktop?.overlayLayout?.(element.offsetHeight, rect?.toJSON() ?? null);
    };
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, [dark, automatic, stopping, error]);

  async function stop() {
    if (stopping) return;
    setStopping(true);
    setError('');
    try {
      const result = await forceStopAutomation({
        onEscalate: () => setError('引擎阻塞，正在强制重置…'),
      });
      if (!result.ok) throw new Error(result.error || '停止失败，请重试');
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '停止失败，请重试');
      setStopping(false);
    }
  }

  const compactTime = (t: string) => (t && t.length >= 8 ? t.slice(3, 8) : t);

  return (
    <ConfigProvider theme={{ algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm }}>
      <aside className="match-hud" ref={panel}>
        <header>
          <img src="./logo.png" width="18" height="18" alt="" />
          <strong>炉石星舵</strong>
          <span className="hud-live">{automatic ? '挂机' : '只读'}</span>
          {automatic && (
            <Button danger size="small" loading={stopping} icon={<Stop size={11} weight="fill" />}
              onClick={stop}>
              {stopping ? '停止中' : '停止'}
            </Button>
          )}
        </header>
        {error && <div role="alert">{error}</div>}
        {data.warning && <div role="alert">{data.warning}</div>}
        <div className="hud-meta">
          <span>{deck}</span>{turn ? <span>·T{turn}</span> : null}
          <span>{phase}</span>
        </div>
        <section>
          <h2>
            <Sparkle weight="fill" size={14} />推荐
            {plan.openingSamples != null
              ? <small>前三回合推演 · 最多 {plan.openingSamples} 组</small>
              : <small>{plan.modelEstimate ? '模型估计胜率' : '胜率'} <b>{plan.winProb == null ? '—' : plan.winProb.toFixed(1) + '%'}</b></small>}
          </h2>
          <div className="hud-advice">
            <strong className={isLongAdvice ? 'long' : ''}>
              {adviceLines.join('\n')}
            </strong>
            {next.length > 0 && <div className="hud-next"><span>后续</span>{(plan.conditional ? next : next.slice(0, 3)).join(' → ')}</div>}
            {plan.conditional && <div className="hud-next">{plan.conditional}</div>}
          </div>
        </section>
        {automatic && (
          <section>
            <h2><TerminalWindow size={14} />操作日志</h2>
            {operations.map(({ time, action, result }, index) => (
              <div key={index} className="hud-row" data-active={result === '执行中'}>
                <time>{compactTime(time)}</time><span>{action}</span><Result value={result} />
              </div>
            ))}
            {!operations.length && <div className="hud-empty">等待首次操作</div>}
          </section>
        )}
        <section>
          <h2><FileText size={14} />对局日志</h2>
          {events.map(({ time, text }, index) => (
            <div key={index} className="hud-row"><time>{compactTime(time)}</time><span>{text}</span></div>
          ))}
          {!events.length && <div className="hud-empty">等待对局事件</div>}
        </section>
      </aside>
    </ConfigProvider>
  );
}

export function MatchOverlay() {
  const [data, setData] = useState<OverlayData | null>(null);
  useEffect(() => window.hsDesktop?.onOverlay?.(setData), []);
  return data ? <MatchPanel key={data.id} data={data} /> : null;
}
