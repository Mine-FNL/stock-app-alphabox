import { describe, expect, it } from "vitest";
import { defaultBacktestConfig, runBacktest } from "./backtest";
import { createOptionFlow, createStockAlerts, createSymbols, generateCandles } from "./market-data";

 describe("market simulation invariants", () => {
  it("builds a deterministic, internally consistent tape", () => {
    const symbols = createSymbols();
    const options = createOptionFlow(symbols);
    const stocks = createStockAlerts(symbols);
    expect(symbols).toHaveLength(26);
    expect(options.length).toBeGreaterThan(40);
    expect(stocks.length).toBeGreaterThan(20);
    for (const flow of options) {
      expect(flow.premium).toBeCloseTo(flow.price * flow.size * 100, 6);
      expect(flow.volumeOi).toBeCloseTo(flow.volume / flow.openInterest, 6);
      expect(flow.high).toBeGreaterThanOrEqual(flow.alertPrice);
      expect(flow.score).toBeGreaterThanOrEqual(0);
      expect(flow.score).toBeLessThanOrEqual(100);
    }
  });

  it("generates ordered OHLC candles with valid ranges", () => {
    const candles = generateCandles("NVDA", 120);
    expect(candles).toHaveLength(120);
    expect(candles.at(-1)?.close).toBeCloseTo(createSymbols().find((item) => item.symbol === "NVDA")!.price, 6);
    candles.forEach((candle, index) => {
      expect(candle.high).toBeGreaterThanOrEqual(Math.max(candle.open, candle.close));
      expect(candle.low).toBeLessThanOrEqual(Math.min(candle.open, candle.close));
      expect(candle.volume).toBeGreaterThan(0);
      if (index) expect(candle.time).toBeGreaterThan(candles[index - 1].time);
    });
  });
});

describe("backtest execution", () => {
  it("executes a complete, deterministic trade ledger", () => {
    const first = runBacktest(defaultBacktestConfig);
    const second = runBacktest(defaultBacktestConfig);
    expect(first.trades.length).toBeGreaterThan(0);
    expect(first.trades).toEqual(second.trades);
    expect(first.stats).toEqual(second.stats);
    expect(first.equity.at(-1)?.equity).toBeCloseTo(defaultBacktestConfig.startingCapital + first.stats.netPnl, 6);
  });

  it("keeps position quantity within the risk and equity constraints", () => {
    const result = runBacktest(defaultBacktestConfig);
    result.trades.forEach((trade, index) => {
      const accountEquity = result.equity[index].equity;
      const unitRisk = trade.entry * result.config.stopLoss / 100;
      expect(trade.quantity).toBeGreaterThan(0);
      expect(trade.entry * trade.quantity).toBeLessThanOrEqual(accountEquity * 0.96);
      expect(unitRisk * trade.quantity).toBeLessThanOrEqual(accountEquity * result.config.riskPerTrade / 100 * 1.01);
      expect(trade.exitTime).toBeGreaterThanOrEqual(trade.entryTime);
    });
  });

  it("applies commission and supports all strategy families", () => {
    const base = runBacktest({ ...defaultBacktestConfig, commission: 0 });
    const charged = runBacktest({ ...defaultBacktestConfig, commission: 3 });
    expect(charged.stats.netPnl).toBeLessThan(base.stats.netPnl);
    for (const strategy of ["Stock momentum", "Sweep continuation", "Dark pool reaction"] as const) {
      const result = runBacktest({ ...defaultBacktestConfig, strategy });
      expect(result.stats.totalTrades).toBe(result.trades.length);
      expect(Number.isFinite(result.stats.maxDrawdown)).toBe(true);
      expect(Number.isFinite(result.stats.sharpe)).toBe(true);
    }
  });
});
