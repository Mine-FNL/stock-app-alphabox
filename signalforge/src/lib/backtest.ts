import { generateCandles, hashString, seededRandom } from "./market-data";
import type { BacktestConfig, BacktestResult, BacktestTrade, Candle } from "@/types/market";

export const defaultBacktestConfig: BacktestConfig = {
  name: "Opening momentum · quality filter",
  strategy: "Stock momentum",
  universe: ["NVDA", "AMD", "PLTR", "TSLA", "COIN", "MARA", "SMCI", "HOOD"],
  days: 20,
  minRelativeVolume: 2.2,
  minVelocity: 0.65,
  minPremium: 250_000,
  stopLoss: 1.4,
  target: 2.8,
  maxHold: 24,
  startingCapital: 100_000,
  riskPerTrade: 0.75,
  slippage: 0.04,
  commission: 1,
};

function average(values: number[]) {
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0;
}

function relativeVolume(candles: Candle[], index: number) {
  const start = Math.max(0, index - 20);
  const baseline = average(candles.slice(start, index).map((candle) => candle.volume));
  return baseline ? candles[index].volume / baseline : 0;
}

function evaluateEntry(config: BacktestConfig, candles: Candle[], index: number, random: () => number) {
  if (index < 22) return null;
  const lookback = config.strategy === "Sweep continuation" ? 5 : 10;
  const velocity = ((candles[index].close - candles[index - lookback].close) / candles[index - lookback].close) * 100;
  const rvol = relativeVolume(candles, index);
  const price = candles[index].close;
  const burst = candles[index].volume > candles[index - 1].volume * 1.12;
  const syntheticPremium = candles[index].volume * price * (0.08 + random() * 0.15);
  let triggered = false;
  if (config.strategy === "Stock momentum") {
    triggered = rvol >= config.minRelativeVolume && Math.abs(velocity) >= config.minVelocity && burst;
  } else if (config.strategy === "Sweep continuation") {
    triggered = rvol >= config.minRelativeVolume * 0.8 && Math.abs(velocity) >= config.minVelocity * 0.7 && syntheticPremium >= config.minPremium;
  } else {
    const midpoint = (candles[index].high + candles[index].low + candles[index].close) / 3;
    triggered = rvol >= config.minRelativeVolume * 0.9 && Math.abs(velocity) >= config.minVelocity * 0.55 && Math.abs(price - midpoint) / price > 0.0004;
  }
  if (!triggered) return null;
  return {
    side: (velocity >= 0 ? "LONG" : "SHORT") as "LONG" | "SHORT",
    score: Math.min(99, Math.round(50 + rvol * 8 + Math.abs(velocity) * 9)),
  };
}

export function runBacktest(input: BacktestConfig): BacktestResult {
  const config = { ...input, universe: input.universe.length ? input.universe : ["SPY"] };
  const trades: BacktestTrade[] = [];
  const random = seededRandom(hashString(JSON.stringify(config)));
  let equity = config.startingCapital;
  let totalBarsHeld = 0;
  let availableBars = 0;

  for (let day = 0; day < config.days; day += 1) {
    for (const symbol of config.universe) {
      const candles = generateCandles(symbol, 100, undefined, day + 101, 300);
      availableBars += candles.length - 22;
      let lastEntry = -30;
      for (let index = 22; index < candles.length - 2; index += 1) {
        if (index - lastEntry < config.maxHold + 5) continue;
        const signal = evaluateEntry(config, candles, index, random);
        if (!signal) continue;
        lastEntry = index;
        const entryIndex = index + 1;
        const direction = signal.side === "LONG" ? 1 : -1;
        const rawEntry = candles[entryIndex].open;
        const entry = rawEntry * (1 + direction * config.slippage / 100);
        const stopDistance = entry * config.stopLoss / 100;
        const riskBudget = equity * config.riskPerTrade / 100;
        const riskQuantity = Math.floor(riskBudget / Math.max(0.01, stopDistance));
        const leverageCap = Math.floor((equity * 0.95) / Math.max(0.01, entry));
        const quantity = Math.max(0, Math.min(riskQuantity, leverageCap));
        if (quantity === 0) continue;
        let exitIndex = Math.min(candles.length - 1, entryIndex + config.maxHold);
        let exitReason: BacktestTrade["exitReason"] = "Time";
        let rawExit = candles[exitIndex].close;
        for (let bar = entryIndex; bar <= Math.min(candles.length - 1, entryIndex + config.maxHold); bar += 1) {
          const candle = candles[bar];
          const stopPrice = entry - direction * stopDistance;
          const targetPrice = entry + direction * entry * config.target / 100;
          const stopHit = direction === 1 ? candle.low <= stopPrice : candle.high >= stopPrice;
          const targetHit = direction === 1 ? candle.high >= targetPrice : candle.low <= targetPrice;
          if (stopHit) {
            exitIndex = bar;
            rawExit = stopPrice;
            exitReason = "Stop";
            break;
          }
          if (targetHit) {
            exitIndex = bar;
            rawExit = targetPrice;
            exitReason = "Target";
            break;
          }
          if (bar === candles.length - 1) exitReason = "Close";
        }
        const exit = rawExit * (1 - direction * config.slippage / 100);
        const pnl = (exit - entry) * direction * quantity - config.commission * 2;
        equity += pnl;
        totalBarsHeld += exitIndex - entryIndex + 1;
        trades.push({
          id: `bt-${day}-${symbol}-${index}`, symbol, day: day + 1,
          entryTime: candles[entryIndex].time, exitTime: candles[exitIndex].time,
          side: signal.side, entry, exit, quantity, pnl,
          returnPct: ((exit - entry) / entry) * direction * 100,
          exitReason, barsHeld: exitIndex - entryIndex + 1, score: signal.score,
        });
        index = exitIndex;
      }
    }
  }

  let running = config.startingCapital;
  let peak = running;
  let maxDrawdown = 0;
  const equityCurve = [{ trade: 0, equity: running, drawdown: 0 }];
  trades.forEach((trade, index) => {
    running += trade.pnl;
    peak = Math.max(peak, running);
    const drawdown = peak ? ((peak - running) / peak) * 100 : 0;
    maxDrawdown = Math.max(maxDrawdown, drawdown);
    equityCurve.push({ trade: index + 1, equity: running, drawdown });
  });
  const wins = trades.filter((trade) => trade.pnl > 0);
  const losses = trades.filter((trade) => trade.pnl < 0);
  const grossProfit = wins.reduce((sum, trade) => sum + trade.pnl, 0);
  const grossLoss = Math.abs(losses.reduce((sum, trade) => sum + trade.pnl, 0));
  const returns = trades.map((trade) => trade.returnPct);
  const mean = average(returns);
  const standardDeviation = Math.sqrt(average(returns.map((value) => (value - mean) ** 2)));
  return {
    config: { ...config },
    generatedAt: Date.now(), trades, equity: equityCurve,
    stats: {
      netPnl: equity - config.startingCapital,
      returnPct: ((equity - config.startingCapital) / config.startingCapital) * 100,
      winRate: trades.length ? wins.length / trades.length * 100 : 0,
      profitFactor: grossLoss ? grossProfit / grossLoss : grossProfit > 0 ? 99 : 0,
      expectancy: average(trades.map((trade) => trade.pnl)),
      maxDrawdown,
      sharpe: standardDeviation ? mean / standardDeviation * Math.sqrt(trades.length) : 0,
      totalTrades: trades.length,
      averageHold: average(trades.map((trade) => trade.barsHeld)),
      exposure: availableBars ? Math.min(100, totalBarsHeld / availableBars * 100) : 0,
    },
  };
}
