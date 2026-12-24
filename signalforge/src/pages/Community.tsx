import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { ArrowUpRight, Bookmark, Copy, MessageSquare, Radio, Reply, Send, ShieldCheck, Users } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/hooks/useAuth";
import { useMarket } from "@/providers/MarketProvider";
import { trpc } from "@/providers/trpc";
import { dateTime } from "@/lib/format";
import { SESSION_START } from "@/lib/market-data";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DirectionBadge, PageHeader, Panel, ScoreBadge } from "@/components/terminal/primitives";
import { cn } from "@/lib/utils";

const channels = [
  { id: "floor", name: "The floor", description: "Cross-market observations and process" },
  { id: "options", name: "Options desk", description: "Flow interpretation, Greeks, and risk" },
  { id: "stocks", name: "Momentum desk", description: "Price action, relative volume, and levels" },
  { id: "review", name: "Post-market review", description: "What worked, what failed, and why" },
];
const starterMessages = [
  { id: -1, channel: "floor", symbol: "SPY", body: "Welcome to the SignalForge research floor. Share the evidence and invalidation—not just a directional call. All seeded desk notes are educational examples.", author: "SignalForge Guide", avatar: null, createdAt: new Date(SESSION_START + 3600000) },
  { id: -2, channel: "options", symbol: "NVDA", body: "Reading exercise: when call premium trades at the ask but next-day OI falls, discuss three explanations before calling it new institutional positioning.", author: "Options Curriculum", avatar: null, createdAt: new Date(SESSION_START + 5400000) },
  { id: -3, channel: "stocks", symbol: "PLTR", body: "Review checklist: opening-range break, RVOL above baseline, spread quality, VWAP acceptance, and a defined failure level. Which one is missing from your plan?", author: "Momentum Curriculum", avatar: null, createdAt: new Date(SESSION_START + 7200000) },
  { id: -4, channel: "review", symbol: "MARA", body: "Post-market prompt: separate signal quality from execution quality. A strong anomaly can still become a poor trade through late entry or oversized risk.", author: "SignalForge Guide", avatar: null, createdAt: new Date(SESSION_START + 9000000) },
];

