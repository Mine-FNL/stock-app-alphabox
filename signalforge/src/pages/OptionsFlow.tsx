import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BellPlus, Bookmark, ChevronDown, Download, Filter, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { useMarket } from "@/providers/MarketProvider";
import { compact, compactMoney, downloadCsv, money, number, tapeTime } from "@/lib/format";
import type { Direction, OptionFlow as OptionFlowItem } from "@/types/market";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Change, DirectionBadge, EmptyState, PageHeader, Panel, ScoreBadge, SymbolButton, WatchButton } from "@/components/terminal/primitives";
import { RuleBuilder } from "@/components/terminal/RuleBuilder";
import { cn } from "@/lib/utils";

interface Filters { query: string; right: "all" | "C" | "P"; direction: "all" | Direction; execution: "all" | OptionFlowItem["execution"]; minPremium: number; minVolOi: number; dte: string; unusualOnly: boolean; hideLate: boolean }
const defaultFilters: Filters = { query: "", right: "all", direction: "all", execution: "all", minPremium: 0, minVolOi: 0, dte: "all", unusualOnly: false, hideLate: false };
type DeskTab = "flow" | "alerts" | "heatmap" | "analytics";
type SortKey = "timestamp" | "premium" | "volumeOi" | "score" | "gain";

export default function OptionsFlow() {
  const { optionFlow, symbols, selectedSymbol, setSelectedSymbol, setSelectedAlertId, setAlertStatus, togglePin } = useMarket();
  const [tab, setTab] = useState<DeskTab>("flow");
  const [filters, setFilters] = useState(defaultFilters);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [sortKey, setSortKey] = useState<SortKey>("timestamp");
  const [asc, setAsc] = useState(false);
  const [ruleOpen, setRuleOpen] = useState(false);
  const [heatmapSymbol, setHeatmapSymbol] = useState(selectedSymbol);
  const [oiMode, setOiMode] = useState<"largest" | "calls" | "puts">("largest");
  const filtered = useMemo(() => optionFlow.filter((flow) => {
    if (flow.status === "dismissed") return false;
    if (filters.query && !`${flow.symbol} ${flow.strike}${flow.right} ${flow.alertType}`.toLowerCase().includes(filters.query.toLowerCase())) return false;
    if (filters.right !== "all" && flow.right !== filters.right) return false;
    if (filters.direction !== "all" && flow.direction !== filters.direction) return false;
    if (filters.execution !== "all" && flow.execution !== filters.execution) return false;
    if (flow.premium < filters.minPremium || flow.volumeOi < filters.minVolOi) return false;
    if (filters.dte !== "all" && (filters.dte === "0" ? flow.dte !== 0 : filters.dte === "7" ? flow.dte > 7 : flow.dte < 7)) return false;
    if (filters.unusualOnly && flow.volumeOi < 1.25) return false;
    if (filters.hideLate && flow.late) return false;
    return true;
  }).sort((a, b) => (Number(a[sortKey]) - Number(b[sortKey])) * (asc ? 1 : -1)), [optionFlow, filters, sortKey, asc]);
  const alertRows = filtered.filter((flow) => flow.alertType !== "Flow");
  const netPremium = filtered.reduce((sum, flow) => sum + flow.premium * (flow.direction === "bullish" ? 1 : -1), 0);
  const callPremium = filtered.filter((flow) => flow.right === "C").reduce((sum, flow) => sum + flow.premium, 0);
  const putPremium = filtered.filter((flow) => flow.right === "P").reduce((sum, flow) => sum + flow.premium, 0);
  const activeCount = Object.entries(filters).filter(([key, value]) => value !== defaultFilters[key as keyof Filters]).length;
  const sort = (key: SortKey) => { if (sortKey === key) setAsc((value) => !value); else { setSortKey(key); setAsc(false); } };
  const exportRows = () => {
    const rows = filtered.map((flow) => ({ time: tapeTime(flow.timestamp), symbol: flow.symbol, expiration: flow.expiration, strike: flow.strike, right: flow.right, dte: flow.dte, alert: flow.alertType, execution: flow.execution, side: flow.side, direction: flow.direction, optionPrice: flow.price, last: flow.last, high: flow.high, maxGainPct: flow.gain.toFixed(2), size: flow.size, premium: Math.round(flow.premium), volume: flow.volume, openInterest: flow.openInterest, oiChange: flow.oiChange, volOi: flow.volumeOi.toFixed(3), ivPct: flow.impliedVolatility.toFixed(2), delta: flow.delta.toFixed(3), gamma: flow.gamma.toFixed(4), theta: flow.theta.toFixed(4), score: flow.score, late: Boolean(flow.late), reason: flow.reason }));
    if (downloadCsv("signalforge-options-flow-simulated.csv", rows)) toast.success(`${rows.length} option prints exported`); else toast.error("No option prints match this screen");
  };
  return (
    <>
      <PageHeader title="Options intelligence" description="Aggressive flow, repeat clusters, open-interest pressure, Greeks, and contract-level post-alert outcomes." meta={<span className={cn("font-mono text-xs", netPremium >= 0 ? "text-market-up" : "text-market-down")}>{compactMoney(netPremium)} NET</span>} actions={<><Button size="sm" variant="outline" onClick={exportRows}><Download />Export</Button><Button size="sm" onClick={() => setRuleOpen(true)}><BellPlus />Create rule</Button></>} />
      <div className="mb-3 grid grid-cols-2 border bg-surface lg:grid-cols-4">
        <FlowStat label="Filtered premium" value={compactMoney(callPremium + putPremium)} detail={`${filtered.length} prints`} />
        <FlowStat label="Net directional" value={compactMoney(netPremium)} detail={netPremium >= 0 ? "Bullish pressure" : "Bearish pressure"} tone={netPremium >= 0 ? "up" : "down"} />
        <FlowStat label="Call / put premium" value={`${callPremium && putPremium ? (callPremium / putPremium).toFixed(2) : "—"}×`} detail={`${compactMoney(callPremium)} / ${compactMoney(putPremium)}`} />
        <FlowStat label="Unusual contracts" value={String(filtered.filter((flow) => flow.volumeOi > 1.25).length)} detail="Volume/OI above 1.25×" />
      </div>
      <div className="mb-3 flex flex-wrap items-center gap-2 border-b pb-3">
        <div className="segmented">{(["flow", "alerts", "heatmap", "analytics"] as const).map((item) => <button key={item} data-active={tab === item} onClick={() => setTab(item)}>{item === "flow" ? "Flow tape" : item === "alerts" ? "Algo alerts" : item === "heatmap" ? "Strike heatmap" : "OI & volume"}</button>)}</div>
        <Button size="sm" variant={filtersOpen ? "secondary" : "outline"} onClick={() => setFiltersOpen((open) => !open)}><Filter />Filters{activeCount > 0 && <span className="rounded-full bg-market-up px-1.5 font-mono text-[9px] text-background">{activeCount}</span>}</Button>
        {(tab === "flow" || tab === "alerts") && <Select value={sortKey} onValueChange={(value) => setSortKey(value as SortKey)}><SelectTrigger className="h-8 w-[160px] rounded-sm bg-surface-inset font-mono text-[10px]"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="timestamp">Sort: Latest</SelectItem><SelectItem value="premium">Sort: Premium</SelectItem><SelectItem value="volumeOi">Sort: Vol / OI</SelectItem><SelectItem value="score">Sort: Score</SelectItem><SelectItem value="gain">Sort: Max gain</SelectItem></SelectContent></Select>}
        <div className="ml-auto hidden items-center gap-3 font-mono text-[9px] text-muted-foreground md:flex"><span><i className="mr-1 inline-block size-1.5 rounded-full bg-market-up" />ASK CALL / BID PUT = BULLISH</span><span><i className="mr-1 inline-block size-1.5 rounded-full bg-market-down" />BID CALL / ASK PUT = BEARISH</span></div>
      </div>
      {filtersOpen && <section className="mb-3 border bg-surface p-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-8">
          <div className="xl:col-span-2"><label htmlFor="option-query" className="terminal-label">Contract or alert</label><Input id="option-query" className="terminal-input" placeholder="NVDA, 150C, Sweep…" value={filters.query} onChange={(event) => setFilters((current) => ({ ...current, query: event.target.value }))} /></div>
          <FilterSelect label="Right" value={filters.right} onChange={(value) => setFilters((current) => ({ ...current, right: value as Filters["right"] }))} items={[['all','Calls + puts'],['C','Calls only'],['P','Puts only']]} />
          <FilterSelect label="Direction" value={filters.direction} onChange={(value) => setFilters((current) => ({ ...current, direction: value as Filters["direction"] }))} items={[['all','All directions'],['bullish','Bullish'],['bearish','Bearish']]} />
          <FilterSelect label="Execution" value={filters.execution} onChange={(value) => setFilters((current) => ({ ...current, execution: value as Filters["execution"] }))} items={[['all','All executions'],['SWEEP','Sweeps'],['BLOCK','Blocks'],['SPLIT','Splits']]} />
          <FilterSelect label="Expiration" value={filters.dte} onChange={(value) => setFilters((current) => ({ ...current, dte: value }))} items={[['all','Any DTE'],['0','0 DTE'],['7','Weekly · ≤7 DTE'],['30','7+ DTE']]} />
          <div><label htmlFor="min-premium" className="terminal-label">Minimum premium</label><Input id="min-premium" className="terminal-input" type="number" min="0" step="100000" value={filters.minPremium} onChange={(event) => setFilters((current) => ({ ...current, minPremium: Math.max(0, Number(event.target.value)) }))} /></div>
          <div><label htmlFor="min-vol-oi" className="terminal-label">Minimum Vol / OI</label><Input id="min-vol-oi" className="terminal-input" type="number" min="0" step="0.25" value={filters.minVolOi} onChange={(event) => setFilters((current) => ({ ...current, minVolOi: Math.max(0, Number(event.target.value)) }))} /></div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-5 border-t pt-3"><div className="flex items-center gap-2"><Switch id="unusual-only" checked={filters.unusualOnly} onCheckedChange={(value) => setFilters((current) => ({ ...current, unusualOnly: value }))} /><label htmlFor="unusual-only" className="text-xs">Unusual activity only</label></div><div className="flex items-center gap-2"><Switch id="hide-late" checked={filters.hideLate} onCheckedChange={(value) => setFilters((current) => ({ ...current, hideLate: value }))} /><label htmlFor="hide-late" className="text-xs">Hide late / out-of-sequence</label></div><Button className="ml-auto" variant="ghost" size="sm" onClick={() => setFilters(defaultFilters)}><RotateCcw />Reset</Button></div>
      </section>}

      {(tab === "flow" || tab === "alerts") && <section className="terminal-panel overflow-hidden"><div className="overflow-x-auto"><table className="w-full min-w-[82rem] border-collapse"><thead className="bg-surface-inset"><tr><th className="data-head"></th><SortHead label="Time" id="timestamp" current={sortKey} onSort={sort} /><th className="data-head">Symbol</th><th className="data-head">Contract</th><th className="data-head">Alert</th><th className="data-head">Exec / side</th><th className="data-head text-right">Price</th><th className="data-head text-right">Size</th><SortHead label="Premium" id="premium" current={sortKey} onSort={sort} right /><SortHead label="Vol / OI" id="volumeOi" current={sortKey} onSort={sort} right /><th className="data-head text-right">OI Δ</th><th className="data-head text-right">IV</th><th className="data-head text-right">Delta</th><SortHead label="Max gain" id="gain" current={sortKey} onSort={sort} right /><SortHead label="Score" id="score" current={sortKey} onSort={sort} right /><th className="data-head text-right">Inspect</th></tr></thead><tbody className="divide-y divide-border/60">
        {(tab === "alerts" ? alertRows : filtered).map((flow) => <FlowRow key={flow.id} flow={flow} onOpen={() => { setSelectedAlertId(flow.id); setAlertStatus(flow.id, "tracking"); }} onPin={() => togglePin(flow.id)} />)}
      </tbody></table></div>{!(tab === "alerts" ? alertRows : filtered).length && <EmptyState onReset={() => setFilters(defaultFilters)} description={tab === "alerts" ? "No algorithmic alerts match these filters. Switch to Flow tape to see unalerted prints." : "No option prints satisfy every active filter."} />}<div className="flex flex-wrap justify-between gap-2 border-t px-3 py-2 font-mono text-[9px] uppercase tracking-wide text-muted-foreground"><span>Yellow conditions = late print · Vol/OI uses opening OI</span><span>{(tab === "alerts" ? alertRows : filtered).length} displayed · {optionFlow.length} total prints</span></div></section>}

      {tab === "heatmap" && <Heatmap flows={filtered} symbol={heatmapSymbol} symbols={symbols.map((item) => item.symbol)} onSymbolChange={(symbol) => { setHeatmapSymbol(symbol); setSelectedSymbol(symbol); }} onOpen={(id) => setSelectedAlertId(id)} />}
      {tab === "analytics" && <OptionsAnalytics flows={filtered} mode={oiMode} onModeChange={setOiMode} onOpen={(id) => setSelectedAlertId(id)} />}
      <RuleBuilder open={ruleOpen} onOpenChange={setRuleOpen} defaultMarket="options" />
    </>
  );
}

