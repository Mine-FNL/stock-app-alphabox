import type { ReactNode } from "react";
import { ArrowDownRight, ArrowUpRight, Minus, SearchX, Star } from "lucide-react";
import { useNavigate } from "react-router";
import { cn } from "@/lib/utils";
import { percent } from "@/lib/format";
import { useMarket } from "@/providers/MarketProvider";
import type { Direction } from "@/types/market";
import { Button } from "@/components/ui/button";

export function Panel({ title, subtitle, action, children, className, contentClassName }: {
  title: string; subtitle?: string; action?: ReactNode; children: ReactNode; className?: string; contentClassName?: string;
}) {
  return (
    <section className={cn("terminal-panel min-w-0 overflow-hidden", className)}>
      <header className="terminal-header">
        <div className="min-w-0">
          <h2 className="terminal-title">{title}</h2>
          {subtitle && <p className="mt-0.5 truncate text-[11px] text-muted-foreground">{subtitle}</p>}
        </div>
        {action && <div className="flex shrink-0 items-center gap-1">{action}</div>}
      </header>
      <div className={contentClassName}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, description, actions, meta }: { title: string; description: string; actions?: ReactNode; meta?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-col justify-between gap-3 md:flex-row md:items-end">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="font-condensed text-2xl font-semibold tracking-[-0.02em] text-foreground md:text-[28px]">{title}</h1>
          {meta}
        </div>
        <p className="mt-1 max-w-[75ch] text-sm leading-6 text-muted-foreground">{description}</p>
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function DirectionBadge({ direction, children, className }: { direction: Direction; children?: ReactNode; className?: string }) {
  const Icon = direction === "bullish" ? ArrowUpRight : direction === "bearish" ? ArrowDownRight : Minus;
  return (
    <span className={cn("inline-flex items-center gap-1 font-mono text-[11px] font-medium uppercase", direction === "bullish" ? "text-market-up" : direction === "bearish" ? "text-market-down" : "text-muted-foreground", className)}>
      <Icon className="size-3.5" aria-hidden="true" />{children ?? direction}
    </span>
  );
}

export function Change({ value, className }: { value: number; className?: string }) {
  return <span className={cn("font-mono tabular-nums", value > 0 ? "text-market-up" : value < 0 ? "text-market-down" : "text-muted-foreground", className)}>{percent(value)}</span>;
}

export function ScoreBadge({ score, showLabel = false }: { score: number; showLabel?: boolean }) {
  const label = score >= 85 ? "Exceptional" : score >= 72 ? "Strong" : score >= 60 ? "Moderate" : "Low";
  return (
    <span className="inline-flex items-center gap-2" title={`Signal quality score: ${score}/100 (${label})`}>
      <span className={cn("inline-flex min-w-8 justify-center rounded-[2px] border px-1.5 py-0.5 font-mono text-[11px]", score >= 85 ? "border-market-up/35 bg-market-up/10 text-market-up" : score >= 72 ? "border-market-blue/35 bg-market-blue/10 text-market-blue" : "border-border text-muted-foreground")}>{score}</span>
      {showLabel && <span className="text-xs text-muted-foreground">{label}</span>}
    </span>
  );
}

export function SymbolButton({ symbol, navigateToChart = true, className }: { symbol: string; navigateToChart?: boolean; className?: string }) {
  const { setSelectedSymbol } = useMarket();
  const navigate = useNavigate();
  return (
    <button
      type="button"
      className={cn("rounded-[2px] font-mono text-xs font-semibold text-foreground underline decoration-border underline-offset-4 transition-colors hover:text-market-up hover:decoration-market-up", className)}
      onClick={(event) => {
        event.stopPropagation();
        setSelectedSymbol(symbol);
        if (navigateToChart) navigate("/charts");
      }}
      aria-label={`Open ${symbol} chart`}
    >{symbol}</button>
  );
}

export function WatchButton({ symbol, compact = false }: { symbol: string; compact?: boolean }) {
  const { watchlist, toggleWatch } = useMarket();
  const active = watchlist.includes(symbol);
  return (
    <button
      type="button"
      onClick={(event) => { event.stopPropagation(); toggleWatch(symbol); }}
      className={cn("inline-flex size-8 items-center justify-center rounded-sm text-muted-foreground transition-colors hover:bg-accent hover:text-market-amber", active && "text-market-amber", compact && "size-7")}
      aria-label={active ? `Remove ${symbol} from watchlist` : `Add ${symbol} to watchlist`}
      aria-pressed={active}
      title={active ? "Remove from watchlist" : "Add to watchlist"}
    ><Star className={cn("size-3.5", active && "fill-current")} /></button>
  );
}

export function Sparkline({ values, positive, width = 84, height = 26 }: { values: number[]; positive?: boolean; width?: number; height?: number }) {
  if (!values.length) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  const isPositive = positive ?? values[values.length - 1] >= values[0];
  const points = values.map((value, index) => `${index / Math.max(1, values.length - 1) * width},${height - 2 - ((value - min) / range) * (height - 4)}`).join(" ");
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${isPositive ? "Upward" : "Downward"} price sparkline`} className={isPositive ? "text-market-up" : "text-market-down"}>
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function EmptyState({ title = "No matching activity", description = "Loosen the filters or reset the view to see more of the tape.", onReset }: { title?: string; description?: string; onReset?: () => void }) {
  return (
    <div className="flex min-h-48 flex-col items-center justify-center px-6 py-10 text-center">
      <SearchX className="mb-3 size-6 text-muted-foreground" />
      <h3 className="font-condensed text-base font-medium">{title}</h3>
      <p className="mt-1 max-w-[48ch] text-sm text-muted-foreground">{description}</p>
      {onReset && <Button variant="outline" size="sm" className="mt-4" onClick={onReset}>Reset filters</Button>}
    </div>
  );
}

export function Metric({ label, value, tone, hint }: { label: string; value: ReactNode; tone?: "up" | "down" | "neutral"; hint?: string }) {
  return (
    <div className="min-w-0 py-1" title={hint}>
      <div className="font-condensed text-[10px] uppercase tracking-[0.1em] text-muted-foreground">{label}</div>
      <div className={cn("mt-1 truncate font-mono text-sm", tone === "up" ? "text-market-up" : tone === "down" ? "text-market-down" : "text-foreground")}>{value}</div>
    </div>
  );
}

export function SimulationBadge({ short = false }: { short?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-[2px] border border-market-amber/35 bg-market-amber/10 px-2 py-1 font-mono text-[10px] font-medium uppercase tracking-[0.08em] text-market-amber" title="All market values and scenario headlines are synthetic. No exchange feed is connected.">
      <span className="size-1.5 rounded-full bg-market-amber" aria-hidden="true" />
      {short ? "SIM" : "Simulated tape"}
    </span>
  );
}
