import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { AlertTriangle, Bell, BellRing, Check, Database, Download, Info, Laptop, LogOut, Plus, Radio, RotateCcw, ShieldCheck, Trash2, Volume2, WifiOff } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/hooks/useAuth";
import { useMarket } from "@/providers/MarketProvider";
import { trpc } from "@/providers/trpc";
import { downloadJson } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { PageHeader, Panel, SimulationBadge } from "@/components/terminal/primitives";
import { RuleBuilder } from "@/components/terminal/RuleBuilder";
import { cn } from "@/lib/utils";

interface InstallPrompt extends Event { prompt: () => Promise<void>; userChoice: Promise<{ outcome: "accepted" | "dismissed" }> }

export default function Settings() {
  const { user, isAuthenticated, logout } = useAuth();
  const { settings, updateSettings, rules, toggleRule, deleteRule, watchlist, resetWorkspace, symbols, stockAlerts, optionFlow } = useMarket();
  const [params, setParams] = useSearchParams();
  const [ruleOpen, setRuleOpen] = useState(params.get("new-rule") === "1");
  const [resetOpen, setResetOpen] = useState(false);
  const [dataOpen, setDataOpen] = useState(false);
  const [installOpen, setInstallOpen] = useState(false);
  const [installPrompt, setInstallPrompt] = useState<InstallPrompt | null>(null);
  const feed = trpc.feed.status.useQuery();
  const navigate = useNavigate();
  useEffect(() => { if (params.get("new-rule") === "1") { setRuleOpen(true); setParams({}); } }, [params, setParams]);
  useEffect(() => {
    const handler = (event: Event) => { event.preventDefault(); setInstallPrompt(event as InstallPrompt); };
    window.addEventListener("beforeinstallprompt", handler);
    return () => window.removeEventListener("beforeinstallprompt", handler);
  }, []);
  const setDesktopNotifications = async (enabled: boolean) => {
    if (!enabled) { updateSettings({ desktopNotifications: false }); return; }
    if (!("Notification" in window)) { toast.error("This browser does not support notifications"); return; }
    const permission = await Notification.requestPermission();
    if (permission === "granted") { updateSettings({ desktopNotifications: true }); toast.success("Desktop notifications enabled"); }
    else { updateSettings({ desktopNotifications: false }); toast.error("Notification permission was not granted", { description: "Enable notifications in your browser's site settings if you change your mind." }); }
  };
  const testNotification = () => { if (Notification.permission === "granted") new Notification("SignalForge test alert", { body: "Notifications are configured. This is a simulated alert.", icon: "/icons/icon-192.png" }); };
  const testAudio = () => {
    try {
      const context = new AudioContext(); const oscillator = context.createOscillator(); const gain = context.createGain();
      oscillator.frequency.value = 840; gain.gain.setValueAtTime(0.04, context.currentTime); gain.gain.exponentialRampToValueAtTime(0.0001, context.currentTime + 0.18);
      oscillator.connect(gain); gain.connect(context.destination); oscillator.start(); oscillator.stop(context.currentTime + 0.18); oscillator.onended = () => void context.close();
    } catch { toast.error("Audio is not available in this browser"); }
  };
  const install = async () => {
    if (installPrompt) { await installPrompt.prompt(); const choice = await installPrompt.userChoice; if (choice.outcome === "accepted") toast.success("SignalForge installed"); setInstallPrompt(null); }
    else setInstallOpen(true);
  };
  const exportWorkspace = () => { downloadJson("signalforge-workspace.json", { exportedAt: new Date().toISOString(), mode: "simulated", watchlist, rules, settings, alertCounts: { stocks: stockAlerts.length, options: optionFlow.length }, universe: symbols.map((item) => item.symbol) }); toast.success("Workspace configuration exported"); };
  return (
    <>
      <PageHeader title="Workspace settings" description="Control tape behavior, alert delivery, persistence, installation, and the market-data boundary." meta={isAuthenticated ? <span className="flex items-center gap-1 font-mono text-[10px] uppercase text-market-up"><Check className="size-3" />Cloud sync enabled</span> : <span className="font-mono text-[10px] uppercase text-muted-foreground">Browser-local mode</span>} actions={<Button size="sm" onClick={() => setRuleOpen(true)}><Plus />New rule</Button>} />
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <div className="space-y-4">
          <Panel title="Tape & workspace" subtitle="Applied immediately and persisted" contentClassName="p-4"><div className="space-y-4">
            <SettingRow label="Table density" description="Compact for maximum tape; comfortable for longer review."><Select value={settings.density} onValueChange={(value) => updateSettings({ density: value as "compact" | "comfortable" })}><SelectTrigger className="h-9 w-36 rounded-sm bg-surface-inset text-xs"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="compact">Compact</SelectItem><SelectItem value="comfortable">Comfortable</SelectItem></SelectContent></Select></SettingRow>
            <SettingRow label="Simulation tick interval" description="Lower intervals update the tape more frequently."><Select value={String(settings.streamSpeed)} onValueChange={(value) => updateSettings({ streamSpeed: Number(value) })}><SelectTrigger className="h-9 w-36 rounded-sm bg-surface-inset font-mono text-xs"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="700">700 ms · Fast</SelectItem><SelectItem value="1400">1.4 s · Normal</SelectItem><SelectItem value="2500">2.5 s · Slow</SelectItem><SelectItem value="5000">5 s · Review</SelectItem></SelectContent></Select></SettingRow>
            <SettingRow label="Preferred opening desk" description="Used once when the application opens in a new session."><Select value={settings.defaultTab} onValueChange={(value) => updateSettings({ defaultTab: value })}><SelectTrigger className="h-9 w-36 rounded-sm bg-surface-inset text-xs"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="overview">Overview</SelectItem><SelectItem value="stocks">Stock scanner</SelectItem><SelectItem value="options">Options flow</SelectItem><SelectItem value="charts">Charts</SelectItem><SelectItem value="replay">Strategy lab</SelectItem></SelectContent></Select></SettingRow>
            <SettingRow label="Extended-hours alerts" description="Include pre-market and after-hours scenarios in stock screens."><Switch checked={settings.showExtendedHours} onCheckedChange={(value) => updateSettings({ showExtendedHours: value })} /></SettingRow>
            <SettingRow label="Reduce interface motion" description="Minimize tape entrances and component transitions."><Switch checked={settings.reducedMotion} onCheckedChange={(value) => updateSettings({ reducedMotion: value })} /></SettingRow>
          </div></Panel>
          <Panel title="Alert delivery" subtitle="Browser-native and rule-specific controls" contentClassName="p-4"><div className="space-y-4">
            <SettingRow label="Audio cues" description="Allow matching rules to play a short alert tone."><div className="flex items-center gap-2"><Button size="icon-sm" variant="ghost" onClick={testAudio} aria-label="Test audio"><Volume2 /></Button><Switch checked={settings.sound} onCheckedChange={(value) => updateSettings({ sound: value })} /></div></SettingRow>
            <SettingRow label="Desktop notifications" description={`Browser permission: ${"Notification" in window ? Notification.permission : "unsupported"}.`}><div className="flex items-center gap-2"><Button size="icon-sm" variant="ghost" onClick={testNotification} disabled={!("Notification" in window) || Notification.permission !== "granted"} aria-label="Send test notification"><Bell /></Button><Switch checked={settings.desktopNotifications} onCheckedChange={(value) => void setDesktopNotifications(value)} /></div></SettingRow>
            <div className="border border-market-blue/25 bg-market-blue/[0.04] p-3 text-xs leading-5 text-muted-foreground"><Info className="mr-2 inline size-4 text-market-blue" />Each rule has independent sound and desktop switches. Global sound must also be on for audio. Browsers may throttle background notifications.</div>
          </div></Panel>
          <Panel title="Account & synchronization" subtitle={isAuthenticated ? "Cloud workspace connected" : "Local-first evaluation mode"} contentClassName="p-4">
            <div className="flex items-start gap-3"><div className="flex size-10 shrink-0 items-center justify-center rounded-sm bg-surface-raised font-mono text-xs">{user?.name?.slice(0, 2).toUpperCase() ?? "SF"}</div><div className="min-w-0 flex-1"><div className="font-condensed text-sm font-semibold">{user?.name ?? "Local workspace"}</div><div className="mt-0.5 truncate text-xs text-muted-foreground">{isAuthenticated ? user?.email ?? "Kimi account" : "Watchlists, rules, settings, notes, drawings, and progress stay in this browser."}</div></div>{isAuthenticated ? <Button variant="outline" size="sm" onClick={logout}><LogOut />Sign out</Button> : <Button size="sm" onClick={() => navigate("/login")}><ShieldCheck />Sign in</Button>}</div>
            <p className="mt-4 border-t pt-3 text-xs leading-5 text-muted-foreground">{isAuthenticated ? "Watchlist symbols, custom rules, settings, lesson progress, and saved backtests can sync to your account. Alert notes and drawings remain browser-local." : "Sign in with Kimi to sync supported workspace data and post to the community. Clearing browser storage removes local-only data."}</p>
          </Panel>
          <Panel title="Install SignalForge" subtitle="Desktop and mobile app shell" contentClassName="p-4"><div className="flex flex-wrap items-center justify-between gap-3"><div className="flex items-start gap-3"><Laptop className="mt-0.5 size-5 text-market-up" /><div><div className="text-sm">Install the workspace</div><p className="mt-1 text-xs text-muted-foreground">Standalone launch, app icons, and offline shell support.</p></div></div><Button variant="outline" size="sm" onClick={() => void install()}><Download />Install app</Button></div></Panel>
        </div>

        <div className="space-y-4">
          <Panel title="Custom alert rules" subtitle={`${rules.filter((rule) => rule.enabled).length} active · ${rules.length} total`} contentClassName="p-0" action={<Button size="sm" variant="ghost" onClick={() => setRuleOpen(true)}><Plus />Create</Button>}>
            <div className="divide-y divide-border/60">{rules.map((rule) => <div key={rule.id} className="px-4 py-3"><div className="flex items-start gap-3"><button onClick={() => toggleRule(rule.id)} className={cn("mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-sm border", rule.enabled ? "border-market-up/30 bg-market-up/10 text-market-up" : "text-muted-foreground")} aria-label={`${rule.enabled ? "Disable" : "Enable"} ${rule.name}`}><BellRing className="size-3.5" /></button><div className="min-w-0 flex-1"><div className="flex items-center gap-2"><span className="font-condensed text-sm font-medium">{rule.name}</span><span className="rounded-[2px] border px-1 font-mono text-[8px] uppercase text-muted-foreground">{rule.market}</span>{rule.cloudId && <span title="Cloud synced"><Database className="size-3 text-market-blue" /></span>}</div><div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 font-mono text-[9px] text-muted-foreground"><span>SCORE ≥ {rule.minScore}</span><span>{rule.market === "stocks" ? "RVOL" : "VOL/OI"} ≥ {rule.minRelativeVolume}×</span>{rule.market === "options" && <span>PREMIUM ≥ ${(rule.minPremium / 1000).toFixed(0)}K</span>}<span>{rule.symbols.length ? rule.symbols.join(", ") : "ALL SYMBOLS"}</span></div><div className="mt-1.5 flex gap-3 text-[10px] text-muted-foreground"><span className={rule.desktop ? "text-foreground" : ""}>Desktop {rule.desktop ? "on" : "off"}</span><span className={rule.sound ? "text-foreground" : ""}>Sound {rule.sound ? "on" : "off"}</span></div></div><Switch checked={rule.enabled} onCheckedChange={() => toggleRule(rule.id)} aria-label={`Toggle ${rule.name}`} /><Button variant="ghost" size="icon-sm" onClick={() => deleteRule(rule.id)} aria-label={`Delete ${rule.name}`}><Trash2 className="text-muted-foreground hover:text-destructive" /></Button></div></div>)}{!rules.length && <div className="p-6 text-center"><BellRing className="mx-auto mb-2 size-5 text-muted-foreground" /><p className="text-sm">No custom rules</p><Button size="sm" className="mt-3" onClick={() => setRuleOpen(true)}>Create first rule</Button></div>}</div>
          </Panel>
          <Panel title="Market-data connection" subtitle="Licensing and feed state are never obscured" contentClassName="p-4" action={<Button variant="ghost" size="sm" onClick={() => void feed.refetch()} disabled={feed.isFetching}><Radio />{feed.isFetching ? "Checking" : "Refresh"}</Button>}>
            <div className="flex items-start gap-3"><div className="flex size-10 shrink-0 items-center justify-center rounded-sm bg-market-amber/10"><WifiOff className="size-5 text-market-amber" /></div><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h3 className="font-condensed text-sm font-semibold">Deterministic simulation active</h3><SimulationBadge short /></div><p className="mt-2 text-xs leading-5 text-muted-foreground">{feed.data?.message ?? "Checking the server-side feed configuration…"}</p></div></div>
            <div className="mt-4 grid grid-cols-2 gap-px border bg-border"><DataStatus label="Exchange entitlement" value="Not connected" /><DataStatus label="Tape latency" value={`${settings.streamSpeed} ms · simulated`} /><DataStatus label="Alert engine" value="Rules active" tone /><DataStatus label="Persistence" value={isAuthenticated ? "Cloud + local" : "Browser local"} tone={isAuthenticated} /></div>
            <Button variant="outline" size="sm" className="mt-4 w-full" onClick={() => setDataOpen(true)}><Database />Provider integration requirements</Button>
          </Panel>
          <Panel title="Data & privacy" subtitle="Portable configuration and explicit reset" contentClassName="p-4"><div className="space-y-3"><SettingRow label="Export workspace" description="Download watchlist, rules, settings, and universe metadata as JSON."><Button variant="outline" size="sm" onClick={exportWorkspace}><Download />Export</Button></SettingRow><SettingRow label="Reset demo workspace" description="Restore local alerts, rules, watchlist, and settings. Cloud records are not deleted."><Button variant="outline" size="sm" className="text-destructive" onClick={() => setResetOpen(true)}><RotateCcw />Reset</Button></SettingRow></div></Panel>
          <Panel title="Risk disclosure" contentClassName="p-4"><div className="flex items-start gap-3 text-xs leading-5 text-muted-foreground"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-market-amber" /><p>SignalForge is an analytics and education interface, not a broker or investment adviser. Simulated performance and synthetic headlines do not represent actual market results or events. Options involve substantial risk and are not suitable for every investor.</p></div></Panel>
        </div>
      </div>
      <RuleBuilder open={ruleOpen} onOpenChange={setRuleOpen} />
      <AlertDialog open={resetOpen} onOpenChange={setResetOpen}><AlertDialogContent className="rounded-sm"><AlertDialogHeader><AlertDialogTitle>Reset this demo workspace?</AlertDialogTitle><AlertDialogDescription>This restores local watchlists, rules, settings, alerts, and stream state. Chart drawings, saved backtests, notes, and cloud records are not deleted.</AlertDialogDescription></AlertDialogHeader><AlertDialogFooter><AlertDialogCancel>Keep workspace</AlertDialogCancel><AlertDialogAction onClick={() => { resetWorkspace(); setResetOpen(false); }}>Reset workspace</AlertDialogAction></AlertDialogFooter></AlertDialogContent></AlertDialog>
      <Dialog open={dataOpen} onOpenChange={setDataOpen}><DialogContent className="max-w-xl rounded-sm"><DialogHeader><DialogTitle>Production feed requirements</DialogTitle><DialogDescription>What must be connected before any “live” claim is valid.</DialogDescription></DialogHeader><div className="space-y-4 text-sm leading-6 text-muted-foreground"><p>The delivered workspace runs on deterministic synthetic data. A production deployment requires entitled stock and OPRA options feeds, server-side credentials, a streaming ingestion worker, reference/OI baselines, and compliant redistribution rights.</p><ol className="space-y-2 border-y py-4"><li><strong className="text-foreground">1. Provider credential:</strong> configure MASSIVE_API_KEY server-side, never in browser code.</li><li><strong className="text-foreground">2. Streaming worker:</strong> normalize trades/quotes and maintain rolling symbol/contract state.</li><li><strong className="text-foreground">3. Entitlements:</strong> verify real-time equity and options permissions plus display/redistribution terms.</li><li><strong className="text-foreground">4. Activation:</strong> only switch the UI from simulated after sampled values and timestamps are validated end to end.</li></ol><p className="text-xs">The current status endpoint detects credential presence but deliberately does not claim a live connection. This preview cannot validate exchange entitlements or provider streaming.</p></div></DialogContent></Dialog>
      <Dialog open={installOpen} onOpenChange={setInstallOpen}><DialogContent className="rounded-sm"><DialogHeader><DialogTitle>Install from your browser</DialogTitle><DialogDescription>Your browser did not expose an automatic install prompt.</DialogDescription></DialogHeader><div className="space-y-3 text-sm leading-6 text-muted-foreground"><p><strong className="text-foreground">Chrome / Edge:</strong> open the browser menu and choose “Install SignalForge” or “Add to Home screen”.</p><p><strong className="text-foreground">Safari:</strong> open the Share menu, then choose “Add to Home Screen”.</p><p>The app shell caches static assets; market scenarios still require the application runtime.</p></div></DialogContent></Dialog>
    </>
  );
}
function SettingRow({ label, description, children }: { label: string; description: string; children: React.ReactNode }) { return <div className="flex items-center justify-between gap-4"><div className="min-w-0"><div className="text-sm">{label}</div><p className="mt-0.5 text-xs leading-5 text-muted-foreground">{description}</p></div><div className="shrink-0">{children}</div></div>; }
function DataStatus({ label, value, tone = false }: { label: string; value: string; tone?: boolean }) { return <div className="bg-surface-inset p-3"><div className="font-condensed text-[9px] uppercase tracking-wider text-muted-foreground">{label}</div><div className={cn("mt-1 font-mono text-[11px]", tone && "text-market-up")}>{value}</div></div>; }
