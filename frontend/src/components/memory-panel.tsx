"use client";

import { useEffect, useState } from "react";
import { ArrowRight, ShieldCheck, ShieldX } from "lucide-react";
import { ApiProblem } from "@/components/api-problem";
import { Chip } from "@/components/chip";
import { Badge } from "@/components/ui/badge";
import { ApiError, getMemory, type MemoryEpisode, type MemoryFact, type MemorySnapshot, type Size } from "@/lib/api";
import { cn } from "@/lib/utils";

const DEMO_DAY = "2026-12-14";
/** HH:MM on the demo day; other days keep their month-day so an earlier fact is not read as today. */
const clock = (iso: string | null) =>
  iso === null ? "open" : iso.startsWith(DEMO_DAY) ? iso.slice(11, 16) : `${iso.slice(5, 10)} ${iso.slice(11, 16)}`;

const TRUST: Record<string, string> = {
  official: "bg-success-tint text-success",
  confirmation: "bg-success-tint text-success",
};

function Column({ title, hint, children }: { title: string; hint: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="min-w-0 rounded-[18px] bg-white p-4 shadow-sm">
      <h3 className="text-[16px]">{title}</h3>
      <p className="text-[12px] text-muted-foreground">{hint}</p>
      <div className="mt-3 space-y-2">{children}</div>
    </section>
  );
}

function FactRow({ fact }: { fact: MemoryFact }) {
  const tone = TRUST[fact.trust] ?? "bg-[#fff4e5] text-[#7a4300]";
  return (
    <div className="rounded-[12px] border border-[#e8e8ed] p-3 text-[12px]">
      <div className="flex flex-wrap items-center gap-1.5">
        <Chip mono>{fact.id}</Chip>
        <Badge className={cn("h-5 px-2 text-[11px]", tone)}>{fact.trust}</Badge>
      </div>
      <p className="mt-1.5 text-[13px] font-medium">{fact.label}</p>
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 text-muted-foreground tabular-nums">
        <dt>true</dt>
        <dd>
          {clock(fact.valid_from)} <ArrowRight className="inline size-3" /> {clock(fact.valid_to)}
        </dd>
        <dt>known</dt>
        <dd>{clock(fact.known_at)}</dd>
      </dl>
      {fact.supersedes && (
        <p className="mt-1.5 flex items-center gap-1 text-[#424245]">
          supersedes <ArrowRight className="size-3" /> <Chip mono>{fact.supersedes}</Chip>
        </p>
      )}
    </div>
  );
}

const STATUS: Record<MemoryEpisode["status"], string> = {
  current: "bg-teal-tint text-primary",
  stale: "bg-[#fff4e5] text-[#7a4300]",
  corrected: "bg-muted text-[#424245]",
};

function claimText(episode: MemoryEpisode): string {
  const { kind, gate } = episode.claim;
  if (kind === "gate") return `Told Gate ${gate}`;
  if (kind === "no_gate") return "Told: not confirmed";
  return kind === "note" ? "Showed your note" : "Said you have no note";
}

function EpisodeRow({ episode }: { episode: MemoryEpisode }) {
  return (
    <div className="rounded-[12px] border border-[#e8e8ed] p-3 text-[12px]">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge className={cn("h-5 px-2 text-[11px]", STATUS[episode.status])}>{episode.status}</Badge>
        <span className="text-muted-foreground tabular-nums">asked {clock(episode.asked_at)}</span>
        {episode.as_of !== episode.asked_at && (
          <span className="text-muted-foreground tabular-nums">about {clock(episode.as_of)}</span>
        )}
      </div>
      <p className="mt-1.5 text-[13px] font-medium">{claimText(episode)}</p>
      <div className="mt-1 flex flex-wrap items-center gap-1.5">
        {episode.depends_on.map((id) => (
          <Chip key={id} mono>
            {id}
          </Chip>
        ))}
        {episode.superseded_by && (
          <span className="flex items-center gap-1 text-muted-foreground">
            changed by <Chip mono>{episode.superseded_by}</Chip>
          </span>
        )}
      </div>
    </div>
  );
}

