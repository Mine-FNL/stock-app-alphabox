import { useEffect, useRef, useState } from "react";
import { createChart, ColorType, CrosshairMode, LineStyle, type IChartApi, type ISeriesApi, type UTCTimestamp } from "lightweight-charts";
import { Camera, Crosshair, Minus, MousePointer2, Trash2, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { generateCandles, SESSION_START } from "@/lib/market-data";
import { compact, money, percent, tapeTime } from "@/lib/format";
import type { Candle, MarketSymbol } from "@/types/market";
import { Button } from "@/components/ui/button";
import { WatchButton } from "./primitives";
import { cn } from "@/lib/utils";

export type Timeframe = "1m" | "5m" | "15m" | "1h" | "1D";
export interface StudySettings { ema9: boolean; ema21: boolean; vwap: boolean; bollinger: boolean; volume: boolean; darkPool: boolean }
interface Drawing { id: string; type: "horizontal" | "trend"; price: number; time?: number; endPrice?: number; endTime?: number }

function aggregate(candles: Candle[], minutes: number) {
  if (minutes === 1) return candles;
  const result: Candle[] = [];
  for (let index = 0; index < candles.length; index += minutes) {
    const group = candles.slice(index, index + minutes);
    if (!group.length) continue;
    result.push({ time: group[0].time, open: group[0].open, close: group[group.length - 1].close, high: Math.max(...group.map((item) => item.high)), low: Math.min(...group.map((item) => item.low)), volume: group.reduce((sum, item) => sum + item.volume, 0) });
  }
  return result;
}

function ema(candles: Candle[], period: number) {
  const multiplier = 2 / (period + 1);
  let previous = candles[0]?.close ?? 0;
  return candles.map((candle, index) => { previous = index === 0 ? candle.close : (candle.close - previous) * multiplier + previous; return { time: candle.time as UTCTimestamp, value: previous }; });
}
function vwap(candles: Candle[]) {
  let cumulativeVolume = 0; let cumulativeValue = 0;
  return candles.map((candle) => { const typical = (candle.high + candle.low + candle.close) / 3; cumulativeVolume += candle.volume; cumulativeValue += typical * candle.volume; return { time: candle.time as UTCTimestamp, value: cumulativeValue / cumulativeVolume }; });
}
function bollinger(candles: Candle[], period = 20) {
  return candles.map((candle, index) => {
    const group = candles.slice(Math.max(0, index - period + 1), index + 1);
    const mean = group.reduce((sum, item) => sum + item.close, 0) / group.length;
    const deviation = Math.sqrt(group.reduce((sum, item) => sum + (item.close - mean) ** 2, 0) / group.length);
    return { time: candle.time as UTCTimestamp, upper: mean + deviation * 2, lower: mean - deviation * 2 };
  });
}

export function ChartCanvas({ symbolData, timeframe, studies, height = 480, onTimeframeChange, showToolbar = true }: {
  symbolData: MarketSymbol; timeframe: Timeframe; studies: StudySettings; height?: number; onTimeframeChange?: (timeframe: Timeframe) => void; showToolbar?: boolean;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const drawingSeriesRef = useRef<ISeriesApi<"Line">[]>([]);
  const lastCandleRef = useRef<Candle | null>(null);
  const [tool, setTool] = useState<"cursor" | "horizontal" | "trend">("cursor");
  const toolRef = useRef(tool);
  const firstPoint = useRef<{ time: number; price: number } | null>(null);
  const [legend, setLegend] = useState<Candle | null>(null);
  const [drawingCount, setDrawingCount] = useState(0);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => { toolRef.current = tool; firstPoint.current = null; }, [tool]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const base = timeframe === "1D" ? generateCandles(symbolData.symbol, 180, undefined, 0, 86400) : generateCandles(symbolData.symbol, 390);
    const minutes = timeframe === "5m" ? 5 : timeframe === "15m" ? 15 : timeframe === "1h" ? 60 : 1;
    const candles = aggregate(base, minutes);
    setLegend(candles[candles.length - 1]);
    const chart = createChart(container, {
      width: container.clientWidth, height,
      layout: { background: { type: ColorType.Solid, color: "#090d0b" }, textColor: "#8f8f8f", fontFamily: "IBM Plex Mono", fontSize: 10, attributionLogo: false },
      grid: { vertLines: { color: "rgba(46,46,46,.35)" }, horzLines: { color: "rgba(46,46,46,.35)" } },
      crosshair: { mode: CrosshairMode.Normal, vertLine: { color: "rgba(143,143,143,.5)", labelBackgroundColor: "#27332f" }, horzLine: { color: "rgba(143,143,143,.5)", labelBackgroundColor: "#27332f" } },
      rightPriceScale: { borderColor: "#2e2e2e", scaleMargins: { top: 0.08, bottom: studies.volume ? 0.24 : 0.08 } },
      timeScale: {
        borderColor: "#2e2e2e", timeVisible: true, secondsVisible: false, rightOffset: 4, barSpacing: timeframe === "1D" ? 7 : 5,
        tickMarkFormatter: (time: UTCTimestamp) => timeframe === "1D"
          ? new Date(Number(time) * 1000).toLocaleDateString("en-US", { month: "short", day: "2-digit", timeZone: "America/New_York" })
          : tapeTime(Number(time) * 1000, false),
      },
      localization: { priceFormatter: (price: number) => price.toFixed(2), timeFormatter: (time: UTCTimestamp) => tapeTime(Number(time) * 1000, false) },
    });
    chartRef.current = chart;
    const series = chart.addCandlestickSeries({ upColor: "#00bb7f", downColor: "#fb2c36", borderVisible: false, wickUpColor: "#00bb7f", wickDownColor: "#fb2c36", priceLineColor: "#8f8f8f", priceLineStyle: LineStyle.Dashed });
    candleSeriesRef.current = series;
    lastCandleRef.current = candles[candles.length - 1];
    series.setData(candles.map((candle) => ({ ...candle, time: candle.time as UTCTimestamp })));
    if (studies.volume) {
      const volume = chart.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "volume", lastValueVisible: false, priceLineVisible: false });
      chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
      volume.setData(candles.map((candle) => ({ time: candle.time as UTCTimestamp, value: candle.volume, color: candle.close >= candle.open ? "rgba(0,187,127,.22)" : "rgba(251,44,54,.20)" })));
    }
    if (studies.ema9) chart.addLineSeries({ color: "#3080ff", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "EMA 9" }).setData(ema(candles, 9));
    if (studies.ema21) chart.addLineSeries({ color: "#e5a63d", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "EMA 21" }).setData(ema(candles, 21));
    if (studies.vwap) chart.addLineSeries({ color: "#d2d9d5", lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false, title: "VWAP" }).setData(vwap(candles));
    if (studies.bollinger) {
      const bands = bollinger(candles);
      chart.addLineSeries({ color: "rgba(143,143,143,.45)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "BB upper" }).setData(bands.map((item) => ({ time: item.time, value: item.upper })));
      chart.addLineSeries({ color: "rgba(143,143,143,.45)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: "BB lower" }).setData(bands.map((item) => ({ time: item.time, value: item.lower })));
    }
    if (studies.darkPool) {
      [symbolData.price * 1.008, symbolData.price * 0.994].forEach((price, index) => series.createPriceLine({ price, color: index === 0 ? "#00bb7f" : "#fb2c36", lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: true, title: `DP ${index === 0 ? "resistance" : "support"}` }));
    }
    const storageKey = `sf-drawings-${symbolData.symbol}-${timeframe}`;
    let saved: Drawing[] = [];
    try { saved = JSON.parse(localStorage.getItem(storageKey) ?? "[]"); } catch { saved = []; }
    const applyDrawing = (drawing: Drawing) => {
      if (drawing.type === "horizontal") series.createPriceLine({ price: drawing.price, color: "#e5a63d", lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "Level" });
      else if (drawing.time && drawing.endTime && drawing.endPrice) {
        const line = chart.addLineSeries({ color: "#e5a63d", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
        line.setData([{ time: drawing.time as UTCTimestamp, value: drawing.price }, { time: drawing.endTime as UTCTimestamp, value: drawing.endPrice }].sort((a, b) => Number(a.time) - Number(b.time)));
        drawingSeriesRef.current.push(line);
      }
    };
    saved.forEach(applyDrawing); setDrawingCount(saved.length);
    const persistDrawing = (drawing: Drawing) => {
      saved.push(drawing); localStorage.setItem(storageKey, JSON.stringify(saved)); setDrawingCount(saved.length);
    };
    chart.subscribeCrosshairMove((param) => {
      if (!param.time) return;
      const data = param.seriesData.get(series) as { open: number; high: number; low: number; close: number } | undefined;
      if (data) setLegend({ ...data, time: Number(param.time), volume: 0 });
    });
    chart.subscribeClick((param) => {
      if (toolRef.current === "cursor" || !param.point || !param.time) return;
      const price = series.coordinateToPrice(param.point.y);
      if (price == null) return;
      if (toolRef.current === "horizontal") {
        const drawing: Drawing = { id: `d-${Date.now()}`, type: "horizontal", price };
        series.createPriceLine({ price, color: "#e5a63d", lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: "Level" });
        persistDrawing(drawing); toast.success(`Level drawn at ${money(price)}`);
      } else {
        if (!firstPoint.current) { firstPoint.current = { time: Number(param.time), price }; toast.info("Trend anchor set · select the second point"); }
        else {
          const start = firstPoint.current; firstPoint.current = null;
          const drawing: Drawing = { id: `d-${Date.now()}`, type: "trend", time: start.time, price: start.price, endTime: Number(param.time), endPrice: price };
          applyDrawing(drawing); persistDrawing(drawing); toast.success("Trendline saved");
        }
      }
    });
    chart.timeScale().fitContent();
    const observer = new ResizeObserver((entries) => { const width = entries[0]?.contentRect.width; if (width) chart.applyOptions({ width }); });
    observer.observe(container);
    return () => {
      observer.disconnect(); chart.remove(); chartRef.current = null; candleSeriesRef.current = null; drawingSeriesRef.current = [];
    };
  }, [symbolData.symbol, timeframe, studies, height, refresh]);

  useEffect(() => {
    const series = candleSeriesRef.current;
    const last = lastCandleRef.current;
    if (!series || !last || !Number.isFinite(symbolData.price)) return;
    const next = { ...last, close: symbolData.price, high: Math.max(last.high, symbolData.price), low: Math.min(last.low, symbolData.price), volume: last.volume + Math.round(symbolData.volume / 390) };
    lastCandleRef.current = next;
    series.update({ ...next, time: next.time as UTCTimestamp });
    setLegend(next);
  }, [symbolData.price, symbolData.volume]);

  const clearDrawings = () => {
    localStorage.removeItem(`sf-drawings-${symbolData.symbol}-${timeframe}`);
    setDrawingCount(0); firstPoint.current = null;
    setRefresh((value) => value + 1);
    toast.success("Drawings cleared");
  };
  const takeScreenshot = () => {
    const chart = chartRef.current;
    if (!chart) return;
    const canvas = chart.takeScreenshot();
    const link = document.createElement("a"); link.download = `signalforge-${symbolData.symbol}-${timeframe}.png`; link.href = canvas.toDataURL("image/png"); link.click();
    toast.success("Chart snapshot downloaded");
  };
  const current = legend ?? { open: symbolData.open, high: symbolData.dayHigh, low: symbolData.dayLow, close: symbolData.price, volume: 0, time: SESSION_START / 1000 };
  return (
    <div className="min-w-0 bg-background">
      {showToolbar && <div className="flex min-h-11 flex-wrap items-center gap-1 border-b px-2 py-1">
        <div className="mr-2 flex items-center gap-1"><span className="font-mono text-sm font-semibold">{symbolData.symbol}</span><WatchButton symbol={symbolData.symbol} compact /></div>
        <div className="segmented">{(["1m", "5m", "15m", "1h", "1D"] as Timeframe[]).map((item) => <button key={item} data-active={timeframe === item} onClick={() => onTimeframeChange?.(item)}>{item}</button>)}</div>
        <div className="mx-1 hidden h-5 w-px bg-border sm:block" />
        <Button variant={tool === "cursor" ? "secondary" : "ghost"} size="icon-sm" onClick={() => setTool("cursor")} title="Crosshair cursor" aria-label="Crosshair cursor"><MousePointer2 /></Button>
        <Button variant={tool === "horizontal" ? "secondary" : "ghost"} size="icon-sm" onClick={() => setTool("horizontal")} title="Draw horizontal level" aria-label="Draw horizontal level"><Minus /></Button>
        <Button variant={tool === "trend" ? "secondary" : "ghost"} size="icon-sm" onClick={() => setTool("trend")} title="Draw trendline" aria-label="Draw trendline"><TrendingUp /></Button>
        <Button variant="ghost" size="icon-sm" onClick={clearDrawings} disabled={!drawingCount} title={`Clear ${drawingCount} drawings`} aria-label="Clear drawings"><Trash2 /></Button>
        <Button variant="ghost" size="icon-sm" className="ml-auto" onClick={takeScreenshot} title="Download chart PNG" aria-label="Download chart snapshot"><Camera /></Button>
      </div>}
      <div className="flex min-h-8 flex-wrap items-center gap-x-3 gap-y-1 border-b px-3 py-1 font-mono text-[9px] text-muted-foreground">
        <span>O <b className="font-normal text-foreground">{current.open.toFixed(2)}</b></span><span>H <b className="font-normal text-market-up">{current.high.toFixed(2)}</b></span><span>L <b className="font-normal text-market-down">{current.low.toFixed(2)}</b></span><span>C <b className="font-normal text-foreground">{current.close.toFixed(2)}</b></span><span>VOL <b className="font-normal text-foreground">{compact(symbolData.volume)}</b></span><span className={symbolData.change >= 0 ? "text-market-up" : "text-market-down"}>{percent(symbolData.change)}</span>
        {tool !== "cursor" && <span className="ml-auto flex items-center gap-1 text-market-amber"><Crosshair className="size-3" />{tool === "horizontal" ? "Click chart to place level" : firstPoint.current ? "Click second anchor" : "Click first anchor"}</span>}
      </div>
      <div ref={containerRef} className={cn("w-full", tool !== "cursor" && "cursor-crosshair")} style={{ height }} aria-label={`${symbolData.symbol} ${timeframe} candlestick chart`} />
      <div className="flex items-center justify-between border-t px-3 py-1 font-mono text-[8px] uppercase tracking-wider text-muted-foreground"><span>SignalForge synthetic OHLCV · drawings saved locally</span><a href="https://www.tradingview.com/lightweight-charts/" target="_blank" rel="noreferrer" className="hover:text-foreground">Lightweight Charts™</a></div>
    </div>
  );
}
