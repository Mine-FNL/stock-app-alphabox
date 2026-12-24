import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { toast } from "sonner";
import { useAuth } from "@/hooks/useAuth";
import { trpc } from "@/providers/trpc";
import { createDarkPoolPrints, createNews, createOptionFlow, createStockAlerts, createSymbols, SESSION_START, seededRandom } from "@/lib/market-data";
import type { Alert, CustomRule, DarkPoolPrint, MarketSymbol, NewsItem, OptionFlow, StockAlert, WorkspaceSettings } from "@/types/market";

const defaultRules: CustomRule[] = [
  { id: "rule-momentum", name: "High conviction momentum", market: "stocks", enabled: true, minScore: 82, minRelativeVolume: 3, minPremium: 0, symbols: [], desktop: true, sound: false, createdAt: SESSION_START },
  { id: "rule-sweeps", name: "Opening sweep · $500K+", market: "options", enabled: true, minScore: 78, minRelativeVolume: 1.25, minPremium: 500_000, symbols: [], desktop: true, sound: true, createdAt: SESSION_START },
  { id: "rule-watchlist", name: "Watchlist unusual activity", market: "stocks", enabled: false, minScore: 65, minRelativeVolume: 2, minPremium: 0, symbols: ["NVDA", "TSLA", "PLTR", "AMD"], desktop: false, sound: false, createdAt: SESSION_START },
];

const defaultSettings: WorkspaceSettings = {
  density: "compact", streamSpeed: 1400, sound: false, desktopNotifications: false,
  reducedMotion: false, showExtendedHours: true, defaultTab: "overview",
};

function readLocal<T>(key: string, fallback: T): T {
  try {
    const value = localStorage.getItem(key);
    return value ? JSON.parse(value) as T : fallback;
  } catch { return fallback; }
}

function usePersistentState<T>(key: string, fallback: T) {
  const [state, setState] = useState<T>(() => readLocal(key, fallback));
  useEffect(() => {
    try { localStorage.setItem(key, JSON.stringify(state)); } catch { /* storage may be unavailable */ }
  }, [key, state]);
  return [state, setState] as const;
}

interface MarketContextValue {
  symbols: MarketSymbol[];
  stockAlerts: StockAlert[];
  optionFlow: OptionFlow[];
  darkPoolPrints: DarkPoolPrint[];
  news: NewsItem[];
  selectedSymbol: string;
  selectedAlert: Alert | null;
  selectedAlertId: string | null;
  watchlist: string[];
  rules: CustomRule[];
  settings: WorkspaceSettings;
  paused: boolean;
  streamTime: number;
  tick: number;
  unreadCount: number;
  setSelectedSymbol: (symbol: string) => void;
  setSelectedAlertId: (id: string | null) => void;
  toggleWatch: (symbol: string) => void;
  togglePause: () => void;
  setAlertStatus: (id: string, status: Alert["status"]) => void;
  togglePin: (id: string) => void;
  updateAlertNote: (id: string, note: string) => void;
  markAllRead: () => void;
  addRule: (rule: Omit<CustomRule, "id" | "createdAt">) => void;
  toggleRule: (id: string) => void;
  deleteRule: (id: string) => void;
  updateSettings: (settings: Partial<WorkspaceSettings>) => void;
  resetWorkspace: () => void;
  getSymbol: (symbol: string) => MarketSymbol | undefined;
  cloudEnabled: boolean;
}

const MarketContext = createContext<MarketContextValue | null>(null);

function playAlertTone() {
  try {
    const AudioContextClass = window.AudioContext || (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioContextClass) return;
    const context = new AudioContextClass();
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    oscillator.frequency.setValueAtTime(740, context.currentTime);
    oscillator.frequency.exponentialRampToValueAtTime(980, context.currentTime + 0.08);
    gain.gain.setValueAtTime(0.0001, context.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.045, context.currentTime + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, context.currentTime + 0.13);
    oscillator.connect(gain); gain.connect(context.destination);
    oscillator.start(); oscillator.stop(context.currentTime + 0.14);
    oscillator.onended = () => void context.close();
  } catch { /* audio is an optional enhancement */ }
}