function LedgerColumn({ memory }: { memory: MemorySnapshot }) {
  const { ledger, tombstones } = memory;
  return (
    <Column title="Ledger" hint="Tamper-evident log of every memory write.">
      <div className="rounded-[12px] border border-[#e8e8ed] p-3 text-[12px]">
        <div className="flex items-center gap-2">
          {ledger.ok ? (
            <Badge className="h-6 gap-1 bg-success-tint px-2.5 text-[12px] text-success">
              <ShieldCheck /> verified
            </Badge>
          ) : (
            <Badge className="h-6 gap-1 bg-[#fdecea] px-2.5 text-[12px] text-destructive">
              <ShieldX /> chain broken
            </Badge>
          )}
          <span className="tabular-nums text-muted-foreground">{ledger.length.toLocaleString("en-US")} entries</span>
        </div>
        <p className="mt-2 text-muted-foreground">head</p>
        <p className="font-mono text-[11px] break-all" title={ledger.head}>
          {ledger.head.slice(0, 16)}…
        </p>
      </div>
      <h4 className="pt-1 text-[13px] font-semibold">Forgotten notes</h4>
      {tombstones.length === 0 ? (
        <p className="text-[12px] text-muted-foreground">Nothing forgotten.</p>
      ) : (
        tombstones.map((tombstone) => (
          <div key={tombstone.id} className="rounded-[12px] border border-[#e8e8ed] p-3 text-[12px]">
            <Chip mono>{tombstone.id}</Chip>
            <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-2 text-muted-foreground">
              <dt>forgotten</dt>
              <dd className="tabular-nums">{clock(tombstone.forgotten_at)}</dd>
              <dt>receipt</dt>
              <dd className="font-mono text-[11px]">{tombstone.receipt}</dd>
              <dt>ledger seq</dt>
              <dd className="tabular-nums">{tombstone.ledger_seq}</dd>
            </dl>
            <p className="mt-1 text-muted-foreground">The text is gone; only this receipt remains.</p>
          </div>
        ))
      )}
    </Column>
  );
}

interface Loaded {
  key: string;
  memory: MemorySnapshot | null;
  error: ApiError | null;
}

/** The rider's memory in this session. Keeps showing the last snapshot while the next one loads. */
export function MemoryPanel(props: {
  sessionId: string;
  size: Size;
  login: string | null;
  at: string;
  version: number;
}) {
  const { sessionId, size, login, at, version } = props;
  const key = `${sessionId}|${size}|${login}|${at}|${version}`;
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  useEffect(() => {
    if (login === null) return;
    let current = true;
    getMemory(sessionId, size, login, at).then(
      (memory) => current && setLoaded({ key, memory, error: null }),
      (error: unknown) =>
        current &&
        setLoaded({ key, memory: null, error: error instanceof ApiError ? error : new ApiError(String(error), 0) }),
    );
    return () => {
      current = false;
    };
  }, [key, sessionId, size, login, at]);

  const memory = loaded?.memory ?? null;
  const updating = loaded !== null && loaded.key !== key;
  return (
    <section id="memory" aria-label="Memory" className="scroll-mt-20 bg-background py-12">
      <div className="mx-auto max-w-[1280px] px-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-[34px] tracking-[-0.025em]">
            What Chief <span className="text-primary">remembers</span>
          </h2>
          <p className="text-[13px] text-muted-foreground" aria-live="polite">
            As of {at}
            {updating ? " · updating…" : ""}
          </p>
        </div>
        {loaded?.error && (
          <div className="mt-4">
            <ApiProblem error={loaded.error} />
          </div>
        )}
        {memory === null ? (
          !loaded?.error && <p className="mt-4 text-[14px] text-muted-foreground">Loading memory…</p>
        ) : (
          <div className="mt-6 grid gap-4 lg:grid-cols-3">
            <Column title="Semantic" hint="Facts with two clocks: when true, and when Chief knew.">
              {memory.facts.length === 0 && <p className="text-[12px] text-muted-foreground">No facts yet.</p>}
              {memory.facts.map((fact) => (
                <FactRow key={fact.id} fact={fact} />
              ))}
            </Column>
            <Column title="Episodic" hint="What Chief told you, and whether it still holds.">
              {memory.episodes.length === 0 && (
                <p className="text-[12px] text-muted-foreground">Ask a question and it appears here.</p>
              )}
              {memory.episodes.map((episode) => (
                <EpisodeRow key={episode.id} episode={episode} />
              ))}
            </Column>
            <LedgerColumn memory={memory} />
          </div>
        )}
      </div>
    </section>
  );
}
