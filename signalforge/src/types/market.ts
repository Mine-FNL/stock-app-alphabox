export type Direction = "bullish" | "bearish" | "neutral";
export type Market = "stocks" | "options";
export type Session = "Pre-market" | "Regular" | "After-hours";
export type AlertStatus = "new" | "tracking" | "dismissed";

export interface MarketSymbol {
  symbol: string;
  name: string;
  sector: string;
  price: number;
  previousClose: number;
  open: number;
  dayHigh: number;
  dayLow: number;
  change: number;
  volume: number;
  averageVolume: number;
  relativeVolume: number;
  float: number;
  marketCap: number;
  shortInterest: number;
  volatility: number;
  bid: number;
  ask: number;
  spread: number;
  vwap: number;
  gap: number;
  haltRisk: "Low" | "Elevated" | "High";
  sparkline: number[];
}

export interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface StockAlert {
  id: string;
  kind: "stock";
  symbol: string;
  alertType: "Pre-Market" | "Volume Active" | "Price Spike" | "Rapid Decline" | "Retracement" | "Usual Suspect" | "Opening Range";
  direction: Direction;
  timestamp: number;
  alertPrice: number;
  last: number;
  high: number;
  gain: number;
  score: number;
  status: AlertStatus;
  session: Session;
  relativeVolume: number;
  velocity: number;
  dollarVolume: number;
  float: number;
  reason: string;
  evidence: string[];
  invalidation: string;
  pinned: boolean;
  note?: string;
}

export interface OptionFlow {
  id: string;
  kind: "option";
  symbol: string;
  timestamp: number;
  expiration: string;
  strike: number;
  right: "C" | "P";
  side: "ASK" | "BID" | "MID" | "ABOVE" | "BELOW";
  execution: "SWEEP" | "BLOCK" | "SPLIT";
  alertType: "Large" | "Rapidfire" | "Repeater" | "Swift" | "Steady" | "Roulette" | "Flow";
  direction: Direction;
  price: number;
  alertPrice: number;
  last: number;
  high: number;
  gain: number;
  size: number;
  premium: number;
  volume: number;
  openInterest: number;
  oiChange: number;
  volumeOi: number;
  impliedVolatility: number;
  delta: number;
  gamma: number;
  theta: number;
  spot: number;
  dte: number;
  score: number;
  status: AlertStatus;
  reason: string;
  evidence: string[];
  invalidation: string;
  pinned: boolean;
  late?: boolean;
  cancelled?: boolean;
  note?: string;
}

export type Alert = StockAlert | OptionFlow;

export interface DarkPoolPrint {
  id: string;
  symbol: string;
  timestamp: number;
  price: number;
  size: number;
  notional: number;
  venue: string;
  condition: "Regular" | "Late" | "Out of sequence";
  premiumRank: number;
  volumePercent: number;
  priceLocation: "Above ask" | "At ask" | "Inside spread" | "At bid" | "Below bid";
  direction: Direction;
}

export interface NewsItem {
  id: string;
  symbol: string;
  timestamp: number;
  source: string;
  headline: string;
  summary: string;
  category: "Earnings" | "Analyst" | "SEC" | "Macro" | "Product" | "M&A";
  sentiment: Direction;
  relevance: number;
  read?: boolean;
}

export interface CustomRule {
  id: string;
  cloudId?: number;
  name: string;
  market: Market;
  enabled: boolean;
  minScore: number;
  minRelativeVolume: number;
  minPremium: number;
  symbols: string[];
  desktop: boolean;
  sound: boolean;
  createdAt: number;
}

export interface BacktestConfig {
  name: string;
  strategy: "Stock momentum" | "Sweep continuation" | "Dark pool reaction";
  universe: string[];
  days: number;
  minRelativeVolume: number;
  minVelocity: number;
  minPremium: number;
  stopLoss: number;
  target: number;
  maxHold: number;
  startingCapital: number;
  riskPerTrade: number;
  slippage: number;
  commission: number;
}

export interface BacktestTrade {
  id: string;
  symbol: string;
  day: number;
  entryTime: number;
  exitTime: number;
  side: "LONG" | "SHORT";
  entry: number;
  exit: number;
  quantity: number;
  pnl: number;
  returnPct: number;
  exitReason: "Target" | "Stop" | "Time" | "Close";
  barsHeld: number;
  score: number;
}

export interface BacktestResult {
  config: BacktestConfig;
  generatedAt: number;
  trades: BacktestTrade[];
  equity: { trade: number; equity: number; drawdown: number }[];
  stats: {
    netPnl: number;
    returnPct: number;
    winRate: number;
    profitFactor: number;
    expectancy: number;
    maxDrawdown: number;
    sharpe: number;
    totalTrades: number;
    averageHold: number;
    exposure: number;
  };
}

export interface WorkspaceSettings {
  density: "compact" | "comfortable";
  streamSpeed: number;
  sound: boolean;
  desktopNotifications: boolean;
  reducedMotion: boolean;
  showExtendedHours: boolean;
  defaultTab: string;
}
