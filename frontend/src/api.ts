import type {
  AutoSurrenderConfig,
  ConcedeConfig,
  DelaysConfig,
  EnvStatusResponse,
  HearthPilotEndpointInfo,
  MatchMode,
  HumanLikeConfig,
  LogEntry,
  MacPermissionsState,
  RankStopConfig,
  RegionsPreviewResponse,
  ResidentConfig,
  SelfCheckResult,
  StatusSnapshot,
  ThemeMode,
} from './types';
import type { OverlayData } from './matchView';

declare global {
  interface Window {
    __HS_BACKEND_URL__?: string;
    hsDesktop?: {
      isElectron: boolean;
      updateOverlay?: (data: OverlayData | null) => void;
      onOverlay?: (receive: (data: OverlayData) => void) => () => void;
      overlayLayout?: (height: number, stopRect: DOMRectInit | null) => void;
      platform: string;
      backendUrl?: string;
      initialThemeMode?: ThemeMode | null;
      notifyThemeChanged?: (isDark: boolean) => void;
      saveThemeMode?: (mode: ThemeMode, isDark: boolean) => void;
      probeEnv?: () => Promise<EnvStatusResponse>;
      installEnv?: (mirror: string, boxOnly?: boolean) => Promise<{
        ok: boolean;
        ready: boolean;
        status?: EnvStatusResponse;
        error?: string | null;
      }>;
      enterCockpit?: () => Promise<{ ok: boolean }>;
      openEnvWizard?: () => Promise<{ ok: boolean }>;
      checkMacPermissions?: () => Promise<MacPermissionsState>;
      requestMacPermission?: (kind: 'accessibility' | 'screen' | 'all') => Promise<{
        ok: boolean;
        accessibility: boolean;
        screen: boolean;
      }>;
      relaunchApp?: () => Promise<{ ok: boolean }>;
      relaunchAsAdmin?: () => Promise<{ ok: boolean; error?: string }>;
      forceStopBackend?: () => Promise<{
        ok: boolean;
        restarted?: boolean;
        url?: string;
        error?: string;
      }>;
      onEnvLog?: (callback: (line: string) => void) => () => void;
    };
  }
}

export function detectHostPlatform(): 'darwin' | 'win32' | 'other' {
  if (typeof window === 'undefined') return 'darwin';
  const p = window.hsDesktop?.platform;
  if (p === 'win32') return 'win32';
  if (p === 'darwin') return 'darwin';
  const ua = navigator.userAgent || '';
  if (ua.includes('Windows')) return 'win32';
  if (ua.includes('Mac')) return 'darwin';
  return 'other';
}

function baseUrl(): string {
  if (typeof window !== 'undefined') {
    if (window.hsDesktop?.backendUrl) return window.hsDesktop.backendUrl.replace(/\/$/, '');
    if (window.__HS_BACKEND_URL__) return window.__HS_BACKEND_URL__.replace(/\/$/, '');
  }
  return '';
}

async function requestJson<T>(path: string, init?: RequestInit, timeoutMs = 12000): Promise<T> {
  const base = baseUrl();
  if (!base && typeof window !== 'undefined' && window.location.protocol === 'file:') {
    throw new Error('后端尚未启动（首次运行环境引导模式）');
  }
  const controller = new AbortController();
  const timer = timeoutMs > 0 ? window.setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    const res = await fetch(`${base}${path}`, {
      ...init,
      signal: init?.signal || controller.signal,
      headers: {
        'Content-Type': 'application/json',
        ...(init?.headers || {}),
      },
    });
    const text = await res.text();
    let data: unknown;
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      throw new Error(`接口响应解析失败 (${res.status})`);
    }
    return data as T;
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error('后端响应超时（可能已阻塞）');
    }
    throw err;
  } finally {
    if (timer !== null) window.clearTimeout(timer);
  }
}

