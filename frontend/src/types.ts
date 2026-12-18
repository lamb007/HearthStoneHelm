export type ThemeMode = 'dark' | 'light' | 'system';

export interface StrategyOption {
  key: string;
  label: string;
  deck_code?: string;
}

export interface LogEntry {
  match_id?: string | null;
  seq?: number;
  id?: number;
  t?: string | null;
  ts?: string | null;
  time?: string | null;
  level: string;
  eff_level?: string;
  text?: string;
  msg?: string;
  clean?: string;
  is_phase?: boolean;
}

export interface ConcedeConfig {
  enabled: boolean;
  threshold: number;
  rounds: number;
}

export interface ConcedeDetectState extends ConcedeConfig {
  rate: number | null;
  streak: number;
  checked_turn: number | null;
  triggered: boolean;
}

export interface SurrenderLeafCondition {
  type: 'played_or_revealed' | 'played' | 'revealed' | 'start_of_game' | 'turn';
  card?: string[];
  min?: number;
  max?: number;
}

export interface SurrenderDeckRule {
  name: string;
  classes?: string[];
  when: {
    all?: SurrenderLeafCondition[];
    any?: SurrenderLeafCondition[];
  };
}

export interface AutoSurrenderConfig {
  enabled: boolean;
  aliases?: Record<string, string[]>;
  decks: SurrenderDeckRule[];
}

export interface HumanLikeConfig {
  enabled: boolean;
  preset: 'fast' | 'balanced' | 'casual';
  start_emote_enabled?: boolean;
  hand_hover_enabled: boolean;
  minion_hover_enabled: boolean;
  board_click_enabled: boolean;
  think_hand_hover_enabled: boolean;
  reset_mouse_to_corner: boolean;
  post_delay_min: number;
  post_delay_max: number;
  hover_min: number;
  hover_max: number;
  minion_hover_min: number;
  minion_hover_max: number;
  drag_ratio: number;
  seed?: number;
}

export interface DelaysConfig {
  mulligan_ready_delay_seconds: number;
  mulligan_post_ocr_delay_seconds: number;
  mulligan_retry_delay_seconds: number;
  post_action_delay_seconds: number;
  draw_extra_delay_per_card_seconds: number;
  discover_target_delay_seconds: number;
  ocr_preprocess_scale?: number;
}

export interface RankStopConfig {
  enabled: boolean;
  mode: string;
  action: string;
  legend_number: number;
  triggered?: boolean;
  stop_reason?: string | null;
}

export interface ResidentConfig {
  enabled: boolean;
  state: string;
  mode: string;
  stale_in_game_seconds: number;
  warn_seconds: number;
  max_restarts: number;
  dry_run: boolean;
  restarts_total?: number;
}

export interface SelfCheckItem {
  key: string;
  label: string;
  status: 'ok' | 'warn' | 'fail' | string;
  detail: string;
  hint?: string;
  required?: boolean;
  purpose?: string;
}

export interface SelfCheckResult {
  ok: boolean;
  summary: string;
  failed: number;
  warned: number;
  passed: number;
  total: number;
  python?: string;
  platform?: string;
  checked_at?: string;
  items: SelfCheckItem[];
}

export interface LiveServiceItem {
  key: string;
  label: string;
  running: boolean;
  detail: string;
}

export interface MacPermissionsState {
  platform?: string;
  accessibility: boolean;
  screen: boolean;
}

export type MatchMode = 'standard' | 'wild';

export interface StatusSnapshot {
  match_mode: MatchMode | null;
  started_at?: number;
  advising?: boolean;
  match?: {
    id: string;
    turn?: number;
    our_turn?: boolean;
    mulligan?: boolean;
    recommendation?: string | null;
    warning?: string | null;
    deck?: string;
    model?: string;
    window: { x: number; y: number; width: number; height: number } | null;
  } | null;
  server_time: string;
  uptime_seconds: number;
  version: { name: string; version: string; label: string };
  is_admin?: boolean;
  running: boolean;
  starting: boolean;
  phase: 'idle' | 'waiting' | 'playing' | 'stopping' | 'finished' | string;
  stopped_by: string | null;
  stop_after_game: boolean;
  state: string;
  state_label: string;
  in_game: boolean;
  games: number;
  wins: number;
  concede_count: number;
  win_rate: number;
  game_elapsed_sec: number;
  schedule_start: string | null;
  schedule_end: string | null;
  concede: ConcedeConfig;
  concede_detect: ConcedeDetectState;
  auto_surrender: AutoSurrenderConfig;
  surrenders?: {
    triggered: boolean;
    hit: string | null;
    compile_errors: Array<{ path?: string; message?: string }>;
    facts?: {
      generation?: number;
      played?: Array<{ card_id: string; side: string; round: number }>;
      revealed?: Array<{ card_id: string; side: string; round: number }>;
    };
  };
  rank_stop: RankStopConfig;
  human_like: HumanLikeConfig;
  liveness?: {
    enabled: boolean;
    status: string;
    process: string;
    in_game: boolean;
    alert: string | null;
  };
  resident: ResidentConfig;
  name_match?: {
    config: string;
    players: Record<string, string>;
    matched: boolean | null;
  };
  delays: DelaysConfig;
  strategy: { key: string; label: string };
  strategy_options: StrategyOption[];
  box_dom?: {
    enabled: boolean;
    port?: number;
    dom_only?: boolean;
    ocr_fallback?: boolean;
    exe_path?: string;
  };
  box_status?: {
    running: boolean;
    cdp_ready: boolean;
    port: number;
    exe_path: string;
  };
  config: { name: string; log_root: string };
  last_error: string | null;
  last_summary: string | null;
  hotkey_ok: boolean;
  hotkey_label?: string;
  theme_mode?: ThemeMode | null;
  live_services?: LiveServiceItem[];
  permissions?: MacPermissionsState;
}

