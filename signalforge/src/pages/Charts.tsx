import { useEffect, useState } from "react";
import { Grid2X2, Save, Search, Square } from "lucide-react";
import { toast } from "sonner";
import { useNavigate } from "react-router";
import { useMarket } from "@/providers/MarketProvider";
import { compact, compactMoney, money, percent, tapeTime } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Change, DirectionBadge, PageHeader, Panel, Sparkline, WatchButton } from "@/components/terminal/primitives";
import { ChartCanvas, type StudySettings, type Timeframe } from "@/components/terminal/ChartCanvas";
import { cn } from "@/lib/utils";

interface ChartSlot { symbol: string; timeframe: Timeframe }
const defaultStudies: StudySettings = { ema9: true, ema21: true, vwap: true, bollinger: false, volume: true, darkPool: true };

export default function Charts() {
  const { symbols, selectedSymbol, setSelectedSymbol, getSymbol, watchlist, optionFlow, news, setSelectedAlertId } = useMarket();
  const [layout, setLayout] = useState<1 | 4>(1);
  const [slots, setSlots] = useState<ChartSlot[]>([{ symbol: selectedSymbol, timeframe: "5m" }, { symbol: "SPY", timeframe: "15m" }, { symbol: "QQQ", timeframe: "5m" }, { symbol: "TSLA", timeframe: "1h" }]);
  const [studies, setStudies] = useState<StudySettings>(defaultStudies);
  const [query, setQuery] = useState(selectedSymbol);
  const navigate = useNavigate();
  const active = getSymbol(selectedSymbol) ?? symbols[0];
  useEffect(() => { setQuery(selectedSymbol); setSlots((current) => [{ ...current[0], symbol: selectedSymbol }, ...current.slice(1)]); }, [selectedSymbol]);
  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem("sf-chart-layout") ?? "null");
      if (saved?.slots && saved?.studies) { setSlots(saved.slots); setStudies(saved.studies); setLayout(saved.layout === 4 ? 4 : 1); }
    } catch { /* default layout */ }
  }, []);
  const submitSymbol = (event: React.FormEvent) => {
    event.preventDefault(); const symbol = query.trim().toUpperCase();
    if (getSymbol(symbol)) { setSelectedSymbol(symbol); } else toast.error("Symbol not available", { description: "This demo universe contains 26 liquid US symbols and ETFs." });
  };
  const saveLayout = () => { localStorage.setItem("sf-chart-layout", JSON.stringify({ layout, slots, studies })); toast.success("Chart workspace saved", { description: "Layouts, timeframes, and studies will restore in this browser." }); };
  const updateSlot = (index: number, update: Partial<ChartSlot>) => setSlots((current) => current.map((slot, slotIndex) => slotIndex === index ? { ...slot, ...update } : slot));
  const relatedFlow = optionFlow.filter((flow) => flow.symbol === active.symbol).slice(0, 6);
  const relatedNews = news.filter((item) => item.symbol === active.symbol);
  return (
    <>
      <PageHeader title="Chart workstation" description="Multi-symbol OHLCV, market-structure studies, persistent drawings, and direct alert context." actions={<><div className="segmented"><button data-active={layout === 1} onClick={() => setLayout(1)} aria-label="Single chart"><Square className="size-3.5" /><span className="sr-only sm:not-sr-only">Single</span></button><button data-active={layout === 4} onClick={() => setLayout(4)} aria-label="Four charts"><Grid2X2 className="size-3.5" /><span className="sr-only sm:not-sr-only">Quad</span></button></div><Button size="sm" variant="outline" onClick={saveLayout}><Save />Save layout</Button></>} />
      <div className="flex flex-col gap-4 xl:flex-row">
        <div className="min-w-0 flex-1">
          <section className="mb-3 border bg-surface p-3">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
              <form onSubmit={submitSymbol} className="relative w-full lg:w-56"><Search className="absolute left-3 top-2.5 size-3.5 text-muted-foreground" /><Input value={query} onChange={(event) => setQuery(event.target.value.toUpperCase())} className="terminal-input pl-9 pr-16 uppercase" aria-label="Chart symbol" /><button type="submit" className="absolute right-1 top-1 flex h-7 items-center px-2 font-mono text-[9px] text-market-up hover:bg-accent">LOAD</button></form>
              <div className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-3 gap-y-1"><h2 className="font-condensed text-xl font-semibold">{active.name}</h2><span className="font-mono text-xl">{money(active.price)}</span><Change value={active.change} className="text-sm" /><span className="text-xs text-muted-foreground">{active.sector}</span></div>
              <div className="grid grid-cols-4 gap-3 font-mono text-[10px] lg:gap-5"><HeaderMetric label="Bid" value={money(active.bid)} /><HeaderMetric label="Ask" value={money(active.ask)} /><HeaderMetric label="VWAP" value={money(active.vwap)} /><HeaderMetric label="RVOL" value={`${active.relativeVolume.toFixed(2)}×`} /></div>
            </div>
          </section>
          <div className={cn("grid gap-3", layout === 4 && "2xl:grid-cols-2")}>
            {slots.slice(0, layout).map((slot, index) => {
              const data = getSymbol(slot.symbol) ?? active;
              return <section key={`${index}-${slot.symbol}`} className="terminal-panel min-w-0 overflow-hidden">
                {layout === 4 && <div className="flex h-10 items-center justify-between border-b bg-surface-inset px-2"><Select value={slot.symbol} onValueChange={(symbol) => updateSlot(index, { symbol })}><SelectTrigger className="h-8 w-28 border-0 bg-transparent font-mono text-xs"><SelectValue /></SelectTrigger><SelectContent>{symbols.map((item) => <SelectItem key={item.symbol} value={item.symbol}>{item.symbol}</SelectItem>)}</SelectContent></Select><span className="font-mono text-[9px] text-muted-foreground">PANE {index + 1}</span></div>}
                <ChartCanvas symbolData={data} timeframe={slot.timeframe} studies={studies} height={layout === 1 ? 500 : 330} onTimeframeChange={(timeframe) => updateSlot(index, { timeframe })} />
              </section>;
            })}
          </div>
          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <Panel title={`${active.symbol} options context`} subtitle="Latest contracts on the simulated tape" contentClassName="p-0" action={<Button variant="ghost" size="sm" onClick={() => navigate("/options")}>Full flow</Button>}><div className="divide-y divide-border/60">{relatedFlow.map((flow) => <button key={flow.id} onClick={() => setSelectedAlertId(flow.id)} className="flex w-full items-center gap-3 px-3 py-2 text-left hover:bg-accent/40"><DirectionBadge direction={flow.direction} /><span className="font-mono text-xs">${flow.strike}{flow.right} · {flow.expiration.slice(5)}</span><span className="ml-auto font-mono text-xs">{compactMoney(flow.premium)}</span><span className="font-mono text-[10px] text-muted-foreground">{tapeTime(flow.timestamp, false)}</span></button>)}{!relatedFlow.length && <p className="p-4 text-sm text-muted-foreground">No option prints for this symbol in the current scenario.</p>}</div></Panel>
            <Panel title={`${active.symbol} catalyst & structure`} subtitle="Reference data for alert validation" contentClassName="p-3"><div className="grid grid-cols-3 gap-3 border-b pb-3"><HeaderMetric label="Day range" value={`${active.dayLow.toFixed(2)}–${active.dayHigh.toFixed(2)}`} /><HeaderMetric label="Float" value={compact(active.float)} /><HeaderMetric label="Short interest" value={`${active.shortInterest.toFixed(1)}%`} /></div><div className="mt-3 space-y-3">{relatedNews.map((item) => <button key={item.id} className="text-left" onClick={() => navigate(`/news?symbol=${active.symbol}`)}><div className="flex items-center gap-2 font-mono text-[9px] uppercase text-muted-foreground"><span>{item.category}</span><DirectionBadge direction={item.sentiment} /></div><p className="mt-1 text-sm leading-5 hover:text-market-up">{item.headline}</p></button>)}{!relatedNews.length && <p className="text-sm text-muted-foreground">No synthetic catalyst assigned. Validate against a licensed real-time news source before trading.</p>}</div></Panel>
          </div>
        </div>

        <aside className="w-full shrink-0 space-y-4 xl:w-[272px]">
          <Panel title="Chart studies" subtitle="Applied to every pane" contentClassName="p-3"><div className="space-y-3">{(Object.keys(studies) as Array<keyof StudySettings>).map((key) => <div key={key} className="flex items-center justify-between gap-3"><label htmlFor={`study-${key}`} className="text-xs capitalize">{key === "ema9" ? "EMA 9 · fast trend" : key === "ema21" ? "EMA 21 · slow trend" : key === "vwap" ? "VWAP · session" : key === "bollinger" ? "Bollinger Bands · 20,2" : key === "volume" ? "Volume · price colored" : "Dark-pool levels"}</label><Switch id={`study-${key}`} checked={studies[key]} onCheckedChange={(value) => setStudies((current) => ({ ...current, [key]: value }))} /></div>)}</div><p className="mt-4 border-t pt-3 text-[11px] leading-5 text-muted-foreground">Studies are computed from the displayed synthetic candles. Dark-pool levels mark scenario support and resistance.</p></Panel>
          <Panel title="Watchlist" subtitle={`${watchlist.length} symbols`} contentClassName="p-0"><div className="divide-y divide-border/60">{watchlist.map((symbol) => { const item = getSymbol(symbol); if (!item) return null; return <div key={symbol} className={cn("flex items-center gap-2 px-3 py-2", selectedSymbol === symbol && "bg-accent/50")}><WatchButton symbol={symbol} compact /><button onClick={() => setSelectedSymbol(symbol)} className="min-w-0 flex-1 text-left"><div className="font-mono text-xs font-semibold">{symbol}</div><div className="font-mono text-[9px] text-muted-foreground">{money(item.price)} <span className={item.change >= 0 ? "text-market-up" : "text-market-down"}>{percent(item.change)}</span></div></button><Sparkline values={item.sparkline} positive={item.change >= 0} width={52} height={22} /></div>; })}</div></Panel>
        </aside>
      </div>
    </>
  );
}

function HeaderMetric({ label, value }: { label: string; value: string }) {
  return <div><div className="font-condensed text-[9px] uppercase tracking-wider text-muted-foreground">{label}</div><div className="mt-0.5 truncate font-mono text-[11px]">{value}</div></div>;
}
