import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { ArrowDown, ArrowUp, Download, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { useData } from "@/providers/DataProvider";
import { compactMoney, dateLabel, downloadCsv, has, multiple, percent, points, signedPercent } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { EmptyState, PageHeader, SymbolButton, WatchButton } from "@/components/terminal/primitives";
import { cn } from "@/lib/utils";

const LENSES: Array<[string, string]> = [
  ["value_peer", "Value"], ["quality_peer", "Quality"], ["growth_peer", "Growth"],
  ["momentum_peer", "Momentum"], ["stability_peer", "Stability"], ["payout_peer", "Payout"],
];
const CAPS = [[0, "Any size"], [1e8, "Over $100M"], [3e8, "Over $300M"], [1e9, "Over $1B"], [2e9, "Over $2B"], [1e10, "Over $10B"], [5e10, "Over $50B"]] as const;
const PRESETS: Array<{ name: string; filters: Array<[string, number]> }> = [
  { name: "Cheap and profitable", filters: [["ey", 0.06], ["roic", 0.15]] },
  { name: "Fast growing", filters: [["rev_g", 0.25], ["opm", 0.1]] },
  { name: "High dividend", filters: [["divy", 0.04]] },
  { name: "Strong momentum", filters: [["mom12", 0.4]] },
];

export default function StockScanner() {
  const { ranks, rankCols, index, ranksAt } = useData();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [sector, setSector] = useState("all");
  const [minCap, setMinCap] = useState(2e9);
  const [sortKey, setSortKey] = useState("cap");
  const [asc, setAsc] = useState(false);
  const [minFilters, setMinFilters] = useState<Array<[string, number]>>([]);
  const [limit, setLimit] = useState(100);

  const sectors = useMemo(() => Array.from(new Set(ranks.map((row) => row.sector).filter(Boolean))).sort() as string[], [ranks]);
  const metrics = useMemo(() => index?.metrics || {}, [index]);
  const sortOptions = useMemo(() => {
    const options: Array<[string, string]> = [["cap", "Market value"], ["y1", "1-year return"], ...LENSES.map(([key, label]) => [key, `${label} score`] as [string, string])];
    for (const [key, meta] of Object.entries(metrics)) {
      if (rankCols.includes(key)) options.push([key, meta[1]]);
    }
    return options;
  }, [metrics, rankCols]);

  const formatMeasure = (key: string, value: number | null | undefined) => {
    if (!has(value)) return "–";
    const meta = metrics[key];
    if (key === "cap") return compactMoney(value);
    if (key === "y1" || key.endsWith("_peer") || key.endsWith("_all")) return key === "y1" ? signedPercent(value) : String(Math.round(value));
    if (meta) return meta[2] === "pct" ? percent(value) : meta[2] === "pts" ? points(value) : meta[2] === "x" ? multiple(value, 2) : String(value);
    return String(value);
  };

  const filtered = useMemo(() => {
    const wanted = query.trim().toLowerCase();
    return ranks.filter((row) => {
      const cap = row.cap as number | null;
      if (has(cap) && cap < minCap) return false;
      if (sector !== "all" && row.sector !== sector) return false;
      if (wanted && !`${row.t} ${row.name} ${row.industry} ${row.sector}`.toLowerCase().includes(wanted)) return false;
      for (const [key, minimum] of minFilters) {
        const value = row[key];
        if (!has(value as number) || (value as number) < minimum) return false;
      }
      return true;
    }).sort((a, b) => {
      const left = a[sortKey];
      const right = b[sortKey];
      if (!has(left as number) && !has(right as number)) return String(a.t).localeCompare(String(b.t));
      if (!has(left as number)) return 1;
      if (!has(right as number)) return -1;
      return (asc ? 1 : -1) * ((left as number) - (right as number)) || String(a.t).localeCompare(String(b.t));
    });
  }, [ranks, query, sector, minCap, minFilters, sortKey, asc]);

  const visible = filtered.slice(0, limit);
  const extraColumn = !["cap", "y1"].includes(sortKey) && !LENSES.some(([key]) => key === sortKey);
  const reset = () => { setQuery(""); setSector("all"); setMinCap(2e9); setSortKey("cap"); setAsc(false); setMinFilters([]); setLimit(100); };
  const exportRows = () => {
    const rows = filtered.map((row) => {
      const out: Record<string, unknown> = { ticker: row.t, name: row.name, sector: row.sector, industry: row.industry, market_cap: row.cap, return_1y: row.y1 };
      for (const [key] of LENSES) out[key] = row[key];
      for (const key of Object.keys(metrics)) if (rankCols.includes(key)) out[key] = row[key];
      return out;
    });
    if (downloadCsv("alphabox-screener.csv", rows)) toast.success(`${rows.length} companies exported`);
  };

  return (
    <>
      <PageHeader
        title="Screener"
        description="Every company with stored measures. Filter by size, sector and thresholds, then sort by any score or measure."
        meta={<span className="font-mono text-[10px] text-muted-foreground">{filtered.length.toLocaleString("en-US")} MATCHES</span>}
        actions={<Button size="sm" variant="outline" onClick={exportRows}><Download />Export CSV</Button>}
      />

      <div className="mb-3 flex flex-wrap items-center gap-2 border-b pb-3">
        <span className="text-xs text-muted-foreground">Start from</span>
        {PRESETS.map((preset) => <button key={preset.name} onClick={() => { setMinFilters(preset.filters); setMinCap(2e9); setLimit(100); }} className="min-h-8 rounded-[2px] border px-2.5 font-condensed text-[11px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground">{preset.name}</button>)}
        <span className="ml-auto font-mono text-[10px] text-muted-foreground">Measures as of {dateLabel(ranksAt || index?.prices)}</span>
      </div>

      <section className="mb-3 border bg-surface p-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="lg:col-span-2">
            <label htmlFor="screener-query" className="terminal-label">Company, ticker or industry</label>
            <Input id="screener-query" className="terminal-input" value={query} onChange={(event) => { setQuery(event.target.value); setLimit(100); }} placeholder="NVDA, semiconductors…" />
          </div>
          <div>
            <label className="terminal-label">Sector</label>
            <Select value={sector} onValueChange={(value) => { setSector(value); setLimit(100); }}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">All sectors</SelectItem>{sectors.map((item) => <SelectItem key={item} value={item}>{item}</SelectItem>)}</SelectContent></Select>
          </div>
          <div>
            <label className="terminal-label">Market value</label>
            <Select value={String(minCap)} onValueChange={(value) => { setMinCap(Number(value)); setLimit(100); }}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent>{CAPS.map(([value, label]) => <SelectItem key={value} value={String(value)}>{label}</SelectItem>)}</SelectContent></Select>
          </div>
          <div>
            <label className="terminal-label">Sort by</label>
            <div className="flex gap-1">
              <Select value={sortKey} onValueChange={(value) => { setSortKey(value); setLimit(100); }}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent>{sortOptions.map(([key, label]) => <SelectItem key={key} value={key}>{label}</SelectItem>)}</SelectContent></Select>
              <Button variant="outline" size="icon" className="size-9 shrink-0" onClick={() => setAsc((value) => !value)} aria-label={asc ? "Sort ascending" : "Sort descending"} title={asc ? "Lowest first" : "Highest first"}>{asc ? <ArrowUp className="size-4" /> : <ArrowDown className="size-4" />}</Button>
            </div>
          </div>
        </div>
        {minFilters.length > 0 && <div className="mt-3 flex flex-wrap items-center gap-2 border-t pt-3">
          <span className="terminal-label mb-0">Minimums</span>
          {minFilters.map(([key, value]) => <span key={key} className="rounded-[2px] border bg-surface-inset px-2 py-1 font-mono text-[10px]">{metrics[key]?.[1] || key} ≥ {formatMeasure(key, value)}</span>)}
          <Button variant="ghost" size="sm" onClick={() => setMinFilters([])}><RotateCcw />Clear</Button>
        </div>}
      </section>

      <section className="terminal-panel overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[68rem] border-collapse">
            <thead className="bg-surface-inset">
              <tr>
                <th className="data-head">Company</th>
                <th className="data-head">Sector</th>
                <th className="data-head text-right">Market value</th>
                <th className="data-head text-right">1 year</th>
                {LENSES.map(([key, label]) => <th key={key} className="data-head text-right"><button className={cn("inline-flex min-h-8 items-center uppercase", sortKey === key && "text-foreground")} onClick={() => { setSortKey(key); setAsc(false); }}>{label}</button></th>)}
                {extraColumn && <th className="data-head text-right">{metrics[sortKey]?.[1] || sortKey}</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {visible.map((row) => {
                const ticker = String(row.t);
                return (
                  <tr key={ticker} className="tape-row cursor-pointer" onClick={() => navigate(`/charts?symbol=${encodeURIComponent(ticker)}`)}>
                    <td className="data-cell">
                      <div className="flex items-center gap-1"><WatchButton symbol={ticker} compact /><SymbolButton symbol={ticker} navigateToChart={false} /></div>
                      <span className="block max-w-56 truncate text-[10px] text-muted-foreground">{String(row.name || "")} · {String(row.industry || "–")}</span>
                    </td>
                    <td className="data-cell font-sans text-[11px] text-muted-foreground">{String(row.sector || "–")}</td>
                    <td className="data-cell text-right">{compactMoney(row.cap as number)}</td>
                    <td className={cn("data-cell text-right", has(row.y1 as number) ? ((row.y1 as number) >= 0 ? "text-market-up" : "text-market-down") : "")}>{signedPercent(row.y1 as number)}</td>
                    {LENSES.map(([key]) => <td key={key} className="data-cell text-right">{has(row[key] as number) ? Math.round(row[key] as number) : "–"}</td>)}
                    {extraColumn && <td className="data-cell text-right">{formatMeasure(sortKey, row[sortKey] as number | null)}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {!visible.length && <EmptyState onReset={reset} description="No company matches these filters." />}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t px-3 py-2 font-mono text-[9px] uppercase tracking-wide text-muted-foreground">
          <span>Scores are percentiles against the company's industry; 100 is best</span>
          <span>{visible.length.toLocaleString("en-US")} of {filtered.length.toLocaleString("en-US")} shown</span>
        </div>
        {filtered.length > limit && <div className="border-t p-3 text-center"><Button variant="outline" size="sm" onClick={() => setLimit((value) => value + 200)}>Show 200 more</Button></div>}
      </section>
    </>
  );
}
