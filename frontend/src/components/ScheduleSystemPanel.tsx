import React, { useEffect, useRef, useState } from 'react';
import {
  Alert,
  App as AntdApp,
  Button,
  Col,
  DatePicker,
  Divider,
  Input,
  InputNumber,
  Row,
  Select,
  Space,
  Typography,
} from 'antd';
import dayjs, { type Dayjs } from 'dayjs';
import {
  CalendarCheck,
  Cpu,
  FloppyDisk,
  FolderOpen,
  Trash,
} from '@phosphor-icons/react';
import { api, detectHostPlatform } from '../api';
import {
  inferDeckClass,
  type HearthPilotEndpointInfo,
  type StatusSnapshot,
} from '../types';

const { Text, Title } = Typography;

interface ScheduleSystemPanelProps {
  status: StatusSnapshot | null;
  pilotInfo: HearthPilotEndpointInfo | null;
  onRefreshStatus: () => Promise<void>;
  onRefreshPilot: () => Promise<void>;
  onOpenInitPage: () => void;
}

export const ScheduleSystemPanel: React.FC<ScheduleSystemPanelProps> = ({
  status,
  pilotInfo,
  onRefreshStatus,
  onRefreshPilot,
  onOpenInitPage,
}) => {
  const { message } = AntdApp.useApp();
  const isWin = detectHostPlatform() === 'win32';

  // 1. Scheduled Task
  const [schedStart, setSchedStart] = useState<Dayjs | null>(() => dayjs().add(15, 'minute'));
  const [schedEnd, setSchedEnd] = useState<Dayjs | null>(() => dayjs().add(3, 'hour'));
  const [schedDeck, setSchedDeck] = useState<string>('');
  const [savingSched, setSavingSched] = useState(false);

  // 2. Account & Hearthstone Log Dir Config
  const [playerName, setPlayerName] = useState('');
  const [logRoot, setLogRoot] = useState('');
  const [savingCfg, setSavingCfg] = useState(false);
  const [checkingLog, setCheckingLog] = useState(false);

  // 3. HearthPilot Engine Config
  const [hpDevice, setHpDevice] = useState<string>('auto');
  const [hpCheckpoint, setHpCheckpoint] = useState<string>('');
  const [hpEvTop, setHpEvTop] = useState<number>(4);
  const [savingHp, setSavingHp] = useState(false);

  const cfgInitRef = useRef(false);
  useEffect(() => {
    if (!status) return;
    if (!schedDeck && status.strategy?.key) {
      setSchedDeck(status.strategy.key);
    }
    const serverName = status.config?.name || '';
    const serverLogRoot = status.config?.log_root || '';
    if (!cfgInitRef.current) {
      cfgInitRef.current = true;
      setPlayerName(serverName);
      setLogRoot(serverLogRoot);
    } else {
      setPlayerName((prev) => (prev ? prev : serverName));
      setLogRoot((prev) => (prev ? prev : serverLogRoot));
    }
  }, [status, schedDeck]);

  const hpInitRef = useRef(false);
  useEffect(() => {
    if (!pilotInfo || hpInitRef.current) return;
    hpInitRef.current = true;
    setHpDevice(pilotInfo.config?.device || 'auto');
    setHpCheckpoint(pilotInfo.config?.checkpoint || '');
    setHpEvTop(pilotInfo.config?.ev_rerank_top ?? 4);
  }, [pilotInfo]);

  const strategyOptions = status?.strategy_options || [];

  const applySchedulePreset = (mode: 'in30m' | 'tonight' | '2hours') => {
    const now = dayjs();
    if (mode === 'in30m') {
      setSchedStart(now.add(30, 'minute').second(0));
      setSchedEnd(now.add(3, 'hour').add(30, 'minute').second(0));
    } else if (mode === '2hours') {
      setSchedStart(now.add(2, 'minute').second(0));
      setSchedEnd(now.add(2, 'hour').add(2, 'minute').second(0));
    } else {
      const midnight =
        now.hour() < 5
          ? now.add(5, 'minute').second(0)
          : now.add(1, 'day').hour(0).minute(5).second(0);
      const morning = midnight.hour(6).minute(30).second(0);
      setSchedStart(midnight);
      setSchedEnd(morning);
    }
  };

  const handleSaveSchedule = async () => {
    if (!schedStart) {
      message.warning('请选择计划开始时间');
      return;
    }
    if (!schedDeck) {
      message.warning('请选择定时任务的推荐来源或训练套牌');
      return;
    }
    setSavingSched(true);
    try {
      const startIso = schedStart.format('YYYY-MM-DDTHH:mm:ss');
      const endIso = schedEnd ? schedEnd.format('YYYY-MM-DDTHH:mm:ss') : null;
      const res = await api.setSchedule(startIso, endIso, schedDeck);
      if (!res.ok) {
        message.error(res.error || '设置定时任务失败');
      } else {
        message.success(res.message || '定时挂机计划已启用');
        await onRefreshStatus();
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '定时请求异常');
    } finally {
      setSavingSched(false);
    }
  };

  const handleCancelSchedule = async () => {
    setSavingSched(true);
    try {
      const res = await api.cancelSchedule();
      if (!res.ok) {
        message.error(res.error || '取消定时任务失败');
      } else {
        message.info(res.message || '已取消当前定时任务');
        await onRefreshStatus();
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '取消失败');
    } finally {
      setSavingSched(false);
    }
  };

  const handleCheckLogDir = async () => {
    setCheckingLog(true);
    try {
      const res = await api.checkLog(logRoot);
      const passed =
        res.ok !== undefined
          ? Boolean(res.ok)
          : Boolean(res.exists && (res.power_log_found || res.power_log || res.session));
      if (!passed) {
        message.warning(res.error || res.message || '日志目录校验未通过');
      } else {
        message.success(res.message || '炉石日志目录有效，Power.log 可正常读取');
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '校验异常');
    } finally {
      setCheckingLog(false);
    }
  };

  const handleSaveConfig = async () => {
    setSavingCfg(true);
    try {
      const res = await api.saveConfig(playerName, logRoot);
      if (!res.ok) {
        message.error(res.error || '保存账号与日志配置失败');
      } else {
        message.success(res.message || '基础配置已保存');
        await onRefreshStatus();
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '保存异常');
    } finally {
      setSavingCfg(false);
    }
  };

  const handleSaveHearthPilot = async () => {
    setSavingHp(true);
    try {
      const res = await api.saveHearthPilot({
        device: hpDevice,
        checkpoint: hpCheckpoint,
        ev_rerank_top: hpEvTop,
        reload: true,
      });
      if (!res.ok) {
        message.error(res.error || '更新推理引擎配置失败');
      } else {
        message.success('HearthPilot 推理配置已保存并热重载');
        await onRefreshPilot();
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '更新失败');
    } finally {
      setSavingHp(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <Row gutter={[18, 18]}>
        {/* Left: Scheduled Automation + caffeinate Guard */}
        <Col xs={24} lg={12}>
          <div className="hs-bezel" style={{ height: '100%' }}>
            <div className="hs-bezel-inner">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <div className="hs-eyebrow">
                    <CalendarCheck size={14} weight="bold" />
                    <span>
                      {isWin
                        ? '无人值守定时挂机（支持预约窗口自动启停）'
                        : '无人值守定时挂机（自动挂载 macOS caffeinate 防休眠）'}
                    </span>
                  </div>
                  <Title level={5} style={{ margin: '4px 0 0' }}>
                    预约自动开挂与本局打完优雅停机窗口
                  </Title>
                </div>
                <Space size={6}>
                  <Button size="small" onClick={() => applySchedulePreset('2hours')}>
                    2分钟后挂2小时
                  </Button>
                  <Button size="small" onClick={() => applySchedulePreset('in30m')}>
                    +30分钟
                  </Button>
                  <Button size="small" onClick={() => applySchedulePreset('tonight')}>
                    今晚通宵
                  </Button>
                </Space>
              </div>

              {status?.schedule_start && (
                <Alert
                  type="info"
                  showIcon
                  style={{ marginTop: 14, borderRadius: 10 }}
                  message={
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span>
                        已激活计划：<strong>{status.schedule_start.replace('T', ' ')}</strong>
                        {status.schedule_end
                          ? ` 至 ${status.schedule_end.replace('T', ' ')}（到点打完当局停）`
                          : '（不设结束时间）'}
                      </span>
                      <Button
                        size="small"
                        danger
                        icon={<Trash size={13} />}
                        loading={savingSched}
                        onClick={handleCancelSchedule}
                      >
                        取消计划
                      </Button>
                    </div>
                  }
                />
              )}

              <Row gutter={[12, 12]} style={{ marginTop: 16 }}>
                <Col xs={24} sm={12}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    计划启动时间
                  </Text>
                  <DatePicker
                    showTime
                    style={{ width: '100%', marginTop: 4 }}
                    value={schedStart}
                    onChange={setSchedStart}
                    format="YYYY-MM-DD HH:mm:ss"
                  />
                </Col>
                <Col xs={24} sm={12}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    计划停止时间（留空则一直挂机）
                  </Text>
                  <DatePicker
                    showTime
                    allowClear
                    style={{ width: '100%', marginTop: 4 }}
                    value={schedEnd}
                    onChange={setSchedEnd}
                    format="YYYY-MM-DD HH:mm:ss"
                  />
                </Col>
                <Col span={24}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    定时推荐来源或训练套牌
                  </Text>
                  <Select
                    showSearch
                    style={{ width: '100%', marginTop: 4 }}
                    value={schedDeck || undefined}
                    onChange={setSchedDeck}
                    placeholder="选择盒子或 HearthPilot 训练套牌"
                    options={strategyOptions.map((opt) => {
                      if (opt.key === 'hsbox') {
                      const boxLabel =
                        status?.box_dom?.enabled === false ? '盒子 OCR' : '盒子 DOM';
                      return { value: opt.key, label: `炉石盒子（当前：${boxLabel}）` };
                    }
                      const cls = inferDeckClass(opt.key);
                      const clean = opt.label.replace(/^HearthPilot\s*·\s*/, '').trim();
                      return {
                        value: opt.key,
                        label: `[${cls.name}] ${clean}`,
                      };
                    })}
                  />
                </Col>
              </Row>

              <div style={{ marginTop: 18, display: 'flex', justifyContent: 'flex-end' }}>
                <Button
                  type="primary"
                  loading={savingSched}
                  icon={<CalendarCheck size={16} />}
                  onClick={handleSaveSchedule}
                >
                  保存并启用定时计划
                </Button>
              </div>
            </div>
          </div>
        </Col>

        {/* Right: Battle.net Player Name, Log Root & HearthPilot Engine */}
        <Col xs={24} lg={12}>
          <div className="hs-bezel" style={{ height: '100%' }}>
            <div className="hs-bezel-inner">
              <div className="hs-eyebrow">
                <Cpu size={14} weight="bold" />
                <span>策略层与账号日志路径（解耦热插拔升级架构）</span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, margin: '4px 0 12px' }}>
                <Title level={5} style={{ margin: 0 }}>战网识别信息与 HearthPilot 引擎</Title>
                <Button size="small" onClick={onOpenInitPage}>环境配置</Button>
              </div>

              <Row gutter={[12, 10]}>
                <Col xs={24} sm={9}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    战网昵称（含 #编号，可自动识别）
                  </Text>
                  <Input
                    style={{ marginTop: 4 }}
                    placeholder="例如：Player#51234"
                    value={playerName}
                    onChange={(e) => setPlayerName(e.target.value)}
                  />
                </Col>
                <Col xs={24} sm={15}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {isWin ? '炉石传说 Logs 目录' : 'macOS 炉石传说 Logs 目录'}
                  </Text>
                  <Space.Compact style={{ width: '100%', marginTop: 4 }}>
                    <Input
                      placeholder={
                        isWin
                          ? 'C:\\Program Files (x86)\\Hearthstone\\Logs'
                          : '/Applications/Hearthstone/Logs'
                      }
                      value={logRoot}
                      onChange={(e) => setLogRoot(e.target.value)}
                    />
                    <Button
                      loading={checkingLog}
                      icon={<FolderOpen size={14} />}
                      onClick={handleCheckLogDir}
                    >
                      校验
                    </Button>
                  </Space.Compact>
                </Col>
              </Row>

              <div style={{ marginTop: 10, display: 'flex', justifyContent: 'flex-end' }}>
                <Button
                  size="small"
                  type="primary"
                  ghost
                  loading={savingCfg}
                  icon={<FloppyDisk size={14} />}
                  onClick={handleSaveConfig}
                >
                  保存日志路径配置
                </Button>
              </div>

              <Divider style={{ margin: '14px 0' }} />

              <Row gutter={[12, 12]}>
                <Col xs={24} sm={11}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    策略模型权重 (hearthpilot/checkpoints)
                  </Text>
                  <Select
                    style={{ width: '100%', marginTop: 4 }}
                    value={hpCheckpoint}
                    onChange={setHpCheckpoint}
                    options={[
                      { value: '', label: '自动选用最新权重（推荐）' },
                      ...(pilotInfo?.environment?.checkpoints || []).map((cp) => ({
                        value: cp,
                        label: cp,
                      })),
                    ]}
                  />
                </Col>
                <Col xs={12} sm={7}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    推理加速设备
                  </Text>
                  <Select
                    style={{ width: '100%', marginTop: 4 }}
                    value={hpDevice}
                    onChange={setHpDevice}
                    options={
                      isWin
                        ? [
                            { value: 'auto', label: '自动 (CUDA / CPU)' },
                            { value: 'cuda', label: '强制 NVIDIA CUDA' },
                            { value: 'cpu', label: '仅 CPU' },
                          ]
                        : [
                            { value: 'auto', label: '自动 (Apple MPS)' },
                            { value: 'mps', label: '强制 Metal MPS' },
                            { value: 'cpu', label: '仅 CPU' },
                          ]
                    }
                  />
                </Col>
                <Col xs={12} sm={6}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    EV 重排候选数
                  </Text>
                  <InputNumber
                    style={{ width: '100%', marginTop: 4 }}
                    min={1}
                    max={12}
                    value={hpEvTop}
                    onChange={(v) => setHpEvTop(Number(v ?? 4))}
                  />
                </Col>
              </Row>

              <div
                style={{
                  marginTop: 12,
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <Text type="secondary" style={{ fontSize: 12, overflowWrap: 'anywhere' }}>
                  {status?.live_services?.find(s => s.key === 'hearthpilot')?.detail ||
                    pilotInfo?.environment?.summary || '正在检查 HearthPilot 环境…'}
                </Text>
                <Button
                  size="small"
                  type="primary"
                  ghost
                  loading={savingHp}
                  onClick={handleSaveHearthPilot}
                >
                  应用并热重载权重
                </Button>
              </div>
            </div>
          </div>
        </Col>
      </Row>
    </div>
  );
};
