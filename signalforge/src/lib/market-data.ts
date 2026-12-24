import type { DarkPoolPrint, MarketSymbol, NewsItem, OptionFlow, StockAlert } from "@/types/market";

export const SESSION_START = Date.UTC(2026, 11, 23, 14, 30, 0);
export const SESSION_LABEL = "23 Dec 2026 · Regular session";

export function seededRandom(seed: number) {
  let value = seed >>> 0;
  return () => {
    value += 0x6d2b79f5;
    let t = value;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function hashString(value: string) {
  let hash = 2166136261;
  for (let i = 0; i < value.length; i += 1) {
    hash ^= value.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

const symbolSeed: Array<[string, string, string, number, number, number, number, number]> = [
  ["NVDA", "NVIDIA", "Semiconductors", 142.63, 138.69, 41.8, 18.4, 3.7],
  ["TSLA", "Tesla", "Automobiles", 341.27, 345.49, 58.2, 21.7, 4.2],
  ["AMD", "Advanced Micro Devices", "Semiconductors", 168.44, 165.54, 34.6, 19.8, 2.9],
  ["PLTR", "Palantir Technologies", "Software", 82.19, 78.57, 49.1, 12.3, 5.8],
  ["MARA", "MARA Holdings", "Capital Markets", 24.83, 23.01, 38.7, 8.2, 8.9],
  ["SMCI", "Super Micro Computer", "Hardware", 48.36, 45.85, 29.4, 7.1, 6.5],
  ["AAPL", "Apple", "Hardware", 236.84, 235.61, 29.8, 23.5, 1.4],
  ["MSFT", "Microsoft", "Software", 428.15, 429.61, 17.2, 31.4, 1.2],
  ["AMZN", "Amazon", "Retail", 224.92, 222.52, 26.9, 19.1, 1.8],
  ["META", "Meta Platforms", "Interactive Media", 612.77, 607.36, 12.4, 16.8, 2.1],
  ["COIN", "Coinbase", "Capital Markets", 315.44, 303.77, 9.8, 6.4, 5.4],
  ["MSTR", "Strategy", "Software", 382.62, 360.05, 14.6, 8.8, 7.2],
  ["SOFI", "SoFi Technologies", "Consumer Finance", 15.28, 14.97, 44.2, 10.2, 3.6],
  ["RIVN", "Rivian Automotive", "Automobiles", 13.86, 14.15, 32.7, 11.6, 4.8],
  ["INTC", "Intel", "Semiconductors", 23.14, 23.34, 51.8, 14.7, 2.8],
  ["SPY", "SPDR S&P 500 ETF", "Index ETF", 601.28, 598.77, 44.9, 61.3, 0.8],
  ["QQQ", "Invesco QQQ Trust", "Index ETF", 528.74, 525.53, 23.4, 31.8, 1.0],
  ["IWM", "iShares Russell 2000 ETF", "Index ETF", 225.31, 225.65, 21.1, 29.4, 1.4],
  ["GME", "GameStop", "Specialty Retail", 28.76, 26.53, 16.8, 6.2, 9.8],
  ["HOOD", "Robinhood Markets", "Capital Markets", 49.22, 47.72, 22.1, 8.4, 4.6],
  ["ARM", "Arm Holdings", "Semiconductors", 145.77, 142.44, 8.9, 4.6, 4.3],
  ["AVGO", "Broadcom", "Semiconductors", 226.41, 223.96, 15.4, 12.8, 2.2],
  ["MU", "Micron Technology", "Semiconductors", 103.28, 100.33, 19.7, 11.4, 3.1],
  ["SHOP", "Shopify", "Software", 112.62, 113.85, 6.4, 5.8, 2.7],
  ["NFLX", "Netflix", "Entertainment", 918.40, 906.18, 2.7, 8.1, 1.6],
  ["BA", "Boeing", "Aerospace", 181.36, 179.44, 8.3, 9.7, 2.3],
];

export function createSymbols(): MarketSymbol[] {
  return symbolSeed.map(([symbol, name, sector, price, previousClose, volume, averageVolume, volatility], index) => {
    const random = seededRandom(index * 917 + 42);
    const open = previousClose * (1 + (random() - 0.42) * 0.028);
    const change = ((price - previousClose) / previousClose) * 100;
    const spread = Math.max(0.01, price * (0.00012 + random() * 0.00035));
    const sparkline = Array.from({ length: 24 }, (_, point) => {
      const progress = point / 23;
      return previousClose + (price - previousClose) * progress + Math.sin(point * 0.72 + index) * price * volatility * 0.00065 + (random() - 0.5) * price * 0.0018;
    });
    return {
      symbol, name, sector, price, previousClose, open,
      dayHigh: Math.max(open, price) * (1 + random() * 0.009),
      dayLow: Math.min(open, price) * (1 - random() * 0.009),
      change, volume: volume * 1_000_000, averageVolume: averageVolume * 1_000_000,
      relativeVolume: volume / averageVolume * 1.65,
      float: (85 + random() * 2200) * 1_000_000,
      marketCap: price * (85 + random() * 2200) * 1_000_000,
      shortInterest: 1.2 + random() * 19,
      volatility,
      bid: price - spread / 2, ask: price + spread / 2, spread,
      vwap: (open + price) / 2 * (1 + (random() - 0.5) * 0.002),
      gap: ((open - previousClose) / previousClose) * 100,
      haltRisk: volatility > 7 ? "High" : volatility > 4 ? "Elevated" : "Low",
      sparkline,
    };
  });
}

export function generateCandles(symbol: string, count = 240, startPrice?: number, seedOffset = 0, intervalSeconds = 60) {
  const symbols = createSymbols();
  const base = startPrice ?? symbols.find((item) => item.symbol === symbol)?.price ?? 100;
  const random = seededRandom(hashString(symbol) + seedOffset * 7919);
  const candles = [];
  let last = base * (0.92 + random() * 0.035);
  const drift = (base - last) / count;
  for (let i = 0; i < count; i += 1) {
    const cycle = Math.sin(i / 17) * base * 0.0006 + Math.sin(i / 43) * base * 0.00035;
    const open = last;
    const close = Math.max(1, open + drift + cycle + (random() - 0.485) * base * 0.0038);
    const high = Math.max(open, close) + random() * base * 0.0019;
    const low = Math.min(open, close) - random() * base * 0.0019;
    const volume = Math.round(18_000 + random() * 70_000 + Math.abs(close - open) / base * 8_000_000 + (i % 47 === 0 ? 180_000 : 0));
    candles.push({ time: SESSION_START / 1000 + i * intervalSeconds, open, high, low, close, volume });
    last = close;
  }
  // Anchor the final candle to the underlying snapshot so the first live update
  // extends the current bar instead of introducing an artificial price jump.
  const adjustment = base - last;
  return candles.map((candle, index) => {
    const offset = adjustment * ((index + 1) / count);
    return { ...candle, open: candle.open + offset, high: candle.high + offset, low: candle.low + offset, close: candle.close + offset };
  });
}

const stockAlertTypes: StockAlert["alertType"][] = [
  "Price Spike", "Volume Active", "Usual Suspect", "Opening Range", "Rapid Decline", "Retracement", "Pre-Market",
];

function stockExplanation(type: StockAlert["alertType"], symbol: string, price: number, relativeVolume: number, velocity: number) {
  const direction = type === "Rapid Decline" || type === "Retracement" ? "bearish" : "bullish";
  const reasons: Record<StockAlert["alertType"], string> = {
    "Pre-Market": `${symbol} is trading at an unusual pre-market volume multiple while holding above its prior close.`,
    "Volume Active": `${symbol} crossed its time-of-day volume baseline with price confirmation and persistent bid support.`,
    "Price Spike": `${symbol} moved ${velocity.toFixed(2)}% inside the detection window with accelerating traded value.`,
    "Rapid Decline": `${symbol} lost ${Math.abs(velocity).toFixed(2)}% in the detection window as offer-side liquidity thinned.`,
    "Retracement": `${symbol} retraced a statistically extreme opening move; this is a reversal observation, not a short signal.`,
    "Usual Suspect": `${symbol} matched its recurring intraday expansion pattern and cleared its 20-session activity baseline.`,
    "Opening Range": `${symbol} broke its opening range with a relative-volume expansion and acceptance outside the range.`,
  };
  return {
    direction: direction as "bullish" | "bearish",
    reason: reasons[type],
    evidence: [
      `Relative volume ${relativeVolume.toFixed(2)}× versus time-of-day baseline`,
      `Price velocity ${velocity >= 0 ? "+" : ""}${velocity.toFixed(2)}% over the active window`,
      `Traded value confirms liquidity floor at $${(price * relativeVolume * 1.7).toFixed(1)}M`,
      "No earnings or ex-dividend exclusion in the simulated reference calendar",
    ],
  };
}

export function createStockAlerts(symbols = createSymbols()): StockAlert[] {
  const picks = [4, 18, 3, 11, 5, 19, 10, 1, 12, 20, 0, 13, 8, 23, 21, 6, 22, 14, 2, 24, 9, 15, 25, 16];
  return picks.map((symbolIndex, index) => {
    const symbol = symbols[symbolIndex];
    const alertType = stockAlertTypes[index % stockAlertTypes.length];
    const relativeVolume = 1.6 + ((index * 37) % 80) / 10;
    const velocity = (alertType === "Rapid Decline" || alertType === "Retracement" ? -1 : 1) * (0.7 + ((index * 17) % 54) / 10);
    const explanation = stockExplanation(alertType, symbol.symbol, symbol.price, relativeVolume, velocity);
    const alertPrice = symbol.price * (1 - (index % 4) * 0.0035);
    const high = alertType === "Rapid Decline" ? symbol.price * 1.008 : Math.max(symbol.price, alertPrice) * (1 + (index % 5) * 0.002);
    return {
      id: `sa-${index + 1}`, kind: "stock", symbol: symbol.symbol, alertType,
      direction: explanation.direction, timestamp: SESSION_START + (18 + index * 5) * 60_000,
      alertPrice, last: symbol.price, high, gain: ((high - alertPrice) / alertPrice) * 100,
      score: Math.min(98, Math.round(55 + relativeVolume * 4 + Math.abs(velocity) * 3)),
      status: index < 4 ? "new" : "tracking", session: index === 6 ? "Pre-market" : "Regular",
      relativeVolume, velocity, dollarVolume: symbol.volume * symbol.price, float: symbol.float,
      reason: explanation.reason, evidence: explanation.evidence,
      invalidation: `A sustained move back through $${(symbol.vwap).toFixed(2)} VWAP with relative volume falling below 1.2× invalidates the continuation premise.`,
      pinned: index === 0 || index === 3,
    };
  });
}

const expirations = ["2026-12-24", "2026-12-31", "2027-01-15", "2027-02-19"];
const alertCycle: OptionFlow["alertType"][] = ["Large", "Repeater", "Rapidfire", "Flow", "Swift", "Roulette", "Steady", "Large"];

export function createOptionFlow(symbols = createSymbols()): OptionFlow[] {
  const random = seededRandom(73021);
  return Array.from({ length: 54 }, (_, index) => {
    const symbol = symbols[(index * 7 + 3) % symbols.length];
    const right: "C" | "P" = index % 3 === 0 || index % 7 === 0 ? "P" : "C";
    const execution: OptionFlow["execution"] = index % 5 === 0 ? "BLOCK" : index % 7 === 0 ? "SPLIT" : "SWEEP";
    const side: OptionFlow["side"] = index % 6 === 0 ? "BID" : index % 11 === 0 ? "MID" : index % 13 === 0 ? "ABOVE" : "ASK";
    const bullish = (right === "C" && (side === "ASK" || side === "ABOVE")) || (right === "P" && side === "BID");
    const alertType = alertCycle[index % alertCycle.length];
    const expiration = expirations[index % expirations.length];
    const dte = [0, 7, 22, 57][index % 4];
    const strike = Math.round(symbol.price * (0.86 + random() * 0.27) * 2) / 2;
    const price = Math.max(0.18, Math.abs(symbol.price - strike) * 0.72 + symbol.price * (0.009 + random() * 0.026));
    const size = Math.round(180 + random() * (index % 4 === 0 ? 8800 : 2900));
    const openInterest = Math.round(300 + random() * 8500);
    const volume = size + Math.round(random() * size * 1.8);
    const premium = price * size * 100;
    const volumeOi = volume / openInterest;
    const alertPrice = price * (0.96 + random() * 0.025);
    const high = price * (1 + random() * 0.16);
    const score = Math.min(99, Math.round(51 + Math.min(20, premium / 100_000) + Math.min(18, volumeOi * 4) + (execution === "SWEEP" ? 7 : 0)));
    return {
      id: `of-${index + 1}`, kind: "option", symbol: symbol.symbol,
      timestamp: SESSION_START + (24 + index * 3) * 60_000, expiration, strike, right, side, execution,
      alertType, direction: bullish ? "bullish" : "bearish", price, alertPrice, last: price, high,
      gain: ((high - alertPrice) / alertPrice) * 100, size, premium, volume, openInterest,
      oiChange: Math.round((random() - 0.25) * openInterest * 0.4), volumeOi,
      impliedVolatility: 22 + random() * 96, delta: (right === "C" ? 1 : -1) * (0.18 + random() * 0.67),
      gamma: random() * 0.075, theta: -(0.015 + random() * 0.22), spot: symbol.price, dte, score,
      status: index < 5 ? "new" : "tracking",
      reason: `${execution === "SWEEP" ? "Aggressive intermarket sweep" : "Large negotiated print"}: ${size.toLocaleString()} ${right === "C" ? "calls" : "puts"} traded ${side === "BID" ? "at the bid" : side === "MID" ? "inside the spread" : "at or above the ask"}.`,
      evidence: [
        `$${(premium / 1_000_000).toFixed(2)}M notional premium across ${execution === "SWEEP" ? 3 + (index % 7) : 1} venue${execution === "SWEEP" ? "s" : ""}`,
        `Volume/OI ${volumeOi.toFixed(2)}× · ${volume.toLocaleString()} contracts versus ${openInterest.toLocaleString()} opening OI`,
        `${dte} DTE · ${impliedVolatilityLabel(22 + index * 1.37)} IV · delta ${(right === "C" ? 1 : -1) * (0.18 + (index % 60) / 100) >= 0 ? "" : ""}${((right === "C" ? 1 : -1) * (0.18 + (index % 60) / 100)).toFixed(2)}`,
        alertType === "Roulette" ? "Current-week expiration: elevated gamma and decay risk" : `${alertType} clustering rule satisfied in the active detection window`,
      ],
      invalidation: `Treat the directional premise as weakened if ${symbol.symbol} loses $${(symbol.vwap).toFixed(2)} and subsequent prints flip to the opposite side of the spread.`,
      pinned: index === 2 || index === 9,
      late: index % 19 === 0, cancelled: false,
    };
  });
}

function impliedVolatilityLabel(value: number) {
  return `${value.toFixed(1)}%`;
}

export function createDarkPoolPrints(symbols = createSymbols()): DarkPoolPrint[] {
  const random = seededRandom(90811);
  const venues = ["UBSA", "MSPL", "SGMT", "JPBX", "CDED", "XOFF"];
  const liquid = [0, 1, 2, 3, 5, 10, 15, 16, 17, 19];
  return Array.from({ length: 64 }, (_, index) => {
    const symbolIndex = index % 2 === 0 ? liquid[(index / 2) % liquid.length] : (index * 5 + 1) % symbols.length;
    const symbol = symbols[symbolIndex];
    const size = Math.round((15_000 + random() * 1_450_000) / 100) * 100;
    const price = symbol.price * (0.994 + random() * 0.012);
    const locationIndex = index % 5;
    const locations: DarkPoolPrint["priceLocation"][] = ["Above ask", "At ask", "Inside spread", "At bid", "Below bid"];
    return {
      id: `dp-${index + 1}`, symbol: symbol.symbol, timestamp: SESSION_START + (32 + index * 6) * 60_000,
      price, size, notional: price * size, venue: venues[index % venues.length],
      condition: index % 13 === 0 ? "Late" : index % 17 === 0 ? "Out of sequence" : "Regular",
      premiumRank: Math.round(60 + random() * 40), volumePercent: size / symbol.volume * 100,
      priceLocation: locations[locationIndex], direction: locationIndex < 2 ? "bullish" : locationIndex > 2 ? "bearish" : "neutral",
    };
  });
}

const headlines: Array<[string, NewsItem["category"], NewsItem["sentiment"], string, string]> = [
  ["NVDA", "Product", "bullish", "Next-generation accelerator supply checks point to stronger hyperscaler demand", "Simulated scenario: channel checks suggest improved rack availability and a firmer second-half delivery schedule."],
  ["TSLA", "Analyst", "bearish", "Margin assumptions trimmed as regional incentive pressure persists", "Simulated scenario: a sell-side desk lowers near-term automotive gross-margin expectations while leaving delivery estimates unchanged."],
  ["PLTR", "M&A", "bullish", "Commercial platform expansion wins a new multi-year enterprise deployment", "Simulated scenario: the disclosed rollout expands an initial pilot across additional operating regions."],
  ["SMCI", "SEC", "neutral", "Company files updated risk factors around supply-chain concentration", "Simulated scenario: the filing updates supplier language without changing previously reported financial guidance."],
  ["MARA", "Macro", "bullish", "Digital-asset miners catch a bid as network economics improve", "Simulated scenario: higher underlying asset prices and stable power costs lift sensitivity across the mining cohort."],
  ["AAPL", "Product", "neutral", "Supply-chain checks frame a measured start to the next device cycle", "Simulated scenario: initial build plans remain within the range expected by consensus models."],
  ["AMD", "Analyst", "bullish", "Server share thesis reiterated after distributor inventory normalizes", "Simulated scenario: analysts cite improved inventory days and a richer server mix."],
  ["COIN", "Macro", "bullish", "Trading venues benefit from a broad increase in digital-asset volumes", "Simulated scenario: spot and derivatives activity rise together, improving transaction-revenue sensitivity."],
  ["MSFT", "Earnings", "neutral", "Cloud capacity commentary becomes the key variable for the next print", "Simulated scenario: investors focus on capacity conversion and capital intensity rather than headline revenue."],
  ["RIVN", "Earnings", "bearish", "Production ramp scrutiny increases ahead of the next delivery update", "Simulated scenario: the market focuses on cash burn and manufacturing execution."],
  ["SPY", "Macro", "neutral", "Rates volatility keeps index traders focused on the opening range", "Simulated scenario: a compressed economic calendar shifts attention to positioning and liquidity."],
  ["GME", "Analyst", "neutral", "High short interest amplifies an otherwise routine session", "Simulated scenario: positioning data, not a new fundamental disclosure, explains the rise in expected range."],
];

export function createNews(): NewsItem[] {
  return headlines.map(([symbol, category, sentiment, headline, summary], index) => ({
    id: `news-${index + 1}`, symbol, category, sentiment, headline, summary,
    source: ["SignalForge Newswire", "Desk Research", "Filing Monitor", "Macro Desk"][index % 4],
    timestamp: SESSION_START + (11 + index * 13) * 60_000,
    relevance: Math.round(68 + ((index * 17) % 31)),
  }));
}

export const sectorPerformance = [
  { sector: "Semiconductors", change: 2.84, flow: 84.2 },
  { sector: "Software", change: 1.37, flow: 42.8 },
  { sector: "Capital Markets", change: 3.16, flow: 67.4 },
  { sector: "Automobiles", change: -0.92, flow: -28.6 },
  { sector: "Retail", change: 0.48, flow: 12.1 },
  { sector: "Hardware", change: 0.76, flow: 19.3 },
  { sector: "Consumer Finance", change: 1.82, flow: 22.7 },
  { sector: "Index ETF", change: 0.41, flow: 8.4 },
];
