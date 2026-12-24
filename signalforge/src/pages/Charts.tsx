import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { Search } from "lucide-react";
import { useData } from "@/providers/DataProvider";
import { useBars, useCompany } from "@/hooks/useMarketData";
import { searchCompanies, sparklineFromCompany } from "@/lib/data";
import { compactMoney, has, multiple, signedPercent } from "@/lib/format";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { ChartCanvas, type StudySettings } from "@/components/terminal/ChartCanvas";
import { EmptyState, PageHeader, Panel, Sparkline, SymbolButton, WatchButton } from "@/components/terminal/primitives";

const RANGES: Array<[string, number | null]> = [["3M", 63], ["6M", 126], ["1Y", 252], ["3Y", 756], ["5Y", 1260], ["All", null]];
const DEFAULT_STUDIES: StudySettings = { ema9: true, ema21: true, vwap: false, bollinger: false, volume: true };

export default function Charts() {
  const { index, selectedSymbol, setSelectedSymbol, resolveSymbol, watchlist } = useData();
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const [range, setRange] = useState("1Y");
  const [studies, setStudies] = useState<StudySettings>(DEFAULT_STUDIES);
  const paramSymbol = params.get("symbol");

  useEffect(() => {
    if (!paramSymbol) return;
    const resolved = resolveSymbol(paramSymbol);
    if (resolved) setSelectedSymbol(resolved);
  }, [paramSymbol, resolveSymbol, setSelectedSymbol]);

  const ticker = selectedSymbol;
  const { company, loading: companyLoading } = useCompany(ticker);
  const { candles, loading: barsLoading, error: barsError } = useBars(ticker);
  const matches = useMemo(() => searchCompanies(index, query, 6), [index, query]);

  const visible = useMemo(() => {
    const count = RANGES.find(([key]) => key === range)?.[1] ?? null;
    return count == null ? candles : candles.slice(-count);
  }, [candles, range]);

  const choose = (symbol: string) => {
    setSelectedSymbol(symbol);
    setParams({ symbol });
    setQuery("");
  };

  const oneYear = company?.returns?.["1y"]?.[0] ?? null;
  const oneYearBench = company?.returns?.["1y"]?.[1] ?? null;
  const facts: Array<[string, string]> = [
    ["Sector", company?.sector || "–"],
    ["Industry", company?.industry || "–"],
    ["Market value", compactMoney(company?.cap)],
    ["Price", has(company?.close) ? `$${company.close.toFixed(2)}` : "–"],
    ["52-week range", has(company?.low) && has(company?.high) ? `$${company.low.toFixed(2)} – $${company.high.toFixed(2)}` : "–"],
    ["1-year return", signedPercent(oneYear)],
    ["S&P 500, 1 year", signedPercent(oneYearBench)],
    ["Price / earnings", multiple(company?.x?.pe)],
    ["EV / EBITDA", multiple(company?.x?.evebitda)],
    ["Price / book", multiple(company?.x?.pb)],
  ];

  return (
    <>
      <PageHeader
        title="Charts"
        description="Daily price history for every company on the site, with moving averages, bands and volume. Draw levels and trendlines on the chart; they stay in this browser."
        meta={company?.price_date ? <span className="font-mono text-[10px] text-muted-foreground">PRICES AS OF {company.price_date}</span> : undefined}
      />

      <div className="mb-3 flex flex-wrap items-center gap-2 border-b pb-3">
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-2.5 size-3.5 text-muted-foreground" />
          <Input className="terminal-input pl-9" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`${ticker} · search another company`} aria-label="Search for a company to chart" />
          {matches.length > 0 && <div className="absolute left-0 right-0 top-10 z-40 border bg-popover shadow-lg">
            {matches.map((row) => <button key={row[0]} onClick={() => choose(row[0])} className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-accent"><span className="font-mono font-semibold">{row[0]}</span><span className="truncate text-muted-foreground">{row[1]}</span></button>)}
          </div>}
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {watchlist.slice(0, 8).map((symbol) => <button key={symbol} onClick={() => choose(symbol)} className={`min-h-8 rounded-[2px] border px-2 font-mono text-[11px] ${symbol === ticker ? "border-market-up/50 text-market-up" : "text-muted-foreground hover:bg-accent hover:text-foreground"}`}>{symbol}</button>)}
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <span className="terminal-label mb-0">Range</span>
          <div className="segmented">{RANGES.map(([label]) => <button key={label} data-active={range === label} onClick={() => setRange(label)}>{label}</button>)}</div>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-[1fr_300px]">
        <div className="min-w-0 space-y-3">
          <section className="terminal-panel overflow-hidden">
            {barsLoading ? <div className="flex h-[460px] items-center justify-center text-xs text-muted-foreground">Loading price history…</div>
              : barsError || !visible.length ? <EmptyState title="No price history on file" description="This company does not have stored daily bars yet." />
                : <ChartCanvas symbol={ticker} candles={visible} studies={studies} height={460} />}
          </section>
          <section className="terminal-panel p-3">
            <div className="terminal-label">Studies</div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {([
                ["ema9", "9-day average"], ["ema21", "21-day average"], ["vwap", "20-day VWAP"], ["bollinger", "20-day bands, 2σ"], ["volume", "Volume"],
              ] as Array<[keyof StudySettings, string]>).map(([key, label]) => (
                <div key={key} className="flex items-center justify-between gap-2 border bg-surface-inset px-3 py-2">
                  <label htmlFor={`study-${key}`} className="text-xs">{label}</label>
                  <Switch id={`study-${key}`} checked={studies[key]} onCheckedChange={(value) => setStudies((current) => ({ ...current, [key]: value }))} />
                </div>
              ))}
            </div>
            <p className="mt-3 text-[11px] leading-5 text-muted-foreground">Daily candles show the open, high, low and close; bars below show volume. Prices are adjusted for splits, not dividends. Drawings are saved in this browser only.</p>
          </section>
        </div>

        <aside className="space-y-4">
          <Panel title={company?.name || ticker} subtitle={company ? `${company.exchange || ""} · ${company.location || ""}` : "Company facts"} contentClassName="p-3">
            <div className="mb-3 flex items-center justify-between gap-2">
              <div className="flex items-center gap-1"><SymbolButton symbol={ticker} navigateToChart={false} /><WatchButton symbol={ticker} /></div>
              <Sparkline values={sparklineFromCompany(company, 40)} positive={has(oneYear) ? oneYear >= 0 : undefined} width={84} height={26} />
            </div>
            {companyLoading && !company ? <p className="text-xs text-muted-foreground">Loading company facts…</p> : (
              <dl className="divide-y divide-border/60">
                {facts.map(([label, value]) => <div key={label} className="flex items-center justify-between gap-3 py-2 text-xs"><dt className="text-muted-foreground">{label}</dt><dd className="text-right font-mono">{value}</dd></div>)}
              </dl>
            )}
            {company?.site && <a className="mt-3 inline-block text-xs text-market-blue hover:underline" href={company.site} target="_blank" rel="noreferrer">Company website ↗</a>}
          </Panel>

          {(company?.read?.good?.length || company?.read?.bad?.length) ? (
            <Panel title="What the data says" subtitle="From the site's stored company figures" contentClassName="p-3">
              {company.read?.good?.slice(0, 3).map(([text]) => <p key={text} className="mb-2 text-xs leading-5 text-market-up">+ {text}</p>)}
              {company.read?.bad?.slice(0, 3).map(([text]) => <p key={text} className="mb-2 text-xs leading-5 text-market-down">− {text}</p>)}
            </Panel>
          ) : null}
        </aside>
      </div>
    </>
  );
}
