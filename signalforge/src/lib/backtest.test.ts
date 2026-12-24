import { describe, expect, it } from "vitest";
import { defaultBacktestConfig, runBacktest, type BacktestData } from "./backtest";
import type { BacktestConfig, Candle } from "@/types/market";

function dates(count: number, start = 0) {
  const out: string[] = [];
  const base = Date.UTC(2025, 0, 1);
  for (let i = 0; i < count; i += 1) out.push(new Date(base + (start + i) * 864e5).toISOString().slice(0, 10));
  return out;
}

function bar(time: string, close: number, volume: number, spread = 1): Candle {
  return { time, open: close, high: close + spread, low: close - spread, close, volume };
}

function breakoutBars(): Candle[] {
  const times = dates(30);
  const bars: Candle[] = [];
  for (let i = 0; i < 25; i += 1) bars.push(bar(times[i], 100, 1000));
  bars.push({ time: times[25], open: 106, high: 111, low: 105, close: 110, volume: 5000 });
  bars.push({ time: times[26], open: 112, high: 116, low: 111, close: 115, volume: 1200 });
  bars.push({ time: times[27], open: 115, high: 130, low: 114, close: 125, volume: 1200 });
  bars.push({ time: times[28], open: 125, high: 126, low: 124, close: 125, volume: 1200 });
  bars.push({ time: times[29], open: 125, high: 126, low: 124, close: 125, volume: 1200 });
  return bars;
}

const baseConfig: BacktestConfig = {
  ...defaultBacktestConfig,
  universe: ["TEST"],
  days: 30,
  lookback: 20,
  minRelativeVolume: 1.5,
  minMove: 1,
  stopLoss: 4,
  target: 8,
  maxHold: 10,
  startingCapital: 100_000,
  riskPerTrade: 1,
  slippagePct: 0.05,
  commission: 1,
};

