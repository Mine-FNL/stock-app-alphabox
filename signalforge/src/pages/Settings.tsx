import { useState } from "react";
import { AlertTriangle, Database, Download, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { useData } from "@/providers/DataProvider";
import { downloadJson, dateLabel } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { PageHeader, Panel } from "@/components/terminal/primitives";
import type { WorkspaceSettings } from "@/types/market";

const PAGES: Array<[WorkspaceSettings["defaultPage"], string]> = [
  ["overview", "Overview"], ["screener", "Screener"], ["charts", "Charts"], ["options", "Options"],
  ["off-exchange", "Off-exchange"], ["strategy", "Strategy lab"], ["news", "News & ratings"], ["academy", "Academy"],
];

export default function Settings() {
  const { settings, updateSettings, watchlist, resetWorkspace, index } = useData();
  const [resetOpen, setResetOpen] = useState(false);
  const exportLocal = () => {
    const data: Record<string, unknown> = { exportedAt: new Date().toISOString() };
    for (const key of ["sf-watchlist", "sf-settings", "sf-lesson-progress", "sf-saved-runs"]) {
      try { const raw = localStorage.getItem(key); if (raw) data[key] = JSON.parse(raw); } catch { /* ignore unreadable local data */ }
    }
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i);
      if (key?.startsWith("sf-drawings-")) { try { const raw = localStorage.getItem(key); if (raw) data[key] = JSON.parse(raw); } catch { /* ignore */ } }
    }
    downloadJson("alphabox-terminal-local-data.json", data);
    toast.success("Local data exported");
  };

  return (
    <>
      <PageHeader
        title="Settings"
        description="Display choices and the data kept in this browser. Nothing on this page is sent to a server."
        meta={<span className="font-mono text-[10px] uppercase text-muted-foreground">Saved in this browser</span>}
      />
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <div className="space-y-4">
          <Panel title="Display" subtitle="Applied immediately and remembered in this browser" contentClassName="p-4">
            <div className="space-y-4">
              <SettingRow label="Table density" description="Compact fits more rows; comfortable adds space for longer reading.">
                <Select value={settings.density} onValueChange={(value) => updateSettings({ density: value as WorkspaceSettings["density"] })}><SelectTrigger className="h-9 w-36 rounded-sm bg-surface-inset text-xs"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="compact">Compact</SelectItem><SelectItem value="comfortable">Comfortable</SelectItem></SelectContent></Select>
              </SettingRow>
              <SettingRow label="Opening page" description="Used when the terminal opens in a new session.">
                <Select value={settings.defaultPage} onValueChange={(value) => updateSettings({ defaultPage: value as WorkspaceSettings["defaultPage"] })}><SelectTrigger className="h-9 w-40 rounded-sm bg-surface-inset text-xs"><SelectValue /></SelectTrigger><SelectContent>{PAGES.map(([value, label]) => <SelectItem key={value} value={value}>{label}</SelectItem>)}</SelectContent></Select>
              </SettingRow>
              <SettingRow label="Reduce motion" description="Turn off interface transitions.">
                <Switch checked={settings.reducedMotion} onCheckedChange={(value) => updateSettings({ reducedMotion: value })} />
              </SettingRow>
            </div>
          </Panel>

          <Panel title="Data in this browser" subtitle="Portable copy and reset" contentClassName="p-4">
            <div className="space-y-3">
              <SettingRow label="Export local data" description={`Watchlist (${watchlist.length} companies), display settings, lesson progress, saved runs and chart drawings.`}>
                <Button variant="outline" size="sm" onClick={exportLocal}><Download />Export</Button>
              </SettingRow>
              <SettingRow label="Reset local data" description="Clears the watchlist and display settings. Lesson progress, saved runs and drawings are kept.">
                <Button variant="outline" size="sm" className="text-destructive" onClick={() => setResetOpen(true)}><RotateCcw />Reset</Button>
              </SettingRow>
            </div>
          </Panel>
        </div>

        <div className="space-y-4">
          <Panel title="Where the figures come from" subtitle="Stored data built into this site" contentClassName="p-4">
            <div className="flex items-start gap-3">
              <div className="flex size-10 shrink-0 items-center justify-center rounded-sm bg-market-blue/10"><Database className="size-5 text-market-blue" /></div>
              <div className="min-w-0 flex-1">
                <h3 className="font-condensed text-sm font-semibold">The same stored data as the rest of the site</h3>
                <p className="mt-2 text-xs leading-5 text-muted-foreground">Prices, company measures, rankings, options quotes, FINRA off-exchange figures, news headlines, analyst estimates and filings are read from the files the site already builds. Nothing is generated in the browser and no live feed is connected.</p>
              </div>
            </div>
            <div className="mt-4 grid grid-cols-2 gap-px border bg-border">
              <DataStatus label="Prices as of" value={index?.prices ? dateLabel(index.prices) : "–"} />
              <DataStatus label="Filings as of" value={index?.filings ? dateLabel(index.filings) : "–"} />
              <DataStatus label="News snapshot" value={index?.news ? dateLabel(index.news.slice(0, 10)) : "Not on file"} />
              <DataStatus label="Estimates snapshot" value={index?.estimates ? dateLabel(index.estimates.slice(0, 10)) : "Not on file"} />
            </div>
          </Panel>

          <Panel title="What this is" contentClassName="p-4">
            <div className="flex items-start gap-3 text-xs leading-5 text-muted-foreground">
              <AlertTriangle className="mt-0.5 size-4 shrink-0 text-market-amber" />
              <p>AlphaBox Terminal is a research view over the site's stored company data. It is not a broker, does not place trades and does not give investment advice. Figures can be missing or out of date; a missing figure shows as a dash, never as zero.</p>
            </div>
          </Panel>
        </div>
      </div>

      <AlertDialog open={resetOpen} onOpenChange={setResetOpen}>
        <AlertDialogContent className="rounded-sm">
          <AlertDialogHeader>
            <AlertDialogTitle>Reset local data?</AlertDialogTitle>
            <AlertDialogDescription>This clears your watchlist and display settings from this browser. Lesson progress, saved runs and chart drawings are kept.</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep my data</AlertDialogCancel>
            <AlertDialogAction onClick={() => { resetWorkspace(); setResetOpen(false); toast.success("Local watchlist and settings reset"); }}>Reset</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

function SettingRow({ label, description, children }: { label: string; description: string; children: React.ReactNode }) {
  return <div className="flex items-center justify-between gap-4"><div className="min-w-0"><div className="text-sm">{label}</div><p className="mt-0.5 text-xs leading-5 text-muted-foreground">{description}</p></div><div className="shrink-0">{children}</div></div>;
}

function DataStatus({ label, value }: { label: string; value: string }) {
  return <div className="bg-surface-inset p-3"><div className="font-condensed text-[9px] uppercase tracking-wider text-muted-foreground">{label}</div><div className="mt-1 font-mono text-[11px]">{value}</div></div>;
}