export default function Community() {
  const { isAuthenticated, user } = useAuth();
  const { selectedSymbol, setSelectedSymbol, stockAlerts, optionFlow } = useMarket();
  const [channel, setChannel] = useState("floor");
  const [body, setBody] = useState("");
  const [includeSymbol, setIncludeSymbol] = useState(true);
  const [guidelinesOpen, setGuidelinesOpen] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [saved, setSaved] = useState<number[]>([]);
  const navigate = useNavigate();
  const utils = trpc.useUtils();
  const query = trpc.community.list.useQuery({ channel }, { refetchInterval: 15_000 });
  const post = trpc.community.post.useMutation({ onSuccess: async () => { setBody(""); await utils.community.list.invalidate(); toast.success("Posted to the research floor"); }, onError: () => toast.error("Could not post the message", { description: "Check your connection and sign-in state, then retry." }) });
  const messages = useMemo(() => {
    const live = (query.data ?? []).map((message) => ({ ...message, avatar: message.avatar ?? null, author: message.author ?? "Trader" }));
    return [...starterMessages.filter((message) => message.channel === channel), ...live].sort((a, b) => a.createdAt.getTime() - b.createdAt.getTime());
  }, [query.data, channel]);
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!isAuthenticated) { toast.info("Sign in to join the discussion"); navigate("/login"); return; }
    if (!body.trim()) return;
    post.mutate({ channel, body: body.trim(), symbol: includeSymbol ? selectedSymbol : undefined });
  };
  const copyMessage = async (text: string) => { try { await navigator.clipboard.writeText(text); toast.success("Message copied"); } catch { toast.error("Clipboard permission was not granted"); } };
  return (
    <>
      <PageHeader title="Research community" description="A persistent, channelled discussion layer built around evidence, risk, and review—not anonymous buy and sell calls." meta={<span className="flex items-center gap-1.5 font-mono text-[10px] text-market-up"><Radio className="size-3.5" />15s refresh</span>} actions={<Button variant="outline" size="sm" onClick={() => setGuidelinesOpen(true)}><ShieldCheck />Community standards</Button>} />
      <div className="grid gap-4 lg:grid-cols-[220px_1fr] xl:grid-cols-[220px_1fr_280px]">
        <aside className="space-y-4"><Panel title="Channels" contentClassName="p-2"><nav className="space-y-1">{channels.map((item) => <button key={item.id} onClick={() => setChannel(item.id)} className={cn("w-full rounded-sm px-3 py-2 text-left transition-colors hover:bg-accent/60", channel === item.id && "bg-accent")}><div className="flex items-center gap-2 font-condensed text-xs font-medium"><MessageSquare className={cn("size-3.5", channel === item.id && "text-market-up")} />{item.name}</div><div className="mt-1 text-[10px] leading-4 text-muted-foreground">{item.description}</div></button>)}</nav></Panel><Panel title="Session contract" contentClassName="p-3"><p className="text-xs leading-5 text-muted-foreground">No personalized financial advice, performance fabrication, or unexplained ticker promotion. Add context and respect risk.</p></Panel></aside>
        <section className="terminal-panel flex min-h-[650px] min-w-0 flex-col overflow-hidden">
          <header className="terminal-header"><div><h2 className="terminal-title">{channels.find((item) => item.id === channel)?.name}</h2><p className="mt-0.5 text-[10px] text-muted-foreground">{channels.find((item) => item.id === channel)?.description}</p></div><span className="font-mono text-[10px] text-muted-foreground">{messages.length} MESSAGES</span></header>
          <div className="flex-1 overflow-y-auto" aria-live="polite">
            {query.isLoading && <div className="space-y-3 p-4">{[1, 2, 3].map((item) => <div key={item} className="h-20 animate-pulse bg-surface" />)}</div>}
            {query.isError && <div className="m-4 border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive">Community messages could not be loaded. <button className="underline" onClick={() => void query.refetch()}>Retry</button></div>}
            {messages.map((message, index) => <article key={message.id} className={cn("border-b px-4 py-4", index === 0 && "bg-market-blue/[0.025]")}>
              <div className="flex items-start gap-3"><Avatar className="size-8 rounded-sm"><AvatarImage src={message.avatar ?? undefined} /><AvatarFallback className="rounded-sm bg-surface-raised font-mono text-[10px]">{message.author.slice(0, 2).toUpperCase()}</AvatarFallback></Avatar><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><span className="font-condensed text-xs font-semibold">{message.author}</span>{message.id < 0 && <span className="rounded-[2px] border px-1 font-mono text-[8px] uppercase text-market-blue">Education desk</span>}<span className="font-mono text-[9px] text-muted-foreground">{dateTime(message.createdAt.getTime())} ET</span></div><p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-foreground/90">{message.body}</p>{message.symbol && <button onClick={() => { setSelectedSymbol(message.symbol!); navigate("/charts"); }} className="mt-2 inline-flex min-h-7 items-center gap-1 rounded-[2px] border border-market-blue/30 bg-market-blue/10 px-2 font-mono text-[10px] text-market-blue hover:bg-market-blue/20">${message.symbol}<ArrowUpRight className="size-3" /></button>}<div className="mt-2 flex items-center gap-1"><button onClick={() => { setBody(`@${message.author.replaceAll(" ", "_")} `); document.getElementById("community-composer")?.focus(); }} className="flex min-h-7 items-center gap-1 px-2 text-[10px] text-muted-foreground hover:text-foreground"><Reply className="size-3" />Reply</button><button onClick={() => { setSaved((current) => current.includes(message.id) ? current.filter((id) => id !== message.id) : [...current, message.id]); toast.success(saved.includes(message.id) ? "Bookmark removed" : "Message bookmarked locally"); }} className={cn("flex min-h-7 items-center gap-1 px-2 text-[10px] text-muted-foreground hover:text-foreground", saved.includes(message.id) && "text-market-amber")}><Bookmark className={cn("size-3", saved.includes(message.id) && "fill-current")} />{saved.includes(message.id) ? "Saved" : "Save"}</button><button onClick={() => copyMessage(message.body)} className="flex min-h-7 items-center gap-1 px-2 text-[10px] text-muted-foreground hover:text-foreground"><Copy className="size-3" />Copy</button></div></div></div>
            </article>)}
          </div>
          <form onSubmit={submit} className="border-t bg-surface p-3"><div className="mb-2 flex items-center justify-between gap-2"><span className="text-[10px] text-muted-foreground">{isAuthenticated ? `Posting as ${user?.name ?? "Trader"}` : "Read freely · sign in to post"}</span><button type="button" onClick={() => setIncludeSymbol((value) => !value)} className={cn("min-h-7 rounded-[2px] border px-2 font-mono text-[10px]", includeSymbol ? "border-market-blue/40 text-market-blue" : "text-muted-foreground")} aria-pressed={includeSymbol}>{includeSymbol ? `$${selectedSymbol} attached` : "No symbol"}</button></div><Textarea id="community-composer" value={body} onChange={(event) => setBody(event.target.value)} className="min-h-20 resize-none rounded-sm bg-surface-inset text-sm" maxLength={1000} placeholder="Share an observation, evidence, and what would invalidate it…" /><div className="mt-2 flex items-center justify-between gap-2"><Button type="button" variant="ghost" size="sm" onClick={() => setShareOpen(true)}><ArrowUpRight />Share alert</Button><div className="flex items-center gap-2"><span className="font-mono text-[9px] text-muted-foreground">{body.length}/1000</span><Button type="submit" size="sm" disabled={post.isPending || isAuthenticated && !body.trim()}>{post.isPending ? "Posting" : isAuthenticated ? "Post message" : "Sign in to post"}<Send /></Button></div></div></form>
        </section>
        <aside className="space-y-4 lg:col-span-2 xl:col-span-1"><Panel title="Better research posts" contentClassName="p-3"><ol className="space-y-3 text-xs leading-5 text-muted-foreground"><li><span className="font-mono text-market-up">01</span> Name the anomaly and timeframe.</li><li><span className="font-mono text-market-up">02</span> Include confirming and conflicting evidence.</li><li><span className="font-mono text-market-up">03</span> State the level or condition that invalidates it.</li><li><span className="font-mono text-market-up">04</span> Review the outcome without hindsight.</li></ol></Panel><Panel title="Persistence" contentClassName="p-3"><div className="flex items-start gap-2 text-xs leading-5 text-muted-foreground"><Users className="mt-0.5 size-4 shrink-0" />Signed-in posts are stored in the community database and refresh every 15 seconds. Bookmarks remain local to this browser.</div></Panel></aside>
      </div>
      <Dialog open={guidelinesOpen} onOpenChange={setGuidelinesOpen}><DialogContent className="rounded-sm"><DialogHeader><DialogTitle>Research before rhetoric</DialogTitle><DialogDescription>Community standards for a useful, safer trading discussion.</DialogDescription></DialogHeader><div className="space-y-3 text-sm leading-6 text-muted-foreground"><p>Share observations, not directives. Never invent fills, returns, credentials, or breaking news.</p><p>Mark uncertainty and conflicts of interest. Do not coordinate price manipulation, spam symbols, or solicit account access.</p><p>Debate the evidence, not the person. Educational desk messages are seeded examples; signed-in user posts persist publicly in the selected channel.</p></div></DialogContent></Dialog>
      <Dialog open={shareOpen} onOpenChange={setShareOpen}><DialogContent className="max-w-lg rounded-sm"><DialogHeader><DialogTitle>Share an alert for discussion</DialogTitle><DialogDescription>Insert the evidence and invalidation into your draft. Nothing posts until you submit.</DialogDescription></DialogHeader><div className="max-h-80 overflow-y-auto">{[...stockAlerts, ...optionFlow].sort((a, b) => b.score - a.score).slice(0, 10).map((alert) => <button key={alert.id} onClick={() => { setBody(`${alert.symbol} ${alert.alertType} · score ${alert.score}\n\nEvidence: ${alert.reason}\n\nInvalidation: ${alert.invalidation}\n\nMy read: `); setShareOpen(false); document.getElementById("community-composer")?.focus(); }} className="flex w-full items-center gap-3 border-b py-3 text-left hover:bg-accent/40"><span className="font-mono text-xs font-semibold">{alert.symbol}</span><span className="font-condensed text-xs">{alert.alertType}</span><DirectionBadge direction={alert.direction} /><span className="ml-auto"><ScoreBadge score={alert.score} /></span></button>)}</div></DialogContent></Dialog>
    </>
  );
}
