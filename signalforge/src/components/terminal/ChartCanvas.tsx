import { useEffect, useRef, useState } from "react";
import { createChart, ColorType, CrosshairMode, LineStyle, type IChartApi, type Time } from "lightweight-charts";
import { Camera, Crosshair, Minus, MousePointer2, Trash2, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { compact, money, signedPercent } from "@/lib/format";
import type { Candle } from "@/types/market";
import { Button } from "@/components/ui/button";
import { WatchButton } from "./primitives";
import { cn } from "@/lib/utils";

export interface StudySettings { ema9: boolean; ema21: boolean; vwap: boolean; bollinger: boolean; volume: boolean }
type Drawing =
  | { id: string; type: "horizontal"; price: number }
  | { id: string; type: "trend"; time: string; price: number; endTime: string; endPrice: number };

function ema(candles: Candle[], period: number) {
  const multiplier = 2 / (period + 1);
  let previous = candles[0]?.close ?? 0;
  return candles.map((candle, index) => {
    previous = index === 0 ? candle.close : (candle.close - previous) * multiplier + previous;
    return { time: candle.time as Time, value: previous };
  });
}

function rollingVwap(candles: Candle[], period = 20) {
  return candles.map((candle, index) => {
    const group = candles.slice(Math.max(0, index - period + 1), index + 1);
    let value = 0;
    let volume = 0;
    for (const bar of group) {
      const typical = (bar.high + bar.low + bar.close) / 3;
      value += typical * bar.volume;
      volume += bar.volume;
    }
    return { time: candle.time as Time, value: volume > 0 ? value / volume : candle.close };
  });
}

function bollinger(candles: Candle[], period = 20) {
  return candles.map((candle, index) => {
    const group = candles.slice(Math.max(0, index - period + 1), index + 1);
    const mean = group.reduce((sum, item) => sum + item.close, 0) / group.length;
    const deviation = Math.sqrt(group.reduce((sum, item) => sum + (item.close - mean) ** 2, 0) / group.length);
    return { time: candle.time as Time, upper: mean + deviation * 2, lower: mean - deviation * 2 };
  });
}

function timeLabel(time: unknown) {
  if (typeof time === "string") return time;
  if (typeof time === "number") return new Date(time * 1000).toISOString().slice(0, 10);
  if (time && typeof time === "object") {
    const value = time as { year: number; month: number; day: number };
    return `${value.year}-${String(value.month).padStart(2, "0")}-${String(value.day).padStart(2, "0")}`;
  }
  return "";
}

export function ChartCanvas({ symbol, candles, studies, height = 460, showToolbar = true }: {
  symbol: string; candles: Candle[]; studies: StudySettings; height?: number; showToolbar?: boolean;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [tool, setTool] = useState<"cursor" | "horizontal" | "trend">("cursor");
  const toolRef = useRef(tool);
  const firstPoint = useRef<{ time: string; price: number } | null>(null);
  const [hover, setHover] = useState<{ symbol: string; candle: Candle; change: number | null } | null>(null);
  const [drawingCount, setDrawingCount] = useState(0);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => { toolRef.current = tool; firstPoint.current = null; }, [tool]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !candles.length) return;
    const byTime = new Map(candles.map((candle, index) => [candle.time, { candle, index }]));

    const chart = createChart(container, {
      width: container.clientWidth, height,
      layout: { background: { type: ColorType.Solid, color: "#090d0b" }, textColor: "#8f8f8f", fontFamily: "IBM Plex Mono", fontSize: 10, attributionLogo: false },
      grid: { vertLines: { color: "rgba(46,46,46,.35)" }, horzLines: { color: "rgba(46,46,46,.35)" } },
      crosshair: { mode: CrosshairMode.Normal, vertLine: { color: "rgba(143,143,143,.5)", labelBackgroundColor: "#27332f" }, horzLine: { color: "rgba(143,143,143,.5)", labelBackgroundColor: "#27332f" } },
      rightPriceScale: { borderColor: "#2e2e2e", scaleMargins: { top: 0.08, bottom: studies.volume ? 0.24 : 0.08 } },
      timeScale: {
        borderColor: "#2e2e2e", timeVisible: false, rightOffset: 4, barSpacing: 6,
        tickMarkFormatter: (time: Time) => {
          const iso = timeLabel(time);
          const [, month, day] = iso.split("-");
          return month && day ? `${day} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][Number(month) - 1]}` : iso;
        },
      },
      localization: { priceFormatter: (price: number) => price.toFixed(2), timeFormatter: (time: Time) => timeLabel(time) },
    });
    chartRef.current = chart;
    const series = chart.addCandlestickSeries({
      upColor: "#00bb7f", downColor: "#fb2c36", borderVisible: false, wickUpColor: "#00bb7f", wickDownColor: "#fb2c36",
      priceLineColor: "#8f8f8f", priceLineStyle: LineStyle.Dashed,
    });
    series.setData(candles.map((candle) => ({ time: candle.time as Time, open: candle.open, high: candle.high, low: candle.low, close: candle.close })));

    if (studies.volume) {
      const volume = chart.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "volume", lastValueVisible: false, priceLineVisible: false });
      chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
      volume.setData(candles.map((candle) => ({ time: candle.time as Time, value: candle.volume, color: candle.close >= candle.open ? "rgba(0,187,127,.22)" : "rgba(251,44,54,.20)" })));
    }
    if (studies.ema9) chart.addLineSeries({ color: "#3080ff", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "EMA 9" }).setData(ema(candles, 9));
    if (studies.ema21) chart.addLineSeries({ color: "#e5a63d", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "EMA 21" }).setData(ema(candles, 21));
    if (studies.vwap) chart.addLineSeries({ color: "#d2d9d5", lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false, title: "20-day VWAP" }).setData(rollingVwap(candles, 20));
    if (studies.bollinger) {
      const bands = bollinger(candles);
      chart.addLineSeries({ color: "rgba(143,143,143,.45)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "Upper band" }).setData(bands.map((item) => ({ time: item.time, value: item.upper })));
      chart.addLineSeries({ color: "rgba(143,143,143,.45)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "Lower band" }).setData(bands.map((item) => ({ time: item.time, value: item.lower })));
    }

    const storageKey = `sf-drawings-${symbol}`;
    let saved: Drawing[] = [];
    try { saved = JSON.parse(localStorage.getItem(storageKey) ?? "[]") as Drawing[]; } catch { saved = []; }
    const applyDrawing = (drawing: Drawing) => {
      if (drawing.type === "horizontal") {
        series.createPriceLine({ price: drawing.price, color: "#e5a63d", lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "Level" });
      } else {
        const line = chart.addLineSeries({ color: "#e5a63d", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        line.setData([{ time: drawing.time as Time, value: drawing.price }, { time: drawing.endTime as Time, value: drawing.endPrice }].sort((a, b) => String(a.time).localeCompare(String(b.time))));
      }
    };
    saved.forEach(applyDrawing);
    // eslint-disable-next-line react-hooks/set-state-in-effect -- sync the drawing count from browser storage
    setDrawingCount(saved.length);
    const persistDrawing = (drawing: Drawing) => {
      saved = [...saved, drawing];
      try { localStorage.setItem(storageKey, JSON.stringify(saved)); } catch { /* storage may be unavailable */ }
      setDrawingCount(saved.length);
    };

    chart.subscribeCrosshairMove((param) => {
      if (!param.time) return;
      const found = byTime.get(timeLabel(param.time));
      if (!found) return;
      const before = candles[found.index - 1];
      setHover({ symbol, candle: found.candle, change: before && before.close > 0 ? found.candle.close / before.close - 1 : null });
    });
    chart.subscribeClick((param) => {
      if (toolRef.current === "cursor" || !param.point || !param.time) return;
      const price = series.coordinateToPrice(param.point.y);
      if (price == null) return;
      const time = timeLabel(param.time);
      if (toolRef.current === "horizontal") {
        const drawing: Drawing = { id: `d-${Date.now()}`, type: "horizontal", price };
        applyDrawing(drawing);
        persistDrawing(drawing);
        toast.success(`Level drawn at ${money(price)}`);
      } else if (!firstPoint.current) {
        firstPoint.current = { time, price };
        toast.info("First point set. Select the second point.");
      } else {
        const start = firstPoint.current;
        firstPoint.current = null;
        if (start.time === time) { toast.error("Pick a different day for the second point."); return; }
        const drawing: Drawing = { id: `d-${Date.now()}`, type: "trend", time: start.time, price: start.price, endTime: time, endPrice: price };
        applyDrawing(drawing);
        persistDrawing(drawing);
        toast.success("Trendline saved");
      }
    });
    chart.timeScale().fitContent();
    const observer = new ResizeObserver((entries) => { const width = entries[0]?.contentRect.width; if (width) chart.applyOptions({ width }); });
    observer.observe(container);
    return () => {
      observer.disconnect(); chart.remove(); chartRef.current = null;
    };
  }, [symbol, candles, studies, height, refresh]);

  const clearDrawings = () => {
    try { localStorage.removeItem(`sf-drawings-${symbol}`); } catch { /* storage may be unavailable */ }
    setDrawingCount(0);
    firstPoint.current = null;
    setRefresh((value) => value + 1);
    toast.success("Drawings cleared");
  };
  const takeScreenshot = () => {
    const chart = chartRef.current;
    if (!chart) return;
    const canvas = chart.takeScreenshot();
    const link = document.createElement("a");
    link.download = `alphabox-${symbol}.png`;
    link.href = canvas.toDataURL("image/png");
    link.click();
    toast.success("Chart image downloaded");
  };
  const lastCandle = candles[candles.length - 1];
  const previous = candles[candles.length - 2];
  const current = hover && hover.symbol === symbol ? hover.candle : lastCandle;
  const change = hover && hover.symbol === symbol ? hover.change : (lastCandle && previous && previous.close > 0 ? lastCandle.close / previous.close - 1 : null);
  return (
    <div className="min-w-0 bg-background">
      {showToolbar && <div className="flex min-h-11 flex-wrap items-center gap-1 border-b px-2 py-1">
        <div className="mr-2 flex items-center gap-1"><span className="font-mono text-sm font-semibold">{symbol}</span><WatchButton symbol={symbol} compact /></div>
        <div className="mx-1 hidden h-5 w-px bg-border sm:block" />
        <Button variant={tool === "cursor" ? "secondary" : "ghost"} size="icon-sm" onClick={() => setTool("cursor")} title="Crosshair cursor" aria-label="Crosshair cursor"><MousePointer2 /></Button>
        <Button variant={tool === "horizontal" ? "secondary" : "ghost"} size="icon-sm" onClick={() => setTool("horizontal")} title="Draw horizontal level" aria-label="Draw horizontal level"><Minus /></Button>
        <Button variant={tool === "trend" ? "secondary" : "ghost"} size="icon-sm" onClick={() => setTool("trend")} title="Draw trendline" aria-label="Draw trendline"><TrendingUp /></Button>
        <Button variant="ghost" size="icon-sm" onClick={clearDrawings} disabled={!drawingCount} title={`Clear ${drawingCount} drawings`} aria-label="Clear drawings"><Trash2 /></Button>
        <Button variant="ghost" size="icon-sm" className="ml-auto" onClick={takeScreenshot} title="Download chart image" aria-label="Download chart image"><Camera /></Button>
      </div>}
      {current && <div className="flex min-h-8 flex-wrap items-center gap-x-3 gap-y-1 border-b px-3 py-1 font-mono text-[9px] text-muted-foreground">
        <span>{current.time}</span>
        <span>O <b className="font-normal text-foreground">{current.open.toFixed(2)}</b></span>
        <span>H <b className="font-normal text-market-up">{current.high.toFixed(2)}</b></span>
        <span>L <b className="font-normal text-market-down">{current.low.toFixed(2)}</b></span>
        <span>C <b className="font-normal text-foreground">{current.close.toFixed(2)}</b></span>
        <span>VOL <b className="font-normal text-foreground">{compact(current.volume)}</b></span>
        <span className={change != null && change >= 0 ? "text-market-up" : "text-market-down"}>{signedPercent(change)}</span>
        {tool !== "cursor" && <span className="ml-auto flex items-center gap-1 text-market-amber"><Crosshair className="size-3" />{tool === "horizontal" ? "Click the chart to place a level" : "Click two points on the chart"}</span>}
      </div>}
      <div ref={containerRef} className={cn("w-full", tool !== "cursor" && "cursor-crosshair")} style={{ height }} aria-label={`${symbol} daily price chart`} />
      <div className="flex items-center justify-between border-t px-3 py-1 font-mono text-[8px] uppercase tracking-wider text-muted-foreground">
        <span>Daily candles: open, high, low and close; bars below show volume</span>
        <a href="https://www.tradingview.com/lightweight-charts/" target="_blank" rel="noreferrer" className="hover:text-foreground">Lightweight Charts™</a>
      </div>
    </div>
  );
}
