import { lazy, Suspense, useEffect, useRef } from "react";
import { Route, Routes, useLocation, useNavigate } from "react-router";
import { Toaster } from "sonner";
import { DataProvider, useData } from "@/providers/DataProvider";
import { TerminalShell } from "@/components/terminal/TerminalShell";
import NotFound from "@/pages/NotFound";

const Overview = lazy(() => import("@/pages/Overview"));
const StockScanner = lazy(() => import("@/pages/StockScanner"));
const Charts = lazy(() => import("@/pages/Charts"));
const OptionsFlow = lazy(() => import("@/pages/OptionsFlow"));
const DarkPools = lazy(() => import("@/pages/DarkPools"));
const StrategyLab = lazy(() => import("@/pages/StrategyLab"));
const News = lazy(() => import("@/pages/News"));
const Academy = lazy(() => import("@/pages/Academy"));
const Settings = lazy(() => import("@/pages/Settings"));

const PAGE_PATHS: Record<string, string> = {
  overview: "/", screener: "/screener", charts: "/charts", options: "/options",
  "off-exchange": "/off-exchange", strategy: "/strategy", news: "/news", academy: "/academy",
};

function Application() {
  const { settings, error } = useData();
  const location = useLocation();
  const navigate = useNavigate();
  const opened = useRef(false);

  useEffect(() => {
    if (opened.current) return;
    opened.current = true;
    if (location.pathname !== "/" || settings.defaultPage === "overview") return;
    if (sessionStorage.getItem("sf-session-opened")) return;
    sessionStorage.setItem("sf-session-opened", "1");
    navigate(PAGE_PATHS[settings.defaultPage] || "/", { replace: true });
  }, [location.pathname, navigate, settings.defaultPage]);

  if (error) {
    return (
      <div className="flex min-h-dvh items-center justify-center p-6">
        <div className="max-w-md border bg-surface p-5">
          <h1 className="font-condensed text-lg font-semibold">The market data did not load</h1>
          <p className="mt-2 text-sm leading-6 text-muted-foreground">{error}. Reload the page to try again.</p>
        </div>
      </div>
    );
  }

  return (
    <TerminalShell>
      <Suspense fallback={<div className="flex min-h-64 items-center justify-center text-xs text-muted-foreground">Loading page…</div>}>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/screener" element={<StockScanner />} />
          <Route path="/charts" element={<Charts />} />
          <Route path="/options" element={<OptionsFlow />} />
          <Route path="/off-exchange" element={<DarkPools />} />
          <Route path="/strategy" element={<StrategyLab />} />
          <Route path="/news" element={<News />} />
          <Route path="/academy" element={<Academy />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </TerminalShell>
  );
}

export default function App() {
  return (
    <DataProvider>
      <Application />
      <Toaster theme="dark" position="bottom-right" closeButton toastOptions={{ className: "font-sans rounded-sm" }} />
    </DataProvider>
  );
}