export function MarketProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated } = useAuth();
  const initialSymbols = useMemo(() => createSymbols(), []);
  const [symbols, setSymbols] = useState(initialSymbols);
  const [stockAlerts, setStockAlerts] = useState(() => createStockAlerts(initialSymbols));
  const [optionFlow, setOptionFlow] = useState(() => createOptionFlow(initialSymbols));
  const [darkPoolPrints, setDarkPoolPrints] = useState(() => createDarkPoolPrints(initialSymbols));
  const [news, setNews] = useState(() => createNews());
  const [selectedSymbol, setSelectedSymbolState] = useState("NVDA");
  const [selectedAlertId, setSelectedAlertId] = useState<string | null>(null);
  const [watchlist, setWatchlist] = usePersistentState<string[]>("sf-watchlist", ["NVDA", "TSLA", "PLTR", "AMD", "MARA", "SPY"]);
  const [rules, setRules] = usePersistentState<CustomRule[]>("sf-rules", defaultRules);
  const [settings, setSettings] = usePersistentState<WorkspaceSettings>("sf-settings", defaultSettings);
  const [paused, setPaused] = useState(false);
  const [streamTime, setStreamTime] = useState(SESSION_START + 4 * 60 * 60 * 1000);
  const [tick, setTick] = useState(0);
  const symbolsRef = useRef(symbols);
  const settingsRef = useRef(settings);
  const rulesRef = useRef(rules);
  const tickRef = useRef(0);
  const streamTimeRef = useRef(SESSION_START + 4 * 60 * 60 * 1000);
  const stockCooldowns = useRef<Record<string, number>>({});
  const optionCluster = useRef<{ key: string; tick: number } | null>(null);
  const hydratedUser = useRef<number | null>(null);

  const workspace = trpc.workspace.get.useQuery(undefined, { enabled: isAuthenticated, retry: false });
  const utils = trpc.useUtils();
  const addWatchMutation = trpc.workspace.addWatch.useMutation();
  const removeWatchMutation = trpc.workspace.removeWatch.useMutation();
  const createRuleMutation = trpc.workspace.createRule.useMutation();
  const toggleRuleMutation = trpc.workspace.toggleRule.useMutation();
  const deleteRuleMutation = trpc.workspace.deleteRule.useMutation();
  const settingsMutation = trpc.workspace.updateSettings.useMutation();

  useEffect(() => { settingsRef.current = settings; }, [settings]);
  useEffect(() => { rulesRef.current = rules; }, [rules]);

  useEffect(() => {
    const data = workspace.data;
    const userId = data?.watchlist[0]?.userId ?? data?.rules[0]?.userId ?? null;
    if (!isAuthenticated || !data || hydratedUser.current === userId) return;
    if (data.watchlist.length) setWatchlist(Array.from(new Set([...data.watchlist.map((item) => item.symbol), ...watchlist])));
    if (data.rules.length) {
      const cloudRules: CustomRule[] = data.rules.map((rule) => {
        const config = rule.config as Partial<CustomRule>;
        return {
          id: `cloud-${rule.id}`, cloudId: rule.id, name: rule.name, market: rule.market,
          enabled: rule.enabled, minScore: Number(config.minScore ?? 70),
          minRelativeVolume: Number(config.minRelativeVolume ?? 2), minPremium: Number(config.minPremium ?? 0),
          symbols: Array.isArray(config.symbols) ? config.symbols : [], desktop: Boolean(config.desktop),
          sound: Boolean(config.sound), createdAt: rule.createdAt.getTime(),
        };
      });
      setRules((local) => {
        const localOnly = local.filter((rule) => !rule.cloudId && !defaultRules.some((item) => item.id === rule.id));
        return [...cloudRules, ...localOnly];
      });
    }
    if (data.settings && typeof data.settings === "object") setSettings((current) => ({ ...current, ...data.settings as Partial<WorkspaceSettings> }));
    hydratedUser.current = userId ?? -1;
  // Hydrate once per workspace response; local changes remain authoritative afterwards.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspace.dataUpdatedAt, isAuthenticated]);

  useEffect(() => {
    if (!isAuthenticated || hydratedUser.current == null) return;
    const timeout = window.setTimeout(() => settingsMutation.mutate({ settings: { ...settings } }), 650);
    return () => window.clearTimeout(timeout);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings, isAuthenticated]);

  useEffect(() => {
    if (paused) return;
    const timer = window.setInterval(() => {
      const nextTick = tickRef.current + 1;
      const eventTime = streamTimeRef.current + 10_000;
      const random = seededRandom(nextTick * 811 + 77);
      const nextSymbols = symbolsRef.current.map((item, index) => {
        if ((index + nextTick) % 3 !== 0 && item.symbol !== selectedSymbol) return item;
        const shock = (nextTick + index * 7) % 83 === 0 ? (random() - 0.35) * item.volatility * 0.004 : 0;
        const delta = (random() - 0.485) * item.price * item.volatility * 0.00016 + shock;
        const price = Math.max(0.5, item.price + delta);
        const spread = Math.max(0.01, price * (0.00012 + random() * 0.0003));
        const relativeVolume = Math.max(0.2, item.relativeVolume + (random() - 0.42) * 0.11 + Math.abs(shock) * 60);
        return {
          ...item, price, change: ((price - item.previousClose) / item.previousClose) * 100,
          dayHigh: Math.max(item.dayHigh, price), dayLow: Math.min(item.dayLow, price),
          volume: item.volume + Math.round(8000 + random() * 95_000), relativeVolume,
          bid: price - spread / 2, ask: price + spread / 2, spread,
          sparkline: [...item.sparkline.slice(1), price],
        };
      });
      symbolsRef.current = nextSymbols;
      setSymbols(nextSymbols);
      setStockAlerts((current) => {
        const updated = current.map((alert) => {
          const symbol = nextSymbols.find((item) => item.symbol === alert.symbol);
          if (!symbol) return alert;
          const high = alert.direction === "bearish" ? alert.high : Math.max(alert.high, symbol.price);
          return { ...alert, last: symbol.price, high, gain: ((high - alert.alertPrice) / alert.alertPrice) * 100 };
        });
        if (nextTick % 2 !== 0) return updated;
        const candidates = nextSymbols.map((candidate) => {
          const history = candidate.sparkline;
          const reference = history[Math.max(0, history.length - 7)] ?? candidate.previousClose;
          const velocity = ((candidate.price - reference) / reference) * 100;
          const score = Math.min(98, Math.round(52 + candidate.relativeVolume * 4 + Math.abs(velocity) * 6));
          return { candidate, velocity, score };
        }).filter(({ candidate, velocity, score }) =>
          candidate.relativeVolume >= 1.6 && Math.abs(velocity) >= 0.35 && score >= 60 &&
          nextTick - (stockCooldowns.current[candidate.symbol] ?? -100) >= 30
        ).sort((a, b) => b.score - a.score);
        if (!candidates.length) return updated;
        const { candidate, velocity, score } = candidates[0];
        const alertType: StockAlert["alertType"] = velocity < -0.75 ? "Rapid Decline" : candidate.relativeVolume >= 4 && Math.abs(velocity) < 1.1 ? "Volume Active" : "Price Spike";
        stockCooldowns.current[candidate.symbol] = nextTick;
        const fresh: StockAlert = {
          id: `live-s-${nextTick}`, kind: "stock", symbol: candidate.symbol, alertType,
          direction: velocity >= 0 ? "bullish" : "bearish", timestamp: eventTime,
          alertPrice: candidate.price, last: candidate.price, high: candidate.price, gain: 0, score,
          status: "new", session: "Regular", relativeVolume: candidate.relativeVolume, velocity,
          dollarVolume: candidate.volume * candidate.price, float: candidate.float,
          reason: `${candidate.symbol} crossed an adaptive ${alertType.toLowerCase()} threshold while price and traded value confirmed the move.`,
          evidence: [`${candidate.relativeVolume.toFixed(2)}× relative volume at detection`, `${velocity >= 0 ? "+" : ""}${velocity.toFixed(2)}% price velocity in the rolling window`, `Spread ${(candidate.spread / candidate.price * 10000).toFixed(1)} bps · liquidity filter passed`],
          invalidation: `Reassess if price accepts below $${candidate.vwap.toFixed(2)} VWAP or relative volume drops below 1.2×.`,
          pinned: false,
        };
        const matchedRules = rulesRef.current.filter((rule) => rule.enabled && rule.market === "stocks" && score >= rule.minScore && candidate.relativeVolume >= rule.minRelativeVolume && (!rule.symbols.length || rule.symbols.includes(candidate.symbol)));
        if (matchedRules.length) {
          if (settingsRef.current.sound && matchedRules.some((rule) => rule.sound)) playAlertTone();
          if (settingsRef.current.desktopNotifications && "Notification" in window && Notification.permission === "granted" && matchedRules.some((rule) => rule.desktop)) {
            new Notification(`${candidate.symbol} · ${alertType}`, { body: `${moneySafe(candidate.price)} · Score ${score} · Simulated alert`, icon: "/icons/icon-192.png" });
          }
        }
        return [fresh, ...updated].slice(0, 100);
      });
      setOptionFlow((current) => {
        const updated = current.map((flow, index) => {
          if ((index + nextTick) % 5 !== 0) return flow;
          const last = Math.max(0.05, flow.last * (1 + (random() - 0.47) * 0.035));
          return { ...flow, last, high: Math.max(flow.high, last), gain: ((Math.max(flow.high, last) - flow.alertPrice) / flow.alertPrice) * 100 };
        });
        if (nextTick % 9 !== 0) return updated;
        const source = updated[Math.floor(nextTick / 18) * 11 % updated.length];
        const size = Math.round(source.size * (0.7 + random() * 1.2));
        const price = Math.max(0.05, source.price * (0.94 + random() * 0.16));
        const premium = price * size * 100;
        const volumeOi = (source.volume + size) / source.openInterest;
        const clusterKey = `${source.symbol}-${source.expiration}-${source.strike}-${source.right}`;
        const clustered = optionCluster.current?.key === clusterKey && nextTick - optionCluster.current.tick <= 18;
        optionCluster.current = { key: clusterKey, tick: nextTick };
        const alertType: OptionFlow["alertType"] = clustered && premium >= 100_000 ? "Rapidfire" : premium >= 500_000 && volumeOi >= 1.25 ? "Large" : "Flow";
        const fresh: OptionFlow = {
          ...source, id: `live-o-${nextTick}`, timestamp: eventTime, size, price,
          alertPrice: price, last: price, high: price, gain: 0, premium,
          volume: source.volume + size, volumeOi,
          status: "new", pinned: false, late: false, cancelled: false,
          alertType,
          reason: `${source.symbol} ${source.right === "C" ? "call" : "put"} ${clustered ? "repeat cluster" : "print"} added ${size.toLocaleString()} contracts ${source.side === "BID" ? "at the bid" : "at or above the ask"}.`,
        };
        const matchedRules = rulesRef.current.filter((rule) => rule.enabled && rule.market === "options" && fresh.score >= rule.minScore && fresh.volumeOi >= rule.minRelativeVolume && fresh.premium >= rule.minPremium && (!rule.symbols.length || rule.symbols.includes(fresh.symbol)));
        if (matchedRules.length) {
          if (settingsRef.current.sound && matchedRules.some((rule) => rule.sound)) playAlertTone();
          if (settingsRef.current.desktopNotifications && "Notification" in window && Notification.permission === "granted" && matchedRules.some((rule) => rule.desktop)) {
            new Notification(`${fresh.symbol} · ${alertType}`, { body: `${moneySafe(fresh.premium)} premium · Score ${fresh.score} · Simulated alert`, icon: "/icons/icon-192.png" });
          }
        }
        return [fresh, ...updated].slice(0, 140);
      });
      if (nextTick % 12 === 0) {
        setDarkPoolPrints((current) => {
          const source = current[(nextTick * 3) % current.length];
          const item = nextSymbols.find((symbol) => symbol.symbol === source.symbol) ?? nextSymbols[0];
          const size = Math.round(source.size * (0.8 + random() * 0.4) / 100) * 100;
          return [{ ...source, id: `live-d-${nextTick}`, timestamp: eventTime, price: item.price, size, notional: item.price * size, condition: "Regular" as const }, ...current].slice(0, 100);
        });
      }
      tickRef.current = nextTick;
      streamTimeRef.current = eventTime;
      setStreamTime(eventTime);
      setTick(nextTick);
    }, settings.streamSpeed);
    return () => window.clearInterval(timer);
  }, [paused, settings.streamSpeed, selectedSymbol]);

  const selectedAlert = useMemo(() => {
    if (!selectedAlertId) return null;
    return [...stockAlerts, ...optionFlow].find((alert) => alert.id === selectedAlertId) ?? null;
  }, [selectedAlertId, stockAlerts, optionFlow]);

  const setSelectedSymbol = useCallback((symbol: string) => {
    const normalized = symbol.toUpperCase();
    if (symbolsRef.current.some((item) => item.symbol === normalized)) setSelectedSymbolState(normalized);
    else toast.error(`${normalized} is not in this simulated universe`, { description: "Try NVDA, TSLA, AMD, PLTR, SPY, or another available symbol." });
  }, []);

  const toggleWatch = useCallback((symbol: string) => {
    const exists = watchlist.includes(symbol);
    setWatchlist((current) => exists ? current.filter((item) => item !== symbol) : [...current, symbol]);
    if (isAuthenticated) {
      if (exists) removeWatchMutation.mutate({ symbol }); else addWatchMutation.mutate({ symbol });
    }
    toast.success(exists ? `${symbol} removed from watchlist` : `${symbol} added to watchlist`);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watchlist, isAuthenticated]);

  const setAlertStatus = useCallback((id: string, status: Alert["status"]) => {
    const setter = (alert: Alert) => alert.id === id ? { ...alert, status } : alert;
    setStockAlerts((items) => items.map(setter) as StockAlert[]);
    setOptionFlow((items) => items.map(setter) as OptionFlow[]);
  }, []);

  const togglePin = useCallback((id: string) => {
    const setter = <T extends Alert>(alert: T): T => alert.id === id ? { ...alert, pinned: !alert.pinned } : alert;
    setStockAlerts((items) => items.map(setter));
    setOptionFlow((items) => items.map(setter));
  }, []);

  const updateAlertNote = useCallback((id: string, note: string) => {
    const setter = <T extends Alert>(alert: T): T => alert.id === id ? { ...alert, note } : alert;
    setStockAlerts((items) => items.map(setter));
    setOptionFlow((items) => items.map(setter));
    toast.success("Research note saved in this browser");
  }, []);

  const markAllRead = useCallback(() => {
    setStockAlerts((items) => items.map((item) => ({ ...item, status: item.status === "new" ? "tracking" as const : item.status })));
    setOptionFlow((items) => items.map((item) => ({ ...item, status: item.status === "new" ? "tracking" as const : item.status })));
  }, []);

  const addRule = useCallback((rule: Omit<CustomRule, "id" | "createdAt">) => {
    const id = `rule-${Date.now()}`;
    setRules((current) => [{ ...rule, id, createdAt: Date.now() }, ...current]);
    if (isAuthenticated) {
      createRuleMutation.mutate({ name: rule.name, market: rule.market, config: { ...rule } }, {
        onSuccess: (saved) => {
          if (saved) setRules((current) => current.map((item) => item.id === id ? { ...item, id: `cloud-${saved.id}`, cloudId: saved.id } : item));
          void utils.workspace.get.invalidate();
        },
      });
    }
    toast.success("Alert rule activated", { description: isAuthenticated ? "Synced to your workspace." : "Saved in this browser. Sign in to sync across devices." });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated]);

  const toggleRule = useCallback((id: string) => {
    const target = rules.find((rule) => rule.id === id);
    if (!target) return;
    setRules((current) => current.map((rule) => rule.id === id ? { ...rule, enabled: !rule.enabled } : rule));
    if (isAuthenticated && target.cloudId) toggleRuleMutation.mutate({ id: target.cloudId, enabled: !target.enabled });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rules, isAuthenticated]);

  const deleteRule = useCallback((id: string) => {
    const target = rules.find((rule) => rule.id === id);
    setRules((current) => current.filter((rule) => rule.id !== id));
    if (isAuthenticated && target?.cloudId) deleteRuleMutation.mutate({ id: target.cloudId });
    toast.success("Alert rule deleted");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rules, isAuthenticated]);

  const updateSettings = useCallback((next: Partial<WorkspaceSettings>) => setSettings((current) => ({ ...current, ...next })), [setSettings]);

  const resetWorkspace = useCallback(() => {
    setWatchlist(["NVDA", "TSLA", "PLTR", "AMD", "MARA", "SPY"]);
    setRules(defaultRules); setSettings(defaultSettings);
    setStockAlerts(createStockAlerts(symbolsRef.current));
    setOptionFlow(createOptionFlow(symbolsRef.current));
    setDarkPoolPrints(createDarkPoolPrints(symbolsRef.current));
    setNews(createNews());
    toast.success("Demo workspace reset", { description: "Cloud records were not deleted." });
  }, [setWatchlist, setRules, setSettings]);

  const value: MarketContextValue = {
    symbols, stockAlerts, optionFlow, darkPoolPrints, news, selectedSymbol, selectedAlert, selectedAlertId,
    watchlist, rules, settings, paused, streamTime, tick,
    unreadCount: [...stockAlerts, ...optionFlow].filter((alert) => alert.status === "new").length,
    setSelectedSymbol, setSelectedAlertId, toggleWatch, togglePause: () => setPaused((value) => !value),
    setAlertStatus, togglePin, updateAlertNote, markAllRead, addRule, toggleRule, deleteRule,
    updateSettings, resetWorkspace, getSymbol: (symbol) => symbols.find((item) => item.symbol === symbol),
    cloudEnabled: isAuthenticated,
  };

  return <MarketContext.Provider value={value}>{children}</MarketContext.Provider>;
}

function moneySafe(value: number) {
  return `$${value.toFixed(2)}`;
}

export function useMarket() {
  const context = useContext(MarketContext);
  if (!context) throw new Error("useMarket must be used inside MarketProvider");
  return context;
}