function FlowStat({ label, value, detail, tone }: { label: string; value: string; detail: string; tone?: "up" | "down" }) {
  return <div className="border-r p-3 last:border-r-0"><div className="font-condensed text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div><div className={cn("mt-1 font-mono text-lg", tone === "up" && "text-market-up", tone === "down" && "text-market-down")}>{value}</div><div className="mt-0.5 text-[10px] text-muted-foreground">{detail}</div></div>;
}
function FilterSelect({ label, value, onChange, items }: { label: string; value: string; onChange: (value: string) => void; items: string[][] }) {
  return <div><label className="terminal-label">{label}</label><Select value={value} onValueChange={onChange}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent>{items.map(([id, text]) => <SelectItem key={id} value={id}>{text}</SelectItem>)}</SelectContent></Select></div>;
}
function SortHead({ label, id, current, onSort, right = false }: { label: string; id: SortKey; current: SortKey; onSort: (key: SortKey) => void; right?: boolean }) {
  return <th className={cn("data-head", right && "text-right")}><button onClick={() => onSort(id)} className={cn("inline-flex min-h-8 items-center gap-1 uppercase", current === id && "text-foreground")}>{label}<ChevronDown className="size-3" /></button></th>;
}
function FlowRow({ flow, onOpen, onPin }: { flow: OptionFlowItem; onOpen: () => void; onPin: () => void }) {
  return <tr className={cn("tape-row", flow.status === "new" && "bg-market-up/[0.025]", flow.late && "bg-market-amber/[0.035]")}>
    <td className="data-cell px-1"><button onClick={onPin} className={cn("flex size-7 items-center justify-center text-muted-foreground hover:text-market-amber", flow.pinned && "text-market-amber")} aria-label={flow.pinned ? "Unpin option print" : "Pin option print"}><Bookmark className={cn("size-3.5", flow.pinned && "fill-current")} /></button></td>
    <td className="data-cell whitespace-nowrap text-muted-foreground">{tapeTime(flow.timestamp)}{flow.late && <span className="block text-[8px] text-market-amber">LATE</span>}</td>
    <td className="data-cell"><div className="flex items-center gap-1"><WatchButton symbol={flow.symbol} compact /><SymbolButton symbol={flow.symbol} navigateToChart={false} /></div></td>
    <td className="data-cell whitespace-nowrap"><span className={flow.right === "C" ? "text-market-blue" : "text-market-amber"}>{flow.expiration.slice(5)} · ${flow.strike}{flow.right}</span><span className="block text-[9px] text-muted-foreground">{flow.dte} DTE · spot {money(flow.spot)}</span></td>
    <td className="data-cell font-sans text-xs">{flow.alertType}</td>
    <td className="data-cell"><span>{flow.execution}</span><span className={cn("ml-1 text-[10px]", flow.side === "ASK" || flow.side === "ABOVE" ? "text-market-up" : flow.side === "BID" || flow.side === "BELOW" ? "text-market-down" : "text-muted-foreground")}>{flow.side}</span><DirectionBadge direction={flow.direction} className="mt-1" /></td>
    <td className="data-cell text-right">{money(flow.last)}<span className="block text-[9px] text-muted-foreground">alert {money(flow.alertPrice)}</span></td>
    <td className="data-cell text-right">{compact(flow.size)}</td><td className="data-cell text-right font-semibold">{compactMoney(flow.premium)}</td>
    <td className={cn("data-cell text-right", flow.volumeOi >= 1.25 && "text-market-amber")}>{number(flow.volumeOi)}×<span className="block text-[9px] text-muted-foreground">OI {compact(flow.openInterest)}</span></td>
    <td className={cn("data-cell text-right", flow.oiChange >= 0 ? "text-market-up" : "text-market-down")}>{flow.oiChange >= 0 ? "+" : ""}{compact(flow.oiChange)}</td>
    <td className="data-cell text-right">{number(flow.impliedVolatility, 1)}%</td><td className="data-cell text-right">{number(flow.delta)}</td><td className="data-cell text-right"><Change value={flow.gain} /></td><td className="data-cell text-right"><ScoreBadge score={flow.score} /></td>
    <td className="data-cell text-right"><Button variant="ghost" size="sm" onClick={onOpen}>Inspect</Button></td>
  </tr>;
}

