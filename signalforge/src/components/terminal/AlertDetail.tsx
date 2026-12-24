import { useMemo, useState, useEffect } from "react";
import { useNavigate } from "react-router";
import { ArrowUpRight, Bookmark, Check, Copy, Download, ExternalLink, Flag, ShieldAlert, X } from "lucide-react";
import { toast } from "sonner";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Separator } from "@/components/ui/separator";
import { DirectionBadge, Metric, ScoreBadge, WatchButton } from "./primitives";
import { useMarket } from "@/providers/MarketProvider";
import { compact, compactMoney, downloadJson, money, number, percent, tapeTime } from "@/lib/format";
import { generateCandles } from "@/lib/market-data";
import type { Alert } from "@/types/market";

function AlertTrajectory({ alert }: { alert: Alert }) {
  const candles = useMemo(() => generateCandles(alert.symbol, 90), [alert.symbol]);
  const width = 520;
  const height = 150;
  const min = Math.min(...candles.map((item) => item.low));
  const max = Math.max(...candles.map((item) => item.high));
  const range = max - min || 1;
  const points = candles.map((item, index) => `${index / (candles.length - 1) * width},${height - 8 - ((item.close - min) / range) * (height - 16)}`).join(" ");
  const markerX = width * 0.58;
  return (
    <div className="border bg-surface-inset p-2">
      <div className="mb-1 flex items-center justify-between px-1 font-mono text-[10px] text-muted-foreground">
        <span>{alert.symbol} · 1 MIN · SIMULATED</span><span>ALERT MARKER</span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="h-36 w-full" role="img" aria-label={`${alert.symbol} simulated price path with alert marker`}>
        {[0.25, 0.5, 0.75].map((position) => <line key={position} x1="0" x2={width} y1={height * position} y2={height * position} stroke="oklch(var(--border) / .45)" strokeDasharray="2 5" />)}
        <polyline points={points} fill="none" stroke={alert.direction === "bearish" ? "oklch(var(--market-down))" : "oklch(var(--market-up))"} strokeWidth="1.8" />
        <line x1={markerX} x2={markerX} y1="0" y2={height} stroke="oklch(var(--market-amber))" strokeWidth="1" strokeDasharray="4 4" />
        <circle cx={markerX} cy={height * 0.43} r="4" fill="oklch(var(--market-amber))" />
      </svg>
    </div>
  );
}

