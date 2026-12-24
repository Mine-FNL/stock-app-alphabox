import { useEffect, useState } from "react";
import { Award, BookOpen, Check, CheckCircle2, Clock, Play, RotateCcw, Search, X } from "lucide-react";
import { toast } from "sonner";
import { glossary, lessons, type Lesson } from "@/lib/education";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Progress } from "@/components/ui/progress";
import { EmptyState, PageHeader } from "@/components/terminal/primitives";
import { cn } from "@/lib/utils";

const STORAGE_KEY = "sf-lesson-progress";

export default function Academy() {
  const [tab, setTab] = useState<"lessons" | "glossary">("lessons");
  const [query, setQuery] = useState("");
  const [level, setLevel] = useState("all");
  const [selected, setSelected] = useState<Lesson | null>(null);
  const [answer, setAnswer] = useState<number | null>(null);
  const [completed, setCompleted] = useState<string[]>(() => {
    try { return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]") as string[]; } catch { return []; }
  });
  useEffect(() => { try { localStorage.setItem(STORAGE_KEY, JSON.stringify(completed)); } catch { /* storage may be unavailable */ } }, [completed]);

  const filteredLessons = lessons.filter((lesson) => (!query || `${lesson.title} ${lesson.summary} ${lesson.category}`.toLowerCase().includes(query.toLowerCase())) && (level === "all" || lesson.level === level));
  const filteredGlossary = glossary.filter(([term, definition]) => !query || `${term} ${definition}`.toLowerCase().includes(query.toLowerCase()));
  const progress = lessons.length ? (completed.length / lessons.length) * 100 : 0;
  const openLesson = (lesson: Lesson) => { setSelected(lesson); setAnswer(null); };
  const toggleComplete = (lesson: Lesson) => {
    const done = !completed.includes(lesson.id);
    setCompleted((current) => done ? [...current, lesson.id] : current.filter((id) => id !== lesson.id));
    toast.success(done ? "Lesson marked complete" : "Lesson marked not complete");
  };

  return (
    <>
      <PageHeader
        title="Academy"
        description="Short lessons on reading anomalies, options, risk and backtests, plus a glossary of the terms used across the site."
        meta={<span className="font-mono text-[10px] text-muted-foreground">{completed.length}/{lessons.length} COMPLETE</span>}
        actions={<div className="w-48"><div className="mb-1 flex justify-between font-mono text-[9px] text-muted-foreground"><span>LEARNING PROGRESS</span><span>{progress.toFixed(0)}%</span></div><Progress value={progress} className="h-1.5 rounded-none" /></div>}
      />
      <div className="mb-4 flex flex-wrap items-center gap-2 border-b pb-3">
        <div className="segmented"><button data-active={tab === "lessons"} onClick={() => setTab("lessons")}>Lessons</button><button data-active={tab === "glossary"} onClick={() => setTab("glossary")}>Glossary</button></div>
        <div className="relative ml-auto w-full sm:w-64"><Search className="absolute left-3 top-2.5 size-3.5 text-muted-foreground" /><Input className="terminal-input pl-9" placeholder={tab === "glossary" ? "Search definitions" : "Search lessons"} value={query} onChange={(event) => setQuery(event.target.value)} /></div>
        {tab === "lessons" && <Select value={level} onValueChange={setLevel}><SelectTrigger className="h-9 w-36 rounded-sm bg-surface-inset text-xs"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">All levels</SelectItem><SelectItem value="Beginner">Beginner</SelectItem><SelectItem value="Intermediate">Intermediate</SelectItem><SelectItem value="Advanced">Advanced</SelectItem></SelectContent></Select>}
      </div>

      {tab === "lessons" && <>
        <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
          {filteredLessons.map((lesson, index) => {
            const done = completed.includes(lesson.id);
            return <article key={lesson.id} className={cn("terminal-panel flex min-h-[240px] flex-col p-4 transition-colors hover:bg-surface-raised", done && "border-market-up/25")}>
              <div className="mb-3 flex items-center justify-between"><span className="font-mono text-[9px] uppercase tracking-wider text-market-blue">{lesson.category} · {lesson.level}</span>{done ? <CheckCircle2 className="size-4 text-market-up" /> : <span className="font-mono text-[10px] text-muted-foreground">{String(index + 1).padStart(2, "0")}</span>}</div>
              <h2 className="font-condensed text-lg font-semibold leading-6">{lesson.title}</h2>
              <p className="mt-2 flex-1 text-sm leading-6 text-muted-foreground">{lesson.summary}</p>
              <div className="mt-4 flex items-center justify-between border-t pt-3"><span className="flex items-center gap-1.5 font-mono text-[10px] text-muted-foreground"><Clock className="size-3" />{lesson.duration} MIN · QUIZ</span><Button size="sm" variant={done ? "outline" : "secondary"} onClick={() => openLesson(lesson)}>{done ? "Review" : "Start"}<Play /></Button></div>
            </article>;
          })}
        </div>
        {!filteredLessons.length && <EmptyState title="No lessons match" onReset={() => { setQuery(""); setLevel("all"); }} />}
      </>}

      {tab === "glossary" && <div className="grid gap-px overflow-hidden border bg-border md:grid-cols-2">
        {filteredGlossary.map(([term, definition]) => <article key={term} className="bg-surface p-4"><h2 className="font-mono text-sm font-semibold text-market-up">{term}</h2><p className="mt-2 text-sm leading-6 text-muted-foreground">{definition}</p></article>)}
      </div>}

      <Dialog open={Boolean(selected)} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent className="max-h-[90dvh] max-w-2xl overflow-y-auto rounded-sm">
          {selected && <>
            <DialogHeader>
              <div className="mb-2 flex items-center gap-2 font-mono text-[9px] uppercase tracking-wider text-market-blue"><BookOpen className="size-3.5" />{selected.category} · {selected.level} · {selected.duration} min</div>
              <DialogTitle className="font-condensed text-2xl leading-8">{selected.title}</DialogTitle>
              <DialogDescription>{selected.summary}</DialogDescription>
            </DialogHeader>
            <div className="space-y-4">
              {selected.body.map((paragraph) => <p key={paragraph} className="text-[15px] leading-7 text-foreground/90">{paragraph}</p>)}
              <div className="border-y py-4"><h3 className="terminal-label">Checklist</h3><ul className="space-y-2">{selected.checklist.map((item) => <li key={item} className="flex items-start gap-2 text-sm text-muted-foreground"><Check className="mt-1 size-3.5 shrink-0 text-market-up" />{item}</li>)}</ul></div>
              <div>
                <h3 className="font-condensed text-base font-semibold">Knowledge check</h3>
                <p className="mt-2 text-sm leading-6">{selected.quiz.question}</p>
                <div className="mt-3 space-y-2">
                  {selected.quiz.options.map((option, index) => {
                    const chosen = answer === index;
                    const correct = answer !== null && index === selected.quiz.answer;
                    const wrong = chosen && index !== selected.quiz.answer;
                    return <button key={option} onClick={() => setAnswer(index)} className={cn("flex min-h-11 w-full items-center gap-3 border px-3 py-2 text-left text-sm transition-colors", answer === null && "hover:bg-accent", correct && "border-market-up/50 bg-market-up/10 text-market-up", wrong && "border-destructive/50 bg-destructive/10 text-destructive")}><span className="flex size-5 shrink-0 items-center justify-center rounded-full border font-mono text-[9px]">{String.fromCharCode(65 + index)}</span>{option}{correct && <Check className="ml-auto size-4" />}{wrong && <X className="ml-auto size-4" />}</button>;
                  })}
                </div>
                {answer !== null && <div className={cn("mt-3 border p-3 text-sm leading-6", answer === selected.quiz.answer ? "border-market-up/30 bg-market-up/[0.06]" : "border-market-amber/30 bg-market-amber/[0.06]")}><strong className="font-condensed">{answer === selected.quiz.answer ? "Correct. " : "Review the concept. "}</strong><span className="text-muted-foreground">{selected.quiz.explanation}</span></div>}
              </div>
              <div className="flex items-center justify-between gap-3 border-t pt-4">
                <span className="text-xs text-muted-foreground">Progress is saved in this browser</span>
                <Button onClick={() => toggleComplete(selected)} variant={completed.includes(selected.id) ? "outline" : "default"}>{completed.includes(selected.id) ? <><RotateCcw />Mark not complete</> : <><Award />Mark complete</>}</Button>
              </div>
            </div>
          </>}
        </DialogContent>
      </Dialog>
    </>
  );
}