function Heatmap({ flows, symbol, symbols, onSymbolChange, onOpen }: { flows: OptionFlowItem[]; symbol: string; symbols: string[]; onSymbolChange: (symbol: string) => void; onOpen: (id: string) => void }) {
  const symbolFlows = flows.filter((flow) => flow.symbol === symbol);
  const strikes = Array.from(new Set(symbolFlows.map((flow) => flow.strike))).sort((a, b) => a - b).slice(0, 12);
  const maxPremium = Math.max(1, ...symbolFlows.map((flow) => flow.premium));
  return <Panel title={`${symbol} strike × expiration heatmap`} subtitle="Premium intensity by contract · select a cell to inspect the strongest print" contentClassName="p-3" action={<Select value={symbol} onValueChange={onSymbolChange}><SelectTrigger className="h-8 w-28 rounded-sm bg-surface-inset font-mono text-xs"><SelectValue /></SelectTrigger><SelectContent>{symbols.map((item) => <SelectItem key={item} value={item}>{item}</SelectItem>)}</SelectContent></Select>}>
    <div className="mb-3 flex flex-wrap items-center gap-4 text-[10px] text-muted-foreground"><span className="flex items-center gap-1.5"><i className="size-2 bg-market-up" />Bullish</span><span className="flex items-center gap-1.5"><i className="size-2 bg-market-down" />Bearish</span><span>0 = current week · 1 = next week · 2 = 8+ DTE</span></div>
    {strikes.length ? <div className="overflow-x-auto"><table className="w-full min-w-[46rem] border-separate border-spacing-1"><thead><tr><th className="data-head">Strike</th>{["C0", "C1", "C2", "P0", "P1", "P2"].map((label) => <th key={label} className="data-head text-center">{label}</th>)}</tr></thead><tbody>{strikes.map((strike) => <tr key={strike}><td className="data-cell bg-surface-inset text-center font-semibold">${strike}</td>{["C0", "C1", "C2", "P0", "P1", "P2"].map((bucket) => {
      const right = bucket[0]; const expiry = Number(bucket[1]);
      const matches = symbolFlows.filter((flow) => flow.right === right && flow.strike === strike && (expiry === 0 ? flow.dte <= 1 : expiry === 1 ? flow.dte > 1 && flow.dte <= 10 : flow.dte > 10));
      const strongest = matches.sort((a, b) => b.premium - a.premium)[0];
      if (!strongest) return <td key={bucket} className="h-12 bg-surface-inset text-center font-mono text-xs text-muted-foreground/40">·</td>;
      const premium = matches.reduce((sum, flow) => sum + flow.premium, 0);
      const opacity = 0.08 + premium / maxPremium * 0.48;
      return <td key={bucket} className="p-0"><button onClick={() => onOpen(strongest.id)} className="flex h-12 w-full flex-col items-center justify-center border font-mono text-[10px] transition-transform hover:scale-[1.025]" style={{ background: `oklch(var(--market-${strongest.direction === "bullish" ? "up" : "down"}) / ${opacity})`, borderColor: `oklch(var(--market-${strongest.direction === "bullish" ? "up" : "down"}) / .3)` }}><span>{compactMoney(premium)}</span><span className="text-[8px] text-muted-foreground">{matches.length} print{matches.length > 1 ? "s" : ""}</span></button></td>;
    })}</tr>)}</tbody></table></div> : <EmptyState title={`No ${symbol} contracts in this screen`} description="Choose another underlying or clear the active filters." />}
  </Panel>;
}