export interface RegionsPreviewResponse {
  ok: boolean;
  error?: string;
  image?: string;
  width?: number;
  height?: number;
  dpi?: number;
  checks?: Array<{
    key: string;
    label: string;
    status: 'ok' | 'warn' | 'fail' | string;
    detail: string;
    hint?: string;
    required?: boolean;
  }>;
  regions?: Array<{
    key: string;
    label: string;
    box: number[];
    screen_box?: number[];
    in_bounds?: boolean;
    color?: string;
  }>;
  generated_at?: string;
}

export interface HearthPilotEndpointInfo {
  ok: boolean;
  environment: {
    ready: boolean;
    summary: string;
    hint: string;
    device: string;
    checkpoint: string;
    checkpoints: string[];
    worker_dll: string;
    dotnet_bin: string;
    pilot_root: string;
  };
  config: {
    pilot_root: string;
    checkpoint: string;
    device: string;
    dotnet_bin: string;
    ev_rerank_top: number;
    ev_prior_lambda: number;
    deck_file: string;
  };
}

export interface EnvMirrorOption {
  key: 'tuna' | 'ustc' | 'official' | string;
  label: string;
  label_en?: string;
  pypi_index: string;
}

export interface EnvComponentStatus {
  key: string;
  label: string;
  label_en?: string;
  ready: boolean;
  optional?: boolean;
  detail: string;
}

export interface EnvStatusResponse {
  pilot_ready?: boolean;
  ok: boolean;
  ready: boolean;
  project_root: string;
  default_mirror: string;
  mirrors: EnvMirrorOption[];
  components: EnvComponentStatus[];
  summary: string;
  permissions?: MacPermissionsState;
  installer?: {
    running: boolean;
    mirror: string;
    logs: string[];
    last_error: string | null;
    started_at: number | null;
    finished_at: number | null;
  };
}

export interface DeckClassMeta {
  code: string;
  name: string;
  color: string;
}

export const HS_CLASSES: DeckClassMeta[] = [
  { code: 'MAGE', name: '法师', color: '#3b82f6' },
  { code: 'SHAMAN', name: '萨满', color: '#2563eb' },
  { code: 'WARRIOR', name: '战士', color: '#dc2626' },
  { code: 'DEATHKNIGHT', name: '死骑', color: '#0891b2' },
  { code: 'DEMONHUNTER', name: '恶魔猎手', color: '#059669' },
  { code: 'PALADIN', name: '圣骑士', color: '#d97706' },
  { code: 'DRUID', name: '德鲁伊', color: '#ea580c' },
  { code: 'ROGUE', name: '潜行者', color: '#64748b' },
  { code: 'PRIEST', name: '牧师', color: '#0284c7' },
  { code: 'WARLOCK', name: '术士', color: '#be123c' },
  { code: 'HUNTER', name: '猎人', color: '#16a34a' },
];

export function inferDeckClass(keyOrLabel: string): DeckClassMeta {
  const clean = keyOrLabel.replace(/^hearthpilot:/, '').replace(/^HearthPilot\s*·\s*/, '').trim();
  const last = clean.slice(-1);
  if (last === '法') return HS_CLASSES[0];
  if (last === '萨') return HS_CLASSES[1];
  if (last === '战') return HS_CLASSES[2];
  if (last.toUpperCase() === 'K' || clean.includes('死骑')) return HS_CLASSES[3];
  if (last === '瞎') return HS_CLASSES[4];
  if (last === '骑') return HS_CLASSES[5];
  if (last === '德') return HS_CLASSES[6];
  if (last === '贼') return HS_CLASSES[7];
  if (last === '牧') return HS_CLASSES[8];
  if (last === '术') return HS_CLASSES[9];
  if (last === '猎') return HS_CLASSES[10];
  return { code: 'OTHER', name: '通用', color: '#64748b' };
}
