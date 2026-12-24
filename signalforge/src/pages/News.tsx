import { useMemo, useState } from "react";
import { Download, ExternalLink, Search } from "lucide-react";
import { toast } from "sonner";
import { useData } from "@/providers/DataProvider";
import { useCompany } from "@/hooks/useMarketData";
import { searchCompanies } from "@/lib/data";
import { compactMoney, dateLabel, downloadCsv, has, money, signedPercent } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EmptyState, PageHeader, Panel, Stat, WatchButton } from "@/components/terminal/primitives";

type Tab = "news" | "analysts" | "filings";
const PERIODS: Array<[string, string]> = [["0q", "Current quarter"], ["+1q", "Next quarter"], ["0y", "Current year"], ["+1y", "Next year"]];
const CONSENSUS: Record<string, string> = { strongBuy: "Strong buy", buy: "Buy", hold: "Hold", underperform: "Underperform", sell: "Sell" };

export default function News() {
  const { index, selectedSymbol, setSelectedSymbol, watchlist } = useData();
  const [tab, setTab] = useState<Tab>("news");
  const [query, setQuery] = useState("");
  const ticker = selectedSymbol;
  const { company, loading } = useCompany(ticker);
  const matches = useMemo(() => searchCompanies(index, query, 6), [index, query]);
  const news = company?.news || [];
  const est = company?.est ?? null;
  const events = company?.events || [];
  const choose = (symbol: string) => { setSelectedSymbol(symbol); setQuery(""); };

  const exportNews = () => {
    const rows = news.map(([published, title, publisher, url]) => ({ published, title, publisher, url }));
    if (downloadCsv(`alphabox-news-${ticker}.csv`, rows)) toast.success(`${rows.length} headlines exported`);
  };

  return (
    <>
      <PageHeader
        title="News & ratings"
        description="Recent headlines, analyst estimates and rating changes, and SEC filings for a company, from the site's stored snapshots."
        meta={<span className="font-mono text-[10px] text-muted-foreground">{company?.name?.toUpperCase() || ticker}</span>}
        actions={tab === "news" ? <Button size="sm" variant="outline" onClick={exportNews}><Download />Export headlines</Button> : undefined}
      />

      <div className="mb-3 flex flex-wrap items-center gap-2 border-b pb-3">
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-2.5 size-3.5 text-muted-foreground" />
          <Input className="terminal-input pl-9" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`${ticker} · search another company`} aria-label="Search for a company's news" />
          {matches.length > 0 && <div className="absolute left-0 right-0 top-10 z-40 border bg-popover shadow-lg">
            {matches.map((row) => <button key={row[0]} onClick={() => choose(row[0])} className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-accent"><span className="font-mono font-semibold">{row[0]}</span><span className="truncate text-muted-foreground">{row[1]}</span></button>)}
          </div>}
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {watchlist.slice(0, 8).map((symbol) => <button key={symbol} onClick={() => choose(symbol)} className={`min-h-8 rounded-[2px] border px-2 font-mono text-[11px] ${symbol === ticker ? "border-market-up/50 text-market-up" : "text-muted-foreground hover:bg-accent hover:text-foreground"}`}>{symbol}</button>)}
        </div>
        <div className="ml-auto flex items-center gap-2">
          <div className="segmented"><button data-active={tab === "news"} onClick={() => setTab("news")}>News</button><button data-active={tab === "analysts"} onClick={() => setTab("analysts")}>Analyst ratings</button><button data-active={tab === "filings"} onClick={() => setTab("filings")}>Filings</button></div>
          <WatchButton symbol={ticker} />
        </div>
      </div>

      {loading && !company ? <div className="flex min-h-48 items-center justify-center text-xs text-muted-foreground">Loading company data…</div> : (
        <>
          {tab === "news" && <Panel title={`${ticker} headlines`} subtitle={company?.news?.length ? `Latest ${news.length} headlines on file` : "Recent company headlines from the stored snapshot"} contentClassName="p-0">
            {news.length ? <div className="divide-y divide-border/60">
              {news.map(([published, title, publisher, url], i) => (
                <a key={`${published}-${i}`} href={url} target="_blank" rel="noreferrer" className="group flex items-start gap-4 px-4 py-3.5 transition-colors hover:bg-accent/35">
                  <div className="w-20 shrink-0 font-mono text-[10px] text-muted-foreground">{dateLabel(published.slice(0, 10))}</div>
                  <div className="min-w-0 flex-1">
                    <div className="mb-1 font-mono text-[9px] uppercase tracking-wider text-muted-foreground">{publisher}</div>
                    <h2 className="font-condensed text-base font-medium leading-6 group-hover:text-market-up">{title}</h2>
                  </div>
                  <ExternalLink className="mt-1 size-3.5 shrink-0 text-muted-foreground group-hover:text-market-up" />
                </a>
              ))}
            </div> : <EmptyState title="No recent news on file" description="The site has not stored headlines for this company yet." />}
          </Panel>}

          {tab === "analysts" && (est ? <>
            <div className="mb-4 grid grid-cols-2 overflow-hidden border bg-surface lg:grid-cols-4">
              <Stat label="Mean price target" value={money(est.px?.mean)} detail={est.px?.n ? `${est.px.n} analysts` : "–"} />
              <Stat label="Implied change" value={signedPercent(has(est.px?.mean) && has(company?.close) && company.close > 0 ? est.px.mean / company.close - 1 : null)} detail={`Price ${money(company?.close)}`} />
              <Stat label="Consensus" value={est.rat?.key ? (CONSENSUS[est.rat.key] || est.rat.key) : "–"} detail={has(est.rat?.mean) ? `Mean score ${est.rat.mean.toFixed(2)}` : "Rating score"} />
              <Stat label="Next earnings" value={est.next?.d ? dateLabel(est.next.d) : "–"} detail={est.next?.est ? "Estimated date" : est.next?.t ? `Timing: ${est.next.t}` : "Date not known"} />
            </div>

            <div className="mb-4 grid gap-4 xl:grid-cols-2">
              <Panel title="Earnings per share estimates" subtitle={est.cur?.eps ? `In ${est.cur.eps}` : "Consensus estimates"} contentClassName="p-0">
                <div className="overflow-x-auto"><table className="w-full min-w-[30rem]"><thead><tr><th className="data-head">Period</th><th className="data-head text-right">Average</th><th className="data-head text-right">Low</th><th className="data-head text-right">High</th><th className="data-head text-right">Analysts</th><th className="data-head text-right">Growth</th></tr></thead>
                  <tbody className="divide-y divide-border/60">{PERIODS.map(([key, label]) => { const row = est.eps?.[key]; return <tr key={key} className="tape-row"><td className="data-cell font-sans text-xs">{label}<span className="block text-[9px] text-muted-foreground">{row?.end ? dateLabel(row.end) : ""}</span></td><td className="data-cell text-right">{money(row?.avg)}</td><td className="data-cell text-right">{money(row?.low)}</td><td className="data-cell text-right">{money(row?.high)}</td><td className="data-cell text-right">{has(row?.n) ? row.n : "–"}</td><td className="data-cell text-right">{signedPercent(row?.g)}</td></tr>; })}</tbody>
                </table></div>
              </Panel>
              <Panel title="Revenue estimates" subtitle={est.cur?.rev ? `In ${est.cur.rev}` : "Consensus estimates"} contentClassName="p-0">
                <div className="overflow-x-auto"><table className="w-full min-w-[30rem]"><thead><tr><th className="data-head">Period</th><th className="data-head text-right">Average</th><th className="data-head text-right">Low</th><th className="data-head text-right">High</th><th className="data-head text-right">Analysts</th><th className="data-head text-right">Growth</th></tr></thead>
                  <tbody className="divide-y divide-border/60">{PERIODS.map(([key, label]) => { const row = est.rev?.[key]; return <tr key={key} className="tape-row"><td className="data-cell font-sans text-xs">{label}<span className="block text-[9px] text-muted-foreground">{row?.end ? dateLabel(row.end) : ""}</span></td><td className="data-cell text-right">{compactMoney(row?.avg)}</td><td className="data-cell text-right">{compactMoney(row?.low)}</td><td className="data-cell text-right">{compactMoney(row?.high)}</td><td className="data-cell text-right">{has(row?.n) ? row.n : "–"}</td><td className="data-cell text-right">{signedPercent(row?.g)}</td></tr>; })}</tbody>
                </table></div>
              </Panel>
            </div>

            <Panel title="Rating and target changes" subtitle={est.at ? `Latest changes on file, as of ${dateLabel(est.at)}` : "Latest analyst actions"} contentClassName="p-0">
              {(est.ud || []).length ? <div className="overflow-x-auto"><table className="w-full min-w-[56rem]"><thead><tr><th className="data-head">Date</th><th className="data-head">Firm</th><th className="data-head">Action</th><th className="data-head">Rating</th><th className="data-head">From → to</th><th className="data-head text-right">Prior target</th><th className="data-head text-right">New target</th></tr></thead>
                <tbody className="divide-y divide-border/60">{(est.ud || []).map((row, i) => { const [date, firm, action, from, to, targetAction, target, prior] = row; return <tr key={`${date}-${firm}-${i}`} className="tape-row"><td className="data-cell">{dateLabel(date)}</td><td className="data-cell font-sans text-xs">{firm}</td><td className="data-cell font-sans text-xs">{action}</td><td className="data-cell font-sans text-xs">{to || "–"}</td><td className="data-cell font-sans text-xs text-muted-foreground">{from && to ? `${from} → ${to}` : "–"}</td><td className="data-cell text-right">{money(prior)}</td><td className="data-cell text-right">{money(target)}<span className="block text-[9px] text-muted-foreground">{targetAction}</span></td></tr>; })}</tbody>
                </table></div> : <EmptyState title="No rating changes on file" description="The stored estimates snapshot has no recent rating or target changes for this company." />}
            </Panel>
          </> : <Panel title={`${ticker} analyst ratings`} contentClassName="p-0"><EmptyState title="No analyst estimates on file" description="The site has not stored estimates, ratings or price targets for this company yet." /></Panel>)}

          {tab === "filings" && <Panel title={`${ticker} SEC filings`} subtitle="Recent 8-K events and other filings from the stored company record" contentClassName="p-0">
            {events.length ? <div className="overflow-x-auto"><table className="w-full min-w-[48rem]"><thead><tr><th className="data-head">Filed</th><th className="data-head">Form</th><th className="data-head">What was reported</th><th className="data-head text-right">SEC</th></tr></thead>
              <tbody className="divide-y divide-border/60">{events.map((row, i) => { const [date, items, , form, url] = row; return <tr key={`${date}-${i}`} className="tape-row"><td className="data-cell">{dateLabel(date)}</td><td className="data-cell font-mono text-[11px]">{form || "8-K"}</td><td className="data-cell font-sans text-xs">{(items || []).join(", ") || "–"}</td><td className="data-cell text-right">{url ? <a href={url} target="_blank" rel="noreferrer" className="text-market-blue hover:underline">SEC ↗</a> : "–"}</td></tr>; })}</tbody>
              </table></div> : <EmptyState title="No filings on file" description="The site has not stored filing events for this company yet." />}
          </Panel>}
        </>
      )}
    </>
  );
}
