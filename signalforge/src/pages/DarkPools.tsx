import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Search } from "lucide-react";
import { useData } from "@/providers/DataProvider";
import { useCompany } from "@/hooks/useMarketData";
import { searchCompanies } from "@/lib/data";
import { dateLabel, has, percent, points, shortDate } from "@/lib/format";
import { Input } from "@/components/ui/input";
import { Change, EmptyState, PageHeader, Panel, Stat, SymbolButton, WatchButton } from "@/components/terminal/primitives";

export default function DarkPools() {
  const { index, selectedSymbol, setSelectedSymbol, watchlist } = useData();
  const [query, setQuery] = useState("");
  const ticker = selectedSymbol;
  const { company, loading } = useCompany(ticker);
  const matches = useMemo(() => searchCompanies(index, query, 6), [index, query]);
  const dark = company?.dark ?? null;
  const history = useMemo(() => {
    const d = dark?.hist?.d;
    const v = dark?.hist?.v;
    if (!Array.isArray(d) || !Array.isArray(v)) return [];
    return d.map((date, i) => ({ date, share: v[i] == null ? null : v[i] * 100 })).filter((row) => has(row.share)).slice(-252);
  }, [dark]);
  const choose = (symbol: string) => { setSelectedSymbol(symbol); setQuery(""); };

  return (
    <>
      <PageHeader
        title="Off-exchange trading"
        description="The share of a company's trading reported off-exchange, including dark pools and wholesalers' internalised orders, from FINRA volume and daily bars."
        meta={<span className="font-mono text-[10px] text-muted-foreground">{dark?.at ? `AS OF ${dateLabel(dark.at).toUpperCase()}` : "NO DATE ON FILE"}</span>}
      />

      <div className="mb-3 flex flex-wrap items-center gap-2 border-b pb-3">
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-2.5 size-3.5 text-muted-foreground" />
          <Input className="terminal-input pl-9" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`${ticker} · search another company`} aria-label="Search for a company's off-exchange data" />
          {matches.length > 0 && <div className="absolute left-0 right-0 top-10 z-40 border bg-popover shadow-lg">
            {matches.map((row) => <button key={row[0]} onClick={() => choose(row[0])} className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-accent"><span className="font-mono font-semibold">{row[0]}</span><span className="truncate text-muted-foreground">{row[1]}</span></button>)}
          </div>}
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {watchlist.slice(0, 8).map((symbol) => <button key={symbol} onClick={() => choose(symbol)} className={`min-h-8 rounded-[2px] border px-2 font-mono text-[11px] ${symbol === ticker ? "border-market-up/50 text-market-up" : "text-muted-foreground hover:bg-accent hover:text-foreground"}`}>{symbol}</button>)}
        </div>
        <div className="ml-auto"><WatchButton symbol={ticker} /></div>
      </div>

      <div className="mb-4 grid grid-cols-2 overflow-hidden border bg-surface lg:grid-cols-6">
        <Stat label="Off-exchange, 20 days" value={percent(dark?.r20)} detail="Share of all trading" />
        <Stat label="Off-exchange, 63 days" value={percent(dark?.r63)} detail="Share of all trading" />
        <Stat label="Change vs prior 20 days" value={points(dark?.chg)} detail="Change in the share" tone={has(dark?.chg) ? (dark.chg >= 0 ? "up" : "down") : undefined} />
        <Stat label="Short share off-exchange" value={percent(dark?.sr20)} detail="Short sales' share of off-exchange volume" />
        <Stat label="Median day, last year" value={percent(dark?.med)} detail="Typical off-exchange share" />
        <Stat label="Rank among companies" value={has(dark?.pr) ? `${dark.pr}th` : "–"} detail="Percentile, 100 is highest" />
      </div>

      <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
        <Panel title={`${ticker} off-exchange share`} subtitle="Daily share of trading reported off-exchange over the last year" contentClassName="p-3">
          {loading ? <div className="flex h-64 items-center justify-center text-xs text-muted-foreground">Loading off-exchange data…</div>
            : !dark ? <EmptyState title="No off-exchange data on file" description="FINRA off-exchange volume is stored separately; this company does not have a stored report yet." />
              : history.length ? <div className="h-[320px]">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={history} margin={{ top: 6, right: 14, left: 0, bottom: 0 }}>
                    <CartesianGrid stroke="oklch(var(--border) / .38)" vertical={false} strokeDasharray="2 4" />
                    <XAxis dataKey="date" tick={{ fill: "oklch(var(--muted-foreground))", fontSize: 9, fontFamily: "IBM Plex Mono" }} tickLine={false} axisLine={false} minTickGap={40} tickFormatter={(value: string) => shortDate(value)} />
                    <YAxis tick={{ fill: "oklch(var(--muted-foreground))", fontSize: 9, fontFamily: "IBM Plex Mono" }} tickLine={false} axisLine={false} tickFormatter={(value: number) => `${value.toFixed(0)}%`} width={44} />
                    <Tooltip contentStyle={{ background: "oklch(var(--popover))", border: "1px solid oklch(var(--border))", borderRadius: 2, fontFamily: "IBM Plex Mono", fontSize: 11 }} formatter={(value: number) => [`${value.toFixed(1)}%`, "Off-exchange share"]} labelFormatter={(label) => dateLabel(String(label))} />
                    <Line type="monotone" dataKey="share" stroke="oklch(var(--market-blue))" strokeWidth={1.8} dot={false} isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div> : <EmptyState title="No daily history on file" description="This company has a summary but no daily off-exchange series." />}
          <p className="mt-2 text-[11px] leading-5 text-muted-foreground">Each point is the share of all trading reported off-exchange that day. Off-exchange includes dark pools and wholesalers' internalised orders; FINRA data does not identify individual prints, buyers or sellers.</p>
        </Panel>

        <div className="space-y-4">
          <Panel title={`${ticker} latest days`} subtitle="Off-exchange share, most recent first" contentClassName="p-0">
            {history.length ? <div className="max-h-[220px] overflow-y-auto"><table className="w-full"><thead><tr><th className="data-head">Date</th><th className="data-head text-right">Off-exchange</th></tr></thead><tbody className="divide-y divide-border/60">
              {[...history].reverse().slice(0, 10).map((row) => <tr key={row.date} className="tape-row"><td className="data-cell">{dateLabel(row.date)}</td><td className="data-cell text-right">{has(row.share) ? `${row.share.toFixed(1)}%` : "–"}</td></tr>)}
            </tbody></table></div> : <p className="p-4 text-sm text-muted-foreground">No daily points on file.</p>}
          </Panel>

          <Panel title="Across the market" subtitle={index?.dark_market?.r20 != null ? `${percent(index.dark_market.r20, 0)} of trading reported off-exchange over 20 days` : "Companies over $300 million with stored off-exchange data"} contentClassName="p-0">
            {(index?.dark || []).length ? <div className="max-h-[320px] overflow-y-auto"><table className="w-full"><thead><tr><th className="data-head">Company</th><th className="data-head text-right">20 days</th><th className="data-head text-right">Change</th></tr></thead><tbody className="divide-y divide-border/60">
              {(index?.dark || []).slice(0, 15).map((row, i) => {
                const [symbol, r20, , chg] = row;
                return <tr key={`${symbol}-${i}`} className="tape-row"><td className="data-cell"><SymbolButton symbol={symbol} navigateToChart={false} /></td><td className="data-cell text-right">{percent(r20)}</td><td className="data-cell text-right"><Change value={chg} /></td></tr>;
              })}
            </tbody></table></div> : <EmptyState title="No market-wide list on file" description="The site has not stored the market's off-exchange ranking yet." />}
          </Panel>
        </div>
      </div>
    </>
  );
}
