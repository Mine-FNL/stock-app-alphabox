import { useEffect, useMemo, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router";
import {
  Activity, Bell, CalendarClock, ChartCandlestick, CircleHelp, FlaskConical,
  GraduationCap, LayoutDashboard, Menu, Newspaper, PanelLeftClose, PanelLeftOpen,
  Search, Settings, ShieldCheck, SlidersHorizontal, Waves,
} from "lucide-react";
import { useData } from "@/providers/DataProvider";
import { searchCompanies } from "@/lib/data";
import { dateLabel, signedPercent } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandSeparator } from "@/components/ui/command";
import { DirectionBadge } from "./primitives";

type NavItem = { label: string; path: string; icon: typeof LayoutDashboard; shortcut?: string };

const researchNav: NavItem[] = [
  { label: "Overview", path: "/", icon: LayoutDashboard, shortcut: "G O" },
  { label: "Screener", path: "/screener", icon: SlidersHorizontal, shortcut: "G S" },
  { label: "Charts", path: "/charts", icon: ChartCandlestick, shortcut: "G C" },
  { label: "Options", path: "/options", icon: Waves, shortcut: "G P" },
  { label: "Off-exchange", path: "/off-exchange", icon: ShieldCheck, shortcut: "G D" },
  { label: "Strategy lab", path: "/strategy", icon: FlaskConical, shortcut: "G R" },
  { label: "News & ratings", path: "/news", icon: Newspaper, shortcut: "G N" },
];
const learnNav: NavItem[] = [
  { label: "Academy", path: "/academy", icon: GraduationCap },
  { label: "Settings", path: "/settings", icon: Settings },
];

function Brand({ collapsed = false }: { collapsed?: boolean }) {
  return (
    <NavLink to="/" className="flex h-16 shrink-0 items-center gap-2.5 border-b px-4" aria-label="AlphaBox Terminal overview">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-[4px] bg-market-up/15 text-market-up"><Activity className="size-4.5" /></span>
      {!collapsed && <div className="min-w-0"><div className="font-condensed text-[17px] font-semibold tracking-[-0.02em]">AlphaBox Terminal</div><div className="font-mono text-[8px] uppercase tracking-[0.22em] text-muted-foreground">Company research</div></div>}
    </NavLink>
  );
}

