import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  App as AntdApp,
  Button,
  ConfigProvider,
  Segmented,
  Space,
  Tag,
  Tooltip,
  theme as antdTheme,
} from 'antd';
import zhCN from 'antd/locale/zh_CN';
import dayjs from 'dayjs';
import 'dayjs/locale/zh-cn';
import {
  CalendarCheck,
  Compass,
  Desktop,
  HandPointing,
  Moon,
  Prohibit,
  ShieldWarning,
  Sun,
} from '@phosphor-icons/react';
import { api, detectHostPlatform, forceStopAutomation } from './api';
import { matchView } from './matchView';
import type {
  HearthPilotEndpointInfo,
  LogEntry,
  StatusSnapshot,
  ThemeMode,
} from './types';
import { RunCockpit } from './components/RunCockpit';
import { SurrenderPanel } from './components/SurrenderPanel';
import { HumanizationPanel } from './components/HumanizationPanel';
import { ScheduleSystemPanel } from './components/ScheduleSystemPanel';
import { InitializationPage } from './components/InitializationPage';

dayjs.locale('zh-cn');

type NavTab = 'cockpit' | 'surrender' | 'human' | 'system';

const THEME_STORAGE_KEY = 'hs_mac_pilot_theme_mode';

function InnerShell({
  themeMode,
  setThemeMode,
  resolvedDark,
  onSyncServerTheme,
}: {
  themeMode: ThemeMode;
  setThemeMode: (m: ThemeMode) => void;
  resolvedDark: boolean;
  onSyncServerTheme: (m: ThemeMode | null | undefined) => void;
}) {
  const { message } = AntdApp.useApp();
  const [activeTab, setActiveTab] = useState<NavTab>('cockpit');
  const [status, setStatus] = useState<StatusSnapshot | null>(null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [pilotInfo, setPilotInfo] = useState<HearthPilotEndpointInfo | null>(null);
  const [connected, setConnected] = useState<boolean>(true);
  const [showInitPage, setShowInitPage] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    return window.location.hash.includes('setup=1') || window.location.hash.includes('init=1');
  });
  const seqRef = useRef<number>(0);
  const fetchingLogs = useRef(false);
  const statusRequest = useRef(0);
  const serverThemeSyncedRef = useRef<boolean>(false);

  const isElectron = useMemo(() => {
    if (typeof window === 'undefined') return false;
    return Boolean(window.hsDesktop?.isElectron || navigator.userAgent.includes('Electron'));
  }, []);

  const hostPlatform = useMemo(() => detectHostPlatform(), []);
  const stopShortcutLabel = useMemo(
    () => status?.hotkey_label || 'Ctrl+Q',
    [status?.hotkey_label]
  );
  const themeShortcutLabel = 'Ctrl+Shift+L';
  const topbarPlatformClass = !isElectron
    ? ''
    : hostPlatform === 'win32'
      ? 'is-electron-win'
      : 'is-electron-mac';

  const fetchStatus = useCallback(async () => {
    const request = ++statusRequest.current;
    try {
      const snap = await api.getStatus();
      if (request !== statusRequest.current) return;
      setStatus(snap);
      setConnected(true);
      if (!serverThemeSyncedRef.current) {
        serverThemeSyncedRef.current = true;
        onSyncServerTheme(snap.theme_mode);
      }
    } catch {
      if (request === statusRequest.current) setConnected(false);
    }
  }, [onSyncServerTheme]);

  const fetchLogs = useCallback(async () => {
    if (fetchingLogs.current) return;
    fetchingLogs.current = true;
    try {
      const resp = await api.getLogs(seqRef.current);
      const nextSeq = resp.seq ?? resp.next_seq;
      if (typeof nextSeq === 'number') {
        if (nextSeq < seqRef.current) {
          seqRef.current = 0;
          setLogs([]);
          return;
        }
        seqRef.current = nextSeq;
      }
      if (resp.lines && resp.lines.length > 0) {
        setLogs((prev) => {
          const merged = [...prev, ...resp.lines!];
          return merged.length > 700 ? merged.slice(-700) : merged;
        });
      }
    } catch {
      // transient disconnect handled by fetchStatus
    } finally {
      fetchingLogs.current = false;
    }
  }, []);

  const fetchPilot = useCallback(async () => {
    try {
      const info = await api.getHearthPilot();
      setPilotInfo(info);
    } catch {
      // optional on startup
    }
  }, []);

  useEffect(() => {
    void fetchStatus();
    void fetchLogs();
    void fetchPilot();

    const timer = window.setInterval(() => {
      void fetchStatus();
      void fetchLogs();
    }, 1000);

    return () => window.clearInterval(timer);
  }, [fetchStatus, fetchLogs, fetchPilot]);

  const handleEmergencyCancel = useCallback(async () => {
    try {
      const res = await forceStopAutomation({
        includeCancel: true,
        onEscalate: () => {
          message.warning('检测到引擎卡死，正在强制终止并重启后台服务…');
        },
      });
      if (res.ok) {
        message.warning(res.message || '已触发全局急停，所有挂机与队列任务已中止');
        await fetchStatus();
      } else {
        message.error(res.error || '急停请求失败');
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : '急停异常');
    }
  }, [fetchStatus, message]);

  useEffect(() => {
    const onMenuCancel = () => {
      void handleEmergencyCancel();
    };
    const onOpenSetup = () => {
      setShowInitPage(true);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (isElectron) return;
      if (e.ctrlKey && !e.metaKey && !e.altKey) {
        const key = e.key.toLowerCase();
        if (!e.shiftKey && key === 'q') {
          e.preventDefault();
          void handleEmergencyCancel();
        } else if (e.shiftKey && key === 'l') {
          e.preventDefault();
          window.dispatchEvent(new Event('hs-toggle-theme'));
        }
      }
    };
    window.addEventListener('hs-emergency-cancel', onMenuCancel);
    window.addEventListener('hs-open-setup', onOpenSetup);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('hs-emergency-cancel', onMenuCancel);
      window.removeEventListener('hs-open-setup', onOpenSetup);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [handleEmergencyCancel, isElectron]);

  // Startup initialization check: inspect OS permissions (Accessibility & Screen Recording)
  // AND runtime dependencies. If any prerequisite is missing, lock onto the Onboarding Guide!
  useEffect(() => {
    if (showInitPage) return;
    let cancelled = false;
    const isMac = hostPlatform === 'darwin';
    (async () => {
      let depsOk = false;
      let permsOk = !isMac;

      if (isMac && window.hsDesktop?.checkMacPermissions) {
        try {
          const p = await window.hsDesktop.checkMacPermissions();
          permsOk = Boolean(p.accessibility && p.screen);
        } catch {
          permsOk = false;
        }
      }

      try {
        const st = await api.getEnvStatus();
        depsOk = Boolean(st.ready);
        if (isMac && !window.hsDesktop?.checkMacPermissions) {
          permsOk =
            !st.permissions ||
            (Boolean(st.permissions.accessibility) && Boolean(st.permissions.screen));
        }
      } catch {
        if (window.hsDesktop?.probeEnv) {
          try {
            const ipcSt = await window.hsDesktop.probeEnv();
            depsOk = Boolean(ipcSt?.ready);
          } catch {
            depsOk = false;
          }
        }
      }

      if (!cancelled && (!depsOk || !permsOk)) {
        setShowInitPage(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [hostPlatform, showInitPage]);

  const isRunning = Boolean(status?.running || status?.starting);
  const view = useMemo(() => matchView(status, logs), [status, logs]);
  useEffect(() => {
    const visible = connected && !showInitPage && view?.window;
    window.hsDesktop?.updateOverlay?.(visible && view ? { ...view, dark: resolvedDark } : null);
  }, [connected, showInitPage, view, resolvedDark]);

  return (
    <div
      style={{
        height: '100dvh',
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
      }}
    >
      {/* Native Cross-Platform Topbar (macOS hiddenInset traffic lights / Windows 11 titleBarOverlay) */}
      <header className={`hs-topbar ${topbarPlatformClass}`}>
        {/* Brand + Status Pill */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 11 }}>
          <img
            src="./logo.png"
            alt="炉石星舵 HearthStoneHelm"
            style={{
              width: 34,
              height: 34,
              borderRadius: 9,
              objectFit: 'cover',
              boxShadow: resolvedDark
                ? '0 4px 14px -2px rgba(15, 23, 42, 0.75), 0 0 0 1px rgba(245, 214, 150, 0.26)'
                : '0 4px 12px -2px rgba(15, 23, 42, 0.25), 0 0 0 1px rgba(15, 23, 42, 0.12)',
            }}
          />
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ fontWeight: 800, fontSize: 15.5, letterSpacing: '-0.01em' }}>
                炉石星舵
              </span>
              <span
                style={{
                  fontWeight: 600,
                  fontSize: 12,
                  letterSpacing: '0.02em',
                  opacity: resolvedDark ? 0.58 : 0.52,
                }}
              >
                HearthStoneHelm
              </span>
              <Tag
                bordered={false}
                color={
                  showInitPage
                    ? 'processing'
                    : !connected
                      ? 'error'
                      : isRunning || status?.advising
                        ? 'success'
                        : status?.phase === 'waiting'
                          ? 'processing'
                          : 'default'
                }
                style={{
                  margin: 0,
                  borderRadius: 999,
                  fontSize: 11.5,
                  fontWeight: 600,
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                }}
              >
                <span
                  className={`hs-status-dot ${isRunning ? 'pulsing' : ''}`}
                  style={{
                    backgroundColor: showInitPage
                      ? '#3b82f6'
                      : !connected
                        ? '#ef4444'
                        : isRunning || status?.advising
                          ? '#10b981'
                          : status?.phase === 'waiting'
                            ? '#3b82f6'
                            : '#94a3b8',
                  }}
                />
                {showInitPage
                  ? '新手引导'
                  : !connected
                    ? '连接后端中…'
                    : status?.advising
                      ? '只读推荐'
                    : isRunning
                      ? `运行中 · ${status?.state_label || '对战'}`
                      : status?.phase === 'waiting'
                        ? '定时待命'
                        : '就绪待机'}
              </Tag>
            </div>
          </div>
        </div>

        {/* Center Navigation Segmented (hidden while on dedicated InitializationPage) */}
        {!showInitPage ? (
          <Segmented
            className="hs-no-drag"
            value={activeTab}
            onChange={(v) => setActiveTab(v as NavTab)}
            options={[
              {
                value: 'cockpit',
                label: (
                  <Space size={6} style={{ paddingInline: 4 }}>
                    <Compass size={15} weight={activeTab === 'cockpit' ? 'fill' : 'regular'} />
                    <span>作战中枢</span>
                  </Space>
                ),
              },
              {
                value: 'surrender',
                label: (
                  <Space size={6} style={{ paddingInline: 4 }}>
                    <ShieldWarning size={15} weight={activeTab === 'surrender' ? 'fill' : 'regular'} />
                    <span>投降与风控</span>
                  </Space>
                ),
              },
              {
                value: 'human',
                label: (
                  <Space size={6} style={{ paddingInline: 4 }}>
                    <HandPointing size={15} weight={activeTab === 'human' ? 'fill' : 'regular'} />
                    <span>真人化与延时</span>
                  </Space>
                ),
              },
              {
                value: 'system',
                label: (
                  <Space size={6} style={{ paddingInline: 4 }}>
                    <CalendarCheck size={15} weight={activeTab === 'system' ? 'fill' : 'regular'} />
                    <span>定时与系统</span>
                  </Space>
                ),
              },
            ]}
          />
        ) : (
          <Tag bordered={false} color="processing" style={{ margin: 0, borderRadius: 999, paddingInline: 12 }}>
            新手引导 · 授权与环境配置
          </Tag>
        )}

        {/* Right: Light / Dark / System Theme Switcher + Global Emergency Stop */}
        <Space size={10} className="hs-no-drag">

          <Segmented
            size="small"
            value={themeMode}
            onChange={(v) => setThemeMode(v as ThemeMode)}
            options={[
              {
                value: 'light',
                label: (
                  <Tooltip title={`亮色模式（切换 ${themeShortcutLabel}）`}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', padding: '2px 3px' }}>
                      <Sun size={15} weight={themeMode === 'light' ? 'fill' : 'regular'} />
                    </span>
                  </Tooltip>
                ),
              },
              {
                value: 'dark',
                label: (
                  <Tooltip title={`暗色模式（切换 ${themeShortcutLabel}）`}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', padding: '2px 3px' }}>
                      <Moon size={15} weight={themeMode === 'dark' ? 'fill' : 'regular'} />
                    </span>
                  </Tooltip>
                ),
              },
              {
                value: 'system',
                label: (
                  <Tooltip title="跟随系统外观">
                    <span style={{ display: 'inline-flex', alignItems: 'center', padding: '2px 3px' }}>
                      <Desktop size={15} weight={themeMode === 'system' ? 'fill' : 'regular'} />
                    </span>
                  </Tooltip>
                ),
              },
            ]}
          />

          <Tooltip title={`立即中止一切鼠标动作、挂机线程与定时任务（快捷键 ${stopShortcutLabel}）`}>
            <Button
              danger
              size="small"
              icon={<Prohibit size={14} weight="bold" />}
              onClick={handleEmergencyCancel}
              style={{ fontWeight: 600, borderRadius: 8 }}
            >
              急停
            </Button>
          </Tooltip>
        </Space>
      </header>

      {/* Scrollable Main Content Viewport (starts below fixed 56px topbar so Windows scrollbar never overlaps titleBarOverlay close button) */}
      <div style={{ flex: 1, minHeight: 0, overflowY: 'auto', overflowX: 'hidden' }}>
        <main className="hs-main-container" style={{ width: '100%' }}>
          {showInitPage ? (
            <InitializationPage
              onComplete={() => {
                setShowInitPage(false);
                void fetchStatus();
                void fetchPilot();
              }}
            />
          ) : (
            <>
              {activeTab === 'cockpit' && (
                <RunCockpit
                  connected={connected}
                  status={status}
                  logs={logs}
                  view={view}
                  pilotInfo={pilotInfo}
                  onRefreshStatus={fetchStatus}
                  onRefreshPilot={fetchPilot}
                  onClearLocalLogs={() => setLogs([])}
                  onOpenInitPage={() => setShowInitPage(true)}
                />
              )}
              {activeTab === 'surrender' && (
                <SurrenderPanel status={status} onRefreshStatus={fetchStatus} />
              )}
              {activeTab === 'human' && (
                <HumanizationPanel status={status} onRefreshStatus={fetchStatus} />
              )}
              {activeTab === 'system' && (
                <ScheduleSystemPanel
                  status={status}
                  pilotInfo={pilotInfo}
                  onRefreshStatus={fetchStatus}
                  onRefreshPilot={fetchPilot}
                  onOpenInitPage={() => setShowInitPage(true)}
                />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}

function readInitialThemeMode(): { mode: ThemeMode; hadLocal: boolean } {
  if (typeof window === 'undefined') return { mode: 'dark', hadLocal: false };
  try {
    const saved = localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === 'light' || saved === 'dark' || saved === 'system') {
      return { mode: saved, hadLocal: true };
    }
  } catch {
    // ignore storage access errors
  }
  const desktopInitial = window.hsDesktop?.initialThemeMode;
  if (desktopInitial === 'light' || desktopInitial === 'dark' || desktopInitial === 'system') {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, desktopInitial);
    } catch {
      // ignore
    }
    return { mode: desktopInitial, hadLocal: true };
  }
  return { mode: 'dark', hadLocal: false };
}

export const App: React.FC = () => {
  const initialThemeRef = useRef<{ mode: ThemeMode; hadLocal: boolean } | null>(null);
  if (!initialThemeRef.current) {
    initialThemeRef.current = readInitialThemeMode();
  }
  const [themeMode, setThemeModeState] = useState<ThemeMode>(initialThemeRef.current.mode);
  const userTouchedThemeRef = useRef<boolean>(false);

  const [systemPrefersDark, setSystemPrefersDark] = useState<boolean>(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return true;
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  });

  useEffect(() => {
    if (!window.matchMedia) return;
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const handler = (e: MediaQueryListEvent) => setSystemPrefersDark(e.matches);
    mq.addEventListener('change', handler);
    return () => mq.removeEventListener('change', handler);
  }, []);

  const resolvedDark = themeMode === 'system' ? systemPrefersDark : themeMode === 'dark';

  const persistThemeEverywhere = useCallback(
    (next: ThemeMode, syncServer = true) => {
      const nextDark = next === 'system' ? systemPrefersDark : next === 'dark';
      setThemeModeState(next);
      try {
        localStorage.setItem(THEME_STORAGE_KEY, next);
      } catch {
        // ignore
      }
      window.hsDesktop?.saveThemeMode?.(next, nextDark);
      window.hsDesktop?.notifyThemeChanged?.(nextDark);
      if (syncServer) {
        void api.saveThemeMode(next).catch(() => {
          // offline setup mode before :8765 starts; Electron already persisted to ui-preferences.json & ui_config.json
        });
      }
    },
    [systemPrefersDark]
  );

  const setThemeMode = useCallback(
    (next: ThemeMode) => {
      userTouchedThemeRef.current = true;
      persistThemeEverywhere(next, true);
    },
    [persistThemeEverywhere]
  );

  const handleSyncServerTheme = useCallback(
    (serverMode: ThemeMode | null | undefined) => {
      if (userTouchedThemeRef.current) return;
      if (serverMode === 'light' || serverMode === 'dark' || serverMode === 'system') {
        if (!initialThemeRef.current?.hadLocal || serverMode !== themeMode) {
          // If user never had localStorage on this origin (e.g. port change or new build), restore from ui_config.json!
          if (!initialThemeRef.current?.hadLocal) {
            persistThemeEverywhere(serverMode, false);
          } else {
            // Local/Electron preference exists -> push it to ui_config.json so disk & browser stay 100% unified
            void api.saveThemeMode(themeMode).catch(() => {});
          }
        }
      } else {
        // Seed ui_config.json with current active themeMode on first connect
        void api.saveThemeMode(themeMode).catch(() => {});
      }
    },
    [persistThemeEverywhere, themeMode]
  );

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', resolvedDark ? 'dark' : 'light');
    window.hsDesktop?.notifyThemeChanged?.(resolvedDark);
  }, [resolvedDark]);

  // Allow Electron native menu shortcut to toggle Light/Dark mode seamlessly
  useEffect(() => {
    const onMenuToggle = () => {
      setThemeMode(resolvedDark ? 'light' : 'dark');
    };
    window.addEventListener('hs-toggle-theme', onMenuToggle);
    return () => window.removeEventListener('hs-toggle-theme', onMenuToggle);
  }, [resolvedDark, setThemeMode]);

  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        algorithm: resolvedDark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
        token: {
          colorPrimary: resolvedDark ? '#3b82f6' : '#2563eb',
          colorInfo: resolvedDark ? '#3b82f6' : '#2563eb',
          colorBgBase: resolvedDark ? '#090d14' : '#f3f5f9',
          colorBgContainer: resolvedDark ? '#111622' : '#ffffff',
          colorBgElevated: resolvedDark ? '#171e2e' : '#ffffff',
          borderRadius: 10,
          fontFamily:
            "'Plus Jakarta Sans', 'Geist', 'PingFang SC', 'Hiragino Sans GB', -apple-system, BlinkMacSystemFont, sans-serif",
        },
        components: {
          Segmented: {
            trackBg: resolvedDark ? 'rgba(255, 255, 255, 0.05)' : 'rgba(15, 23, 42, 0.055)',
            itemSelectedBg: resolvedDark ? '#1e293b' : '#ffffff',
          },
          Select: {
            controlHeightLG: 44,
          },
        },
      }}
    >
      <AntdApp>
        <InnerShell
          themeMode={themeMode}
          setThemeMode={setThemeMode}
          resolvedDark={resolvedDark}
          onSyncServerTheme={handleSyncServerTheme}
        />
      </AntdApp>
    </ConfigProvider>
  );
};

export default App;