describe("runBacktest on stored daily bars", () => {
  it("signals at the close and enters at the next day's open with slippage", () => {
    const result = runBacktest(baseConfig, { bars: { TEST: breakoutBars() } });
    expect(result.trades).toHaveLength(1);
    const trade = result.trades[0];
    expect(trade.entryDate).toBe(dates(30)[26]);
    expect(trade.entry).toBeCloseTo(112 * 1.0005, 6);
    expect(trade.side).toBe("LONG");
    expect(trade.exitDate).toBe(dates(30)[27]);
    expect(trade.exitReason).toBe("Target");
    expect(trade.exit).toBeCloseTo(trade.entry * 1.08, 6);
  });

  it("sizes each position by the risk budget and never more than 95% of equity", () => {
    const result = runBacktest(baseConfig, { bars: { TEST: breakoutBars() } });
    const trade = result.trades[0];
    const entryEquity = baseConfig.startingCapital;
    const stopDistance = trade.entry * baseConfig.stopLoss / 100;
    expect(trade.quantity).toBeGreaterThan(0);
    expect(trade.quantity * stopDistance).toBeLessThanOrEqual(entryEquity * baseConfig.riskPerTrade / 100 * 1.000001);
    expect(trade.quantity * trade.entry).toBeLessThanOrEqual(entryEquity * 0.95);
    expect(trade.pnl).toBeCloseTo((trade.exit - trade.entry) * trade.quantity - 2 * baseConfig.commission, 6);
  });

  it("is deterministic for the same inputs", () => {
    const first = runBacktest(baseConfig, { bars: { TEST: breakoutBars() } });
    const second = runBacktest(baseConfig, { bars: { TEST: breakoutBars() } });
    expect(first.trades).toEqual(second.trades);
    expect(first.stats).toEqual(second.stats);
    expect(first.equity.at(-1)?.equity).toBeCloseTo(baseConfig.startingCapital + first.stats.netPnl, 6);
  });

  it("takes the stop first when a bar touches both the stop and the target", () => {
    const bars = breakoutBars();
    bars[27] = { time: bars[27].time, open: 115, high: 200, low: 100, close: 150, volume: 1200 };
    const result = runBacktest(baseConfig, { bars: { TEST: bars } });
    const trade = result.trades[0];
    expect(trade.exitReason).toBe("Stop");
    expect(trade.exit).toBeCloseTo(trade.entry * 0.96, 6);
    expect(trade.pnl).toBeLessThan(0);
  });

  it("charges commission on both sides", () => {
    const free = runBacktest({ ...baseConfig, commission: 0 }, { bars: { TEST: breakoutBars() } });
    const charged = runBacktest({ ...baseConfig, commission: 5 }, { bars: { TEST: breakoutBars() } });
    const trade = charged.trades[0];
    expect(charged.stats.netPnl).toBeCloseTo(free.stats.netPnl - 2 * 5, 6);
    expect(trade.quantity).toBe(charged.trades[0].quantity);
  });

  it("shortens a breakdown with a short trade and covers at the target", () => {
    const times = dates(30);
    const bars: Candle[] = [];
    for (let i = 0; i < 25; i += 1) bars.push(bar(times[i], 100, 1000));
    bars.push({ time: times[25], open: 95, high: 95, low: 88, close: 90, volume: 5000 });
    bars.push({ time: times[26], open: 88, high: 89, low: 80, close: 81, volume: 1200 });
    bars.push({ time: times[27], open: 81, high: 82, low: 70, close: 75, volume: 1200 });
    bars.push({ time: times[28], open: 75, high: 76, low: 74, close: 75, volume: 1200 });
    bars.push({ time: times[29], open: 75, high: 76, low: 74, close: 75, volume: 1200 });
    const result = runBacktest(baseConfig, { bars: { TEST: bars } });
    expect(result.trades).toHaveLength(1);
    const trade = result.trades[0];
    expect(trade.side).toBe("SHORT");
    expect(trade.entry).toBeCloseTo(88 * (1 - 0.0005), 6);
    expect(trade.exitReason).toBe("Target");
    expect(trade.pnl).toBeGreaterThan(0);
  });

  it("finds a pullback in an uptrend", () => {
    const times = dates(212);
    const bars: Candle[] = [];
    for (let i = 0; i < 200; i += 1) bars.push(bar(times[i], 50 + i * 0.25, 1000));
    // Five days down from 100 to 94: about -6% over five days, still far above the 200-day average.
    const drops = [99, 98, 97, 96, 94];
    drops.forEach((close, i) => bars.push({ time: times[200 + i], open: close + 0.5, high: close + 0.6, low: close - 0.5, close, volume: i === drops.length - 1 ? 4000 : 1000 }));
    bars.push({ time: times[205], open: 95, high: 104, low: 94.5, close: 103, volume: 1000 });
    for (let i = 206; i < 212; i += 1) bars.push(bar(times[i], 103, 1000));
    const config: BacktestConfig = { ...baseConfig, strategy: "Pullback in an uptrend", days: 12, minMove: 3, minRelativeVolume: 1.5, target: 5, maxHold: 5 };
    const result = runBacktest(config, { bars: { TEST: bars } });
    expect(result.trades.length).toBeGreaterThan(0);
    expect(result.trades[0].entryDate).toBe(times[205]);
    expect(result.trades[0].side).toBe("LONG");
  });

  it("finds a relative strength breakout against the benchmark", () => {
    const times = dates(70);
    const stock: Candle[] = [];
    const bench: Candle[] = [];
    for (let i = 0; i < 66; i += 1) {
      const stockClose = 100 + i * 0.2;
      const benchClose = 100 + i * 0.02;
      stock.push({ time: times[i], open: stockClose, high: stockClose + 0.1, low: stockClose - 0.1, close: stockClose, volume: i === 65 ? 5000 : 1000 });
      bench.push({ time: times[i], open: benchClose, high: benchClose, low: benchClose, close: benchClose, volume: 0 });
    }
    stock.push({ time: times[66], open: 113.5, high: 118, low: 113, close: 117, volume: 1000 });
    stock.push({ time: times[67], open: 117, high: 128, low: 116, close: 126, volume: 1000 });
    stock.push({ time: times[68], open: 126, high: 127, low: 125, close: 126, volume: 1000 });
    stock.push({ time: times[69], open: 126, high: 127, low: 125, close: 126, volume: 1000 });
    bench.push({ time: times[66], open: 101.4, high: 101.4, low: 101.4, close: 101.4, volume: 0 });
    bench.push({ time: times[67], open: 101.4, high: 101.4, low: 101.4, close: 101.4, volume: 0 });
    bench.push({ time: times[68], open: 101.4, high: 101.4, low: 101.4, close: 101.4, volume: 0 });
    bench.push({ time: times[69], open: 101.4, high: 101.4, low: 101.4, close: 101.4, volume: 0 });
    const config: BacktestConfig = { ...baseConfig, strategy: "Relative strength", days: 20, minMove: 5, minRelativeVolume: 1.5, target: 5, maxHold: 5 };
    const data: BacktestData = { bars: { TEST: stock }, benchmark: bench };
    const result = runBacktest(config, data);
    expect(result.trades.length).toBeGreaterThan(0);
    expect(result.trades[0].entryDate).toBe(times[66]);
  });

  it("reports missing figures as null and makes no trades when no bars are supplied", () => {
    const result = runBacktest(baseConfig, { bars: {} });
    expect(result.trades).toEqual([]);
    expect(result.stats.totalTrades).toBe(0);
    expect(result.stats.netPnl).toBe(0);
    expect(result.stats.winRate).toBeNull();
    expect(result.stats.profitFactor).toBeNull();
    expect(result.stats.sharpe).toBeNull();
    expect(result.stats.averageHold).toBeNull();
    expect(result.equity).toEqual([{ trade: 0, equity: baseConfig.startingCapital, drawdown: 0 }]);
  });
});
