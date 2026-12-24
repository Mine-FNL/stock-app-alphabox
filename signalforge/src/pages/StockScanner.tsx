import { useEffect, useMemo, useState } from "react";
import { BellPlus, Bookmark, ChevronDown, Download, Filter, RotateCcw, Save, SlidersHorizontal, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useMarket } from "@/providers/MarketProvider";
import { compactMoney, downloadCsv, money, number, tapeTime } from "@/lib/format";
import type { Direction, Session, StockAlert } from "@/types/market";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Change, DirectionBadge, EmptyState, PageHeader, ScoreBadge, SymbolButton, WatchButton } from "@/components/terminal/primitives";
import { RuleBuilder } from "@/components/terminal/RuleBuilder";
import { cn } from "@/lib/utils";

const alertTypes: StockAlert["alertType"][] = ["Pre-Market", "Volume Active", "Price Spike", "Rapid Decline", "Retracement", "Usual Suspect", "Opening Range"];
interface Filters { query: string; types: StockAlert["alertType"][]; direction: "all" | Direction; session: "all" | Session; minScore: number; minRvol: number; watchlistOnly: boolean }
const defaultFilters: Filters = { query: "", types: [], direction: "all", session: "all", minScore: 50, minRvol: 0, watchlistOnly: false };
type SortKey = "timestamp" | "symbol" | "alertPrice" | "last" | "high" | "gain" | "relativeVolume" | "velocity" | "score";
interface SavedScreen { name: string; filters: Filters }

