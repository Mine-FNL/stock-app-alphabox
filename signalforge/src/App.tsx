import { lazy, Suspense, useEffect, useRef } from "react";
import { Route, Routes, useLocation, useNavigate } from "react-router";
import { Toaster } from "sonner";
import { MarketProvider, useMarket } from "@/providers/MarketProvider";
import { TerminalShell } from "@/components/terminal/TerminalShell";
import Login from "@/pages/Login";
import NotFound from "@/pages/NotFound";

const Overview = lazy(() => import("@/pages/Overview"));
const StockScanner = lazy(() => import("@/pages/StockScanner"));
const OptionsFlow = lazy(() => import("@/pages/OptionsFlow"));
const Charts = lazy(() => import("@/pages/Charts"));
const DarkPools = lazy(() => import("@/pages/DarkPools"));
const StrategyLab = lazy(() => import("@/pages/StrategyLab"));
const News = lazy(() => import("@/pages/News"));
const Community = lazy(() => import("@/pages/Community"));
const Academy = lazy(() => import("@/pages/Academy"));
const Settings = lazy(() => import("@/pages/Settings"));

function Application() {
  const { settings } = useMarket();
  const location = useLocation();
  const navigate = useNavigate();
  const opened = useRef(false);
  useEffect(() => {
    document.documentElement.classList.toggle("reduce-motion", settings.reducedMotion);
    document.documentElement.classList.toggle("density-comfortable", settings.density === "comfortable");
  }, [settings.reducedMotion, settings.density]);
  useEffect(() => {
    if (opened.current) return;
    opened.current = true;
    const paths: Record<string, string> = { stocks: "/stocks", options: "/options", charts: "/charts", replay: "/replay" };
    if (location.pathname === "/" && settings.defaultTab !== "overview" && !sessionStorage.getItem("sf-session-opened")) {
      sessionStorage.setItem("sf-session-opened", "1");
      navigate(paths[settings.defaultTab] ?? "/", { replace: true });
    }
  }, [location.pathname, navigate, settings.defaultTab]);
  if (location.pathname === "/login") return <Routes><Route path="/login" element={<Login />} /></Routes>;
  return (
    <TerminalShell>
      <Suspense fallback={<div className="flex min-h-64 items-center justify-center" role="status"><span className="mr-3 size-4 animate-spin rounded-full border border-market-up/30 border-t-market-up" /><span className="font-mono text-xs text-muted-foreground">Loading desk…</span></div>}>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/stocks" element={<StockScanner />} />
          <Route path="/options" element={<OptionsFlow />} />
          <Route path="/charts" element={<Charts />} />
          <Route path="/dark-pools" element={<DarkPools />} />
          <Route path="/replay" element={<StrategyLab />} />
          <Route path="/news" element={<News />} />
          <Route path="/community" element={<Community />} />
          <Route path="/academy" element={<Academy />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </TerminalShell>
  );
}

export default function App() {
  return <MarketProvider><Application /><Toaster theme="dark" position="bottom-right" closeButton toastOptions={{ className: "font-sans rounded-sm" }} /></MarketProvider>;
}
