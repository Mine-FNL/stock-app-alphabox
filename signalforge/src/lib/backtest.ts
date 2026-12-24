import type { BacktestConfig, BacktestResult, BacktestTrade, Candle, Strategy } from "@/types/market";

export const STRATEGIES: Strategy[] = ["Momentum breakout", "Pullback in an uptrend", "Relative strength"];

export const defaultBacktestConfig: BacktestConfig = {
  name: "Momentum breakout · liquid leaders",
  strategy: "Momentum breakout",
  universe: ["NVDA", "MSFT", "AAPL", "AMZN", "META", "GOOGL"],
  days: 252,
  lookback: 20,
  minRelativeVolume: 1.5,
  minMove: 1,
  stopLoss: 4,
  target: 8,
  maxHold: 20,
  startingCapital: 100_000,
  riskPerTrade: 1,
  slippagePct: 0.05,
  commission: 1,
};

export interface BacktestData {
  bars: Record<string, Candle[]>;
  benchmark?: Candle[];
}

interface Position {
  symbol: string;
  side: "LONG" | "SHORT";
  direction: 1 | -1;
  entry: number;
  entryIndex: number;
  entryDate: string;
  quantity: number;
  stop: number;
  target: number;
  barsHeld: number;
}

function mean(values: number[]) {
  return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0;
}

function averageVolume(series: Candle[], index: number, period = 20) {
  if (index < period) return 0;
  return mean(series.slice(index - period, index).map((bar) => bar.volume));
}

function evaluateSignal(
  strategy: Strategy,
  series: Candle[],
  index: number,
  config: BacktestConfig,
  benchmark: Map<string, number> | null,
  benchmarkDates: string[] | null,
): { side: "LONG" | "SHORT"; strength: number } | null {
  const bar = series[index];
  if (!bar || index < 1) return null;
  const volumeBase = averageVolume(series, index, 20);
  const volumeOk = volumeBase > 0 && bar.volume >= config.minRelativeVolume * volumeBase;
  const threshold = config.minMove / 100;

  if (strategy === "Momentum breakout") {
    const lookback = Math.max(2, Math.round(config.lookback));
    if (index < lookback + 1) return null;
    const prior = series.slice(index - lookback, index);
    const priorHigh = Math.max(...prior.map((item) => item.high));
    const priorLow = Math.min(...prior.map((item) => item.low));
    if (bar.close >= priorHigh * (1 + threshold) && volumeOk) {
      return { side: "LONG", strength: bar.close / priorHigh - 1 };
    }
    if (bar.close <= priorLow * (1 - threshold) && volumeOk) {
      return { side: "SHORT", strength: priorLow / bar.close - 1 };
    }
    return null;
  }

  if (strategy === "Pullback in an uptrend") {
    if (index < 200 || index < 6) return null;
    const average200 = mean(series.slice(index - 200, index).map((item) => item.close));
    const prior5 = series[index - 5].close;
    const move5 = prior5 > 0 ? bar.close / prior5 - 1 : 0;
    if (bar.close > average200 && move5 <= -threshold && volumeOk) {
      return { side: "LONG", strength: -move5 };
    }
    return null;
  }

  if (strategy === "Relative strength") {
    if (!benchmark || !benchmarkDates || index < 61) return null;
    const dateIndex = benchmarkDates.indexOf(bar.time);
    if (dateIndex < 60) return null;
    const benchNow = benchmark.get(bar.time);
    const benchThen = benchmark.get(benchmarkDates[dateIndex - 60]);
    const stockThen = series[index - 60]?.close;
    if (benchNow == null || benchThen == null || !stockThen) return null;
    const stockReturn = bar.close / stockThen - 1;
    const benchReturn = benchNow / benchThen - 1;
    const priorHigh = Math.max(...series.slice(index - 20, index).map((item) => item.high));
    if (stockReturn - benchReturn >= threshold && bar.close >= priorHigh && volumeOk) {
      return { side: "LONG", strength: stockReturn - benchReturn };
    }
    return null;
  }

  return null;
}

