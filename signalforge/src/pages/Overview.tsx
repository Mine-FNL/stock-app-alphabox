import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { ArrowRight, Download } from "lucide-react";
import { toast } from "sonner";
import { useData } from "@/providers/DataProvider";
import { useCompanies } from "@/hooks/useMarketData";
import { flowContracts, sparklineFromCompany } from "@/lib/data";
import { compactMoney, dateLabel, downloadCsv, has, money, percent, shortDate, signedPercent } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Change, DirectionBadge, EmptyState, PageHeader, Panel, Sparkline, Stat, SymbolButton, WatchButton } from "@/components/terminal/primitives";
import { cn } from "@/lib/utils";

type Period = "1M" | "3M" | "6M" | "1Y" | "YTD";
const PERIODS: Period[] = ["1M", "3M", "6M", "1Y", "YTD"];
const STARTERS = ["NVDA", "MSFT", "AAPL", "SPY"];

export default function Overview() {
  const { index, ranks, performance, watchlist, signals } = useData();
  const navigate = useNavigate();
  const [period, setPeriod] = useState<Period>("1Y");
  const [leaderView, setLeaderView] = useState<"1-year return" | "Momentum" | "Quality">("1-year return");
  const [signalFilter, setSignalFilter] = useState<"all" | "filing" | "insider" | "short" | "options">("all");
  const { companies } = useCompanies(watchlist);

  const big = useMemo(() => ranks.filter((row) => has(row.cap as number) && (row.cap as number) >= 2e9), [ranks]);
  const withReturn = useMemo(() => big.filter((row) => has(row.y1 as number)), [big]);
  const advancing = withReturn.filter((row) => (row.y1 as number) > 0).length;
  const medianReturn = useMemo(() => {
    const values = withReturn.map((row) => row.y1 as number).sort((a, b) => a - b);
    if (!values.length) return null;
    const middle = Math.floor(values.length / 2);
    return values.length % 2 ? values[middle] : (values[middle - 1] + values[middle]) / 2;
  }, [withReturn]);

  const spyReturn = useMemo(() => {
    if (!performance?.spy?.length) return null;
    const from = performance.from?.[period];
    if (from == null || performance.spy[from] == null || performance.spy[from] <= 0) return null;
    return performance.spy[performance.spy.length - 1] / performance.spy[from] - 1;
  }, [performance, period]);

  const sectors = useMemo(() => {
    if (!performance?.sectors?.length) return [];
    const from = performance.from?.[period] ?? 0;
    return performance.sectors.map((sector) => {
      const start = sector.v?.[from];
      const end = sector.v?.[sector.v.length - 1];
      return { name: sector.name, n: sector.n, change: has(start) && has(end) && start > 0 ? end / start - 1 : null };
    }).filter((sector) => has(sector.change)).sort((a, b) => (b.change as number) - (a.change as number));
  }, [performance, period]);

  const leaders = useMemo(() => {
    const pool = big.filter((row) => has(row.y1 as number) || has(row.momentum_peer as number) || has(row.quality_peer as number));
    const key = leaderView === "1-year return" ? "y1" : leaderView === "Momentum" ? "momentum_peer" : "quality_peer";
    return [...pool].filter((row) => has(row[key] as number)).sort((a, b) => (b[key] as number) - (a[key] as number)).slice(0, 8);
  }, [big, leaderView]);

  const flowList = useMemo(() => flowContracts(index?.flow?.unusual?.length ? index.flow.unusual : index?.flow?.contracts || []).slice(0, 8), [index]);
  const filteredSignals = signals.filter((signal) => signalFilter === "all" || signal.kind === signalFilter).slice(0, 12);

  const exportSignals = () => {
    const rows = signals.map((signal) => ({ kind: signal.kind, date: signal.date, symbol: signal.symbol, title: signal.title, detail: signal.detail }));
    if (downloadCsv("alphabox-market-signals.csv", rows)) toast.success(`${rows.length} signals exported`);
  };

  return (
    <>
      <PageHeader
        title="Market overview"
        description="Where the market stands, what your watchlist is doing, and the recent filings, insider buying, options activity and off-exchange trading on file."
        meta={<span className="font-mono text-[10px] text-muted-foreground">PRICES AS OF {index?.prices ? dateLabel(index.prices).toUpperCase() : "–"}</span>}
        actions={<><Button size="sm" variant="outline" onClick={exportSignals}><Download />Export signals</Button><Button size="sm" onClick={() => navigate("/screener")}>Open screener<ArrowRight /></Button></>}
      />

      <section className="mb-4 overflow-hidden border bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2">
          <div className="text-xs text-muted-foreground">Market returns for the selected period</div>
          <div className="segmented">{PERIODS.map((item) => <button key={item} data-active={period === item} onClick={() => setPeriod(item)}>{item}</button>)}</div>
        </div>
        <div className="grid grid-cols-2 divide-x divide-y md:grid-cols-4 md:divide-y-0">
          <Stat label="S&P 500" value={signedPercent(spyReturn)} detail={period === "YTD" ? "This year, with dividends" : `${period} return, with dividends`} tone={has(spyReturn) ? (spyReturn >= 0 ? "up" : "down") : undefined} />
          <Stat label="Companies up over a year" value={withReturn.length ? `${Math.round((advancing / withReturn.length) * 100)}%` : "–"} detail={`${advancing.toLocaleString("en-US")} of ${withReturn.length.toLocaleString("en-US")} over $2B`} />
          <Stat label="Median 1-year return" value={signedPercent(medianReturn)} detail="Companies over $2B" tone={has(medianReturn) ? (medianReturn >= 0 ? "up" : "down") : undefined} />
          <Stat label="Companies on file" value={index?.list?.length ? index.list.length.toLocaleString("en-US") : "–"} detail="US-listed companies with stored data" />
        </div>
      </section>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Panel title="Market signals" subtitle="Recent filings, insider buying, short interest, options activity and off-exchange trading" className="xl:col-span-8" contentClassName="p-0" action={<div className="segmented">
          {(["all", "filing", "insider", "short", "options"] as const).map((tab) => <button key={tab} data-active={signalFilter === tab} onClick={() => setSignalFilter(tab)}>{tab === "all" ? "All" : tab === "filing" ? "Filings" : tab === "insider" ? "Insiders" : tab === "short" ? "Shorted" : "Options"}</button>)}
        </div>}>
          <div className="divide-y divide-border/60">
            {filteredSignals.map((signal) => (
              <button key={signal.id} onClick={() => navigate(`/charts?symbol=${encodeURIComponent(signal.symbol)}`)} className="flex w-full items-start gap-3 px-3 py-3 text-left transition-colors hover:bg-accent/35">
                <div className="w-12 shrink-0 font-mono text-[10px] text-muted-foreground">{signal.date ? shortDate(signal.date) : "–"}</div>
                <div className="w-14 shrink-0 font-mono text-xs font-semibold text-market-blue">{signal.symbol}</div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2"><span className="font-condensed text-xs font-medium">{signal.title}</span><DirectionBadge direction={signal.tone} /></div>
                  <div className="mt-0.5 text-[11px] leading-5 text-muted-foreground">{signal.detail}</div>
                </div>
              </button>
            ))}
          </div>
          {!filteredSignals.length && <EmptyState title="No signals on file" description="The site has not stored any items for this group yet." />}
        </Panel>

        <Panel title="Watchlist" subtitle={`${watchlist.length} companies · saved in this browser`} className="xl:col-span-4" contentClassName="p-0" action={<Button variant="ghost" size="sm" onClick={() => navigate("/screener")}>Find companies<ArrowRight /></Button>}>
          {watchlist.length === 0 ? (
            <div className="p-4">
              <p className="text-sm leading-6 text-muted-foreground">Add companies with the star beside a ticker. They show here and on the Charts page.</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {STARTERS.map((symbol) => <div key={symbol} className="flex items-center gap-1 border bg-surface-inset pl-2.5"><SymbolButton symbol={symbol} navigateToChart={false} /><WatchButton symbol={symbol} compact /></div>)}
              </div>
            </div>
          ) : (
            <div className="divide-y divide-border/60">
              {watchlist.map((symbol) => {
                const company = companies[symbol];
                const oneYear = company?.returns?.["1y"]?.[0] ?? null;
                const values = sparklineFromCompany(company, 40);
                return (
                  <div key={symbol} className="flex items-center gap-2 px-3 py-2.5 hover:bg-accent/30">
                    <WatchButton symbol={symbol} compact />
                    <div className="min-w-0 flex-1">
                      <SymbolButton symbol={symbol} />
                      <div className="max-w-40 truncate text-[10px] text-muted-foreground">{company?.name ?? "Loading…"}</div>
                    </div>
                    <Sparkline values={values} positive={has(oneYear) ? oneYear >= 0 : undefined} width={56} height={22} />
                    <div className="w-[88px] text-right">
                      <div className="font-mono text-xs">{money(company?.close)}</div>
                      <Change value={oneYear} className="text-[10px]" />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Panel>

        <Panel title="Market leaders" subtitle="Companies over $2 billion, ranked by the selected measure" className="xl:col-span-7" contentClassName="p-0" action={<div className="segmented">
          {(["1-year return", "Momentum", "Quality"] as const).map((tab) => <button key={tab} data-active={leaderView === tab} onClick={() => setLeaderView(tab)}>{tab}</button>)}
        </div>}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[38rem] border-collapse">
              <thead><tr><th className="data-head">Company</th><th className="data-head">Sector</th><th className="data-head text-right">Market value</th><th className="data-head text-right">1 year</th>{leaderView !== "1-year return" && <th className="data-head text-right">Score</th>}</tr></thead>
              <tbody className="divide-y divide-border/60">
                {leaders.map((row) => {
                  const ticker = String(row.t);
                  const score = leaderView === "1-year return" ? row.y1 : leaderView === "Momentum" ? row.momentum_peer : row.quality_peer;
                  return (
                    <tr key={ticker} className="tape-row cursor-pointer" onClick={() => navigate(`/charts?symbol=${encodeURIComponent(ticker)}`)}>
                      <td className="data-cell"><div className="flex items-center gap-1"><WatchButton symbol={ticker} compact /><SymbolButton symbol={ticker} navigateToChart={false} /></div><span className="block max-w-48 truncate text-[10px] text-muted-foreground">{String(row.name || "")}</span></td>
                      <td className="data-cell font-sans text-[11px] text-muted-foreground">{String(row.sector || "–")}</td>
                      <td className="data-cell text-right">{compactMoney(row.cap as number)}</td>
                      <td className="data-cell text-right"><Change value={row.y1 as number} /></td>
                      {leaderView !== "1-year return" && <td className="data-cell text-right">{has(score as number) ? Math.round(score as number) : "–"}</td>}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {!leaders.length && <EmptyState title="No ranked companies" description="The company measures did not load." />}
        </Panel>

        <Panel title="Sector returns" subtitle={`Weighted by market value, ${period === "YTD" ? "this year" : `over ${period}`}`} className="xl:col-span-5" contentClassName="p-3">
          {sectors.length ? <div className="space-y-3">
            {sectors.map((sector) => {
              const change = sector.change as number;
              const max = Math.max(...sectors.map((item) => Math.abs(item.change as number)), 0.0001);
              const width = Math.min(100, (Math.abs(change) / max) * 48);
              return (
                <div key={sector.name}>
                  <div className="mb-1 flex items-center justify-between gap-3"><span className="truncate text-xs">{sector.name}</span><Change value={change} className="text-[11px]" /></div>
                  <div className="flex h-1.5 items-center bg-surface-inset"><div className={cn("h-full", change >= 0 ? "bg-market-up" : "bg-market-down")} style={{ width: `${Math.max(2, width)}%`, marginLeft: change < 0 ? `${50 - width}%` : "50%" }} /></div>
                </div>
              );
            })}
          </div> : <EmptyState title="No sector returns on file" description="The performance file is not on the site yet." />}
        </Panel>

        <Panel title="Recent filings" subtitle="The last 45 days at companies worth over $300 million" className="xl:col-span-4" contentClassName="p-0">
          <div className="divide-y divide-border/60">
            {(index?.notable || []).slice(0, 8).map((row, i) => {
              const [date, ticker, form, items] = row;
              return (
                <div key={`${ticker}-${date}-${i}`} className="px-3 py-2.5">
                  <div className="flex items-center gap-2"><span className="font-mono text-xs font-semibold"><SymbolButton symbol={ticker} navigateToChart={false} /></span><span className="rounded-[2px] border px-1 font-mono text-[9px] text-muted-foreground">{form}</span><span className="ml-auto font-mono text-[10px] text-muted-foreground">{shortDate(date)}</span></div>
                  <p className="mt-1 text-[11px] leading-5 text-muted-foreground">{(items || []).join(", ")}</p>
                </div>
              );
            })}
          </div>
          {!(index?.notable || []).length && <EmptyState title="No recent filings on file" description="The site has not stored a filings list yet." />}
        </Panel>

        <Panel title="Insider buying" subtitle="Directors, officers and large holders buying in the market, last 30 days" className="xl:col-span-4" contentClassName="p-0">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead><tr><th className="data-head">Company</th><th className="data-head text-right">Insiders</th><th className="data-head text-right">Dollars</th><th className="data-head text-right">Last buy</th></tr></thead>
              <tbody className="divide-y divide-border/60">
                {(index?.insiders || []).slice(0, 8).map((row, i) => {
                  const [ticker, count, dollars, date, many] = row;
                  return <tr key={`${ticker}-${i}`} className="tape-row"><td className="data-cell"><SymbolButton symbol={ticker} navigateToChart={false} />{many && <span className="ml-1 text-market-amber" title="Three or more insiders bought within a month">★</span>}</td><td className="data-cell text-right">{count}</td><td className="data-cell text-right">{compactMoney(dollars)}</td><td className="data-cell text-right text-muted-foreground">{shortDate(date)}</td></tr>;
                })}
              </tbody>
            </table>
          </div>
          {!(index?.insiders || []).length && <EmptyState title="No insider buying on file" description="The site has not stored Form 4 buying yet." />}
        </Panel>

        <Panel title="Most shorted" subtitle="Shares sold short as a share of all shares, latest report" className="xl:col-span-4" contentClassName="p-0">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead><tr><th className="data-head">Company</th><th className="data-head text-right">Shorted</th><th className="data-head text-right">Days to cover</th><th className="data-head text-right">Change</th></tr></thead>
              <tbody className="divide-y divide-border/60">
                {(index?.shorted || []).slice(0, 8).map((row, i) => {
                  const [ticker, share, days, change] = row;
                  return <tr key={`${ticker}-${i}`} className="tape-row"><td className="data-cell"><SymbolButton symbol={ticker} navigateToChart={false} /></td><td className="data-cell text-right">{percent(share)}</td><td className="data-cell text-right">{has(days) ? days.toFixed(1) : "–"}</td><td className="data-cell text-right"><Change value={change} /></td></tr>;
                })}
              </tbody>
            </table>
          </div>
          {!(index?.shorted || []).length && <EmptyState title="No short interest on file" description="The site has not stored a short interest report yet." />}
        </Panel>

        <Panel title="Options activity" subtitle={index?.flow?.at ? `Estimated premium at the latest quotes, ${dateLabel(index.flow.at)}` : "Market-wide options activity"} className="xl:col-span-12" contentClassName="p-0" action={<Button variant="ghost" size="sm" onClick={() => navigate("/options")}>Company options<ArrowRight /></Button>}>
          {flowList.length ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[62rem] border-collapse">
                <thead><tr><th className="data-head">Company</th><th className="data-head">Expiry</th><th className="data-head">Type</th><th className="data-head text-right">Strike</th><th className="data-head text-right">Price</th><th className="data-head text-right">Volume</th><th className="data-head text-right">Open interest</th><th className="data-head text-right">Volume / OI</th><th className="data-head text-right">Est. premium</th></tr></thead>
                <tbody className="divide-y divide-border/60">
                  {flowList.map((row) => <tr key={row.id} className="tape-row">
                    <td className="data-cell"><SymbolButton symbol={row.symbol} navigateToChart={false} /></td>
                    <td className="data-cell">{shortDate(row.expiry)}</td>
                    <td className={cn("data-cell", row.right === "C" ? "text-market-up" : "text-market-down")}>{row.right === "C" ? "Call" : "Put"}</td>
                    <td className="data-cell text-right">{money(row.strike)}</td>
                    <td className="data-cell text-right">{money(row.price)}</td>
                    <td className="data-cell text-right">{row.volume.toLocaleString("en-US")}</td>
                    <td className="data-cell text-right">{row.openInterest.toLocaleString("en-US")}</td>
                    <td className="data-cell text-right">{has(row.volumeOi) ? `${row.volumeOi.toFixed(1)}×` : "–"}</td>
                    <td className="data-cell text-right font-semibold">{compactMoney(row.premium)}</td>
                  </tr>)}
                </tbody>
              </table>
              <p className="border-t px-3 py-2 text-[11px] leading-5 text-muted-foreground">Premium is the midpoint of the bid and ask (or the last trade when no two-sided quote) times volume times 100, an estimate. It does not show whether a trade was a buy or a sell.</p>
            </div>
          ) : <EmptyState title="No option quotes on file" description="Option chains are stored separately; when they arrive, the largest and most unusual contracts show here." />}
        </Panel>
      </div>
    </>
  );
}