function OptionsAnalytics({ flows, mode, onModeChange, onOpen }: { flows: OptionFlowItem[]; mode: "largest" | "calls" | "puts"; onModeChange: (mode: "largest" | "calls" | "puts") => void; onOpen: (id: string) => void }) {
  const symbolStats = useMemo(() => {
    const map = new Map<string, { symbol: string; volume: number; calls: number; puts: number; premium: number; net: number; oi: number }>();
    flows.forEach((flow) => {
      const item = map.get(flow.symbol) ?? { symbol: flow.symbol, volume: 0, calls: 0, puts: 0, premium: 0, net: 0, oi: 0 };
      item.volume += flow.volume; item.premium += flow.premium; item.oi += flow.openInterest;
      if (flow.right === "C") item.calls += flow.volume; else item.puts += flow.volume;
      item.net += flow.premium * (flow.direction === "bullish" ? 1 : -1);
      map.set(flow.symbol, item);
    });
    return Array.from(map.values()).sort((a, b) => b.premium - a.premium).slice(0, 12);
  }, [flows]);
  const contracts = [...flows].filter((flow) => mode === "largest" || mode === "calls" && flow.right === "C" || mode === "puts" && flow.right === "P").sort((a, b) => mode === "largest" ? Math.abs(b.oiChange) - Math.abs(a.oiChange) : b.oiChange - a.oiChange).slice(0, 15);
  return <div className="grid gap-4 xl:grid-cols-2">
    <Panel title="Underlying options volume" subtitle="Aggregated filtered contracts · premium-ranked" contentClassName="p-0"><div className="overflow-x-auto"><table className="w-full min-w-[40rem]"><thead><tr><th className="data-head">Symbol</th><th className="data-head text-right">Volume</th><th className="data-head text-right">Call vol</th><th className="data-head text-right">Put vol</th><th className="data-head text-right">P / C</th><th className="data-head text-right">Vol / OI</th><th className="data-head text-right">Net premium</th></tr></thead><tbody className="divide-y divide-border/60">{symbolStats.map((item) => <tr key={item.symbol} className="tape-row"><td className="data-cell"><SymbolButton symbol={item.symbol} navigateToChart={false} /></td><td className="data-cell text-right">{compact(item.volume)}</td><td className="data-cell text-right text-market-blue">{compact(item.calls)}</td><td className="data-cell text-right text-market-amber">{compact(item.puts)}</td><td className="data-cell text-right">{item.calls ? (item.puts / item.calls).toFixed(2) : "—"}</td><td className="data-cell text-right">{item.oi ? (item.volume / item.oi).toFixed(2) : "—"}×</td><td className={cn("data-cell text-right", item.net >= 0 ? "text-market-up" : "text-market-down")}>{compactMoney(item.net)}</td></tr>)}</tbody></table></div>{!symbolStats.length && <EmptyState />}</Panel>
    <Panel title="Signed premium by underlying" subtitle="Bullish less bearish notional" contentClassName="h-[360px] p-3"><ResponsiveContainer width="100%" height="100%"><BarChart data={symbolStats} layout="vertical" margin={{ left: 8, right: 16 }}><CartesianGrid stroke="oklch(var(--border) / .35)" horizontal={false} /><XAxis type="number" tickFormatter={(value) => `$${(value / 1e6).toFixed(0)}M`} tick={{ fill: "oklch(var(--muted-foreground))", fontSize: 9 }} /><YAxis type="category" dataKey="symbol" width={46} tick={{ fill: "oklch(var(--foreground))", fontSize: 10, fontFamily: "IBM Plex Mono" }} axisLine={false} tickLine={false} /><Tooltip contentStyle={{ background: "oklch(var(--popover))", border: "1px solid oklch(var(--border))", fontSize: 11 }} formatter={(value) => [compactMoney(Number(value)), "Net premium"]} /><Bar dataKey="net" isAnimationActive={false}>{symbolStats.map((item) => <Cell key={item.symbol} fill={item.net >= 0 ? "oklch(var(--market-up))" : "oklch(var(--market-down))"} />)}</Bar></BarChart></ResponsiveContainer></Panel>
    <Panel title="Open-interest changes" subtitle="Contract-level change versus prior session" className="xl:col-span-2" contentClassName="p-0" action={<div className="segmented">{(["largest", "calls", "puts"] as const).map((item) => <button key={item} data-active={mode === item} onClick={() => onModeChange(item)}>{item}</button>)}</div>}><div className="overflow-x-auto"><table className="w-full min-w-[48rem]"><thead><tr><th className="data-head">Contract</th><th className="data-head">Alert</th><th className="data-head text-right">Opening OI</th><th className="data-head text-right">OI change</th><th className="data-head text-right">Day volume</th><th className="data-head text-right">Vol / OI</th><th className="data-head text-right">Premium</th><th className="data-head">Read</th></tr></thead><tbody className="divide-y divide-border/60">{contracts.map((flow) => <tr key={flow.id} className="tape-row cursor-pointer" onClick={() => onOpen(flow.id)}><td className="data-cell"><span className="font-semibold">{flow.symbol}</span> ${flow.strike}{flow.right} · {flow.expiration.slice(5)}</td><td className="data-cell font-sans">{flow.alertType}</td><td className="data-cell text-right">{compact(flow.openInterest)}</td><td className={cn("data-cell text-right", flow.oiChange >= 0 ? "text-market-up" : "text-market-down")}>{flow.oiChange >= 0 ? "+" : ""}{compact(flow.oiChange)}</td><td className="data-cell text-right">{compact(flow.volume)}</td><td className="data-cell text-right">{flow.volumeOi.toFixed(2)}×</td><td className="data-cell text-right">{compactMoney(flow.premium)}</td><td className="data-cell font-sans text-[11px] text-muted-foreground">{flow.oiChange > 0 && flow.volumeOi > 1 ? "Opening interest confirmed" : flow.oiChange < 0 ? "Possible closing / roll" : "Await next-day OI"}</td></tr>)}</tbody></table></div>{!contracts.length && <EmptyState />}</Panel>
  </div>;
}
