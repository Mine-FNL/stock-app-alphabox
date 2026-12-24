import { useEffect, useMemo, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router";
import {
  Activity, Bell, BookOpen, ChartCandlestick, CheckCheck, CircleHelp,
  FlaskConical, GraduationCap, LayoutDashboard, LogOut, Menu, MessageSquare, Newspaper, PanelLeftClose,
  PanelLeftOpen, Pause, Play, Plus, Search, Settings, ShieldCheck, Waves,
} from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { useMarket } from "@/providers/MarketProvider";
import { cn } from "@/lib/utils";
import { tapeTime } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandSeparator, CommandShortcut } from "@/components/ui/command";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { AlertDetail } from "./AlertDetail";
import { Change, DirectionBadge, ScoreBadge, SimulationBadge } from "./primitives";

type NavItem = { label: string; path: string; icon: typeof LayoutDashboard; shortcut?: string };

const navigation: NavItem[] = [
  { label: "Overview", path: "/", icon: LayoutDashboard, shortcut: "G O" },
  { label: "Stock scanner", path: "/stocks", icon: Activity, shortcut: "G S" },
  { label: "Options flow", path: "/options", icon: Waves, shortcut: "G F" },
  { label: "Charts", path: "/charts", icon: ChartCandlestick, shortcut: "G C" },
  { label: "Dark pools", path: "/dark-pools", icon: ShieldCheck },
  { label: "Strategy lab", path: "/replay", icon: FlaskConical, shortcut: "G R" },
];
const intelligence: NavItem[] = [
  { label: "News & ratings", path: "/news", icon: Newspaper },
  { label: "Community", path: "/community", icon: MessageSquare },
  { label: "Academy", path: "/academy", icon: GraduationCap },
];

