import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  App as AntdApp,
  Button,
  Input,
  Modal,
  Popconfirm,
  Progress,
  Segmented,
  Select,
  Space,
  Switch,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import {
  ArrowsClockwise,
  Brain,
  CheckCircle,
  Copy,
  Crosshair,
  Eye,
  FlagBanner,
  Flame,
  GameController,
  MagnifyingGlass,
  Play,
  Robot,
  ShieldWarning,
  Sparkle,
  Stop,
  Sword,
  TerminalWindow,
  Timer,
  Trophy,
  Warning,
} from '@phosphor-icons/react';
import { api, detectHostPlatform, forceStopAutomation } from '../api';
import { WildModelLibrary } from './WildModelLibrary';
import { WildDeckLibrary } from './WildDeckLibrary';
import { parseLatestStrategy, type matchView } from '../matchView';
import {
  HS_CLASSES,
  inferDeckClass,
  type HearthPilotEndpointInfo,
  type LiveServiceItem,
  type LogEntry,
  type MatchMode,
  type RegionsPreviewResponse,
  type StatusSnapshot,
} from '../types';

const { Text } = Typography;

interface RunCockpitProps {
  connected?: boolean;
  status: StatusSnapshot | null;
  logs: LogEntry[];
  view: ReturnType<typeof matchView>;
  pilotInfo: HearthPilotEndpointInfo | null;
  onRefreshStatus: () => Promise<void>;
  onRefreshPilot?: () => Promise<void>;
  onClearLocalLogs: () => void;
  onOpenInitPage?: () => void;
}