function Navigation({ collapsed = false, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const location = useLocation();
  const renderGroup = (label: string, items: NavItem[]) => (
    <div className="mb-5">
      {!collapsed && <div className="mb-2 px-3 font-mono text-[9px] uppercase tracking-[0.18em] text-muted-foreground">{label}</div>}
      <nav className="space-y-0.5" aria-label={label}>
        {items.map((item) => {
          const active = item.path === "/" ? location.pathname === "/" : location.pathname.startsWith(item.path);
          return (
            <NavLink
              key={item.path} to={item.path} onClick={onNavigate} title={collapsed ? item.label : undefined}
              className={cn("group flex min-h-10 items-center gap-3 rounded-sm px-3 font-condensed text-[13px] text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground", active && "bg-accent text-foreground", collapsed && "justify-center px-0")}
            >
              <item.icon className={cn("size-4 shrink-0", active && "text-market-up")} />
              {!collapsed && <><span className="flex-1">{item.label}</span>{item.shortcut && <span className="font-mono text-[9px] text-muted-foreground/60 opacity-0 transition-opacity group-hover:opacity-100">{item.shortcut}</span>}</>}
            </NavLink>
          );
        })}
      </nav>
    </div>
  );
  return <div className="flex-1 overflow-y-auto px-2 py-4">{renderGroup("Research", researchNav)}{renderGroup("Learn", learnNav)}</div>;
}

export function TerminalShell({ children }: { children: ReactNode }) {
  const { index, performance, signals, watchlist, selectedSymbol, setSelectedSymbol, loading } = useData();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [query, setQuery] = useState("");
  const navigate = useNavigate();
  const matches = useMemo(() => searchCompanies(index, query, 10), [index, query]);
  const latest = signals.slice(0, 30);

  useEffect(() => {
    let sequence = "";
    let timeout = 0;
    const handler = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      const editing = target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable;
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") { event.preventDefault(); setCommandOpen((open) => !open); return; }
      if (event.key === "Escape") { sequence = ""; return; }
      if (editing || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "?") { event.preventDefault(); setHelpOpen(true); return; }
      if (event.key.toLowerCase() === "g") { sequence = "g"; window.clearTimeout(timeout); timeout = window.setTimeout(() => { sequence = ""; }, 900); return; }
      if (sequence === "g") {
        const routes: Record<string, string> = { o: "/", s: "/screener", c: "/charts", p: "/options", d: "/off-exchange", r: "/strategy", n: "/news" };
        const path = routes[event.key.toLowerCase()];
        if (path) { event.preventDefault(); navigate(path); }
        sequence = "";
      }
    };
    window.addEventListener("keydown", handler);
    return () => { window.removeEventListener("keydown", handler); window.clearTimeout(timeout); };
  }, [navigate]);

  const pickSymbol = (symbol: string) => {
    setSelectedSymbol(symbol);
    setCommandOpen(false);
    setQuery("");
    navigate("/charts");
  };
  const runCommand = (callback: () => void) => { callback(); setCommandOpen(false); };

  return (
    <div className="flex min-h-100dvh bg-background">
      <aside className={cn("sticky top-0 hidden h-dvh shrink-0 flex-col border-r bg-background transition-[width] duration-200 lg:flex", collapsed ? "w-16" : "w-[218px]")}>
        <Brand collapsed={collapsed} />
        <Navigation collapsed={collapsed} />
        <div className="border-t p-3 text-[10px] leading-4 text-muted-foreground">
          {!collapsed ? <>{watchlist.length} watched · saved in this browser</> : <span className="block text-center font-mono">{watchlist.length}</span>}
        </div>
        <div className="border-t p-2">
          <button onClick={() => setCollapsed((value) => !value)} className="flex min-h-9 w-full items-center gap-3 rounded-sm px-3 text-xs text-muted-foreground hover:bg-accent hover:text-foreground" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>{collapsed ? <PanelLeftOpen className="mx-auto size-4" /> : <><PanelLeftClose className="size-4" />Collapse</>}</button>
        </div>
      </aside>

      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="w-[280px] gap-0 p-0">
          <SheetHeader className="sr-only"><SheetTitle>AlphaBox Terminal navigation</SheetTitle><SheetDescription>Navigate the research workspace</SheetDescription></SheetHeader>
          <Brand /><Navigation onNavigate={() => setMobileOpen(false)} />
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-background/95 px-2 backdrop-blur-sm md:px-3">
          <button className="flex size-9 items-center justify-center rounded-sm hover:bg-accent lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu className="size-5" /></button>
          <button onClick={() => setCommandOpen(true)} className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-sm border bg-surface-inset px-3 text-left text-xs text-muted-foreground transition-colors hover:border-muted-foreground/50 md:max-w-[320px]" aria-label="Search companies and commands">
            <Search className="size-3.5 shrink-0" /><span className="truncate">{selectedSymbol} · search companies or commands</span><kbd className="ml-auto hidden rounded-[2px] border px-1.5 py-0.5 font-mono text-[9px] md:inline">⌘K</kbd>
          </button>
          <div className="mask-ticker hidden min-w-0 flex-1 items-center justify-center gap-5 overflow-hidden xl:flex">
            {performance?.spy?.length ? (() => {
              const from = performance.from?.["1Y"] ?? 0;
              const change = performance.spy[from] > 0 ? performance.spy[performance.spy.length - 1] / performance.spy[from] - 1 : null;
              return <div className="flex items-center gap-2 whitespace-nowrap font-mono text-[11px]"><span className="text-muted-foreground">S&amp;P 500, 1 year</span><span className={cn(change != null && change >= 0 ? "text-market-up" : "text-market-down")}>{signedPercent(change)}</span></div>;
            })() : null}
            {index?.prices ? <div className="flex items-center gap-2 whitespace-nowrap font-mono text-[11px] text-muted-foreground"><CalendarClock className="size-3.5" />Prices as of {dateLabel(index.prices)}</div> : null}
          </div>
          <div className="ml-auto flex shrink-0 items-center gap-1">
            <button onClick={() => setNotificationsOpen(true)} className="relative flex size-9 items-center justify-center rounded-sm text-muted-foreground hover:bg-accent hover:text-foreground" aria-label="Market signals" title="Market signals from the site's data">
              <Bell className="size-4" />
              {signals.length > 0 && <span className="absolute right-1.5 top-1.5 size-1.5 rounded-full bg-market-amber" />}
            </button>
            <button onClick={() => setHelpOpen(true)} className="flex size-9 items-center justify-center rounded-sm text-muted-foreground hover:bg-accent hover:text-foreground" aria-label="Keyboard shortcuts"><CircleHelp className="size-4" /></button>
          </div>
        </header>

        <main className="min-w-0 flex-1 p-3 md:p-5">
          {loading ? <div className="flex min-h-64 items-center justify-center text-xs text-muted-foreground">Loading market data…</div> : children}
        </main>
        <footer className="border-t px-4 py-2 text-[10px] leading-4 text-muted-foreground">
          AlphaBox Terminal · Figures come from the site's stored company data and are not investment advice. Watchlists, drawings and settings stay in this browser.
        </footer>
      </div>

      <CommandDialog open={commandOpen} onOpenChange={setCommandOpen}>
        <CommandInput placeholder="Search a ticker or company name…" value={query} onValueChange={setQuery} />
        <CommandList>
          <CommandEmpty>No company found.</CommandEmpty>
          {matches.length > 0 && <CommandGroup heading="Companies">
            {matches.map((row) => <CommandItem key={row[0]} value={`${row[0]} ${row[1]}`} onSelect={() => pickSymbol(row[0])}><span className="mr-2 font-mono font-semibold">{row[0]}</span><span className="truncate text-muted-foreground">{row[1]}</span></CommandItem>)}
          </CommandGroup>}
          <CommandSeparator />
          <CommandGroup heading="Pages">
            {researchNav.map((item) => <CommandItem key={item.path} value={item.label} onSelect={() => runCommand(() => navigate(item.path))}><item.icon className="mr-2 size-4" />{item.label}</CommandItem>)}
            {learnNav.map((item) => <CommandItem key={item.path} value={item.label} onSelect={() => runCommand(() => navigate(item.path))}><item.icon className="mr-2 size-4" />{item.label}</CommandItem>)}
          </CommandGroup>
        </CommandList>
      </CommandDialog>

      <Sheet open={notificationsOpen} onOpenChange={setNotificationsOpen}>
        <SheetContent side="right" className="w-full gap-0 p-0 sm:max-w-md">
          <SheetHeader className="border-b px-4 py-3">
            <SheetTitle className="font-condensed text-lg">Market signals</SheetTitle>
            <SheetDescription className="text-xs">Recent filings, insider buying, short interest and options activity from the site's stored data.</SheetDescription>
          </SheetHeader>
          <div className="flex-1 divide-y overflow-y-auto">
            {latest.map((signal) => <button key={signal.id} onClick={() => { setNotificationsOpen(false); pickSymbol(signal.symbol); }} className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-accent/40">
              <div className="w-12 shrink-0 font-mono text-[10px] text-muted-foreground">{signal.date ? dateLabel(signal.date).slice(0, 6) : "–"}</div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2"><span className="font-mono text-xs font-semibold">{signal.symbol}</span><DirectionBadge direction={signal.tone} /></div>
                <div className="mt-0.5 text-xs font-medium">{signal.title}</div>
                <div className="mt-0.5 text-[11px] leading-4 text-muted-foreground">{signal.detail}</div>
              </div>
            </button>)}
            {!latest.length && <p className="p-6 text-center text-sm text-muted-foreground">No market signals are on file.</p>}
          </div>
        </SheetContent>
      </Sheet>

      <Dialog open={helpOpen} onOpenChange={setHelpOpen}>
        <DialogContent className="max-w-md rounded-sm">
          <DialogHeader><DialogTitle className="font-condensed text-xl">Keyboard shortcuts</DialogTitle><DialogDescription>Move around the terminal without the mouse.</DialogDescription></DialogHeader>
          <div className="space-y-2 text-sm">
            {[["⌘K / Ctrl K", "Search companies and pages"], ["G then O", "Overview"], ["G then S", "Screener"], ["G then C", "Charts"], ["G then P", "Options"], ["G then D", "Off-exchange"], ["G then R", "Strategy lab"], ["G then N", "News & ratings"], ["?", "This list"]].map(([key, what]) => <div key={key} className="flex items-center justify-between gap-4 border-b py-1.5 last:border-b-0"><span className="text-muted-foreground">{what}</span><kbd className="rounded-[2px] border px-1.5 py-0.5 font-mono text-[10px]">{key}</kbd></div>)}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
