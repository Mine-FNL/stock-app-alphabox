import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Download, Search } from "lucide-react";
import { toast } from "sonner";
import { useData } from "@/providers/DataProvider";
import { useCompany, useOptionRecord } from "@/hooks/useMarketData";
import { optionContracts, searchCompanies } from "@/lib/data";
import { compact, compactMoney, dateLabel, downloadCsv, has, money, percent, shortDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { EmptyState, PageHeader, Panel, Stat, SymbolButton, WatchButton } from "@/components/terminal/primitives";
import { cn } from "@/lib/utils";

type SortKey = "premium" | "volume" | "volumeOi" | "expiry" | "strike";

export default function OptionsFlow() {
  const { index, selectedSymbol, setSelectedSymbol, watchlist } = useData();
  const [query, setQuery] = useState("");
  const [expiry, setExpiry] = useState("all");
  const [right, setRight] = useState<"all" | "C" | "P">("all");
  const [minVolume, setMinVolume] = useState(0);
  const [unusualOnly, setUnusualOnly] = useState(false);
  const [sortKey, setSortKey] = useState<SortKey>("premium");
  const [asc, setAsc] = useState(false);
  const ticker = selectedSymbol;
  const { record, loading } = useOptionRecord(ticker);
  const { company } = useCompany(ticker);
  const matches = useMemo(() => searchCompanies(index, query, 6), [index, query]);
  const contracts = useMemo(() => optionContracts(ticker, record), [ticker, record]);
  const expiries = useMemo(() => Array.from(new Set(contracts.map((item) => item.expiry))).sort(), [contracts]);

  const filtered = useMemo(() => {
    return contracts.filter((item) => {
      if (expiry !== "all" && item.expiry !== expiry) return false;
      if (right !== "all" && item.right !== right) return false;
      if (item.volume < minVolume) return false;
      if (unusualOnly && !(has(item.volumeOi) && item.volumeOi >= 1)) return false;
      return true;
    }).sort((a, b) => {
      const left = sortKey === "expiry" ? a.expiry : a[sortKey];
      const rightValue = sortKey === "expiry" ? b.expiry : b[sortKey];
      if (left == null && rightValue == null) return 0;
      if (left == null) return 1;
      if (rightValue == null) return -1;
      const result = typeof left === "string" ? left.localeCompare(String(rightValue)) : Number(left) - Number(rightValue);
      return (asc ? 1 : -1) * result;
    });
  }, [contracts, expiry, right, minVolume, unusualOnly, sortKey, asc]);

  const summary = useMemo(() => {
    let callVolume = 0, putVolume = 0, callPremium = 0, putPremium = 0;
    for (const item of contracts) {
      if (item.right === "C") { callVolume += item.volume; callPremium += item.premium ?? 0; }
      else { putVolume += item.volume; putPremium += item.premium ?? 0; }
    }
    return { callVolume, putVolume, callPremium, putPremium, ratio: callVolume > 0 ? putVolume / callVolume : null };
  }, [contracts]);

  const byExpiry = useMemo(() => {
    const map = new Map<string, { calls: number; puts: number }>();
    for (const item of contracts) {
      if (item.premium == null) continue;
      const row = map.get(item.expiry) ?? { calls: 0, puts: 0 };
      if (item.right === "C") row.calls += item.premium; else row.puts += item.premium;
      map.set(item.expiry, row);
    }
    return Array.from(map.entries()).sort(([a], [b]) => a.localeCompare(b)).slice(0, 12).map(([expiry, row]) => ({ expiry: shortDate(expiry), ...row }));
  }, [contracts]);

  const choose = (symbol: string) => { setSelectedSymbol(symbol); setQuery(""); setExpiry("all"); };
  const exportRows = () => {
    const rows = filtered.map((item) => ({ symbol: item.symbol, expiry: item.expiry, type: item.right === "C" ? "Call" : "Put", strike: item.strike, bid: item.bid, ask: item.ask, last: item.last, price: item.price, iv: item.iv, volume: item.volume, open_interest: item.openInterest, volume_oi: item.volumeOi, estimated_premium: item.premium }));
    if (downloadCsv(`alphabox-options-${ticker}.csv`, rows)) toast.success(`${rows.length} contracts exported`);
  };

  return (
    <>
      <PageHeader
        title="Options"
        description="Listed option quotes for a company: volume, open interest, implied volatility and estimated premium at the midpoint of the bid and ask."
        meta={<span className="font-mono text-[10px] text-muted-foreground">{record ? `${contracts.length.toLocaleString("en-US")} CONTRACTS ON FILE` : "NO QUOTES ON FILE"}</span>}
        actions={<Button size="sm" variant="outline" onClick={exportRows}><Download />Export contracts</Button>}
      />

      <div className="mb-3 flex flex-wrap items-center gap-2 border-b pb-3">
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-2.5 size-3.5 text-muted-foreground" />
          <Input className="terminal-input pl-9" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`${ticker} · search another company`} aria-label="Search for a company's options" />
          {matches.length > 0 && <div className="absolute left-0 right-0 top-10 z-40 border bg-popover shadow-lg">
            {matches.map((row) => <button key={row[0]} onClick={() => choose(row[0])} className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-accent"><span className="font-mono font-semibold">{row[0]}</span><span className="truncate text-muted-foreground">{row[1]}</span></button>)}
          </div>}
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {watchlist.slice(0, 8).map((symbol) => <button key={symbol} onClick={() => choose(symbol)} className={`min-h-8 rounded-[2px] border px-2 font-mono text-[11px] ${symbol === ticker ? "border-market-up/50 text-market-up" : "text-muted-foreground hover:bg-accent hover:text-foreground"}`}>{symbol}</button>)}
        </div>
        <div className="ml-auto flex items-center gap-2">
          <span className="font-mono text-[10px] text-muted-foreground">{record?.at ? `QUOTES AS OF ${dateLabel(record.at).toUpperCase()}` : ""}</span>
          <WatchButton symbol={ticker} />
        </div>
      </div>

      <div className="mb-4 grid grid-cols-2 overflow-hidden border bg-surface lg:grid-cols-5">
        <Stat label="Spot" value={money(record?.s ?? company?.close)} detail={company?.name || ticker} />
        <Stat label="Call volume" value={record ? compact(summary.callVolume) : "–"} detail={record ? `${compactMoney(summary.callPremium)} est. premium` : "No chain on file"} />
        <Stat label="Put volume" value={record ? compact(summary.putVolume) : "–"} detail={record ? `${compactMoney(summary.putPremium)} est. premium` : "No chain on file"} />
        <Stat label="Put / call volume" value={has(summary.ratio) ? summary.ratio.toFixed(2) : "–"} detail="Contracts traded" />
        <Stat label="Expiries" value={record ? String(expiries.length) : "–"} detail="With stored quotes" />
      </div>

      {loading ? <div className="flex min-h-48 items-center justify-center text-xs text-muted-foreground">Loading option quotes…</div>
        : !contracts.length ? <Panel title={`${ticker} options`} contentClassName="p-0"><EmptyState title="No option quotes on file" description="Option chains are stored separately from company data. This company does not have a stored chain yet." /></Panel>
          : (
            <>
              <section className="mb-3 border bg-surface p-3">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                  <div>
                    <label className="terminal-label">Expiry</label>
                    <Select value={expiry} onValueChange={setExpiry}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">All expiries</SelectItem>{expiries.map((item) => <SelectItem key={item} value={item}>{shortDate(item)}</SelectItem>)}</SelectContent></Select>
                  </div>
                  <div>
                    <label className="terminal-label">Type</label>
                    <Select value={right} onValueChange={(value) => setRight(value as "all" | "C" | "P")}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">Calls and puts</SelectItem><SelectItem value="C">Calls</SelectItem><SelectItem value="P">Puts</SelectItem></SelectContent></Select>
                  </div>
                  <div>
                    <label htmlFor="min-volume" className="terminal-label">Minimum volume</label>
                    <Input id="min-volume" type="number" min="0" step="10" className="terminal-input" value={minVolume} onChange={(event) => setMinVolume(Math.max(0, Number(event.target.value) || 0))} />
                  </div>
                  <div>
                    <label className="terminal-label">Sort by</label>
                    <Select value={sortKey} onValueChange={(value) => setSortKey(value as SortKey)}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="premium">Estimated premium</SelectItem><SelectItem value="volume">Volume</SelectItem><SelectItem value="volumeOi">Volume / open interest</SelectItem><SelectItem value="expiry">Expiry</SelectItem><SelectItem value="strike">Strike</SelectItem></SelectContent></Select>
                  </div>
                  <div className="flex items-end gap-3">
                    <div className="flex flex-1 items-center justify-between gap-2 border px-3 py-2">
                      <label htmlFor="unusual-only" className="text-xs">Volume ≥ open interest</label>
                      <Switch id="unusual-only" checked={unusualOnly} onCheckedChange={setUnusualOnly} />
                    </div>
                    <Button variant="outline" size="icon" className="size-9 shrink-0" onClick={() => setAsc((value) => !value)} aria-label={asc ? "Sort ascending" : "Sort descending"} title={asc ? "Lowest first" : "Highest first"}>{asc ? "↑" : "↓"}</Button>
                  </div>
                </div>
              </section>

              {byExpiry.length > 0 && <Panel title="Estimated premium by expiry" subtitle="Midpoint of bid and ask times volume; it does not show whether trades were buys or sells" className="mb-4" contentClassName="h-[260px] p-3">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={byExpiry} margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
                    <CartesianGrid stroke="oklch(var(--border) / .38)" vertical={false} strokeDasharray="2 4" />
                    <XAxis dataKey="expiry" tick={{ fill: "oklch(var(--muted-foreground))", fontSize: 10, fontFamily: "IBM Plex Mono" }} tickLine={false} axisLine={false} />
                    <YAxis tick={{ fill: "oklch(var(--muted-foreground))", fontSize: 10, fontFamily: "IBM Plex Mono" }} tickLine={false} axisLine={false} tickFormatter={(value: number) => compactMoney(value)} width={64} />
                    <Tooltip contentStyle={{ background: "oklch(var(--popover))", border: "1px solid oklch(var(--border))", borderRadius: 2, fontFamily: "IBM Plex Mono", fontSize: 11 }} formatter={(value: number) => compactMoney(value)} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="calls" name="Calls" stackId="premium" fill="oklch(var(--market-up))" isAnimationActive={false} />
                    <Bar dataKey="puts" name="Puts" stackId="premium" fill="oklch(var(--market-down))" isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </Panel>}

              <section className="terminal-panel overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[76rem] border-collapse">
                    <thead className="bg-surface-inset">
                      <tr>
                        <th className="data-head">Company</th><th className="data-head">Expiry</th><th className="data-head">Type</th>
                        <th className="data-head text-right">Strike</th><th className="data-head text-right">Bid</th><th className="data-head text-right">Ask</th><th className="data-head text-right">Last</th>
                        <th className="data-head text-right">IV</th><th className="data-head text-right">Volume</th><th className="data-head text-right">Open interest</th>
                        <th className="data-head text-right">Volume / OI</th><th className="data-head text-right">Est. premium</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {filtered.slice(0, 250).map((item) => (
                        <tr key={item.id} className="tape-row">
                          <td className="data-cell"><SymbolButton symbol={item.symbol} navigateToChart={false} /></td>
                          <td className="data-cell">{shortDate(item.expiry)}<span className="block text-[9px] text-muted-foreground">{has(item.dte) ? `${item.dte} days` : ""}</span></td>
                          <td className={cn("data-cell", item.right === "C" ? "text-market-up" : "text-market-down")}>{item.right === "C" ? "Call" : "Put"}</td>
                          <td className="data-cell text-right">{money(item.strike)}</td>
                          <td className="data-cell text-right">{money(item.bid)}</td>
                          <td className="data-cell text-right">{money(item.ask)}</td>
                          <td className="data-cell text-right">{money(item.last)}</td>
                          <td className="data-cell text-right">{percent(item.iv, 0)}</td>
                          <td className="data-cell text-right">{item.volume.toLocaleString("en-US")}</td>
                          <td className="data-cell text-right">{item.openInterest.toLocaleString("en-US")}</td>
                          <td className={cn("data-cell text-right", has(item.volumeOi) && item.volumeOi >= 1 && "text-market-amber")}>{has(item.volumeOi) ? `${item.volumeOi.toFixed(2)}×` : "–"}</td>
                          <td className="data-cell text-right font-semibold">{compactMoney(item.premium)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {!filtered.length && <EmptyState onReset={() => { setExpiry("all"); setRight("all"); setMinVolume(0); setUnusualOnly(false); }} description="No contracts match these filters." />}
                <div className="flex flex-wrap items-center justify-between gap-2 border-t px-3 py-2 font-mono text-[9px] uppercase tracking-wide text-muted-foreground">
                  <span>Estimated premium = price × volume × 100; it does not show trade direction</span>
                  <span>{Math.min(250, filtered.length).toLocaleString("en-US")} of {filtered.length.toLocaleString("en-US")} shown</span>
                </div>
              </section>
            </>
          )}
    </>
  );
}
