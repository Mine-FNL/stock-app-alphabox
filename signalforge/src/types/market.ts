export type Direction = "bullish" | "bearish" | "neutral";

export interface IndexData {
  prices: string | null;
  before?: string | null;
  filings?: string | null;
  spy?: { end: string[]; v: number[] } | null;
  metrics?: Record<string, [string, string, string, boolean]>;
  alias?: Record<string, string>;
  notable?: Array<[string, string, string, string[], string?]>;
  list?: Array<[string, string, string, number]>;
  insiders?: Array<[string, number, number, string, boolean]>;
  shorted?: Array<[string, number, number, number]>;
  flow?: FlowData | null;
  dark?: Array<[string, number, number, number | null, number | null]> | null;
  dark_market?: { r20?: number | null; r63?: number | null } | null;
  held?: Array<[string, number | null, number]> | null;
  news?: string | null;
  estimates?: string | null;
}

/** One option contract row from the market-wide flow feed: [ticker, expiry, C/P, strike, price, iv, volume, open interest, estimated premium, spot, days to expiry, volume / open interest]. */
export type OptionFlowRow = [string, string, "C" | "P", number, number, number | null, number, number, number, number, number | null, number | null];

export interface FlowData {
  at: string | null;
  n: number;
  stocks: Array<[string, number, number, number, number, number | null, number, number]>;
  contracts: OptionFlowRow[];
  unusual: OptionFlowRow[];
}

export interface RanksRaw {
  at?: string;
  cols: string[];
  rows: Array<Array<string | number | null>>;
  floor?: number;
}

export type RankRow = Record<string, string | number | null>;

export interface Performance {
  dates: string[];
  from: Record<string, number>;
  spy: number[];
  sectors: Array<{ name: string; sector: string; n: number; big?: [string, number]; v: number[] }>;
  factors: Record<string, Record<string, { top: number[]; bottom: number[] }>>;
  [key: string]: unknown;
}

export interface OhlcRaw {
  d0: string;
  d: number[];
  o: number[];
  h: number[];
  l: number[];
  c: number[];
  v: number[];
  u: number[];
}

export interface Candle {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  traded?: number;
}

export interface OptionChainExpiry {
  d: string;
  c: number[][];
  p: number[][];
}

export interface OptionRecord {
  at?: string;
  s?: number;
  e?: OptionChainExpiry[];
  perp?: unknown;
}

export interface OptionContract {
  id: string;
  symbol: string;
  expiry: string;
  right: "C" | "P";
  strike: number;
  bid: number | null;
  ask: number | null;
  last: number | null;
  price: number | null;
  iv: number | null;
  volume: number;
  openInterest: number;
  premium: number | null;
  spot: number | null;
  dte: number | null;
  volumeOi: number | null;
}

export interface AnalystData {
  at?: string | null;
  px?: { mean?: number | null; median?: number | null; high?: number | null; low?: number | null; n?: number | null } | null;
  rat?: { mean?: number | null; key?: string | null; now?: number[] | null; m1?: number[] | null; m3?: number[] | null } | null;
  eps?: Record<string, { end?: string | null; avg?: number | null; low?: number | null; high?: number | null; ya?: number | null; n?: number | null; g?: number | null }> | null;
  rev?: Record<string, { end?: string | null; avg?: number | null; low?: number | null; high?: number | null; ya?: number | null; n?: number | null; g?: number | null }> | null;
  cur?: { eps?: string; rev?: string } | null;
  surp?: Array<[string, number | null, number | null, number | null]>;
  next?: { d?: string | null; t?: string | null; est?: boolean } | null;
  ud?: Array<[string, string, string, string, string, string, number | null, number | null]>;
}

export interface DarkData {
  at?: string | null;
  r20?: number | null;
  r63?: number | null;
  chg?: number | null;
  sr20?: number | null;
  med?: number | null;
  pr?: number | null;
  hist?: { d: string[]; v: number[] } | null;
}

export interface ShortData {
  date?: string | null;
  shares?: number | null;
  pct?: number | null;
  cover?: number | null;
  chg?: number | null;
  hist?: { d: string[]; v: number[] } | null;
}

export interface CompanyData {
  t: string;
  name?: string;
  sector?: string;
  industry?: string;
  exchange?: string;
  location?: string;
  site?: string;
  sec?: string;
  currency?: string;
  financial?: boolean;
  close?: number | null;
  price_date?: string | null;
  filed?: string | null;
  period?: string | null;
  stale?: boolean;
  cap?: number | null;
  high?: number | null;
  low?: number | null;
  dollar_volume?: number | null;
  m?: Record<string, number | null>;
  x?: Record<string, number | null>;
  returns?: Record<string, [number | null, number | null]>;
  px?: { end: string[]; v: number[] };
  lens?: Record<string, [number | null, number | null]>;
  read?: { good?: Array<[string, string]>; bad?: Array<[string, string]> };
  events?: Array<[string, string[], boolean, string, string?]>;
  news?: Array<[string, string, string, string]>;
  est?: AnalystData | null;
  dark?: DarkData | null;
  short?: ShortData | null;
  ins?: unknown;
  liq?: unknown;
  [key: string]: unknown;
}

export type Strategy = "Momentum breakout" | "Pullback in an uptrend" | "Relative strength";

export interface BacktestConfig {
  name: string;
  strategy: Strategy;
  universe: string[];
  days: number;
  lookback: number;
  minRelativeVolume: number;
  minMove: number;
  stopLoss: number;
  target: number;
  maxHold: number;
  startingCapital: number;
  riskPerTrade: number;
  slippagePct: number;
  commission: number;
}

export interface BacktestTrade {
  id: string;
  symbol: string;
  entryDate: string;
  exitDate: string;
  side: "LONG" | "SHORT";
  entry: number;
  exit: number;
  quantity: number;
  pnl: number;
  returnPct: number;
  barsHeld: number;
  exitReason: "Target" | "Stop" | "Time" | "End of data";
}

export interface BacktestResult {
  config: BacktestConfig;
  generatedAt: number;
  trades: BacktestTrade[];
  equity: Array<{ trade: number; equity: number; drawdown: number }>;
  stats: {
    netPnl: number;
    returnPct: number;
    winRate: number | null;
    profitFactor: number | null;
    expectancy: number | null;
    maxDrawdown: number;
    sharpe: number | null;
    totalTrades: number;
    averageHold: number | null;
    exposure: number;
  };
}

export interface WorkspaceSettings {
  density: "compact" | "comfortable";
  reducedMotion: boolean;
  defaultPage: "overview" | "screener" | "charts" | "options" | "off-exchange" | "strategy" | "news" | "academy";
}

export interface Signal {
  id: string;
  kind: "filing" | "insider" | "short" | "options" | "off-exchange";
  symbol: string;
  date: string;
  title: string;
  detail: string;
  tone: Direction;
}