export function runBacktest(input: BacktestConfig, data: BacktestData): BacktestResult {
  const config: BacktestConfig = {
    ...input,
    universe: input.universe.map((item) => item.trim().toUpperCase()).filter(Boolean),
  };
  const symbols = config.universe.filter((symbol) => (data.bars[symbol] || []).length > 1);
  const seriesBySymbol = new Map<string, Candle[]>();
  const indexBySymbol = new Map<string, Map<string, number>>();
  const allDates = new Set<string>();
  for (const symbol of symbols) {
    const series = (data.bars[symbol] || []).filter((bar) => Number.isFinite(bar.close) && bar.close > 0);
    seriesBySymbol.set(symbol, series);
    indexBySymbol.set(symbol, new Map(series.map((bar, index) => [bar.time, index])));
    for (const bar of series) allDates.add(bar.time);
  }
  const sortedDates = Array.from(allDates).sort();
  const evaluationDates = sortedDates.slice(-Math.max(1, Math.round(config.days)));
  const startDate = evaluationDates[0];

  const benchmark = data.benchmark && data.benchmark.length
    ? { dates: data.benchmark.map((bar) => bar.time), map: new Map(data.benchmark.map((bar) => [bar.time, bar.close])) }
    : null;

  const trades: BacktestTrade[] = [];
  const open = new Map<string, Position>();
  let equity = config.startingCapital;
  let barsInMarket = 0;
  let availableBars = 0;

  for (const date of evaluationDates) {
    let symbolsToday = 0;
    for (const symbol of symbols) {
      const indexMap = indexBySymbol.get(symbol)!;
      const series = seriesBySymbol.get(symbol)!;
      const index = indexMap.get(date);
      if (index == null) continue;
      symbolsToday += 1;
      const bar = series[index];

      const position = open.get(symbol);
      if (position) {
        position.barsHeld += 1;
        barsInMarket += 1;
        const direction = position.direction;
        const stopHit = direction === 1 ? bar.low <= position.stop : bar.high >= position.stop;
        const targetHit = direction === 1 ? bar.high >= position.target : bar.low <= position.target;
        let exit: number | null = null;
        let reason: BacktestTrade["exitReason"] | null = null;
        if (stopHit) {
          exit = position.stop;
          reason = "Stop";
        } else if (targetHit) {
          exit = position.target;
          reason = "Target";
        } else if (position.barsHeld >= config.maxHold) {
          exit = bar.close;
          reason = "Time";
        } else if (date === evaluationDates[evaluationDates.length - 1]) {
          exit = bar.close;
          reason = "End of data";
        }
        if (exit != null && reason) {
          const pnl = (exit - position.entry) * direction * position.quantity - config.commission * 2;
          equity += pnl;
          trades.push({
            id: `${symbol}-${position.entryDate}-${position.side}`,
            symbol,
            entryDate: position.entryDate,
            exitDate: date,
            side: position.side,
            entry: position.entry,
            exit,
            quantity: position.quantity,
            pnl,
            returnPct: ((exit - position.entry) / position.entry) * direction * 100,
            barsHeld: position.barsHeld,
            exitReason: reason,
          });
          open.delete(symbol);
        }
        continue;
      }

      if (index < 1 || series[index - 1].time < startDate) continue;
      const signalBarIndex = index - 1;
      const signal = evaluateSignal(config.strategy, series, signalBarIndex, config, benchmark?.map ?? null, benchmark?.dates ?? null);
      if (!signal) continue;
      const direction: 1 | -1 = signal.side === "LONG" ? 1 : -1;
      const rawEntry = bar.open;
      if (!Number.isFinite(rawEntry) || rawEntry <= 0) continue;
      const entry = rawEntry * (1 + direction * config.slippagePct / 100);
      const stopDistance = entry * config.stopLoss / 100;
      if (stopDistance <= 0) continue;
      const riskBudget = equity * config.riskPerTrade / 100;
      const riskQuantity = Math.floor(riskBudget / stopDistance);
      const equityCap = Math.floor((equity * 0.95) / entry);
      const quantity = Math.max(0, Math.min(riskQuantity, equityCap));
      if (quantity === 0) continue;
      open.set(symbol, {
        symbol,
        side: signal.side,
        direction,
        entry,
        entryIndex: index,
        entryDate: date,
        quantity,
        stop: entry - direction * stopDistance,
        target: entry + direction * entry * config.target / 100,
        barsHeld: 0,
      });
    }
    availableBars += symbolsToday;
  }

  const equityCurve: BacktestResult["equity"] = [{ trade: 0, equity: config.startingCapital, drawdown: 0 }];
  let running = config.startingCapital;
  let peak = running;
  let maxDrawdown = 0;
  trades.forEach((trade, index) => {
    running += trade.pnl;
    peak = Math.max(peak, running);
    const drawdown = peak > 0 ? ((peak - running) / peak) * 100 : 0;
    maxDrawdown = Math.max(maxDrawdown, drawdown);
    equityCurve.push({ trade: index + 1, equity: running, drawdown });
  });

  const wins = trades.filter((trade) => trade.pnl > 0);
  const losses = trades.filter((trade) => trade.pnl < 0);
  const grossProfit = wins.reduce((sum, trade) => sum + trade.pnl, 0);
  const grossLoss = Math.abs(losses.reduce((sum, trade) => sum + trade.pnl, 0));
  const returns = trades.map((trade) => trade.returnPct);
  const meanReturn = returns.length ? mean(returns) : 0;
  const standardDeviation = returns.length
    ? Math.sqrt(mean(returns.map((value) => (value - meanReturn) ** 2)))
    : 0;
  const netPnl = equity - config.startingCapital;

  return {
    config,
    generatedAt: Date.now(),
    trades,
    equity: equityCurve,
    stats: {
      netPnl,
      returnPct: (netPnl / config.startingCapital) * 100,
      winRate: trades.length ? (wins.length / trades.length) * 100 : null,
      profitFactor: grossLoss > 0 ? grossProfit / grossLoss : null,
      expectancy: trades.length ? netPnl / trades.length : null,
      maxDrawdown,
      sharpe: trades.length > 1 && standardDeviation > 0 ? (meanReturn / standardDeviation) * Math.sqrt(trades.length) : null,
      totalTrades: trades.length,
      averageHold: trades.length ? mean(trades.map((trade) => trade.barsHeld)) : null,
      exposure: availableBars > 0 ? Math.min(100, (barsInMarket / availableBars) * 100) : 0,
    },
  };
}
