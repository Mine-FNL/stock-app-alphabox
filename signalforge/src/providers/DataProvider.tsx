import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { buildSignals, loadIndex, loadPerformance, loadRanks, resolveTicker } from "@/lib/data";
import type { IndexData, Performance, RankRow, Signal, WorkspaceSettings } from "@/types/market";

const WATCH_KEY = "sf-watchlist";
const SETTINGS_KEY = "sf-settings";
const DEFAULT_SETTINGS: WorkspaceSettings = { density: "compact", reducedMotion: false, defaultPage: "overview" };

function readLocal<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

interface DataContextValue {
  index: IndexData | null;
  ranks: RankRow[];
  rankByTicker: Map<string, RankRow>;
  rankCols: string[];
  ranksAt: string | null;
  performance: Performance | null;
  loading: boolean;
  error: string | null;
  signals: Signal[];
  watchlist: string[];
  toggleWatch: (symbol: string) => void;
  isWatched: (symbol: string) => boolean;
  settings: WorkspaceSettings;
  updateSettings: (patch: Partial<WorkspaceSettings>) => void;
  resetWorkspace: () => void;
  selectedSymbol: string;
  setSelectedSymbol: (symbol: string) => void;
  resolveSymbol: (input: string) => string | null;
}

const DataContext = createContext<DataContextValue | null>(null);

export function DataProvider({ children }: { children: ReactNode }) {
  const [index, setIndex] = useState<IndexData | null>(null);
  const [ranksData, setRanksData] = useState<{ at: string | null; cols: string[]; rows: RankRow[] }>({ at: null, cols: [], rows: [] });
  const [performance, setPerformance] = useState<Performance | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [watchlist, setWatchlist] = useState<string[]>(() => readLocal<string[]>(WATCH_KEY, []));
  const [settings, setSettings] = useState<WorkspaceSettings>(() => ({ ...DEFAULT_SETTINGS, ...readLocal<Partial<WorkspaceSettings>>(SETTINGS_KEY, {}) }));
  const [selectedSymbol, setSelectedSymbolState] = useState("NVDA");

  useEffect(() => {
    let alive = true;
    Promise.all([loadIndex(), loadRanks(), loadPerformance().catch(() => null)])
      .then(([nextIndex, nextRanks, nextPerformance]) => {
        if (!alive) return;
        setIndex(nextIndex);
        setRanksData(nextRanks);
        setPerformance(nextPerformance);
        setLoading(false);
      })
      .catch((reason: unknown) => {
        if (!alive) return;
        setError(reason instanceof Error ? reason.message : "The market data did not load.");
        setLoading(false);
      });
    return () => { alive = false; };
  }, []);

  useEffect(() => { try { localStorage.setItem(WATCH_KEY, JSON.stringify(watchlist)); } catch { /* storage may be unavailable */ } }, [watchlist]);
  useEffect(() => { try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings)); } catch { /* storage may be unavailable */ } }, [settings]);
  useEffect(() => {
    document.documentElement.classList.toggle("reduce-motion", settings.reducedMotion);
    document.documentElement.classList.toggle("density-comfortable", settings.density === "comfortable");
  }, [settings.reducedMotion, settings.density]);

  const rankByTicker = useMemo(() => new Map(ranksData.rows.map((row) => [String(row.t), row])), [ranksData.rows]);
  const signals = useMemo(() => buildSignals(index), [index]);

  const toggleWatch = useCallback((symbol: string) => {
    setWatchlist((current) => current.includes(symbol) ? current.filter((item) => item !== symbol) : [symbol, ...current]);
  }, []);
  const isWatched = useCallback((symbol: string) => watchlist.includes(symbol), [watchlist]);
  const updateSettings = useCallback((patch: Partial<WorkspaceSettings>) => setSettings((current) => ({ ...current, ...patch })), []);
  const resetWorkspace = useCallback(() => {
    setWatchlist([]);
    setSettings(DEFAULT_SETTINGS);
  }, []);
  const resolveSymbol = useCallback((input: string) => resolveTicker(index, input), [index]);
  const setSelectedSymbol = useCallback((symbol: string) => setSelectedSymbolState(symbol.toUpperCase()), []);

  const value = useMemo<DataContextValue>(() => ({
    index, ranks: ranksData.rows, rankByTicker, rankCols: ranksData.cols, ranksAt: ranksData.at, performance,
    loading, error, signals, watchlist, toggleWatch, isWatched, settings, updateSettings, resetWorkspace,
    selectedSymbol, setSelectedSymbol, resolveSymbol,
  }), [index, ranksData, rankByTicker, performance, loading, error, signals, watchlist, toggleWatch, isWatched, settings, updateSettings, resetWorkspace, selectedSymbol, setSelectedSymbol, resolveSymbol]);

  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useData() {
  const value = useContext(DataContext);
  if (!value) throw new Error("useData must be used inside DataProvider");
  return value;
}
