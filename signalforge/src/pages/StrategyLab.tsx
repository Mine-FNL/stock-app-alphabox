import { useEffect, useMemo, useRef, useState } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Check, Download, FlaskConical, Play, Save, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useData } from "@/providers/DataProvider";
import { STRATEGIES, defaultBacktestConfig, runBacktest, type BacktestData } from "@/lib/backtest";
import { loadBars } from "@/lib/data";
import { compactMoney, dateLabel, downloadCsv, has, money, signedPercent } from "@/lib/format";
import type { BacktestConfig, BacktestResult, Candle, Strategy } from "@/types/market";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { EmptyState, PageHeader, Panel, Stat } from "@/components/terminal/primitives";
import { cn } from "@/lib/utils";

interface SavedRun { name: string; savedAt: string; config: BacktestConfig; stats: BacktestResult["stats"] }

const STORAGE_KEY = "sf-saved-runs";

export default function StrategyLab() {
  const { resolveSymbol } = useData();
  const [config, setConfig] = useState<BacktestConfig>(defaultBacktestConfig);
  const [universeText, setUniverseText] = useState(defaultBacktestConfig.universe.join(", "));
  const [result, setResult] = useState<BacktestResult | null>(null);
  const [running, setRunning] = useState(false);
  const [stale, setStale] = useState(false);
  const [tradeFilter, setTradeFilter] = useState("all");
  const [saved, setSaved] = useState<SavedRun[]>(() => {
    try { return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]") as SavedRun[]; } catch { return []; }
  });
  const started = useRef(false);

  const update = <K extends keyof BacktestConfig>(key: K, value: BacktestConfig[K]) => {
    setConfig((current) => ({ ...current, [key]: value }));
    setStale(true);
  };

  const execute = async (nextConfig: BacktestConfig) => {
    const rawSymbols = nextConfig.universe.map((item) => item.trim().toUpperCase()).filter(Boolean);
    if (!rawSymbols.length) { toast.error("Add at least one ticker to the universe."); return; }
    const symbols: string[] = [];
    for (const raw of rawSymbols) {
      const resolved = resolveSymbol(raw);
      if (!resolved) { toast.error(`${raw} is not on the site.`); return; }
      if (!symbols.includes(resolved)) symbols.push(resolved);
    }
    if (nextConfig.days < 20 || nextConfig.days > 2000 || nextConfig.stopLoss <= 0 || nextConfig.target <= 0 || nextConfig.startingCapital < 1000 || nextConfig.riskPerTrade <= 0) {
      toast.error("Check the test assumptions", { description: "Use 20 to 2,000 trading days, positive stops and targets, and at least $1,000 starting capital." });
      return;
    }
    setRunning(true);
    const normalized: BacktestConfig = { ...nextConfig, universe: symbols };
    try {
      const needed = [...new Set([...symbols, "SPY"])];
      const loaded = await Promise.all(needed.map((symbol) => loadBars(symbol).then((bars) => [symbol, bars] as const).catch(() => [symbol, [] as Candle[]] as const)));
      const map: Record<string, Candle[]> = Object.fromEntries(loaded);
      const missing = symbols.filter((symbol) => !(map[symbol] || []).length);
      if (missing.length === symbols.length) { toast.error("No price history loaded for those tickers."); return; }
      if (missing.length) toast.warning(`No price history for ${missing.join(", ")}; left out of this run.`);
      const data: BacktestData = { bars: map, benchmark: map.SPY };
      const next = runBacktest(normalized, data);
      setResult(next);
      setConfig(normalized);
      setStale(false);
      setTradeFilter("all");
      toast.success("Backtest complete", { description: `${next.stats.totalTrades} closed trade${next.stats.totalTrades === 1 ? "" : "s"} · ${next.stats.netPnl >= 0 ? "+" : "−"}${compactMoney(Math.abs(next.stats.netPnl))} net P&L` });
    } catch (reason) {
      toast.error("The backtest did not run", { description: reason instanceof Error ? reason.message : undefined });
    } finally {
      setRunning(false);
    }
  };

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void execute(defaultBacktestConfig);
    // Run the default once when the page opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const run = () => {
    const universe = universeText.split(/[\s,]+/).map((item) => item.trim().toUpperCase()).filter(Boolean);
    void execute({ ...config, universe });
  };

  const saveRun = () => {
    if (!result) return;
    const entry: SavedRun = { name: result.config.name, savedAt: new Date().toISOString(), config: result.config, stats: result.stats };
    const next = [entry, ...saved.filter((item) => item.name !== entry.name)].slice(0, 8);
    setSaved(next);
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(next)); } catch { toast.error("Browser storage is full."); return; }
    toast.success("Run saved in this browser");
  };

  const loadRun = (entry: SavedRun) => {
    setConfig(entry.config);
    setUniverseText(entry.config.universe.join(", "));
    void execute(entry.config);
  };

  const trades = useMemo(() => {
    if (!result) return [];
    return result.trades.filter((trade) => tradeFilter === "all" || (tradeFilter === "wins" && trade.pnl > 0) || (tradeFilter === "losses" && trade.pnl < 0) || trade.exitReason.toLowerCase() === tradeFilter);
  }, [result, tradeFilter]);

  const symbolBreakdown = useMemo(() => {
    if (!result) return [];
    const map = new Map<string, { symbol: string; pnl: number; trades: number; wins: number }>();
    for (const trade of result.trades) {
      const item = map.get(trade.symbol) ?? { symbol: trade.symbol, pnl: 0, trades: 0, wins: 0 };
      item.pnl += trade.pnl;
      item.trades += 1;
      if (trade.pnl > 0) item.wins += 1;
      map.set(trade.symbol, item);
    }
    return Array.from(map.values()).sort((a, b) => b.pnl - a.pnl);
  }, [result]);

  const exportTrades = () => {
    if (!result) return;
    const rows = trades.map((trade) => ({ symbol: trade.symbol, side: trade.side, entry_date: trade.entryDate, exit_date: trade.exitDate, entry: trade.entry.toFixed(4), exit: trade.exit.toFixed(4), quantity: trade.quantity, pnl: trade.pnl.toFixed(2), return_pct: trade.returnPct.toFixed(3), bars_held: trade.barsHeld, exit_reason: trade.exitReason }));
    if (downloadCsv("alphabox-backtest-trades.csv", rows)) toast.success(`${rows.length} trades exported`);
  };

  return (
    <>
      <PageHeader
        title="Strategy lab"
        description="Test a simple rule on stored daily prices, with explicit entries, exits, costs and position sizing, then inspect every trade."
        meta={stale ? <span className="font-mono text-[10px] uppercase text-market-amber">Settings changed · run to apply</span> : result ? <span className="flex items-center gap-1 font-mono text-[10px] uppercase text-market-up"><Check className="size-3" />Results current</span> : undefined}
        actions={<><Button size="sm" variant="outline" onClick={saveRun} disabled={!result}><Save />Save run</Button><Button size="sm" onClick={run} disabled={running}>{running ? <span className="size-3.5 animate-spin rounded-full border border-background/30 border-t-background" /> : <Play />}{running ? "Running" : "Run backtest"}</Button></>}
      />

      <div className="mb-4 border border-market-blue/25 bg-market-blue/[0.04] px-3 py-2 text-xs leading-5 text-muted-foreground">
        <FlaskConical className="mr-2 inline size-4 text-market-blue" />
        Uses stored daily bars. A signal is checked at a day's close and the trade opens at the next day's open. Stops and targets fill at their price, so gaps and slippage can be worse in practice. Commissions and slippage are included. Past prices do not predict future returns.
      </div>

      <div className="grid gap-4 xl:grid-cols-[320px_1fr]">
        <section className="terminal-panel h-fit overflow-hidden">
          <header className="terminal-header">
            <div><h2 className="terminal-title">Test settings</h2><p className="mt-0.5 text-[10px] text-muted-foreground">Every field changes the result</p></div>
            <Select value={config.strategy} onValueChange={(value) => update("strategy", value as Strategy)}><SelectTrigger className="h-8 w-40 rounded-sm bg-surface-inset text-[10px]"><SelectValue /></SelectTrigger><SelectContent>{STRATEGIES.map((item) => <SelectItem key={item} value={item}>{item}</SelectItem>)}</SelectContent></Select>
          </header>
          <div className="space-y-4 p-3">
            <div><label className="terminal-label" htmlFor="bt-name">Run name</label><Input id="bt-name" className="terminal-input" value={config.name} onChange={(event) => update("name", event.target.value)} maxLength={120} /></div>
            <div><label className="terminal-label" htmlFor="bt-universe">Tickers, comma separated</label><Input id="bt-universe" className="terminal-input" value={universeText} onChange={(event) => { setUniverseText(event.target.value); setStale(true); }} placeholder="NVDA, MSFT, AAPL" /></div>
            <div className="grid grid-cols-2 gap-3">
              <NumberField label="Trading days tested" value={config.days} min={20} max={2000} onChange={(value) => update("days", value)} />
              <NumberField label="Breakout lookback" value={config.lookback} min={2} max={120} onChange={(value) => update("lookback", value)} />
              <NumberField label="Min. volume vs average" value={config.minRelativeVolume} min={0} step={0.1} onChange={(value) => update("minRelativeVolume", value)} />
              <NumberField label="Min. move (%)" value={config.minMove} min={0} step={0.1} onChange={(value) => update("minMove", value)} />
              <NumberField label="Stop loss (%)" value={config.stopLoss} min={0.1} step={0.1} onChange={(value) => update("stopLoss", value)} />
              <NumberField label="Target (%)" value={config.target} min={0.1} step={0.1} onChange={(value) => update("target", value)} />
              <NumberField label="Max hold (days)" value={config.maxHold} min={1} max={250} onChange={(value) => update("maxHold", value)} />
              <NumberField label="Starting capital ($)" value={config.startingCapital} min={1000} step={1000} onChange={(value) => update("startingCapital", value)} />
              <NumberField label="Risk per trade (%)" value={config.riskPerTrade} min={0.05} step={0.05} onChange={(value) => update("riskPerTrade", value)} />
              <NumberField label="Slippage (%)" value={config.slippagePct} min={0} step={0.01} onChange={(value) => update("slippagePct", value)} />
              <NumberField label="Commission per order ($)" value={config.commission} min={0} step={0.5} onChange={(value) => update("commission", value)} />
            </div>
            <p className="border-t pt-3 text-[11px] leading-5 text-muted-foreground">
              Momentum breakout buys a close above the prior high (or shorts a close below the prior low) when volume is high. Pullback in an uptrend buys a short drop above the 200-day average. Relative strength buys a 20-day high when the stock has beaten the S&P 500 over 60 days.
            </p>
          </div>
        </section>

        <div className="min-w-0 space-y-4">
          {running && !result ? <Panel title="Running backtest" contentClassName="p-0"><div className="flex min-h-64 items-center justify-center text-xs text-muted-foreground">Loading price history and running the test…</div></Panel> : null}
          {!result && !running ? <Panel title="No result yet" contentClassName="p-0"><EmptyState title="Run a backtest" description="Set the strategy and assumptions, then choose Run backtest." /></Panel> : null}
          {result && (
            <>
              <section className="grid grid-cols-2 overflow-hidden border bg-surface md:grid-cols-4 xl:grid-cols-8">
                <Stat label="Net P&L" value={`${result.stats.netPnl >= 0 ? "+" : "−"}${compactMoney(Math.abs(result.stats.netPnl))}`} tone={result.stats.netPnl >= 0 ? "up" : "down"} />
                <Stat label="Return" value={signedPercent(result.stats.returnPct / 100)} tone={result.stats.returnPct >= 0 ? "up" : "down"} />
                <Stat label="Win rate" value={has(result.stats.winRate) ? `${result.stats.winRate.toFixed(1)}%` : "–"} />
                <Stat label="Profit factor" value={has(result.stats.profitFactor) ? result.stats.profitFactor.toFixed(2) : "–"} />
                <Stat label="Max drawdown" value={`${result.stats.maxDrawdown.toFixed(1)}%`} />
                <Stat label="Trades" value={String(result.stats.totalTrades)} />
                <Stat label="Avg. hold (days)" value={has(result.stats.averageHold) ? result.stats.averageHold.toFixed(1) : "–"} />
                <Stat label="Exposure" value={`${result.stats.exposure.toFixed(0)}%`} />
              </section>

              <Panel title="Equity curve" subtitle="Account value after each closed trade, starting at the chosen capital" contentClassName="h-[280px] p-3">
                {result.equity.length > 1 ? <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={result.equity} margin={{ top: 6, right: 14, left: 0, bottom: 0 }}>
                    <CartesianGrid stroke="oklch(var(--border) / .38)" vertical={false} strokeDasharray="2 4" />
                    <XAxis dataKey="trade" tick={{ fill: "oklch(var(--muted-foreground))", fontSize: 10, fontFamily: "IBM Plex Mono" }} tickLine={false} axisLine={false} />
                    <YAxis tick={{ fill: "oklch(var(--muted-foreground))", fontSize: 10, fontFamily: "IBM Plex Mono" }} tickLine={false} axisLine={false} tickFormatter={(value: number) => compactMoney(value)} width={70} />
                    <Tooltip contentStyle={{ background: "oklch(var(--popover))", border: "1px solid oklch(var(--border))", borderRadius: 2, fontFamily: "IBM Plex Mono", fontSize: 11 }} formatter={(value: number, name: string) => [name === "equity" ? money(value) : `${Number(value).toFixed(2)}%`, name === "equity" ? "Account value" : "Drawdown"]} labelFormatter={(label) => `After trade ${label}`} />
                    <Area type="monotone" dataKey="equity" stroke="oklch(var(--market-up))" strokeWidth={1.8} fill="oklch(var(--market-up) / .09)" isAnimationActive={false} />
                  </AreaChart>
                </ResponsiveContainer> : <EmptyState title="No closed trades" description="This rule did not trigger any trades in the tested window." />}
                <p className="mt-1 text-[11px] leading-5 text-muted-foreground">Hover a point to see the account value after that trade and its fall from the previous peak.</p>
              </Panel>

              <div className="grid gap-4 xl:grid-cols-[1fr_300px]">
                <Panel title="Trades" subtitle={`${result.trades.length} closed trade${result.trades.length === 1 ? "" : "s"} · ${result.config.strategy}`} contentClassName="p-0" action={<div className="flex items-center gap-2"><div className="segmented">{(["all", "wins", "losses", "stop", "target", "time"] as const).map((item) => <button key={item} data-active={tradeFilter === item} onClick={() => setTradeFilter(item)}>{item === "all" ? "All" : item === "wins" ? "Wins" : item === "losses" ? "Losses" : item[0].toUpperCase() + item.slice(1)}</button>)}</div><Button variant="ghost" size="sm" onClick={exportTrades}><Download />CSV</Button></div>}>
                  <div className="max-h-[420px] overflow-auto">
                    <table className="w-full min-w-[58rem] border-collapse">
                      <thead className="sticky top-0 bg-surface-inset"><tr><th className="data-head">Symbol</th><th className="data-head">Side</th><th className="data-head">Entry</th><th className="data-head">Exit</th><th className="data-head text-right">Entry price</th><th className="data-head text-right">Exit price</th><th className="data-head text-right">Shares</th><th className="data-head text-right">P&L</th><th className="data-head text-right">Return</th><th className="data-head text-right">Days</th><th className="data-head">Exit reason</th></tr></thead>
                      <tbody className="divide-y divide-border/60">
                        {trades.map((trade) => <tr key={trade.id} className="tape-row">
                          <td className="data-cell font-semibold">{trade.symbol}</td>
                          <td className={cn("data-cell", trade.side === "LONG" ? "text-market-up" : "text-market-down")}>{trade.side === "LONG" ? "Long" : "Short"}</td>
                          <td className="data-cell">{dateLabel(trade.entryDate)}</td>
                          <td className="data-cell">{dateLabel(trade.exitDate)}</td>
                          <td className="data-cell text-right">{money(trade.entry)}</td>
                          <td className="data-cell text-right">{money(trade.exit)}</td>
                          <td className="data-cell text-right">{trade.quantity.toLocaleString("en-US")}</td>
                          <td className={cn("data-cell text-right", trade.pnl >= 0 ? "text-market-up" : "text-market-down")}>{trade.pnl >= 0 ? "+" : "−"}{money(Math.abs(trade.pnl))}</td>
                          <td className={cn("data-cell text-right", trade.returnPct >= 0 ? "text-market-up" : "text-market-down")}>{trade.returnPct >= 0 ? "+" : "−"}{Math.abs(trade.returnPct).toFixed(2)}%</td>
                          <td className="data-cell text-right">{trade.barsHeld}</td>
                          <td className="data-cell font-sans text-[11px]">{trade.exitReason}</td>
                        </tr>)}
                      </tbody>
                    </table>
                  </div>
                  {!trades.length && <EmptyState title="No trades match" description="Change the trade filter or run the test with different assumptions." />}
                </Panel>

                <div className="space-y-4">
                  <Panel title="By company" subtitle="Net P&L and win rate per ticker" contentClassName="p-0">
                    {symbolBreakdown.length ? <table className="w-full"><thead><tr><th className="data-head">Company</th><th className="data-head text-right">Trades</th><th className="data-head text-right">Wins</th><th className="data-head text-right">Net P&L</th></tr></thead><tbody className="divide-y divide-border/60">
                      {symbolBreakdown.map((item) => <tr key={item.symbol} className="tape-row"><td className="data-cell font-semibold">{item.symbol}</td><td className="data-cell text-right">{item.trades}</td><td className="data-cell text-right">{item.wins}</td><td className={cn("data-cell text-right", item.pnl >= 0 ? "text-market-up" : "text-market-down")}>{item.pnl >= 0 ? "+" : "−"}{money(Math.abs(item.pnl))}</td></tr>)}
                    </tbody></table> : <p className="p-4 text-sm text-muted-foreground">No trades.</p>}
                  </Panel>
                  <Panel title="Saved runs" subtitle="Stored in this browser" contentClassName="p-0">
                    {saved.length ? <div className="divide-y divide-border/60">{saved.map((entry) => <div key={`${entry.name}-${entry.savedAt}`} className="flex items-center gap-2 px-3 py-2.5">
                      <button className="min-w-0 flex-1 text-left" onClick={() => loadRun(entry)} title="Load these settings and run again">
                        <div className="truncate text-xs font-medium">{entry.name}</div>
                        <div className="mt-0.5 font-mono text-[10px] text-muted-foreground">{entry.config.universe.slice(0, 4).join(", ")} · {signedPercent(entry.stats.returnPct / 100)} · {entry.stats.totalTrades} trades</div>
                      </button>
                      <button className="flex size-7 items-center justify-center text-muted-foreground hover:text-destructive" aria-label={`Delete ${entry.name}`} onClick={() => { const next = saved.filter((item) => item !== entry); setSaved(next); try { localStorage.setItem(STORAGE_KEY, JSON.stringify(next)); } catch { /* storage may be unavailable */ } }}><Trash2 className="size-3.5" /></button>
                    </div>)}</div> : <p className="p-4 text-xs leading-5 text-muted-foreground">No saved runs yet. Choose Save run to keep the settings and result summary here.</p>}
                  </Panel>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}

function NumberField({ label, value, min, max, step = 1, onChange }: { label: string; value: number; min?: number; max?: number; step?: number; onChange: (value: number) => void }) {
  return (
    <div>
      <label className="terminal-label">{label}</label>
      <Input type="number" className="terminal-input" value={value} min={min} max={max} step={step} onChange={(event) => { const next = Number(event.target.value); if (Number.isFinite(next)) onChange(next); }} />
    </div>
  );
}
