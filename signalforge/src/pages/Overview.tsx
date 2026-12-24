import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ArrowRight, BellPlus, Download, Radio, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { useMarket } from "@/providers/MarketProvider";
import { compactMoney, downloadCsv, money, tapeTime } from "@/lib/format";
import { sectorPerformance, SESSION_LABEL } from "@/lib/market-data";
import type { Alert } from "@/types/market";
import { Button } from "@/components/ui/button";
import { Change, DirectionBadge, PageHeader, Panel, ScoreBadge, Sparkline, SymbolButton, WatchButton } from "@/components/terminal/primitives";
import { RuleBuilder } from "@/components/terminal/RuleBuilder";
import { cn } from "@/lib/utils";

export default function Overview() {
  const { symbols, stockAlerts, optionFlow, watchlist, news, setSelectedAlertId, setAlertStatus } = useMarket();
  const [feedTab, setFeedTab] = useState<"all" | "stocks" | "options" | "pinned">("all");
  const [ruleOpen, setRuleOpen] = useState(false);
  const navigate = useNavigate();
  const allAlerts = useMemo(() => [...stockAlerts, ...optionFlow].filter((alert) => alert.status !== "dismissed").sort((a, b) => b.timestamp - a.timestamp), [stockAlerts, optionFlow]);
  const feed = allAlerts.filter((alert) => feedTab === "all" || feedTab === "pinned" && alert.pinned || feedTab === "stocks" && alert.kind === "stock" || feedTab === "options" && alert.kind === "option").slice(0, 12);
  const watched = watchlist.map((symbol) => symbols.find((item) => item.symbol === symbol)).filter(Boolean);
  const totalPremium = optionFlow.reduce((sum, item) => sum + item.premium, 0);
  const advancing = symbols.filter((item) => item.change > 0).length;
  const flowSeries = useMemo(() => {
    let cumulative = 0;
    return [...optionFlow].sort((a, b) => a.timestamp - b.timestamp).filter((_, index) => index % 2 === 0).map((item) => {
      cumulative += item.premium * (item.direction === "bullish" ? 1 : -1);
      return { time: tapeTime(item.timestamp, false), premium: cumulative / 1_000_000, symbol: item.symbol };
    });
  }, [optionFlow]);
  const exportSession = () => {
    const rows = allAlerts.map((alert) => ({ kind: alert.kind, symbol: alert.symbol, type: alert.alertType, time: tapeTime(alert.timestamp), direction: alert.direction, score: alert.score, alertPrice: alert.alertPrice, last: alert.last, high: alert.high, maxGainPct: alert.gain.toFixed(2), reason: alert.reason }));
    if (downloadCsv("signalforge-simulated-session.csv", rows)) toast.success(`${rows.length} alerts exported`, { description: "The CSV includes all currently active alerts, not just visible rows." });
  };
  const stats = [
    { label: "Active alerts", value: String(allAlerts.length), detail: `${allAlerts.filter((item) => item.status === "new").length} awaiting triage`, tone: "up" as const },
    { label: "Option premium", value: compactMoney(totalPremium), detail: `${optionFlow.filter((item) => item.direction === "bullish").length} bullish · ${optionFlow.filter((item) => item.direction === "bearish").length} bearish` },
    { label: "Universe breadth", value: `${advancing}/${symbols.length}`, detail: `${(advancing / symbols.length * 100).toFixed(0)}% advancing in scenario` },
    { label: "Median max gain", value: `${median(allAlerts.map((item) => item.gain)).toFixed(2)}%`, detail: "Post-alert high, not realized return", tone: "up" as const },
  ];
  return (
    <>
      <PageHeader title="Market command" description={`${SESSION_LABEL}. One connected view of anomalies, positioning, and catalysts.`} meta={<span className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-market-up"><Radio className="size-3.5" />Scenario running</span>} actions={<><Button variant="outline" size="sm" onClick={exportSession}><Download />Export session</Button><Button size="sm" onClick={() => setRuleOpen(true)}><BellPlus />New alert rule</Button></>} />

      <section className="mb-4 grid grid-cols-2 overflow-hidden border bg-surface xl:grid-cols-4">
        {stats.map((stat, index) => <div key={stat.label} className={cn("p-3 md:p-4", index % 2 === 0 && "border-r", index < 2 && "border-b xl:border-b-0", index === 1 && "xl:border-r", index === 2 && "xl:border-r")}><div className="font-condensed text-[10px] uppercase tracking-[0.11em] text-muted-foreground">{stat.label}</div><div className={cn("mt-2 font-mono text-xl tracking-tight md:text-2xl", stat.tone === "up" && "text-market-up")}>{stat.value}</div><div className="mt-1 truncate text-[11px] text-muted-foreground">{stat.detail}</div></div>)}
      </section>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Panel title="Priority alert stream" subtitle="Ranked by recency · select any alert for evidence and invalidation" className="xl:col-span-8" contentClassName="p-0" action={<div className="segmented">{(["all", "stocks", "options", "pinned"] as const).map((tab) => <button key={tab} data-active={feedTab === tab} onClick={() => setFeedTab(tab)} className="capitalize">{tab}</button>)}</div>}>
          <div className="divide-y divide-border/60">
            {feed.map((alert) => <AlertFeedRow key={alert.id} alert={alert} onOpen={() => { setSelectedAlertId(alert.id); setAlertStatus(alert.id, "tracking"); }} />)}
          </div>
          <button onClick={() => navigate(feedTab === "options" ? "/options" : "/stocks")} className="flex min-h-10 w-full items-center justify-center gap-2 border-t text-xs text-muted-foreground transition-colors hover:bg-accent/50 hover:text-foreground">Open full scanner<ArrowRight className="size-3.5" /></button>
        </Panel>

        <Panel title="Watchlist" subtitle={`${watched.length} symbols · browser + cloud sync`} className="xl:col-span-4" contentClassName="p-0" action={<Button variant="ghost" size="sm" onClick={() => navigate("/charts")}>Charts<ArrowRight /></Button>}>
          <div className="divide-y divide-border/60">
            {watched.map((item) => item && <div key={item.symbol} className="group flex items-center gap-2 px-3 py-2.5 hover:bg-accent/30">
              <WatchButton symbol={item.symbol} compact />
              <div className="min-w-0 flex-1"><SymbolButton symbol={item.symbol} /><div className="max-w-32 truncate text-[10px] text-muted-foreground">{item.name}</div></div>
              <Sparkline values={item.sparkline} positive={item.change >= 0} width={62} height={24} />
              <div className="w-[72px] text-right"><div className="font-mono text-xs">{money(item.price)}</div><Change value={item.change} className="text-[10px]" /></div>
            </div>)}
          </div>
        </Panel>

        <Panel title="Net options dollar flow" subtitle="Cumulative signed premium · simulated executions" className="xl:col-span-8" contentClassName="h-[260px] px-2 pb-2 pt-4" action={<span className="font-mono text-[10px] text-muted-foreground">ASK CALLS + BID PUTS / ASK PUTS + BID CALLS</span>}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={flowSeries} margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="oklch(var(--border) / .38)" vertical={false} strokeDasharray="2 4" />
              <XAxis dataKey="time" tick={{ fill: "oklch(var(--muted-foreground))", fontSize: 10, fontFamily: "IBM Plex Mono" }} tickLine={false} axisLine={false} minTickGap={42} />
              <YAxis tick={{ fill: "oklch(var(--muted-foreground))", fontSize: 10, fontFamily: "IBM Plex Mono" }} tickLine={false} axisLine={false} tickFormatter={(value) => `$${value.toFixed(0)}M`} width={52} />
              <Tooltip contentStyle={{ background: "oklch(var(--popover))", border: "1px solid oklch(var(--border))", borderRadius: 2, fontFamily: "IBM Plex Mono", fontSize: 11 }} formatter={(value) => [`$${Number(value).toFixed(2)}M`, "Net premium"]} labelFormatter={(label) => `${label} ET`} />
              <Area type="monotone" dataKey="premium" stroke="oklch(var(--market-up))" strokeWidth={1.8} fill="oklch(var(--market-up) / .09)" isAnimationActive={false} />
            </AreaChart>
          </ResponsiveContainer>
        </Panel>

        <Panel title="Sector pressure" subtitle="Price change + signed option premium" className="xl:col-span-4" contentClassName="p-3">
          <div className="space-y-3">
            {sectorPerformance.map((sector) => <div key={sector.sector}>
              <div className="mb-1 flex items-center justify-between gap-3"><span className="truncate text-xs">{sector.sector}</span><Change value={sector.change} className="text-[10px]" /></div>
              <div className="flex h-1.5 items-center bg-surface-inset"><div className={cn("h-full", sector.flow >= 0 ? "bg-market-up" : "bg-market-down")} style={{ width: `${Math.min(100, 18 + Math.abs(sector.flow))}%`, marginLeft: sector.flow < 0 ? `${Math.max(0, 82 - Math.abs(sector.flow))}%` : 0 }} /></div>
              <div className="mt-1 text-right font-mono text-[9px] text-muted-foreground">{sector.flow >= 0 ? "+" : "−"}${Math.abs(sector.flow).toFixed(1)}M flow</div>
            </div>)}
          </div>
        </Panel>

        <Panel title="Top post-alert performance" subtitle="Maximum gain since detection · not a realized return" className="xl:col-span-5" contentClassName="p-0">
          <div className="overflow-x-auto"><table className="w-full border-collapse"><thead><tr><th className="data-head">Symbol</th><th className="data-head">Setup</th><th className="data-head text-right">Alert</th><th className="data-head text-right">High</th><th className="data-head text-right">Max gain</th></tr></thead><tbody>
            {[...allAlerts].sort((a, b) => b.gain - a.gain).slice(0, 6).map((alert) => <tr key={alert.id} className="tape-row cursor-pointer" onClick={() => setSelectedAlertId(alert.id)}><td className="data-cell"><SymbolButton symbol={alert.symbol} navigateToChart={false} /></td><td className="data-cell font-sans text-[11px]">{alert.alertType}</td><td className="data-cell text-right">{money(alert.alertPrice)}</td><td className="data-cell text-right">{money(alert.high)}</td><td className="data-cell text-right text-market-up">+{alert.gain.toFixed(2)}%</td></tr>)}
          </tbody></table></div>
        </Panel>

        <Panel title="Catalyst monitor" subtitle="Synthetic scenario headlines · relevance ranked" className="xl:col-span-7" contentClassName="p-0" action={<Button variant="ghost" size="sm" onClick={() => navigate("/news")}>All news<ArrowRight /></Button>}>
          <div className="divide-y divide-border/60">{[...news].sort((a, b) => b.relevance - a.relevance).slice(0, 5).map((item) => <button key={item.id} onClick={() => navigate(`/news?symbol=${item.symbol}`)} className="flex w-full items-start gap-3 px-3 py-3 text-left hover:bg-accent/30"><span className="mt-0.5 w-12 shrink-0 font-mono text-xs font-semibold text-market-blue">{item.symbol}</span><span className="min-w-0 flex-1"><span className="line-clamp-1 text-xs font-medium">{item.headline}</span><span className="mt-1 block font-mono text-[9px] uppercase tracking-wide text-muted-foreground">{item.source} · {item.category} · relevance {item.relevance}</span></span><DirectionBadge direction={item.sentiment}><span className="sr-only">{item.sentiment}</span></DirectionBadge></button>)}</div>
        </Panel>
      </div>
      <div className="mt-4 flex items-start gap-2 text-[11px] leading-5 text-muted-foreground"><TrendingUp className="mt-0.5 size-3.5 shrink-0" />Scores measure rule strength and liquidity confirmation, not expected profitability. Validate every anomaly against price action, catalyst, spread, and your own risk plan.</div>
      <RuleBuilder open={ruleOpen} onOpenChange={setRuleOpen} />
    </>
  );
}

function AlertFeedRow({ alert, onOpen }: { alert: Alert; onOpen: () => void }) {
  return (
    <button onClick={onOpen} className="group flex w-full items-center gap-3 px-3 py-2.5 text-left transition-colors hover:bg-accent/40">
      <div className="w-[58px] shrink-0 font-mono text-[10px] text-muted-foreground">{tapeTime(alert.timestamp, false)}<div className="mt-1 text-[8px] uppercase">{alert.kind === "stock" ? "STOCK" : "OPTION"}</div></div>
      <div className="w-14 shrink-0 font-mono text-xs font-semibold group-hover:text-market-up">{alert.symbol}</div>
      <div className="hidden w-24 shrink-0 sm:block"><DirectionBadge direction={alert.direction} /></div>
      <div className="min-w-0 flex-1"><div className="truncate font-condensed text-xs font-medium">{alert.alertType}{alert.kind === "option" && <span className="ml-2 font-mono text-[10px] font-normal text-muted-foreground">${alert.strike}{alert.right} · {alert.expiration.slice(5)}</span>}</div><div className="mt-0.5 truncate text-[11px] text-muted-foreground">{alert.reason}</div></div>
      <div className="hidden text-right md:block"><div className="font-mono text-xs">{money(alert.last, alert.last < 5 ? 3 : 2)}</div><div className={cn("font-mono text-[10px]", alert.gain >= 0 ? "text-market-up" : "text-market-down")}>{alert.gain >= 0 ? "+" : ""}{alert.gain.toFixed(2)}%</div></div>
      <ScoreBadge score={alert.score} />
    </button>
  );
}

function median(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b);
  if (!sorted.length) return 0;
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}