function Brand({ collapsed = false }: { collapsed?: boolean }) {
  return (
    <NavLink to="/" className="flex h-16 shrink-0 items-center gap-2.5 border-b px-4" aria-label="SignalForge overview">
      <img src="/icons/icon-192.png" alt="" className="size-8 shrink-0 rounded-[4px]" />
      {!collapsed && <div className="min-w-0"><div className="font-condensed text-[17px] font-semibold tracking-[-0.02em]">SignalForge</div><div className="font-mono text-[8px] uppercase tracking-[0.22em] text-muted-foreground">Market intelligence</div></div>}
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
  return <div className="flex-1 overflow-y-auto px-2 py-4">{renderGroup("Trading desk", navigation)}{renderGroup("Research & network", intelligence)}</div>;
}

export function TerminalShell({ children }: { children: ReactNode }) {
  const { symbols, paused, togglePause, streamTime, unreadCount, stockAlerts, optionFlow, setSelectedAlertId, markAllRead, setSelectedSymbol, updateSettings } = useMarket();
  const { user, isAuthenticated, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const latestAlerts = useMemo(() => [...stockAlerts, ...optionFlow].sort((a, b) => b.timestamp - a.timestamp).slice(0, 14), [stockAlerts, optionFlow]);
  const indices = ["SPY", "QQQ", "IWM"].map((symbol) => symbols.find((item) => item.symbol === symbol)).filter(Boolean);

  useEffect(() => {
    let sequence = "";
    let timeout = 0;
    const handler = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      const editing = target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable;
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault(); setCommandOpen((open) => !open); return;
      }
      if (event.key === "Escape") { sequence = ""; return; }
      if (editing || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "?") { event.preventDefault(); setHelpOpen(true); return; }
      if (event.key.toLowerCase() === "g") {
        sequence = "g"; window.clearTimeout(timeout); timeout = window.setTimeout(() => { sequence = ""; }, 900); return;
      }
      if (sequence === "g") {
        const routes: Record<string, string> = { o: "/", s: "/stocks", f: "/options", c: "/charts", r: "/replay" };
        const path = routes[event.key.toLowerCase()];
        if (path) { event.preventDefault(); navigate(path); }
        sequence = "";
      }
    };
    window.addEventListener("keydown", handler);
    return () => { window.removeEventListener("keydown", handler); window.clearTimeout(timeout); };
  }, [navigate]);

  useEffect(() => setMobileOpen(false), [location.pathname]);

  const runCommand = (callback: () => void) => { callback(); setCommandOpen(false); };
  const accountControl = (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button className="flex min-w-0 items-center gap-2 rounded-sm px-1.5 py-1 transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label="Account and workspace menu">
          <Avatar className="size-7 rounded-sm"><AvatarImage src={user?.avatar ?? undefined} /><AvatarFallback className="rounded-sm bg-surface-raised font-mono text-[10px]">{user?.name?.slice(0, 2).toUpperCase() ?? "SF"}</AvatarFallback></Avatar>
          <span className="hidden max-w-24 truncate text-xs text-muted-foreground xl:block">{user?.name ?? "Local workspace"}</span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64 rounded-sm">
        <DropdownMenuLabel><div className="font-condensed">{isAuthenticated ? user?.name : "Browser-local workspace"}</div><div className="mt-1 text-xs font-normal text-muted-foreground">{isAuthenticated ? user?.email ?? "Cloud sync active" : "Sign in to sync settings and community posts."}</div></DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={() => navigate("/settings")}><Settings />Workspace settings</DropdownMenuItem>
        <DropdownMenuItem onClick={() => setHelpOpen(true)}><CircleHelp />Keyboard shortcuts</DropdownMenuItem>
        <DropdownMenuSeparator />
        {isAuthenticated ? <DropdownMenuItem onClick={logout}><LogOut />Sign out</DropdownMenuItem> : <DropdownMenuItem onClick={() => navigate("/login")}><ShieldCheck />Sign in with Kimi</DropdownMenuItem>}
      </DropdownMenuContent>
    </DropdownMenu>
  );

  return (
    <div className="flex min-h-100dvh bg-background">
      <aside className={cn("sticky top-0 hidden h-dvh shrink-0 flex-col border-r bg-background transition-[width] duration-200 lg:flex", collapsed ? "w-16" : "w-[218px]")}>
        <Brand collapsed={collapsed} />
        <Navigation collapsed={collapsed} />
        <div className="border-t p-2">
          <NavLink to="/settings" title="Settings" className={cn("flex min-h-10 items-center gap-3 rounded-sm px-3 font-condensed text-[13px] text-muted-foreground hover:bg-accent hover:text-foreground", collapsed && "justify-center px-0", location.pathname === "/settings" && "bg-accent text-foreground")}><Settings className="size-4" />{!collapsed && "Settings"}</NavLink>
          <button onClick={() => setCollapsed((value) => !value)} className="mt-1 flex min-h-9 w-full items-center gap-3 rounded-sm px-3 text-xs text-muted-foreground hover:bg-accent hover:text-foreground" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>{collapsed ? <PanelLeftOpen className="mx-auto size-4" /> : <><PanelLeftClose className="size-4" />Collapse</>}</button>
        </div>
      </aside>

      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="w-[280px] gap-0 p-0">
          <SheetHeader className="sr-only"><SheetTitle>SignalForge navigation</SheetTitle><SheetDescription>Navigate the market workspace</SheetDescription></SheetHeader>
          <Brand /><Navigation onNavigate={() => setMobileOpen(false)} />
          <div className="border-t p-3"><NavLink to="/settings" className="flex min-h-11 items-center gap-3 px-3 text-sm"><Settings className="size-4" />Settings</NavLink></div>
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-background/95 px-2 backdrop-blur-sm md:px-3">
          <button className="flex size-9 items-center justify-center rounded-sm hover:bg-accent lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu className="size-5" /></button>
          <button onClick={() => setCommandOpen(true)} className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-sm border bg-surface-inset px-3 text-left text-xs text-muted-foreground transition-colors hover:border-muted-foreground/50 md:max-w-[320px]" aria-label="Search symbols and commands">
            <Search className="size-3.5 shrink-0" /><span className="truncate">Symbol, alert, or command</span><kbd className="ml-auto hidden rounded-[2px] border px-1.5 py-0.5 font-mono text-[9px] md:inline">⌘K</kbd>
          </button>
          <div className="mask-ticker hidden min-w-0 flex-1 items-center justify-center gap-5 overflow-hidden xl:flex">
            {indices.slice(0, 2).map((item) => item && <div key={item.symbol} className="flex items-center gap-2 whitespace-nowrap font-mono text-[11px]"><span className="text-muted-foreground">{item.symbol}</span><span>{item.price.toFixed(2)}</span><Change value={item.change} /></div>)}
          </div>
          <div className="ml-auto flex shrink-0 items-center gap-1">
            <div className="mr-1 hidden text-right md:block"><div className="font-mono text-[11px]">{tapeTime(streamTime)} <span className="text-muted-foreground">ET</span></div><div className="font-mono text-[9px] uppercase tracking-wider text-muted-foreground">{paused ? "Tape paused" : "Scenario running"}</div></div>
            <SimulationBadge short />
            <Button variant="ghost" size="icon-sm" onClick={togglePause} title={paused ? "Resume simulated tape" : "Pause simulated tape"} aria-label={paused ? "Resume tape" : "Pause tape"}>{paused ? <Play className="text-market-up" /> : <Pause />}</Button>
            <Button variant="ghost" size="icon-sm" className="relative" onClick={() => setNotificationsOpen(true)} aria-label={`${unreadCount} unread alerts`}><Bell />{unreadCount > 0 && <span className="absolute right-0.5 top-0.5 flex min-w-4 items-center justify-center rounded-full bg-market-down px-1 font-mono text-[8px] text-white">{Math.min(99, unreadCount)}</span>}</Button>
            <Button variant="ghost" size="icon-sm" className="hidden sm:inline-flex" onClick={() => setHelpOpen(true)} aria-label="Keyboard shortcuts"><CircleHelp /></Button>
            {accountControl}
          </div>
        </header>
        <div className="border-b bg-surface-inset px-3 py-1.5 text-center font-mono text-[9px] uppercase tracking-[0.09em] text-muted-foreground md:text-left">
          Synthetic data for product evaluation · Alerts surface anomalies, not trade recommendations · Exchange feed not connected
        </div>
        <main className="min-w-0 flex-1 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] lg:p-4">{children}</main>
      </div>

      <CommandDialog open={commandOpen} onOpenChange={setCommandOpen} title="SignalForge command palette" description="Search symbols, desks, and workspace actions" className="max-w-xl rounded-sm" showCloseButton={false}>
        <CommandInput placeholder="Type a ticker or command…" autoFocus />
        <CommandList className="max-h-[420px]">
          <CommandEmpty>No symbol or command found.</CommandEmpty>
          <CommandGroup heading="Desks">
            {[...navigation, ...intelligence].map((item) => <CommandItem key={item.path} value={`${item.label} ${item.path}`} onSelect={() => runCommand(() => navigate(item.path))}><item.icon /><span>{item.label}</span>{item.shortcut && <CommandShortcut>{item.shortcut}</CommandShortcut>}</CommandItem>)}
          </CommandGroup>
          <CommandSeparator />
          <CommandGroup heading="Symbols · open chart">
            {symbols.map((item) => <CommandItem key={item.symbol} value={`${item.symbol} ${item.name} ${item.sector}`} onSelect={() => runCommand(() => { setSelectedSymbol(item.symbol); navigate("/charts"); })}><span className="w-14 font-mono text-xs font-semibold text-foreground">{item.symbol}</span><span className="flex-1 truncate text-xs">{item.name}</span><span className="font-mono text-xs">{item.price.toFixed(2)}</span><Change value={item.change} /></CommandItem>)}
          </CommandGroup>
          <CommandSeparator />
          <CommandGroup heading="Actions">
            <CommandItem onSelect={() => runCommand(() => navigate("/settings?new-rule=1"))}><Plus />Create alert rule<CommandShortcut>A</CommandShortcut></CommandItem>
            <CommandItem onSelect={() => runCommand(togglePause)}>{paused ? <Play /> : <Pause />}{paused ? "Resume" : "Pause"} simulated tape</CommandItem>
            <CommandItem onSelect={() => runCommand(() => { updateSettings({ sound: false }); navigate("/settings"); })}><Bell />Notification preferences</CommandItem>
          </CommandGroup>
        </CommandList>
      </CommandDialog>

      <Sheet open={notificationsOpen} onOpenChange={setNotificationsOpen}>
        <SheetContent className="w-full gap-0 p-0 sm:max-w-md">
          <SheetHeader className="border-b px-4 py-4">
            <div className="flex items-center justify-between pr-6"><div><SheetTitle className="font-condensed text-lg">Alert inbox</SheetTitle><SheetDescription className="mt-1 font-mono text-[10px]">{unreadCount} unread · simulated tape</SheetDescription></div><Button variant="ghost" size="sm" onClick={markAllRead}><CheckCheck />Mark read</Button></div>
          </SheetHeader>
          <div className="flex-1 overflow-y-auto">
            {latestAlerts.map((alert) => <button key={alert.id} onClick={() => { setSelectedAlertId(alert.id); setNotificationsOpen(false); if (alert.status === "new") { /* opening inspector preserves triage choice */ } }} className="flex w-full items-start gap-3 border-b px-4 py-3 text-left transition-colors hover:bg-accent/50">
              <span className={cn("mt-1.5 size-1.5 shrink-0 rounded-full", alert.status === "new" ? "bg-market-up" : "bg-border")} />
              <span className="min-w-0 flex-1"><span className="flex items-center gap-2"><span className="font-mono text-xs font-semibold">{alert.symbol}</span><span className="font-condensed text-xs">{alert.alertType}</span><DirectionBadge direction={alert.direction}><span className="sr-only">{alert.direction}</span></DirectionBadge></span><span className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">{alert.reason}</span><span className="mt-1.5 block font-mono text-[9px] text-muted-foreground">{tapeTime(alert.timestamp)} ET</span></span>
              <ScoreBadge score={alert.score} />
            </button>)}
          </div>
        </SheetContent>
      </Sheet>

      <Dialog open={helpOpen} onOpenChange={setHelpOpen}>
        <DialogContent className="max-w-md rounded-sm">
          <DialogHeader><DialogTitle className="font-condensed text-xl">Move at tape speed</DialogTitle><DialogDescription>Keyboard controls work anywhere outside a form field.</DialogDescription></DialogHeader>
          <div className="divide-y border-y">
            {[["Command palette", "⌘ / Ctrl + K"], ["Overview", "G then O"], ["Stock scanner", "G then S"], ["Options flow", "G then F"], ["Charts", "G then C"], ["Strategy lab", "G then R"], ["This help", "?"], ["Close dialog", "Esc"]].map(([label, key]) => <div key={label} className="flex items-center justify-between py-2.5 text-sm"><span>{label}</span><kbd className="rounded-[2px] border bg-surface-inset px-2 py-1 font-mono text-[10px]">{key}</kbd></div>)}
          </div>
          <p className="flex items-start gap-2 text-xs leading-5 text-muted-foreground"><BookOpen className="mt-0.5 size-4 shrink-0" />Every alert includes evidence and invalidation. Treat them as research prompts, not instructions.</p>
        </DialogContent>
      </Dialog>
      <AlertDetail />
    </div>
  );
}