export default function StockScanner() {
  const { stockAlerts, watchlist, setSelectedAlertId, setAlertStatus, togglePin, settings } = useMarket();
  const [filters, setFilters] = useState<Filters>(defaultFilters);
  const [filtersOpen, setFiltersOpen] = useState(true);
  const [tab, setTab] = useState<"live" | "performance" | "dismissed">("live");
  const [sortKey, setSortKey] = useState<SortKey>("timestamp");
  const [sortAsc, setSortAsc] = useState(false);
  const [ruleOpen, setRuleOpen] = useState(false);
  const [saveOpen, setSaveOpen] = useState(false);
  const [screenName, setScreenName] = useState("My momentum screen");
  const [screens, setScreens] = useState<SavedScreen[]>(() => {
    try { return JSON.parse(localStorage.getItem("sf-stock-screens") ?? "[]"); } catch { return []; }
  });
  useEffect(() => { localStorage.setItem("sf-stock-screens", JSON.stringify(screens)); }, [screens]);
  const filtered = useMemo(() => {
    const rows = stockAlerts.filter((alert) => {
      if (tab === "dismissed" ? alert.status !== "dismissed" : alert.status === "dismissed") return false;
      if (filters.query && !`${alert.symbol} ${alert.alertType}`.toLowerCase().includes(filters.query.toLowerCase())) return false;
      if (filters.types.length && !filters.types.includes(alert.alertType)) return false;
      if (filters.direction !== "all" && alert.direction !== filters.direction) return false;
      if (filters.session !== "all" && alert.session !== filters.session) return false;
      if (!settings.showExtendedHours && alert.session !== "Regular") return false;
      if (alert.score < filters.minScore || alert.relativeVolume < filters.minRvol) return false;
      if (filters.watchlistOnly && !watchlist.includes(alert.symbol)) return false;
      return true;
    });
    return rows.sort((a, b) => {
      const left = a[sortKey]; const right = b[sortKey];
      const result = typeof left === "string" ? left.localeCompare(String(right)) : Number(left) - Number(right);
      return sortAsc ? result : -result;
    });
  }, [stockAlerts, filters, tab, sortKey, sortAsc, watchlist, settings.showExtendedHours]);
  const sort = (key: SortKey) => { if (sortKey === key) setSortAsc((value) => !value); else { setSortKey(key); setSortAsc(false); } };
  const reset = () => { setFilters(defaultFilters); setTab("live"); };
  const exportRows = () => {
    const rows = filtered.map((alert) => ({ time: tapeTime(alert.timestamp), symbol: alert.symbol, alert: alert.alertType, direction: alert.direction, session: alert.session, alertPrice: alert.alertPrice, last: alert.last, high: alert.high, maxGainPct: alert.gain.toFixed(3), relativeVolume: alert.relativeVolume.toFixed(2), velocityPct: alert.velocity.toFixed(3), dollarVolume: Math.round(alert.dollarVolume), score: alert.score, status: alert.status, reason: alert.reason, invalidation: alert.invalidation }));
    if (downloadCsv("signalforge-stock-scanner-simulated.csv", rows)) toast.success(`${rows.length} stock alerts exported`);
    else toast.error("No rows match this screen");
  };
  const activeFilterCount = filters.types.length + (filters.direction !== "all" ? 1 : 0) + (filters.session !== "all" ? 1 : 0) + (filters.minScore > 50 ? 1 : 0) + (filters.minRvol > 0 ? 1 : 0) + (filters.watchlistOnly ? 1 : 0) + (filters.query ? 1 : 0);
  return (
    <>
      <PageHeader title="Stock scanner" description="Rule-based price and volume anomalies with full evidence, liquidity context, and post-alert tracking." meta={<span className="font-mono text-[10px] text-muted-foreground">{filtered.length} MATCHES</span>} actions={<><Button size="sm" variant="outline" onClick={exportRows}><Download />Export</Button><Button size="sm" onClick={() => setRuleOpen(true)}><BellPlus />Create rule</Button></>} />

      <div className="mb-3 flex flex-wrap items-center gap-2 border-b pb-3">
        <div className="segmented">{(["live", "performance", "dismissed"] as const).map((item) => <button key={item} data-active={tab === item} onClick={() => setTab(item)}>{item === "live" ? "Live alerts" : item === "performance" ? "Top performance" : "Dismissed"}</button>)}</div>
        <Button variant={filtersOpen ? "secondary" : "outline"} size="sm" onClick={() => setFiltersOpen((open) => !open)}><Filter />Filters{activeFilterCount > 0 && <span className="rounded-full bg-market-up px-1.5 font-mono text-[9px] text-background">{activeFilterCount}</span>}</Button>
        <DropdownMenu><DropdownMenuTrigger asChild><Button variant="outline" size="sm"><Bookmark />Saved screens<ChevronDown /></Button></DropdownMenuTrigger><DropdownMenuContent align="start" className="w-64 rounded-sm">
          <DropdownMenuItem onClick={() => setSaveOpen(true)}><Save />Save current screen</DropdownMenuItem>
          {screens.map((screen, index) => <div key={`${screen.name}-${index}`} className="flex items-center"><DropdownMenuItem className="flex-1" onClick={() => { setFilters(screen.filters); toast.success(`Loaded “${screen.name}”`); }}>{screen.name}</DropdownMenuItem><button className="mr-1 flex size-7 items-center justify-center text-muted-foreground hover:text-destructive" onClick={() => setScreens((current) => current.filter((_, itemIndex) => itemIndex !== index))} aria-label={`Delete ${screen.name}`}><Trash2 className="size-3.5" /></button></div>)}
          {!screens.length && <div className="px-3 py-2 text-xs text-muted-foreground">No custom screens saved yet.</div>}
        </DropdownMenuContent></DropdownMenu>
        <div className="ml-auto flex items-center gap-3 font-mono text-[10px] text-muted-foreground"><span>MED RVOL <strong className="font-normal text-foreground">{median(filtered.map((item) => item.relativeVolume)).toFixed(2)}×</strong></span><span>MED MAX GAIN <strong className="font-normal text-market-up">{median(filtered.map((item) => item.gain)).toFixed(2)}%</strong></span></div>
      </div>

      {filtersOpen && <section className="mb-3 border bg-surface p-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6">
          <div className="xl:col-span-2"><label htmlFor="stock-query" className="terminal-label">Symbol or alert</label><Input id="stock-query" value={filters.query} onChange={(event) => setFilters((current) => ({ ...current, query: event.target.value }))} placeholder="NVDA, Price Spike…" className="terminal-input" /></div>
          <div><label className="terminal-label">Direction</label><Select value={filters.direction} onValueChange={(value) => setFilters((current) => ({ ...current, direction: value as Filters["direction"] }))}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">All directions</SelectItem><SelectItem value="bullish">Bullish</SelectItem><SelectItem value="bearish">Bearish</SelectItem></SelectContent></Select></div>
          <div><label className="terminal-label">Session</label><Select value={filters.session} onValueChange={(value) => setFilters((current) => ({ ...current, session: value as Filters["session"] }))}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">All sessions</SelectItem><SelectItem value="Pre-market">Pre-market</SelectItem><SelectItem value="Regular">Regular</SelectItem><SelectItem value="After-hours">After-hours</SelectItem></SelectContent></Select></div>
          <div><label htmlFor="stock-rvol" className="terminal-label">Minimum relative volume</label><Input id="stock-rvol" type="number" min="0" step="0.5" value={filters.minRvol} onChange={(event) => setFilters((current) => ({ ...current, minRvol: Math.max(0, Number(event.target.value)) }))} className="terminal-input" /></div>
          <div className="flex items-end justify-between gap-3 border px-3 py-2"><label htmlFor="stock-watchlist" className="text-xs">Watchlist only</label><Switch id="stock-watchlist" checked={filters.watchlistOnly} onCheckedChange={(value) => setFilters((current) => ({ ...current, watchlistOnly: value }))} /></div>
        </div>
        <div className="mt-3 grid gap-4 lg:grid-cols-[1fr_260px_auto] lg:items-end">
          <div><div className="terminal-label">Alert families</div><div className="flex flex-wrap gap-1.5">{alertTypes.map((type) => <button key={type} onClick={() => setFilters((current) => ({ ...current, types: current.types.includes(type) ? current.types.filter((item) => item !== type) : [...current.types, type] }))} className={cn("min-h-8 rounded-[2px] border px-2.5 font-condensed text-[11px] transition-colors", filters.types.includes(type) ? "border-market-blue/50 bg-market-blue/10 text-market-blue" : "text-muted-foreground hover:bg-accent hover:text-foreground")} aria-pressed={filters.types.includes(type)}>{type}</button>)}</div></div>
          <div><div className="mb-2 flex justify-between"><label className="terminal-label mb-0">Minimum score</label><span className="font-mono text-xs text-market-up">{filters.minScore}</span></div><Slider min={40} max={95} step={1} value={[filters.minScore]} onValueChange={([value]) => setFilters((current) => ({ ...current, minScore: value }))} /></div>
          <Button variant="ghost" size="sm" onClick={reset}><RotateCcw />Reset</Button>
        </div>
      </section>}

      <section className="terminal-panel overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[68rem] border-collapse">
            <thead className="bg-surface-inset"><tr><th className="data-head w-8"></th><SortableHead label="Time" sortKey="timestamp" current={sortKey} asc={sortAsc} onSort={sort} /><SortableHead label="Symbol" sortKey="symbol" current={sortKey} asc={sortAsc} onSort={sort} /><th className="data-head">Alert</th><th className="data-head">Direction</th><SortableHead label="Alert" sortKey="alertPrice" current={sortKey} asc={sortAsc} onSort={sort} right /><SortableHead label="Last" sortKey="last" current={sortKey} asc={sortAsc} onSort={sort} right /><SortableHead label="High" sortKey="high" current={sortKey} asc={sortAsc} onSort={sort} right /><SortableHead label="Max gain" sortKey="gain" current={sortKey} asc={sortAsc} onSort={sort} right /><SortableHead label="RVOL" sortKey="relativeVolume" current={sortKey} asc={sortAsc} onSort={sort} right /><SortableHead label="Velocity" sortKey="velocity" current={sortKey} asc={sortAsc} onSort={sort} right /><th className="data-head text-right">$ volume</th><SortableHead label="Score" sortKey="score" current={sortKey} asc={sortAsc} onSort={sort} right /><th className="data-head text-right">Track</th></tr></thead>
            <tbody className="divide-y divide-border/60">{filtered.map((alert, index) => {
              return <tr key={alert.id} className={cn("tape-row", alert.status === "new" && "bg-market-up/[0.025]", index === 0 && "animate-tape-in")}>
                <td className="data-cell px-1"><button className={cn("flex size-7 items-center justify-center rounded-sm text-muted-foreground hover:bg-accent hover:text-market-amber", alert.pinned && "text-market-amber")} onClick={() => togglePin(alert.id)} aria-label={alert.pinned ? "Unpin alert" : "Pin alert"}><Bookmark className={cn("size-3.5", alert.pinned && "fill-current")} /></button></td>
                <td className="data-cell whitespace-nowrap text-muted-foreground">{tapeTime(alert.timestamp)}<span className="block text-[8px]">{alert.session}</span></td>
                <td className="data-cell"><div className="flex items-center gap-1"><WatchButton symbol={alert.symbol} compact /><SymbolButton symbol={alert.symbol} navigateToChart={false} /></div></td>
                <td className="data-cell p-0"><button onClick={() => { setSelectedAlertId(alert.id); setAlertStatus(alert.id, "tracking"); }} className="flex min-h-10 w-full items-center gap-2 px-3 text-left font-sans text-xs font-medium hover:text-market-up">{alert.alertType}<SlidersHorizontal className="size-3 text-muted-foreground opacity-0 transition-opacity hover:opacity-100" /></button></td>
                <td className="data-cell"><DirectionBadge direction={alert.direction} /></td>
                <td className="data-cell text-right">{money(alert.alertPrice)}</td><td className="data-cell text-right">{money(alert.last)}</td><td className="data-cell text-right">{money(alert.high)}</td>
                <td className="data-cell text-right"><Change value={alert.gain} /></td><td className="data-cell text-right text-market-blue">{number(alert.relativeVolume)}×</td><td className="data-cell text-right"><Change value={alert.velocity} /></td>
                <td className="data-cell text-right text-muted-foreground">{compactMoney(alert.dollarVolume)}</td><td className="data-cell text-right"><ScoreBadge score={alert.score} /></td>
                <td className="data-cell text-right"><Button size="sm" variant="ghost" onClick={() => { setSelectedAlertId(alert.id); setAlertStatus(alert.id, "tracking"); }}>Inspect</Button></td>
              </tr>;
            })}</tbody>
          </table>
        </div>
        {!filtered.length && <EmptyState onReset={reset} description={tab === "dismissed" ? "Dismissed alerts will appear here for review and export." : "No stock alerts satisfy every active filter."} />}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t px-3 py-2 font-mono text-[9px] uppercase tracking-wide text-muted-foreground"><span>Scenario universe · 26 symbols · live state updates</span><span>{filtered.length} of {stockAlerts.length} alerts · export includes all matches</span></div>
      </section>
      <RuleBuilder open={ruleOpen} onOpenChange={setRuleOpen} defaultMarket="stocks" />
      <Dialog open={saveOpen} onOpenChange={setSaveOpen}><DialogContent className="rounded-sm"><DialogHeader><DialogTitle>Save stock screen</DialogTitle><DialogDescription>Stores all active filters in this browser.</DialogDescription></DialogHeader><form onSubmit={(event) => { event.preventDefault(); if (screenName.trim().length < 3) return; setScreens((current) => [...current.filter((item) => item.name !== screenName.trim()), { name: screenName.trim(), filters }]); setSaveOpen(false); toast.success("Screen saved"); }}><label className="terminal-label" htmlFor="screen-name">Screen name</label><Input id="screen-name" className="terminal-input" minLength={3} required value={screenName} onChange={(event) => setScreenName(event.target.value)} /><DialogFooter className="mt-4"><Button type="button" variant="ghost" onClick={() => setSaveOpen(false)}>Cancel</Button><Button type="submit">Save screen</Button></DialogFooter></form></DialogContent></Dialog>
    </>
  );
}

function SortableHead({ label, sortKey, current, asc, onSort, right = false }: { label: string; sortKey: SortKey; current: SortKey; asc: boolean; onSort: (key: SortKey) => void; right?: boolean }) {
  return <th className={cn("data-head", right && "text-right")} aria-sort={current === sortKey ? asc ? "ascending" : "descending" : "none"}><button className={cn("inline-flex min-h-8 items-center gap-1 uppercase", right && "flex-row-reverse", current === sortKey && "text-foreground")} onClick={() => onSort(sortKey)}>{label}<ChevronDown className={cn("size-3 transition-transform", current === sortKey && asc && "rotate-180", current !== sortKey && "opacity-30")} /></button></th>;
}

function median(values: number[]) {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b); const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}