export async function forceStopAutomation(options?: {
  includeCancel?: boolean;
  onEscalate?: () => void;
}): Promise<{ ok: boolean; forced: boolean; message: string; error?: string }> {
  const includeCancel = Boolean(options?.includeCancel);
  let gracefulOk = false;
  let gracefulMsg = '';
  let lastError = '';

  try {
    const res = includeCancel ? await api.cancelAll() : await api.stop('now');
    if (res.ok) {
      gracefulOk = true;
      gracefulMsg = res.message || (includeCancel ? '已触发全局急停' : '正在立即停止挂机');
    } else {
      lastError = res.error || '';
    }
  } catch (err) {
    lastError = err instanceof Error ? err.message : '停止请求超时';
  }

  // If graceful /api/stop returned ok, verify within 2.0s that automation actually exited
  if (gracefulOk) {
    const deadline = Date.now() + 2000;
    while (Date.now() < deadline) {
      await new Promise((r) => window.setTimeout(r, 320));
      try {
        const st = await api.getStatus();
        if (!st.running && !st.starting) {
          return { ok: true, forced: false, message: gracefulMsg };
        }
      } catch {
        break;
      }
    }
  }

  // Best-effort secondary /api/cancel if we haven't tried it yet
  if (!includeCancel) {
    try {
      await api.cancelAll();
      await new Promise((r) => window.setTimeout(r, 450));
      const st = await api.getStatus();
      if (!st.running && !st.starting) {
        return { ok: true, forced: false, message: gracefulMsg || '已强制中止挂机' };
      }
    } catch {
      // Fall through to Electron process-tree force reset
    }
  }

  // Final guarantee: if still running or backend is deadlocked, let Electron kill & respawn backend
  if (typeof window !== 'undefined' && window.hsDesktop?.forceStopBackend) {
    options?.onEscalate?.();
    try {
      const reset = await window.hsDesktop.forceStopBackend();
      if (reset.ok) {
        return {
          ok: true,
          forced: true,
          message: '检测到后端阻塞，已强制终止并重启引擎恢复待机',
        };
      }
      return {
        ok: false,
        forced: true,
        message: '',
        error: reset.error || '强制重置引擎失败',
      };
    } catch (err) {
      return {
        ok: false,
        forced: true,
        message: '',
        error: err instanceof Error ? err.message : '强制重置引擎异常',
      };
    }
  }

  if (gracefulOk) {
    return { ok: true, forced: false, message: gracefulMsg };
  }
  return { ok: false, forced: false, message: '', error: lastError || '停止失败，请重试' };
}

export interface ApiResult {
  ok: boolean;
  message?: string;
  error?: string;
  [key: string]: unknown;
}

export type WildModel = {
  id: string;
  version: string;
  kind: 'general' | 'specialist';
  deck_code?: string;
  deck_mismatch?: boolean;
  schema: number;
  card_build: string;
  vocab_size: number;
  vocab_sha256: string;
  sha256: string;
  training: { games: number; epochs: number };
  evaluation: Record<string, unknown> | null;
};

export type WildModelAction = File | { action: 'list' } | { action: 'select' | 'rollback'; id: string };
export type WildModelResult =
  | { ok: true; selected_id: string | null; previous_id: string | null; models: (WildModel | { id: string; version?: string; error: string })[] }
  | { ok: false; error: string };

export interface WildDeck {
  id: string;
  name: string;
  code: string;
  format: 1 | 2;
}

export type WildDeckAction =
  | { action: 'list' }
  | { action: 'save'; id?: string; name: string; code: string }
  | { action: 'select' | 'delete'; id: string };

export type WildDeckResult =
  | { ok: true; selected_id: string | null; decks: WildDeck[] }
  | {
      ok: false;
      error: string;
      main?: number[];
      side?: number[];
      owners?: number[];
      missing?: { name: string; dbf_id: number; card_id: string; status: string; text: string }[];
    };