function formatDuration(sec: number): string {
  if (!sec || sec <= 0) return '00:00';
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export const RunCockpit: React.FC<RunCockpitProps> = ({
  connected = true,
  status,
  logs,
  view,
  pilotInfo,
  onRefreshStatus,
  onClearLocalLogs,
  onOpenInitPage,
}) => {
  const { message } = AntdApp.useApp();
  const [classFilter, setClassFilter] = useState<string>('ALL');
  const [selectedDeck, setSelectedDeck] = useState<string>('');
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const advising = Boolean(status?.advising);
  const [copiedDeckCode, setCopiedDeckCode] = useState<boolean>(false);

  const [logCategory, setLogCategory] = useState<'ALL' | 'STRATEGY' | 'EXEC' | 'WARN'>('ALL');
  const [logSearch, setLogSearch] = useState<string>('');
  const [autoScroll, setAutoScroll] = useState<boolean>(true);
  const terminalRef = useRef<HTMLDivElement | null>(null);

  const hostPlatform = useMemo(() => detectHostPlatform(), []);
  const isMac = hostPlatform === 'darwin';
  const isWin = hostPlatform === 'win32';
  const stopHotkeyTag = status?.hotkey_label || 'Ctrl+Q';
  const stopHotkeySpaced = stopHotkeyTag.replace('+', ' + ');
  const supportsBox = Boolean(
    !isMac && status?.strategy_options?.some((item) => item.key === 'hsbox')
  );
  const [decisionMode, setDecisionMode] = useState<'box_ocr' | 'box_dom' | 'hearthpilot'>(
    'hearthpilot'
  );
  const [regionModalOpen, setRegionModalOpen] = useState(false);
  const [regionLoading, setRegionLoading] = useState(false);
  const [regionPreview, setRegionPreview] = useState<RegionsPreviewResponse | null>(null);
  const wild = status?.match_mode === 'wild';
  const invalidMode = status?.match_mode === null;
  const readOnly = wild || invalidMode;
  const boxSelected = !readOnly && supportsBox && (decisionMode === 'box_ocr' || decisionMode === 'box_dom');
  const startStrategy = boxSelected ? 'hsbox' : selectedDeck;

  useEffect(() => {
    if (isMac) {
      setDecisionMode('hearthpilot');
    }
    const serverKey = status?.strategy?.key || '';
    if (!isMac && serverKey === 'hsbox') {
      setDecisionMode(status?.box_dom?.enabled === false ? 'box_ocr' : 'box_dom');
    } else if (serverKey.startsWith('hearthpilot:')) {
      setSelectedDeck(serverKey);
      setDecisionMode('hearthpilot');
    }
  }, [isMac, status?.strategy?.key, status?.box_dom?.enabled]);

  const strategyOptions = useMemo(() => {
    return (status?.strategy_options || []).filter((o) => o.key.startsWith('hearthpilot:'));
  }, [status?.strategy_options]);

  const filteredDecks = useMemo(() => {
    if (classFilter === 'ALL') return strategyOptions;
    return strategyOptions.filter((opt) => inferDeckClass(opt.key).code === classFilter);
  }, [strategyOptions, classFilter]);

  const currentDeckOption = useMemo(() => {
    return strategyOptions.find((o) => o.key === selectedDeck) || null;
  }, [strategyOptions, selectedDeck]);

  const currentDeckCleanName = useMemo(() => {
    if (!currentDeckOption) return '未选择套牌';
    return currentDeckOption.label.replace(/^HearthPilot\s*·\s*/, '').trim();
  }, [currentDeckOption]);

  const handleSelectDeck = async (nextKey: string) => {
    if (advising) return;
    try {
      const res = await api.saveStrategy(nextKey);
      if (!res.ok) {
        message.error(res.error || '切换策略套牌失败');
      } else {
        if (nextKey === 'hsbox') {
          setDecisionMode(status?.box_dom?.enabled === false ? 'box_ocr' : 'box_dom');
        } else {
          setDecisionMode('hearthpilot');
          setSelectedDeck(nextKey);
          setCopiedDeckCode(false);
        }
        await onRefreshStatus();
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '切换套牌异常');
    }
  };

  const handleSelectDecisionMode = async (nextMode: 'box_ocr' | 'box_dom' | 'hearthpilot') => {
    if (isMac || isRunning || advising || busyAction) return;
    setBusyAction('switch_mode');
    try {
      if (nextMode === 'box_ocr' || nextMode === 'box_dom') {
        const domEnabled = nextMode === 'box_dom';
        const resDom = await api.setBoxDom(domEnabled);
        if (!resDom.ok) {
          message.error(resDom.error || '切换盒子读取模式失败');
          return;
        }
        const resStrat = await api.saveStrategy('hsbox');
        if (!resStrat.ok) {
          message.error(resStrat.error || '切换到盒子模式失败');
          return;
        }
        setDecisionMode(nextMode);
        message.success(
          domEnabled ? '已切换至「盒子 DOM」模式' : '已切换至「盒子 OCR」模式'
        );
        await onRefreshStatus();
      } else {
        setDecisionMode('hearthpilot');
        const targetDeck = selectedDeck || strategyOptions[0]?.key || '';
        if (targetDeck) {
          const res = await api.saveStrategy(targetDeck);
          if (!res.ok) {
            message.error(res.error || '切换到 HearthPilot 模式失败');
            return;
          }
          setSelectedDeck(targetDeck);
          await onRefreshStatus();
        }
        message.success('已切换至「HearthPilot」模式');
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '切换模式异常');
    } finally {
      setBusyAction(null);
    }
  };

  const handleLaunchBox = async () => {
    setBusyAction('launch_box');
    const mode = decisionMode === 'box_dom' ? 'dom' : 'ocr';
    try {
      const res = await api.launchBox(mode, true);
      if (!res.ok) {
        message.error(res.error || '启动炉石盒子失败');
      } else {
        message.success(res.message || '炉石盒子已就绪');
      }
      await onRefreshStatus();
    } catch (err) {
      message.error(err instanceof Error ? err.message : '启动炉石盒子异常');
    } finally {
      setBusyAction(null);
    }
  };

  const handleAlignWindow = async () => {
    setBusyAction('align_window');
    try {
      const res = await api.alignHearthstoneWindow(1920, 1080);
      if (!res.ok) {
        message.error(res.error || '对齐 1920×1080 失败');
      } else {
        message.success(res.message || '炉石窗口已对齐 1920×1080');
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '窗口对齐请求异常');
    } finally {
      setBusyAction(null);
    }
  };

  const handleRelaunchAsAdmin = async () => {
    if (!window.hsDesktop?.relaunchAsAdmin) {
      message.info('请右键应用图标，选择「以管理员身份运行」。');
      return;
    }
    const res = await window.hsDesktop.relaunchAsAdmin();
    if (!res.ok && res.error) {
      message.warning(res.error);
    }
  };

  const handleSelectClassFilter = (nextClassCode: string) => {
    if (advising) return;
    setClassFilter(nextClassCode);
    if (nextClassCode !== 'ALL') {
      const classDecks = strategyOptions.filter(
        (opt) => inferDeckClass(opt.key).code === nextClassCode
      );
      if (classDecks.length > 0 && !classDecks.some((opt) => opt.key === selectedDeck)) {
        void handleSelectDeck(classDecks[0].key);
      }
    }
  };

  const handleCopyDeckCode = async () => {
    const code = currentDeckOption?.deck_code?.trim();
    if (!code) {
      message.warning('当前套牌暂无卡组代码');
      return;
    }
    const formatted = `### ${currentDeckCleanName}\n${code}`;
    try {
      await navigator.clipboard.writeText(formatted);
      setCopiedDeckCode(true);
      message.success(`已复制《${currentDeckCleanName}》卡组代码，可直接在炉石「我的收藏 → 新建套牌」导入`);
      window.setTimeout(() => setCopiedDeckCode(false), 2000);
    } catch {
      message.error('复制失败，请手动选中代码复制');
    }
  };

  const executeStart = async () => {
    if (!boxSelected && !selectedDeck.startsWith('hearthpilot:')) {
      message.warning('请先从列表中选择一套训练卡组');
      return;
    }
    setBusyAction('start');
    try {
      const res = await api.start(startStrategy);
      if (!res.ok) {
        message.error(res.error || '启动挂机失败');
      } else {
        message.success(res.message || `已启动全自动挂机：${currentDeckCleanName}`);
        await onRefreshStatus();
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '启动请求异常');
    } finally {
      setBusyAction(null);
    }
  };

  const handleCalibrateBox = async () => {
    try {
      const res = await api.calibrateBox();
      if (!res.ok) message.error(res.error || '无法打开校准窗口');
      else message.success(res.message || '校准窗口已启动，拖框对齐后按 S 保存');
    } catch (err) {
      message.error(err instanceof Error ? err.message : '无法打开校准窗口');
    }
  };

  const handleCheckRegions = async () => {
    setRegionModalOpen(true);
    setRegionLoading(true);
    try {
      const res = await api.fetchRegions();
      setRegionPreview(res);
      if (!res.ok && res.error) {
        message.error(res.error);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : '区域校验截图失败';
      setRegionPreview({ ok: false, error: msg });
      message.error(msg);
    } finally {
      setRegionLoading(false);
    }
  };

  const changeMatchMode = async (mode: MatchMode) => {
    setBusyAction('match_mode');
    try {
      const result = await api.setMatchMode(mode);
      if (!result.ok) message.error(result.error || '对局模式保存失败');
      await onRefreshStatus();
    } catch (err) {
      message.error(err instanceof Error ? err.message : '对局模式保存失败');
    } finally {
      setBusyAction(null);
    }
  };

  const toggleAdvisor = async () => {
    if (!advising && !wild && (!selectedDeck || !selectedDeck.startsWith('hearthpilot:'))) {
      message.warning('请先从列表中选择一套训练卡组');
      return;
    }
    setBusyAction('advisor');
    try {
      const result = await api.setAdvisor(!advising, wild ? '' : selectedDeck);
      if (!result.ok) {
        message.error(result.error || 'AI 提示模式切换失败');
        return;
      }
      message.success(
        result.message || (!advising ? '已开启只读 AI 提示浮窗，请在炉石中自行对战' : '已关闭只读 AI 提示')
      );
      await onRefreshStatus();
    } catch (err) {
      message.error(err instanceof Error ? err.message : 'AI 提示模式切换失败');
    } finally {
      setBusyAction(null);
    }
  };

  const handleStop = async (mode: 'now' | 'after_game') => {
    setBusyAction(`stop_${mode}`);
    try {
      if (mode === 'after_game') {
        const res = await api.stop('after_game');
        if (!res.ok) {
          message.error(res.error || '停止请求失败');
        } else {
          message.info(res.message || '已设置本局结束后自动停止');
          await onRefreshStatus();
        }
        return;
      }
      const res = await forceStopAutomation({
        onEscalate: () => {
          message.warning('挂机线程响应超时，正在强制终止并重启后端引擎…');
        },
      });
      if (!res.ok) {
        message.error(res.error || '停止请求失败');
      } else if (res.forced) {
        message.success(res.message);
        await onRefreshStatus();
      } else {
        message.info(res.message || '已停止挂机');
        await onRefreshStatus();
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '停止请求异常');
    } finally {
      setBusyAction(null);
    }
  };

  const handleConcedeNow = async () => {
    setBusyAction('concede');
    try {
      const res = await api.concedeNow();
      if (!res.ok) {
        message.error(res.error || '认输执行失败');
      } else {
        message.success(res.message || '已发送当局认输指令');
        await onRefreshStatus();
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '认输指令异常');
    } finally {
      setBusyAction(null);
    }
  };

  const handleEnterBattle = async () => {
    setBusyAction('enter');
    try {
      const res = await api.enterBattle('standard');
      if (!res.ok) {
        message.error(res.error || '进入传统对战失败');
      } else {
        message.success(res.message || '正在引导进入传统对战界面');
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '操作异常');
    } finally {
      setBusyAction(null);
    }
  };

  const handleRestartHS = async () => {
    setBusyAction('restart_hs');
    try {
      const res = await api.restartHearthstone();
      if (!res.ok) {
        message.error(res.error || '重启炉石失败');
      } else {
        message.info(res.message || '已触发炉石客户端重启流程');
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '重启异常');
    } finally {
      setBusyAction(null);
    }
  };

  const plan = view?.plan ?? parseLatestStrategy([]);

  const filteredLogs = useMemo(() => {
    const q = logSearch.trim().toLowerCase();
    return logs.filter((item) => {
      const text = (item.clean || item.msg || item.text || '').trim();
      if (!text || text.startsWith('环境自检')) return false;
      const lvl = (item.eff_level || item.level || 'INFO').toUpperCase();
      if (logCategory === 'STRATEGY') {
        if (!text.includes('[策略推荐]') && !text.includes('[策略换牌]')) return false;
      } else if (logCategory === 'EXEC') {
        if (
          !text.includes('[执行]') &&
          !text.includes('[操作确认]') &&
          !text.includes('[操作失败]') &&
          !text.includes('执行结果：') &&
          !text.includes('[推荐]') &&
          !text.includes('推荐动作') &&
          !text.includes('执行成功') &&
          !text.includes('回合结束')
        ) {
          return false;
        }
      } else if (logCategory === 'WARN') {
        if (lvl !== 'WARN' && lvl !== 'ERROR') return false;
      }
      if (q && !text.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [logs, logCategory, logSearch]);

  useEffect(() => {
    if (autoScroll && terminalRef.current) {
      terminalRef.current.scrollTop = terminalRef.current.scrollHeight;
    }
  }, [filteredLogs.length, autoScroll]);

  const handleCopyLogs = async () => {
    const content = filteredLogs
      .slice(-200)
      .map((l) => `[${l.t || l.time || '--:--:--'}] [${l.level}] ${l.clean || l.msg || l.text || ''}`)
      .join('\n');
    try {
      await navigator.clipboard.writeText(content);
      message.success('已复制最近 200 条日志到剪贴板');
    } catch {
      message.error('复制失败，请手动选中复制');
    }
  };

  const isRunning = Boolean(status?.running || status?.starting);
  const isActiveMatch = Boolean(view);
  const stageDisplayLabel = advising
    ? view?.phase || '等待对局'
    : isRunning
      ? status?.state_label || '运行中'
      : status?.phase === 'waiting'
        ? '定时待命'
        : '就绪待机';

  const liveWinProb = !isActiveMatch
    ? null
    : !advising && status?.concede_detect?.rate != null
      ? Number(status.concede_detect.rate)
      : plan.winProb != null
        ? plan.winProb
        : null;

  const hsProcessAlive = status?.liveness?.process
    ? status.liveness.process !== 'stopped'
    : Boolean(isRunning && status?.state && status.state !== 'Leave Hearth Stone');

  // Real-time game & service health check: ONLY collect services that are NOT started!
  const unstartedServices = useMemo<LiveServiceItem[]>(() => {
    if (!connected) {
      return [
        {
          key: 'backend',
          label: '本地控制后端 (:8765)',
          running: false,
          detail: '本地后台服务未启动或正在重连',
        },
      ];
    }
    if (!status) return [];
    const list: LiveServiceItem[] = [];
    if (Array.isArray(status.live_services)) {
      for (const svc of status.live_services) {
        if (!svc.running) {
          list.push(svc);
        }
      }
    } else {
      if (!hsProcessAlive) {
        list.push({
          key: 'hearthstone',
          label: '《炉石传说》客户端',
          running: false,
          detail: '《炉石传说》未启动',
        });
      }
      if (pilotInfo && !pilotInfo.environment?.ready) {
        list.push({
          key: 'hearthpilot',
          label: 'HearthPilot 推理引擎',
          running: false,
          detail: '推理引擎未就绪',
        });
      }
    }
    if (hostPlatform === 'darwin' && status.permissions) {
      if (!status.permissions.accessibility) {
        list.push({
          key: 'perm_ax',
          label: 'macOS 辅助功能权限',
          running: false,
          detail: '未授权辅助功能',
        });
      }
      if (!status.permissions.screen) {
        list.push({
          key: 'perm_screen',
          label: 'macOS 屏幕录制权限',
          running: false,
          detail: '未授权屏幕录制',
        });
      }
    }
    return list;
  }, [connected, status, hsProcessAlive, pilotInfo, hostPlatform]);
  const pilotIssue = unstartedServices.find((s) => s.key === 'hearthpilot');

  return (
    <div>
      {isWin && status && status.is_admin === false && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 14, borderRadius: 12 }}
          message="当前未以管理员身份运行"
          description="Windows 端鼠标自动点击、全局急停（Ctrl+Q）及启动炉石盒子均需要管理员权限。"
          action={
            <Button size="small" type="primary" onClick={() => void handleRelaunchAsAdmin()}>
              以管理员重启
            </Button>
          }
        />
      )}

      {status?.last_error && (
        <Alert
          type="error"
          showIcon
          closable
          style={{ marginBottom: 14, borderRadius: 12 }}
          message="最近一次运行提示"
          description={status.last_error}
        />
      )}

      {/* Hero Command Deck: Left Mode & Deck Studio | Right Dual-Mode Action Dock */}
      <div className="hs-bezel">
        <div className="hs-bezel-inner">
          <div className="hs-command-hero">
            {/* Left: Mode Selector + Box Controls OR Trained Deck Selector */}
            <div style={{ minWidth: 0 }}>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 10,
                  marginBottom: 12,
                  flexWrap: 'wrap',
                }}
              >
                <div className="hs-eyebrow" style={{ marginBottom: 0 }}>
                  <Brain size={14} weight="bold" style={{ color: 'var(--hs-accent)' }} />
                  <span>决策模式</span>
                </div>
                <Tooltip title={isMac ? 'macOS 仅支持 HearthPilot 模式' : undefined}>
                  <Select
                    aria-label="决策模式"
                    value={isMac || readOnly ? 'hearthpilot' : decisionMode}
                    disabled={isMac || readOnly || isRunning || advising || Boolean(busyAction)}
                    style={{ minWidth: 210, flex: '1 1 210px', maxWidth: 280 }}
                    options={[
                      { value: 'box_ocr', label: '盒子 OCR', disabled: isMac },
                      { value: 'box_dom', label: '盒子 DOM', disabled: isMac },
                      { value: 'hearthpilot', label: 'HearthPilot' },
                    ]}
                    onChange={(value) =>
                      void handleSelectDecisionMode(
                        value as 'box_ocr' | 'box_dom' | 'hearthpilot'
                      )
                    }
                  />
                </Tooltip>
              </div>

            {isWin && !boxSelected && (
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
                <span className="hs-eyebrow">只读提示 · 对局模式</span>
                <Select<MatchMode>
                  aria-label="对局模式"
                  value={status?.match_mode ?? undefined}
                  placeholder="请选择模式"
                  style={{ minWidth: 140 }}
                  disabled={!connected || !status || isRunning || advising || Boolean(busyAction)}
                  options={[
                    { value: 'standard', label: '标准' },
                    { value: 'wild', label: '狂野（只读）' },
                  ]}
                  onChange={(mode) => void changeMatchMode(mode)}
                />
              </div>
            )}

            {invalidMode ? (
              <Alert type="error" showIcon message="对局模式无效，请重新选择标准或狂野。" />
            ) : wild ? (
              <>
                <WildDeckLibrary disabled={!connected || advising || isRunning || Boolean(busyAction)} />
                <WildModelLibrary disabled={!connected || advising || isRunning || Boolean(busyAction)} />
              </>
            ) : boxSelected ? (
              <div
                style={{
                  padding: '14px 16px',
                  borderRadius: 12,
                  background: 'var(--hs-card-elevated)',
                  border: '1px solid var(--hs-shell-ring)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 12,
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    flexWrap: 'wrap',
                    gap: 8,
                  }}
                >
                  <Space size={6} wrap>
                    <Tag
                      bordered={false}
                      color={status?.box_status?.running ? 'success' : 'warning'}
                      style={{ margin: 0 }}
                    >
                      {status?.box_status?.running ? '炉石盒子已运行' : '炉石盒子未启动'}
                    </Tag>
                    {decisionMode === 'box_dom' && (
                      <Tag
                        bordered={false}
                        color={status?.box_status?.cdp_ready ? 'success' : 'processing'}
                        style={{ margin: 0 }}
                      >
                        {status?.box_status?.cdp_ready
                          ? `DOM 端口 ${status?.box_status?.port || 9222} 就绪`
                          : `DOM 端口 ${status?.box_status?.port || 9222} 未监听`}
                      </Tag>
                    )}
                  </Space>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {decisionMode === 'box_dom'
                      ? 'DOM 直读（自动 OCR 兜底）'
                      : '纯 OCR 面板识别'}
                  </Text>
                </div>

                <Space wrap size={8}>
                  <Button
                    type="primary"
                    icon={<Play size={14} weight="fill" />}
                    loading={busyAction === 'launch_box'}
                    disabled={isRunning || advising}
                    onClick={() => void handleLaunchBox()}
                  >
                    启动盒子
                  </Button>
                  <Button
                    disabled={isRunning || advising || Boolean(busyAction)}
                    onClick={() => void handleCalibrateBox()}
                  >
                    校准推荐区域
                  </Button>
                  <Button
                    icon={<Crosshair size={14} />}
                    loading={regionLoading}
                    disabled={Boolean(busyAction)}
                    onClick={() => void handleCheckRegions()}
                  >
                    校验区域
                  </Button>
                  <Button
                    loading={busyAction === 'align_window'}
                    disabled={isRunning || advising}
                    onClick={() => void handleAlignWindow()}
                  >
                    对齐 1920×1080
                  </Button>
                </Space>

                <Text type="secondary" style={{ fontSize: 12 }}>
                  {decisionMode === 'box_dom'
                    ? '点击「启动盒子」会自动以 9222 调试端口启动（或重启）网易炉石传说盒子；对局浮窗将自动停靠在炉石右上角避免遮挡左侧推荐面板。'
                    : '点击「启动盒子」拉起网易炉石传说盒子，窗口保持 16:9（推荐 1920×1080）并校准推荐区域后即可开始挂机。'}
                </Text>
              </div>
            ) : (
            <fieldset disabled={advising} style={{ border: 0, margin: 0, padding: 0, minWidth: 0 }}>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  marginBottom: 10,
                  gap: 8,
                }}
              >
                <div className="hs-eyebrow">
                  <Sword size={14} weight="bold" style={{ color: 'var(--hs-accent)' }} />
                  <span>训练套牌选择</span>
                </div>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  内置 {strategyOptions.length || 52} 套 HearthPilot 模型
                </Text>
              </div>

              <div className="hs-class-chips">
                <button
                  type="button"
                  disabled={advising}
                  className={`hs-class-chip ${classFilter === 'ALL' ? 'active' : ''}`}
                  onClick={() => handleSelectClassFilter('ALL')}
                >
                  全部 ({strategyOptions.length})
                </button>
                {HS_CLASSES.map((cls) => {
                  const count = strategyOptions.filter(
                    (o) => inferDeckClass(o.key).code === cls.code
                  ).length;
                  if (count === 0) return null;
                  return (
                    <button
                      key={cls.code}
                      type="button"
                      disabled={advising}
                      className={`hs-class-chip ${classFilter === cls.code ? 'active' : ''}`}
                      onClick={() => handleSelectClassFilter(cls.code)}
                    >
                      <span className="hs-class-dot" style={{ backgroundColor: cls.color }} />
                      <span>{cls.name}</span>
                      <span style={{ opacity: 0.65, fontSize: 11 }}>{count}</span>
                    </button>
                  );
                })}
              </div>

              {classFilter !== 'ALL' && filteredDecks.length > 0 && (
                <div className="hs-class-chips" style={{ marginBottom: 10 }}>
                  {filteredDecks.map((opt) => {
                    const clean = opt.label.replace(/^HearthPilot\s*·\s*/, '').trim();
                    const isSel = selectedDeck === opt.key;
                    return (
                      <button
                        key={opt.key}
                        type="button"
                        disabled={advising}
                        className={`hs-class-chip ${isSel ? 'active' : ''}`}
                        onClick={() => handleSelectDeck(opt.key)}
                      >
                        {clean}
                      </button>
                    );
                  })}
                </div>
              )}

              <Select
                disabled={advising}
                showSearch
                size="large"
                style={{ width: '100%' }}
                placeholder="搜索或选择你在游戏内正在使用的训练卡组（例如：打脸法、随从克苏恩萨、傻龙战）"
                value={selectedDeck || undefined}
                onChange={handleSelectDeck}
                optionFilterProp="label"
                filterOption={(input, option) =>
                  String(option?.searchText || '')
                    .toLowerCase()
                    .includes(input.toLowerCase())
                }
                options={filteredDecks.map((opt) => {
                  const cls = inferDeckClass(opt.key);
                  const clean = opt.label.replace(/^HearthPilot\s*·\s*/, '').trim();
                  return {
                    value: opt.key,
                    searchText: `${clean} ${cls.name} ${opt.key}`,
                    label: (
                      <Space size={8}>
                        <Tag
                          bordered={false}
                          style={{
                            margin: 0,
                            backgroundColor: `${cls.color}1c`,
                            color: cls.color,
                            fontWeight: 600,
                            fontSize: 12,
                          }}
                        >
                          {cls.name}
                        </Tag>
                        <span style={{ fontWeight: 600 }}>{clean}</span>
                      </Space>
                    ),
                  };
                })}
              />

              {currentDeckOption?.deck_code && (
                <div className="hs-deck-code-bar">
                  <Tag
                    bordered={false}
                    color="processing"
                    style={{ margin: 0, fontWeight: 600, fontSize: 11, borderRadius: 6, flexShrink: 0 }}
                  >
                    卡组代码
                  </Tag>
                  <Text
                    style={{
                      flex: 1,
                      minWidth: 0,
                      fontFamily: 'var(--hs-font-mono)',
                      fontSize: 11.5,
                      color: 'var(--hs-text-secondary)',
                      userSelect: 'all',
                    }}
                    ellipsis={{ tooltip: currentDeckOption.deck_code }}
                  >
                    {currentDeckOption.deck_code}
                  </Text>
                  <Button
                    size="small"
                    type={copiedDeckCode ? 'primary' : 'default'}
                    ghost={copiedDeckCode}
                    icon={
                      copiedDeckCode ? (
                        <CheckCircle size={13} weight="fill" />
                      ) : (
                        <Copy size={13} />
                      )
                    }
                    onClick={() => void handleCopyDeckCode()}
                    style={{ flexShrink: 0, borderRadius: 7, fontWeight: 600, fontSize: 11.5 }}
                  >
                    {copiedDeckCode ? '已复制' : '复制'}
                  </Button>
                </div>
              )}
            </fieldset>
            )}
            </div>

            {/* Right: Dual-Mode Action Dock (Auto Operation vs Read-Only AI Hint) */}
            <div className="hs-action-dock">
              <div>
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    marginBottom: 10,
                  }}
                >
                  <span className="hs-eyebrow">
                    {advising ? (
                      <>
                        <Eye size={14} weight="fill" style={{ color: 'var(--hs-emerald)' }} />
                        <span style={{ color: 'var(--hs-emerald)' }}>只读 AI 提示模式运行中</span>
                      </>
                    ) : isRunning ? (
                      <>
                        <Robot size={14} weight="fill" style={{ color: 'var(--hs-accent)' }} />
                        <span style={{ color: 'var(--hs-accent)' }}>全自动挂机运行中</span>
                      </>
                    ) : (
                      <span>{readOnly ? '只读 AI 提示' : '选择运行模式（操作 / 只读）'}</span>
                    )}
                  </span>
                  {status?.schedule_start && (
                    <Tag color="processing" bordered={false} style={{ margin: 0, borderRadius: 999, fontSize: 11 }}>
                      定时 {status.schedule_start.slice(11, 16)}
                    </Tag>
                  )}
                </div>

                {!isRunning ? (
                  <div className="hs-mode-btn-row">
                    {!readOnly && <button
                      type="button"
                      className="hs-mode-cta is-auto"
                      disabled={!startStrategy || advising || Boolean(busyAction) || !connected}
                      onClick={() => void executeStart()}
                    >
                      <span className="hs-mode-icon">
                        <Play size={18} weight="fill" />
                      </span>
                      <span>
                        <span className="hs-mode-title">
                          {busyAction === 'start' ? '启动中…' : '开始挂机'}
                        </span>
                        <span className="hs-mode-sub">自动操作 · 接管出牌</span>
                      </span>
                    </button>}

                    {!boxSelected && <button
                      type="button"
                      className={`hs-mode-cta is-hint ${advising ? 'is-active' : ''}`}
                      disabled={(!advising && (invalidMode || (!wild && !selectedDeck))) || Boolean(busyAction) || !connected}
                      onClick={() => void toggleAdvisor()}
                    >
                      <span className="hs-mode-icon">
                        {advising ? <Stop size={18} weight="fill" /> : <Sparkle size={18} weight="fill" />}
                      </span>
                      <span>
                        <span className="hs-mode-title">
                          {busyAction === 'advisor'
                            ? '切换中…'
                            : advising
                              ? '关闭 AI 提示'
                              : '开启 AI 提示'}
                        </span>
                        <span className="hs-mode-sub">
                          {advising ? (view?.phase || '等待读取对局') : '只读推荐 · 不操作鼠标'}
                        </span>
                      </span>
                    </button>}
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                    <Button
                      danger
                      type="primary"
                      size="large"
                      loading={busyAction === 'stop_now'}
                      icon={<Stop size={17} weight="fill" />}
                      onClick={() => handleStop('now')}
                      style={{ flex: 1, height: 48, fontWeight: 700, borderRadius: 11 }}
                    >
                      立即停止挂机
                    </Button>
                    <Button
                      size="large"
                      type={status?.stop_after_game ? 'primary' : 'default'}
                      ghost={status?.stop_after_game}
                      loading={busyAction === 'stop_after_game'}
                      icon={<Timer size={17} weight="duotone" />}
                      onClick={() => handleStop('after_game')}
                      style={{ height: 48, borderRadius: 11, fontWeight: 600 }}
                    >
                      {status?.stop_after_game ? '已设本局后停' : '本局后停止'}
                    </Button>
                  </div>
                )}
              </div>

              {readOnly && !advising ? (
                <Text type="secondary">请在游戏内自行选择天梯、排队、换牌和出牌。</Text>
              ) : advising ? (
                <div
                  style={{
                    padding: '9px 12px',
                    borderRadius: 10,
                    background: 'var(--hs-emerald-soft)',
                    border: '1px solid var(--hs-emerald-border)',
                    fontSize: 12,
                    color: 'var(--hs-text-secondary)',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                  }}
                >
                  <Eye size={15} weight="duotone" style={{ color: 'var(--hs-emerald)', flexShrink: 0 }} />
                  <span>
                    {!view ? '正在等待读取对局。已在对局中时，请检查炉石日志目录。'
                      : !view.window ? '已读到对局，请将炉石窗口切到前台以显示浮窗。'
                      : '已读到对局。浮窗跟随炉石窗口，换牌和出牌由你操作。'}
                  </span>
                </div>
              ) : (
                <div className="hs-utility-strip">
                  <Button
                    size="small"
                    loading={busyAction === 'enter'}
                    icon={<GameController size={14} weight="duotone" />}
                    onClick={handleEnterBattle}
                    style={{ borderRadius: 8 }}
                  >
                    进入传统对战
                  </Button>
                  <Popconfirm
                    title="确认重启炉石传说客户端？"
                    okText="重启炉石"
                    cancelText="取消"
                    onConfirm={handleRestartHS}
                  >
                    <Button
                      size="small"
                      loading={busyAction === 'restart_hs'}
                      icon={<ArrowsClockwise size={14} />}
                      style={{ borderRadius: 8 }}
                    >
                      重启炉石
                    </Button>
                  </Popconfirm>
                  <Popconfirm
                    title="确认立即认输当前对局？"
                    okText="立即认输"
                    okButtonProps={{ danger: true }}
                    cancelText="取消"
                    onConfirm={handleConcedeNow}
                  >
                    <Button
                      size="small"
                      loading={busyAction === 'concede'}
                      icon={<FlagBanner size={14} weight="duotone" />}
                      style={{ borderRadius: 8 }}
                    >
                      当局认输
                    </Button>
                  </Popconfirm>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Unified Compact Telemetry Strip */}
      <div className="hs-telemetry-strip">
        <div className="hs-telemetry-cell">
          <div
            className="hs-telemetry-badge"
            style={{
              background: advising
                ? 'var(--hs-emerald-soft)'
                : isRunning
                  ? 'var(--hs-accent-soft)'
                  : 'var(--hs-card-elevated)',
              color: advising
                ? 'var(--hs-emerald)'
                : isRunning
                  ? 'var(--hs-accent)'
                  : 'var(--hs-text-muted)',
              border: '1px solid var(--hs-shell-ring)',
            }}
          >
            {advising ? <Eye size={20} weight="duotone" /> : <Crosshair size={20} weight="duotone" />}
          </div>
          <div style={{ minWidth: 0, flex: 1 }}>
            <div className="hs-eyebrow">当前阶段与用时</div>
            <div className="hs-metric-value" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span>{stageDisplayLabel}</span>
              {isActiveMatch && (
                <Tag color={advising ? 'success' : 'processing'} bordered={false} style={{ margin: 0, fontSize: 11.5 }}>
                  T{view?.turn ?? '-'}
                </Tag>
              )}
            </div>
            <div style={{ marginTop: 3, fontSize: 12, color: 'var(--hs-text-secondary)' }}>
              用时 <Text code style={{ fontSize: 11.5 }}>{formatDuration(isActiveMatch ? (status?.game_elapsed_sec || 0) : 0)}</Text>
              {advising ? ' · 只读 AI 提示' : status?.human_like?.enabled ? ' · 真人化已启用' : ' · 极速直驱'}
            </div>
          </div>
        </div>

        <div className="hs-telemetry-cell">
          <div
            className="hs-telemetry-badge"
            style={{
              background: 'rgba(245, 158, 11, 0.1)',
              color: '#d97706',
              border: '1px solid rgba(245, 158, 11, 0.2)',
            }}
          >
            <Trophy size={20} weight="duotone" />
          </div>
          <div style={{ minWidth: 0, flex: 1 }}>
            <div className="hs-eyebrow">对局战绩与胜率</div>
            <div className="hs-metric-value">
              {status?.wins ?? 0} 胜 / {status?.games ?? 0} 场
              <span
                style={{
                  fontSize: 14,
                  fontWeight: 600,
                  marginLeft: 8,
                  color: (status?.win_rate || 0) >= 50 ? 'var(--hs-emerald)' : 'var(--hs-text-muted)',
                }}
              >
                {status?.games ? `${status.win_rate}%` : '--'}
              </span>
            </div>
            <div style={{ marginTop: 3, fontSize: 12, color: 'var(--hs-text-secondary)' }}>
              策略自动认输：{status?.concede_count ?? 0} 场
            </div>
          </div>
        </div>

        <div className="hs-telemetry-cell">
          <div
            className="hs-telemetry-badge"
            style={{
              background: 'var(--hs-accent-soft)',
              color: 'var(--hs-accent)',
              border: '1px solid var(--hs-shell-ring)',
            }}
          >
            <Brain size={20} weight="duotone" />
          </div>
          <div style={{ minWidth: 0, flex: 1 }}>
            <div className="hs-eyebrow">AI 实时局面胜率</div>
            <div className="hs-metric-value" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span>{liveWinProb != null ? `${liveWinProb.toFixed(1)}%` : '--'}</span>
              {isActiveMatch && plan.lethal && (
                <Tag color="error" bordered={false} style={{ margin: 0, fontWeight: 700, fontSize: 11.5 }}>
                  <Flame size={12} weight="fill" style={{ marginRight: 3 }} />
                  发现斩杀线
                </Tag>
              )}
            </div>
            <div style={{ marginTop: 3, fontSize: 12, color: 'var(--hs-text-secondary)' }}>
              {status?.concede?.enabled
                ? `低胜率投降 < ${status.concede.threshold}%（连低 ${status.concede_detect?.streak ?? 0}/${status.concede.rounds}）`
                : 'AI 低胜率自动投降未开启'}
            </div>
          </div>
        </div>
      </div>

      {/* Inline Real-Time Alert Strip (ONLY visible when any service/permission is NOT started) */}
      {unstartedServices.length > 0 && (
        <div className="hs-service-alert">
          <Space size={8} wrap>
            <Warning size={16} weight="fill" style={{ color: '#f59e0b' }} />
            <Text strong style={{ fontSize: 12.5 }}>
              实时检测 · {unstartedServices.length} 项未就绪
            </Text>
            {unstartedServices.map((svc) => (
              <Tag
                key={svc.key}
                bordered={false}
                color="warning"
                style={{ margin: 0, borderRadius: 7, fontWeight: 600, fontSize: 12 }}
              >
                {svc.label}
              </Tag>
            ))}
          </Space>
          {pilotIssue && (
            <Text style={{ flex: '1 1 260px', fontSize: 12.5, overflowWrap: 'anywhere' }}>
              {pilotIssue.detail}。HearthPilot 会在开启 AI 提示后自动加载。
            </Text>
          )}
          {(pilotIssue || unstartedServices.some((s) => s.key.startsWith('perm_'))) && onOpenInitPage && (
            <Button size="small" type="primary" ghost onClick={onOpenInitPage} style={{ borderRadius: 8 }}>
              {pilotIssue ? '环境配置' : '前往授权向导 →'}
            </Button>
          )}
        </div>
      )}

      {/* Split Workspace: Left AI Strategy Route | Right Live Execution Terminal */}
      <div className="hs-cockpit-split">
        {/* Left: AI Strategy Route Visualizer */}
        <div className="hs-bezel">
          <div className="hs-bezel-inner" style={{ display: 'flex', flexDirection: 'column' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <div className="hs-eyebrow">
                <Sparkle
                  size={15}
                  weight="fill"
                  style={{ color: advising ? 'var(--hs-emerald)' : 'var(--hs-accent)' }}
                />
                <span>{boxSelected ? '炉石盒子推荐' : 'HearthPilot 实时策略决策链'}</span>
              </div>
              <Space size={6}>
                {advising && (
                  <Tag bordered={false} color="success" style={{ margin: 0, fontSize: 11, borderRadius: 6 }}>
                    只读浮窗
                  </Tag>
                )}
                {isActiveMatch && plan.timestamp && (
                  <Text type="secondary" style={{ fontSize: 11.5, fontFamily: 'var(--hs-font-mono)' }}>
                    {plan.timestamp}
                  </Text>
                )}
              </Space>
            </div>

            {isActiveMatch && liveWinProb != null && (
              <div style={{ marginTop: 14 }}>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    fontSize: 12,
                    marginBottom: 5,
                  }}
                >
                  <Text type="secondary">模型评估胜率 {plan.turn ? `· 第 ${plan.turn} 回合` : ''}</Text>
                  <Text strong style={{ fontVariantNumeric: 'tabular-nums' }}>
                    {liveWinProb.toFixed(1)}%
                  </Text>
                </div>
                <Progress
                  percent={Number(liveWinProb.toFixed(1))}
                  showInfo={false}
                  strokeColor={
                    plan.lethal
                      ? '#ef4444'
                      : advising
                        ? '#10b981'
                        : liveWinProb >= 50
                          ? '#2563eb'
                          : '#f59e0b'
                  }
                  size="small"
                />
              </div>
            )}

            {isActiveMatch && plan.mulliganSummary && (
              <div
                style={{
                  marginTop: 12,
                  padding: '9px 12px',
                  borderRadius: 10,
                  background: 'var(--hs-card-elevated)',
                  border: '1px solid var(--hs-shell-ring)',
                  fontSize: 12.5,
                }}
              >
                <Text type="secondary">起手换牌建议：</Text>
                <Text strong>{plan.mulliganSummary}</Text>
                {plan.openingSamples != null && (
                  <div><Text type="secondary">前三回合推演 · 最多 {plan.openingSamples} 组</Text></div>
                )}
              </div>
            )}

            <div style={{ flex: 1 }}>
              {isActiveMatch && plan.steps.length > 0 ? (
                <div className="hs-route-chain">
                  {plan.steps.map((step, idx) => {
                    const isCurrent = idx === 0;
                    return (
                      <div
                        key={`${idx}-${step}`}
                        className={`hs-route-step ${isCurrent ? 'current' : ''} ${advising ? 'is-hint-mode' : ''}`}
                      >
                        <span className="hs-step-index">{idx + 1}</span>
                        <span style={{ flex: 1 }}>{step}</span>
                        {isCurrent && (
                          <Tag
                            color={advising ? 'success' : 'processing'}
                            bordered={false}
                            style={{ margin: 0, fontSize: 11, borderRadius: 6 }}
                          >
                            {advising ? '当前推荐' : '当前执行'}
                          </Tag>
                        )}
                      </div>
                    );
                  })}
                  {plan.conditional && <Text type="secondary">{plan.conditional}</Text>}
                </div>
              ) : (
                <div className="hs-strategy-empty">
                  <div
                    className="hs-strategy-empty-icon"
                    style={
                      advising
                        ? {
                            background: 'var(--hs-emerald-soft)',
                            color: 'var(--hs-emerald)',
                          }
                        : undefined
                    }
                  >
                    {advising ? <Eye size={24} weight="duotone" /> : <Sparkle size={24} weight="duotone" />}
                  </div>
                  <Text strong style={{ fontSize: 14.5 }}>
                    {advising ? '已开启只读 AI 提示，等待进入对局' : '等待进入我方出牌回合'}
                  </Text>
                  <Text type="secondary" style={{ fontSize: 12.5, marginTop: 4, maxWidth: 340 }}>
                    {advising
                      ? '开局后将在炉石窗口左上角显示透明推荐浮窗，并同步在此处展示完整步骤链。'
                      : readOnly ? '只读提示不会操作鼠标或切换游戏天梯。'
                      : '选好上方训练卡组后，可按需选择全自动操作或只读提示浮窗：'}
                  </Text>
                  {!advising && !readOnly && (
                    <div className="hs-strategy-empty-modes">
                      <div className="hs-strategy-empty-card">
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 12.5 }}>
                          <Play size={13} weight="fill" style={{ color: 'var(--hs-accent)' }} />
                          <span>开始挂机（操作）</span>
                        </div>
                        <div style={{ fontSize: 11.5, color: 'var(--hs-text-muted)', marginTop: 4 }}>
                          自动匹配、出牌、攻击与结算，浮窗同步展示操作日志。
                        </div>
                      </div>
                      <div className="hs-strategy-empty-card">
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 12.5 }}>
                          <Sparkle size={13} weight="fill" style={{ color: 'var(--hs-emerald)' }} />
                          <span>开启 AI 提示（只读）</span>
                        </div>
                        <div style={{ fontSize: 11.5, color: 'var(--hs-text-muted)', marginTop: 4 }}>
                          完全不接管鼠标，仅在炉石左上角浮窗实时给出打法建议。
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Right: Live Execution Terminal */}
        <div className="hs-bezel">
          <div className="hs-bezel-inner">
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 8,
                marginBottom: 12,
              }}
            >
              <div className="hs-eyebrow">
                <TerminalWindow size={15} weight="bold" />
                <span>实时执行日志流 ({filteredLogs.length})</span>
              </div>

              <Space size={6} wrap>
                <Segmented
                  size="small"
                  value={logCategory}
                  onChange={(v) => setLogCategory(v as typeof logCategory)}
                  options={[
                    { label: '全部', value: 'ALL' },
                    { label: '策略', value: 'STRATEGY' },
                    { label: '执行', value: 'EXEC' },
                    { label: '告警', value: 'WARN' },
                  ]}
                />
                <Input
                  size="small"
                  allowClear
                  prefix={<MagnifyingGlass size={13} />}
                  placeholder="搜索…"
                  value={logSearch}
                  onChange={(e) => setLogSearch(e.target.value)}
                  style={{ width: 120, borderRadius: 7 }}
                />
                <Tooltip title="自动滚动到底部">
                  <Switch
                    size="small"
                    checked={autoScroll}
                    onChange={setAutoScroll}
                    checkedChildren="跟随"
                    unCheckedChildren="暂停"
                  />
                </Tooltip>
                <Tooltip title="复制最近日志">
                  <Button size="small" icon={<Copy size={13} />} onClick={handleCopyLogs} />
                </Tooltip>
                <Button size="small" type="text" onClick={onClearLocalLogs}>
                  清屏
                </Button>
              </Space>
            </div>

            <div className="hs-terminal" ref={terminalRef}>
              {filteredLogs.length === 0 ? (
                <div
                  style={{
                    height: '100%',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'var(--hs-text-muted)',
                  }}
                >
                  暂无匹配的日志记录
                </div>
              ) : (
                filteredLogs.slice(-450).map((entry, idx) => {
                  const text = entry.clean || entry.msg || entry.text || '';
                  const ts = entry.t || entry.time || entry.ts || '--:--:--';
                  const lvl = (entry.eff_level || entry.level || 'INFO').toUpperCase();
                  const isStrategy = text.includes('[策略推荐]') || text.includes('[策略换牌]');
                  const isExec =
                    !isStrategy &&
                    (text.includes('[执行]') ||
                      text.includes('[操作确认]') ||
                      text.includes('[操作失败]') ||
                      text.includes('执行结果：') ||
                      text.includes('执行成功') ||
                      text.includes('推荐动作：'));
                  const rowCls = isStrategy
                    ? 'is-strategy'
                    : lvl === 'ERROR'
                      ? 'is-error'
                      : lvl === 'WARN'
                        ? 'is-warn'
                        : isExec
                          ? 'is-exec'
                          : '';

                  return (
                    <div key={entry.seq ?? `${idx}-${ts}`} className={`hs-log-row ${rowCls}`}>
                      <span style={{ color: 'var(--hs-text-muted)', flexShrink: 0 }}>{ts}</span>
                      <span
                        style={{
                          flexShrink: 0,
                          minWidth: 38,
                          fontWeight: 600,
                          color:
                            lvl === 'ERROR'
                              ? '#ef4444'
                              : lvl === 'WARN'
                                ? '#f59e0b'
                                : isStrategy
                                  ? 'var(--hs-accent)'
                                  : 'var(--hs-text-secondary)',
                        }}
                      >
                        {isStrategy ? 'AI' : lvl === 'INFO' ? 'EXEC' : lvl}
                      </span>
                      <span style={{ flex: 1 }}>{text}</span>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Subtle Footer Hint */}
      <div
        style={{
          marginTop: 12,
          display: 'flex',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: 8,
          fontSize: 11.5,
          color: 'var(--hs-text-muted)',
          paddingInline: 4,
        }}
      >
        <Space size={6}>
          <CheckCircle size={13.5} weight="fill" style={{ color: 'var(--hs-emerald)' }} />
          <span>
            {detectHostPlatform() === 'win32'
              ? '操作层 (Win32) 与策略层 (HearthPilot .NET + PyTorch) 解耦运行'
              : '操作层 (macOS Quartz) 与策略层 (HearthPilot .NET + PyTorch MPS) 解耦运行'}
          </span>
        </Space>
        <Space size={6}>
          <ShieldWarning size={13.5} />
          <span>随时按 {stopHotkeySpaced} 全局急停接管鼠标</span>
        </Space>
      </div>
      <Modal
        open={regionModalOpen}
        onCancel={() => setRegionModalOpen(false)}
        title="盒子 OCR 框选区域校验检测"
        width={920}
        footer={[
          <Button key="align" loading={busyAction === 'align_window'} onClick={() => void handleAlignWindow()}>
            对齐 1920×1080
          </Button>,
          <Button key="calib" disabled={isRunning || advising} onClick={() => void handleCalibrateBox()}>
            打开校准窗口
          </Button>,
          <Button key="refresh" type="primary" loading={regionLoading} onClick={() => void handleCheckRegions()}>
            重新截图校验
          </Button>,
        ]}
      >
        {regionLoading && !regionPreview ? (
          <div style={{ padding: 24, textAlign: 'center' }}>
            <Text type="secondary">正在截取当前炉石与盒子画面并执行框选区域校验……</Text>
          </div>
        ) : regionPreview?.error ? (
          <Alert type="error" showIcon message="区域校验失败" description={regionPreview.error} />
        ) : regionPreview ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <Alert
              type={regionPreview.ok ? 'success' : 'warning'}
              showIcon
              message={
                regionPreview.ok
                  ? '区域几何校验通过（请结合下方标注图确认绿框准确框住盒子推荐面板）'
                  : '区域校验发现待修复项（请对齐 1920×1080 或打开校准窗口拖框后按 S 保存）'
              }
            />
            {regionPreview.checks && regionPreview.checks.length > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {regionPreview.checks.map((item) => (
                  <div
                    key={item.key}
                    style={{
                      display: 'flex',
                      alignItems: 'flex-start',
                      justifyContent: 'space-between',
                      gap: 10,
                      padding: '6px 10px',
                      borderRadius: 8,
                      background: 'var(--hs-card-elevated)',
                      border: '1px solid var(--hs-shell-ring)',
                    }}
                  >
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                      <Text strong style={{ fontSize: 12.5 }}>{item.label}</Text>
                      <Text style={{ fontSize: 12 }}>{item.detail}</Text>
                      {item.hint && item.status !== 'ok' && (
                        <Text type="secondary" style={{ fontSize: 11.5 }}>{item.hint}</Text>
                      )}
                    </div>
                    <Tag
                      bordered={false}
                      color={item.status === 'ok' ? 'success' : item.status === 'fail' ? 'error' : 'warning'}
                      style={{ margin: 0, flexShrink: 0 }}
                    >
                      {item.status === 'ok' ? '通过' : item.status === 'fail' ? '异常' : '提示'}
                    </Tag>
                  </div>
                ))}
              </div>
            )}
            {regionPreview.image && (
              <div
                style={{
                  borderRadius: 10,
                  overflow: 'hidden',
                  border: '1px solid var(--hs-shell-ring)',
                  background: '#0b0e14',
                }}
              >
                <img
                  src={regionPreview.image}
                  alt="盒子 OCR 区域校验标注图"
                  style={{ width: '100%', display: 'block' }}
                />
              </div>
            )}
          </div>
        ) : null}
      </Modal>
    </div>
  );
};
