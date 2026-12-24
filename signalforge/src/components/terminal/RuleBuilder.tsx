import { useEffect, useState } from "react";
import { BellRing } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Slider } from "@/components/ui/slider";
import { useMarket } from "@/providers/MarketProvider";
import type { Market } from "@/types/market";

export function RuleBuilder({ open, onOpenChange, defaultMarket = "stocks" }: { open: boolean; onOpenChange: (open: boolean) => void; defaultMarket?: Market }) {
  const { addRule } = useMarket();
  const [name, setName] = useState("High conviction momentum");
  const [market, setMarket] = useState<Market>(defaultMarket);
  const [minScore, setMinScore] = useState(78);
  const [minRelativeVolume, setMinRelativeVolume] = useState("2.5");
  const [minPremium, setMinPremium] = useState("250000");
  const [symbols, setSymbols] = useState("");
  const [desktop, setDesktop] = useState(true);
  const [sound, setSound] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { if (open) { setMarket(defaultMarket); setError(""); } }, [open, defaultMarket]);
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (name.trim().length < 3) { setError("Give this rule a descriptive name (at least 3 characters)."); return; }
    const rvol = Number(minRelativeVolume);
    const premium = Number(minPremium);
    if (!Number.isFinite(rvol) || rvol < 0 || !Number.isFinite(premium) || premium < 0) { setError("Thresholds must be zero or positive numbers."); return; }
    addRule({
      name: name.trim(), market, enabled: true, minScore, minRelativeVolume: rvol, minPremium: premium,
      symbols: symbols.split(",").map((symbol) => symbol.trim().toUpperCase()).filter(Boolean), desktop, sound,
    });
    onOpenChange(false);
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90dvh] max-w-lg overflow-y-auto rounded-sm">
        <DialogHeader><DialogTitle className="flex items-center gap-2 font-condensed text-xl"><BellRing className="size-5 text-market-up" />Create alert rule</DialogTitle><DialogDescription>Rules evaluate the simulated tape immediately and can sync to your cloud workspace after sign-in.</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div><Label htmlFor="rule-name" className="terminal-label">Rule name</Label><Input id="rule-name" className="terminal-input" value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required /></div>
          <div className="grid grid-cols-2 gap-3">
            <div><Label className="terminal-label">Market</Label><Select value={market} onValueChange={(value) => setMarket(value as Market)}><SelectTrigger className="terminal-input"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="stocks">Stocks</SelectItem><SelectItem value="options">Options</SelectItem></SelectContent></Select></div>
            <div><Label htmlFor="rule-symbols" className="terminal-label">Symbols · optional</Label><Input id="rule-symbols" className="terminal-input" placeholder="NVDA, AMD, PLTR" value={symbols} onChange={(event) => setSymbols(event.target.value)} /></div>
          </div>
          <div className="border-y py-4">
            <div className="mb-3 flex items-center justify-between"><Label className="font-condensed text-xs uppercase tracking-wider">Minimum signal score</Label><span className="font-mono text-xs text-market-up">{minScore}/100</span></div>
            <Slider value={[minScore]} onValueChange={([value]) => setMinScore(value)} min={40} max={95} step={1} aria-label="Minimum signal score" />
            <div className="mt-2 flex justify-between font-mono text-[9px] text-muted-foreground"><span>BROAD · 40</span><span>SELECTIVE · 95</span></div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div><Label htmlFor="rule-rvol" className="terminal-label">{market === "stocks" ? "Min relative volume" : "Min volume / OI"}</Label><div className="relative"><Input id="rule-rvol" type="number" min="0" step="0.1" className="terminal-input pr-8" value={minRelativeVolume} onChange={(event) => setMinRelativeVolume(event.target.value)} /><span className="absolute right-3 top-2.5 font-mono text-xs text-muted-foreground">×</span></div></div>
            <div><Label htmlFor="rule-premium" className="terminal-label">Min option premium</Label><div className="relative"><span className="absolute left-3 top-2.5 font-mono text-xs text-muted-foreground">$</span><Input id="rule-premium" type="number" min="0" step="50000" className="terminal-input pl-7" value={minPremium} onChange={(event) => setMinPremium(event.target.value)} disabled={market === "stocks"} /></div></div>
          </div>
          <div className="space-y-3 rounded-sm border p-3">
            <div className="flex items-center justify-between gap-4"><div><Label htmlFor="rule-desktop" className="text-sm">Desktop notification</Label><p className="mt-0.5 text-xs text-muted-foreground">Uses browser permission; simulation only.</p></div><Switch id="rule-desktop" checked={desktop} onCheckedChange={setDesktop} /></div>
            <div className="flex items-center justify-between gap-4"><div><Label htmlFor="rule-sound" className="text-sm">Audio cue</Label><p className="mt-0.5 text-xs text-muted-foreground">Short tone when a matching alert arrives.</p></div><Switch id="rule-sound" checked={sound} onCheckedChange={setSound} /></div>
          </div>
          {error && <p role="alert" className="border border-destructive/40 bg-destructive/10 p-2 text-xs text-destructive">{error}</p>}
          <DialogFooter><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit">Activate rule</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