export const api = {
  getStatus: () => requestJson<StatusSnapshot>('/api/status', undefined, 3500),

  getLogs: (seq = 0) =>
    requestJson<{ seq?: number; next_seq?: number; lines?: LogEntry[] }>(`/api/logs?seq=${seq}`),

  getSelfCheck: (force = false) =>
    force
      ? requestJson<{ ok: boolean; result: SelfCheckResult }>('/api/selfcheck', {
          method: 'POST',
          body: '{}',
        })
      : requestJson<{ ok: boolean; result: SelfCheckResult }>('/api/selfcheck'),

  getHearthPilot: () => requestJson<HearthPilotEndpointInfo>('/api/hearthpilot'),
  calibrateBox: () => requestJson<ApiResult>('/api/calibrate', {
    method: 'POST',
    body: JSON.stringify({ target: 'recommendation' }),
  }),
  fetchRegions: async (): Promise<RegionsPreviewResponse> => {
    const raw = await requestJson<
      RegionsPreviewResponse & { result?: RegionsPreviewResponse }
    >('/api/regions', undefined, 15000);
    if (raw && raw.result && typeof raw.result === 'object') {
      return { ...raw.result, ok: Boolean(raw.ok && raw.result.ok), error: raw.error || raw.result.error };
    }
    return raw;
  },
  setBoxDom: (enabled: boolean) => requestJson<ApiResult>('/api/box_dom', {
    method: 'POST',
    body: JSON.stringify({ enabled }),
  }),
  launchBox: (mode: 'dom' | 'ocr', restartIfRunning = true) =>
    requestJson<ApiResult>(
      '/api/box/launch',
      {
        method: 'POST',
        body: JSON.stringify({ mode, restart_if_running: restartIfRunning }),
      },
      35000
    ),
  alignHearthstoneWindow: (width = 1920, height = 1080) =>
    requestJson<ApiResult>('/api/hs_window/align', {
      method: 'POST',
      body: JSON.stringify({ width, height }),
    }),

  searchCards: async (query: string): Promise<Array<{ id: string; name: string; cost?: number }>> => {
    if (!query.trim()) return [];
    const resp = await requestJson<{
      ok?: boolean;
      items?: Array<{ id?: string; card_id?: string; name: string; cost?: number }>;
      cards?: Array<{ id?: string; card_id?: string; name: string; cost?: number }>;
    }>(`/api/card_search?q=${encodeURIComponent(query.trim())}`);
    const list = resp.items || resp.cards || [];
    return list.map((c) => ({
      id: String(c.id || c.card_id || c.name),
      name: c.name,
      cost: c.cost,
    }));
  },

  start: (strategy: string) =>
    requestJson<ApiResult>('/api/start', {
      method: 'POST',
      body: JSON.stringify({ strategy, deck_confirmed: true }),
    }),

  setMatchMode: (match_mode: MatchMode) =>
    requestJson<ApiResult>('/api/advisor', {
      method: 'POST',
      body: JSON.stringify({ match_mode }),
    }),

  wildModels: (body: WildModelAction) =>
    requestJson<WildModelResult>('/api/advisor/models', body instanceof File
      ? { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body }
      : { method: 'POST', body: JSON.stringify(body) }, 120000),

  wildDecks: (body: WildDeckAction) =>
    requestJson<WildDeckResult>('/api/advisor/decks', {
      method: 'POST',
      body: JSON.stringify(body),
    }, 120000),

  setAdvisor: (enabled: boolean, strategy: string) =>
    requestJson<ApiResult>('/api/advisor', {
      method: 'POST',
      body: JSON.stringify({ enabled, strategy }),
    }),

  stop: (mode: 'now' | 'after_game') =>
    requestJson<ApiResult>(
      '/api/stop',
      {
        method: 'POST',
        body: JSON.stringify({ mode }),
      },
      3500
    ),

  cancelAll: () =>
    requestJson<ApiResult>(
      '/api/cancel',
      {
        method: 'POST',
        body: JSON.stringify({}),
      },
      3000
    ),

  concedeNow: () =>
    requestJson<ApiResult>('/api/concede_now', {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  enterBattle: (mode = 'standard') =>
    requestJson<ApiResult>('/api/enter_battle', {
      method: 'POST',
      body: JSON.stringify({ mode }),
    }),

  restartHearthstone: () =>
    requestJson<ApiResult>('/api/restart_hearthstone', {
      method: 'POST',
      body: JSON.stringify({ confirm: true }),
    }),

  saveStrategy: (strategy: string) =>
    requestJson<ApiResult>('/api/strategy', {
      method: 'POST',
      body: JSON.stringify({ strategy, hot: true }),
    }),

  saveConfig: (name: string, log_root: string) =>
    requestJson<ApiResult>('/api/config', {
      method: 'POST',
      body: JSON.stringify({ name, log_root }),
    }),

  checkLog: (log_root: string) =>
    requestJson<
      ApiResult & {
        exists?: boolean;
        checked?: boolean;
        session?: string | null;
        files?: string[];
        power_log?: string | boolean | null;
        power_log_found?: boolean;
      }
    >(`/api/check_log?path=${encodeURIComponent(log_root)}`),

  saveConcede: (cfg: ConcedeConfig) =>
    requestJson<ApiResult>('/api/concede', {
      method: 'POST',
      body: JSON.stringify({ ...cfg, hot: true }),
    }),

  saveSurrenderRules: (cfg: AutoSurrenderConfig, confirm = false) =>
    requestJson<
      ApiResult & {
        needs_confirm?: boolean;
        hit?: string;
        errors?: Array<{ path?: string; message?: string }>;
      }
    >('/api/surrender_rules', {
      method: 'POST',
      body: JSON.stringify({ config: cfg, confirm, hot: true }),
    }),

  saveHumanLike: (cfg: Partial<HumanLikeConfig>) =>
    requestJson<ApiResult>('/api/human_like', {
      method: 'POST',
      body: JSON.stringify({ ...cfg, hot: true }),
    }),

  saveDelays: (cfg: Partial<DelaysConfig>) =>
    requestJson<ApiResult>('/api/delays', {
      method: 'POST',
      body: JSON.stringify({ ...cfg, hot: true }),
    }),

  saveRankStop: (cfg: Partial<RankStopConfig>) =>
    requestJson<ApiResult>('/api/rank_stop', {
      method: 'POST',
      body: JSON.stringify({ ...cfg, hot: true }),
    }),

  saveResident: (cfg: Partial<ResidentConfig>) =>
    requestJson<ApiResult>('/api/resident', {
      method: 'POST',
      body: JSON.stringify({ ...cfg, hot: true }),
    }),

  saveHearthPilot: (cfg: Record<string, unknown>) =>
    requestJson<ApiResult>('/api/hearthpilot', {
      method: 'POST',
      body: JSON.stringify({ ...cfg, hot: true }),
    }),

  setSchedule: (start: string, end: string | null, strategy: string) =>
    requestJson<ApiResult>('/api/schedule', {
      method: 'POST',
      body: JSON.stringify({ start, end: end || '', strategy }),
    }),

  cancelSchedule: () =>
    requestJson<ApiResult>('/api/schedule/cancel', {
      method: 'POST',
      body: JSON.stringify({}),
    }),

  requestMacPermissions: (kind: 'accessibility' | 'screen' | 'all' = 'all') =>
    requestJson<ApiResult & { permissions?: MacPermissionsState }>('/api/macos/request_permissions', {
      method: 'POST',
      body: JSON.stringify({ kind }),
    }),

  getEnvStatus: () => requestJson<EnvStatusResponse>('/api/env/status'),

  installEnv: (mirror: string, forceRebuild = false, boxOnly = false) =>
    requestJson<ApiResult & { env?: EnvStatusResponse }>('/api/env/install', {
      method: 'POST',
      body: JSON.stringify({ mirror, force_sync: true, force_rebuild: forceRebuild, box_only: boxOnly }),
    }),

  saveThemeMode: (themeMode: ThemeMode) =>
    requestJson<ApiResult & { theme_mode?: ThemeMode }>('/api/theme', {
      method: 'POST',
      body: JSON.stringify({ theme_mode: themeMode }),
    }),
};