export function AlertDetail() {
  const { selectedAlert, selectedAlertId, setSelectedAlertId, setSelectedSymbol, togglePin, setAlertStatus, updateAlertNote } = useMarket();
  const [note, setNote] = useState("");
  const navigate = useNavigate();
  useEffect(() => setNote(selectedAlert?.note ?? ""), [selectedAlert?.id, selectedAlert?.note]);
  if (!selectedAlert) return <Sheet open={Boolean(selectedAlertId)} onOpenChange={() => setSelectedAlertId(null)} />;
  const alert = selectedAlert;
  const isOption = alert.kind === "option";
  const openChart = () => {
    setSelectedSymbol(alert.symbol);
    setSelectedAlertId(null);
    navigate("/charts");
  };
  const copyAlert = async () => {
    const summary = `${alert.symbol} · ${alert.alertType} · ${alert.direction.toUpperCase()} · Score ${alert.score}\n${alert.reason}\nSimulated SignalForge alert — not investment advice.`;
    try { await navigator.clipboard.writeText(summary); toast.success("Alert summary copied"); }
    catch { toast.error("Clipboard permission was not granted"); }
  };
  return (
    <Sheet open={Boolean(selectedAlertId)} onOpenChange={(open) => !open && setSelectedAlertId(null)}>
      <SheetContent className="w-full gap-0 overflow-y-auto border-border bg-background p-0 sm:max-w-[580px]" aria-describedby="alert-detail-description">
        <SheetHeader className="sticky top-0 z-10 border-b bg-background/95 px-5 py-4 backdrop-blur-sm">
          <div className="flex items-start justify-between gap-4 pr-8">
            <div>
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <DirectionBadge direction={alert.direction} />
                <span className="font-mono text-[11px] text-muted-foreground">{tapeTime(alert.timestamp)} ET</span>
                <span className="rounded-[2px] border px-1.5 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">{isOption ? "Options" : "Stocks"}</span>
              </div>
              <SheetTitle className="font-condensed text-2xl font-semibold tracking-tight">
                {alert.symbol} <span className="font-normal text-muted-foreground">/ {alert.alertType}</span>
              </SheetTitle>
              <SheetDescription id="alert-detail-description" className="mt-1 text-xs text-muted-foreground">
                {isOption ? `${alert.expiration} · $${alert.strike}${alert.right} · ${alert.execution} · ${alert.side}` : `${alert.session} · anomaly detected on simulated tape`}
              </SheetDescription>
            </div>
            <ScoreBadge score={alert.score} />
          </div>
        </SheetHeader>

        <div className="space-y-5 px-5 py-5">
          <div className="grid grid-cols-3 gap-x-4 gap-y-3 sm:grid-cols-4">
            <Metric label="Alert" value={money(alert.alertPrice, alert.alertPrice < 5 ? 3 : 2)} />
            <Metric label="Last" value={money(alert.last, alert.last < 5 ? 3 : 2)} />
            <Metric label="Post-alert high" value={money(alert.high, alert.high < 5 ? 3 : 2)} />
            <Metric label="Max gain" value={percent(alert.gain)} tone={alert.gain >= 0 ? "up" : "down"} />
          </div>
          <AlertTrajectory alert={alert} />

          <section>
            <h3 className="mb-2 flex items-center gap-2 font-condensed text-sm font-semibold uppercase tracking-[0.07em]"><Flag className="size-4 text-market-blue" />Why it fired</h3>
            <p className="text-[15px] leading-6 text-foreground/90">{alert.reason}</p>
            <ul className="mt-3 space-y-2 border-l border-border pl-4">
              {alert.evidence.map((evidence) => <li key={evidence} className="text-sm leading-5 text-muted-foreground"><span className="mr-2 text-market-up">↳</span>{evidence}</li>)}
            </ul>
          </section>

          <section className="border border-market-amber/25 bg-market-amber/[0.045] p-3">
            <h3 className="flex items-center gap-2 font-condensed text-xs font-semibold uppercase tracking-[0.08em] text-market-amber"><ShieldAlert className="size-4" />Invalidation & risk</h3>
            <p className="mt-2 text-sm leading-6 text-foreground/85">{alert.invalidation}</p>
            <p className="mt-2 text-xs leading-5 text-muted-foreground">Unusual activity can be a hedge, closing trade, spread leg, or market-maker inventory adjustment. This is not a buy or sell recommendation.</p>
          </section>

          <section>
            <h3 className="mb-3 font-condensed text-sm font-semibold uppercase tracking-[0.07em]">Detection context</h3>
            <div className="grid grid-cols-2 gap-px overflow-hidden border bg-border sm:grid-cols-3">
              {isOption ? <>
                <DetailMetric label="Premium" value={compactMoney(alert.premium)} />
                <DetailMetric label="Contracts" value={compact(alert.size)} />
                <DetailMetric label="Vol / OI" value={`${number(alert.volumeOi)}×`} />
                <DetailMetric label="Open interest" value={compact(alert.openInterest)} />
                <DetailMetric label="OI change" value={`${alert.oiChange >= 0 ? "+" : ""}${compact(alert.oiChange)}`} />
                <DetailMetric label="IV" value={`${number(alert.impliedVolatility, 1)}%`} />
                <DetailMetric label="Delta" value={number(alert.delta)} />
                <DetailMetric label="Gamma" value={number(alert.gamma, 4)} />
                <DetailMetric label="Theta" value={number(alert.theta, 3)} />
                <DetailMetric label="DTE" value={String(alert.dte)} />
                <DetailMetric label="Spot" value={money(alert.spot)} />
                <DetailMetric label="Expiration" value={alert.expiration.slice(5)} />
              </> : <>
                <DetailMetric label="Relative volume" value={`${number(alert.relativeVolume)}×`} />
                <DetailMetric label="Velocity" value={percent(alert.velocity)} />
                <DetailMetric label="Dollar volume" value={compactMoney(alert.dollarVolume)} />
                <DetailMetric label="Float" value={compact(alert.float)} />
                <DetailMetric label="Score" value={`${alert.score}/100`} />
                <DetailMetric label="Session" value={alert.session} />
              </>}
            </div>
          </section>

          <section>
            <label htmlFor="alert-note" className="terminal-label">Research note</label>
            <Textarea id="alert-note" value={note} onChange={(event) => setNote(event.target.value)} placeholder="Add a thesis, level, or follow-up condition…" className="min-h-24 resize-y rounded-sm bg-surface-inset font-sans text-sm" maxLength={1000} />
            <div className="mt-2 flex items-center justify-between">
              <span className="text-[11px] text-muted-foreground">{note.length}/1000 · browser-local note</span>
              <Button size="sm" variant="outline" onClick={() => updateAlertNote(alert.id, note)} disabled={note === (alert.note ?? "")}><Check />Save note</Button>
            </div>
          </section>

          <Separator />
          <div className="flex flex-wrap gap-2 pb-4">
            <Button size="sm" onClick={openChart}>Open chart<ExternalLink /></Button>
            <Button size="sm" variant="outline" onClick={() => togglePin(alert.id)}><Bookmark className={alert.pinned ? "fill-current" : ""} />{alert.pinned ? "Unpin" : "Pin"}</Button>
            <Button size="sm" variant="outline" onClick={copyAlert}><Copy />Copy</Button>
            <Button size="sm" variant="outline" onClick={() => { downloadJson(`signalforge-${alert.symbol}-${alert.id}.json`, alert); toast.success("Alert JSON exported"); }}><Download />Export</Button>
            <WatchButton symbol={alert.symbol} />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4">
            <span className="font-mono text-[10px] uppercase tracking-wider text-muted-foreground">Triage status · {alert.status}</span>
            <div className="flex gap-2">
              <Button size="sm" variant="ghost" onClick={() => { setAlertStatus(alert.id, "dismissed"); setSelectedAlertId(null); }}><X />Dismiss</Button>
              <Button size="sm" variant="secondary" onClick={() => { setAlertStatus(alert.id, "tracking"); toast.success("Moved to tracking"); }}><ArrowUpRight />Track</Button>
            </div>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}

function DetailMetric({ label, value }: { label: string; value: string }) {
  return <div className="bg-surface-inset p-3"><div className="font-condensed text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div><div className="mt-1 font-mono text-xs text-foreground">{value}</div></div>;
}
