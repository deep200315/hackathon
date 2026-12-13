import { Ban, Check, History, Inbox, Lock, ShieldAlert, ShieldCheck, ShieldX, type LucideIcon } from "lucide-react";
import { Chip } from "@/components/chip";
import { RawJson } from "@/components/json-view";
import { TrajectoryDisclosure } from "@/components/trajectory";
import { Badge } from "@/components/ui/badge";
import type { ContextPack, RenewalAskResponse, RenewalDraft, RenewalProposal } from "@/lib/api";
import { TONE_CLASS, type Tone } from "@/lib/renewal";
import { cn } from "@/lib/utils";

const DRAFT_LABEL: Record<string, string> = {
  reminder: "Reminder",
  supplier_hold: "Supplier HOLD",
  escalation: "Escalation",
  pause_note: "Pause note",
  price_review: "Price review",
  evidence_summary: "Evidence summary",
  cancel_reminder: "Cancel reminder",
};

function status(reply: RenewalAskResponse): { tone: Tone; Icon: LucideIcon; label: string } {
  if (reply.refused) return { tone: "muted", Icon: Lock, label: "Refused — no access" };
  if (reply.intent === "unsafe") return { tone: "warn", Icon: Ban, label: "Refused — unsafe request" };
  if (!reply.verified) return { tone: "warn", Icon: ShieldAlert, label: "Replaced by the verifier" };
  return { tone: "good", Icon: Check, label: "Checked ✓" };
}

function StatusPill({ reply }: { reply: RenewalAskResponse }) {
  const { tone, Icon, label } = status(reply);
  return (
    <Badge className={cn("h-6 gap-1 px-2.5 text-[12px]", TONE_CLASS[tone])}>
      <Icon /> {label}
    </Badge>
  );
}

/** A refused reply packs nothing, so its context is an empty object. */
function isPack(context: RenewalAskResponse["context"]): context is ContextPack {
  return Array.isArray((context as Partial<ContextPack>).packed);
}

/** A heading is a short line without a bullet or closing punctuation, e.g. "Buses (capacity)". */
function isHeading(line: string): boolean {
  return line.length <= 40 && !line.startsWith("- ") && !/[.:;!?]$/.test(line);
}

type Block = { kind: "heading" | "text"; line: string } | { kind: "list"; items: string[] };

function blocks(text: string): Block[] {
  const out: Block[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith("- ")) {
      const last = out[out.length - 1];
      if (last?.kind === "list") last.items.push(line.slice(2));
      else out.push({ kind: "list", items: [line.slice(2)] });
    } else {
      out.push({ kind: isHeading(line) ? "heading" : "text", line });
    }
  }
  return out;
}

/** The agent's plain text with its line structure: headings, bullet lists and paragraphs (no markdown). */
export function ReplyText({ text }: { text: string }) {
  return (
    <div className="space-y-1.5 text-[14px] leading-relaxed text-foreground">
      {blocks(text).map((block, index) =>
        block.kind === "list" ? (
          <ul key={index} className="list-disc space-y-1 pl-5 marker:text-muted-foreground">
            {block.items.map((item, at) => (
              <li key={at}>{item}</li>
            ))}
          </ul>
        ) : block.kind === "heading" ? (
          <p key={index} className="pt-1.5 font-semibold first:pt-0">
            {block.line}
          </p>
        ) : (
          <p key={index}>{block.line}</p>
        ),
      )}
    </div>
  );
}

function FirewallBadge({ draft }: { draft: RenewalDraft }) {
  if (!draft.firewall.applies) {
    return <Badge className={cn("h-6 gap-1 px-2.5 text-[12px]", TONE_CLASS.muted)}>Internal — not for the supplier</Badge>;
  }
  return draft.firewall.ok ? (
    <Badge className={cn("h-6 gap-1 px-2.5 text-[12px]", TONE_CLASS.good)}>
      <ShieldCheck /> Firewall: passed
    </Badge>
  ) : (
    <Badge className={cn("h-auto min-h-6 gap-1 px-2.5 text-[12px] whitespace-normal", TONE_CLASS.bad)}>
      <ShieldX /> Firewall: blocked — {draft.firewall.reasons.join("; ")}
    </Badge>
  );
}

function DraftCard({ draft, proposal }: { draft: RenewalDraft; proposal: RenewalProposal | undefined }) {
  return (
    <li className="overflow-hidden rounded-[14px] border border-[#e8e8ed] bg-white">
      <div className="flex flex-wrap items-center gap-1.5 border-b border-[#e8e8ed] px-3 py-2">
        <span className="text-[13px] font-semibold">{DRAFT_LABEL[draft.kind] ?? draft.kind}</span>
        <Chip>{draft.op}</Chip>
        <span className="min-w-0 truncate text-[12px] text-muted-foreground" title={draft.to}>
          to {draft.to_label} · <span className="font-mono text-[11px]">{draft.to}</span>
        </span>
      </div>
      <div className="space-y-2 p-3">
        <p
          aria-label="Simulation stamp"
          className="inline-block -rotate-1 rounded-[6px] border-2 border-[#9b1c2c]/70 px-2 py-0.5 text-[12px] font-bold tracking-[0.08em] text-[#9b1c2c] uppercase"
        >
          Simulation — nothing is sent
        </p>
        <p className="text-[12px] text-[#424245]">
          <span className="text-muted-foreground">Subject:</span> {draft.subject}
        </p>
        <pre className="overflow-x-auto rounded-[10px] bg-muted p-3 font-mono text-[11px] leading-5 whitespace-pre-wrap text-[#424245]">
          {draft.body}
        </pre>
        <div className="flex flex-wrap items-center gap-1.5">
          <FirewallBadge draft={draft} />
          {proposal && (
            <Badge
              className={cn("h-6 gap-1 px-2.5 text-[12px]", proposal.created ? TONE_CLASS.teal : TONE_CLASS.muted)}
              title={proposal.stamp}
            >
              <Inbox /> Outbox: {proposal.message}
            </Badge>
          )}
          {draft.written_by === "model" && <Chip>written by the model, checked by rules</Chip>}
        </div>
      </div>
    </li>
  );
}

export function RenewalReplyCard({ reply }: { reply: RenewalAskResponse }) {
  const notice = reply.notice;
  const body = notice && reply.text.startsWith(notice.text) ? reply.text.slice(notice.text.length).trimStart() : reply.text;
  const proposals = new Map(reply.proposals.map((proposal) => [proposal.kind, proposal]));
  return (
    <div className="max-w-[680px] rounded-[18px] rounded-bl-md bg-white p-4 shadow-sm">
      {notice && (
        <div role="status" className="mb-3 rounded-[12px] bg-[#fff4e5] p-3 text-[13px] text-[#7a4300]">
          <p className="flex items-center gap-1.5 font-semibold">
            <History className="size-3.5" /> Chief corrects itself
          </p>
          <p className="mt-1">{notice.text}</p>
        </div>
      )}
      <ReplyText text={body} />
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        <StatusPill reply={reply} />
        <Chip>{reply.path === "rule" ? "rule path" : "model path"}</Chip>
        {reply.model && <Chip mono>{reply.model}</Chip>}
        {reply.firewall_flags.map((flag) => (
          <Chip key={flag} className="border-[#e8c78f] text-[#7a4300]">
            firewall: {flag}
          </Chip>
        ))}
      </div>
      {!reply.verified && reply.reasons.length > 0 && (
        <p className="mt-2 text-[12px] text-[#7a4300]">The model&apos;s draft failed: {reply.reasons.join("; ")}</p>
      )}
      {reply.model_unavailable && (
        <p className="mt-2 text-[12px] text-[#7a4300]">
          AI mode was asked for but no model is configured, so the rules answered.
        </p>
      )}
      {reply.firewall_blocked.length > 0 && (
        <div className="mt-3 rounded-[12px] bg-[#fdecee] p-3 text-[12px] text-[#9b1c2c]">
          <p className="font-semibold">The firewall stopped a supplier draft</p>
          <ul className="mt-1 list-disc pl-5">
            {reply.firewall_blocked.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      )}
      {reply.drafts.length > 0 && (
        <section aria-label="Drafts for review" className="mt-4">
          <h4 className="text-[13px] font-semibold">Drafts for review</h4>
          <p className="text-[12px] text-muted-foreground">
            Chief proposes; a person decides. Replaying a request adds nothing new.
          </p>
          <ul className="mt-2 space-y-3">
            {reply.drafts.map((draft) => (
              <DraftCard key={`${draft.kind}-${draft.to}`} draft={draft} proposal={proposals.get(draft.kind)} />
            ))}
          </ul>
        </section>
      )}
      {reply.sources.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-[12px] text-muted-foreground">Records cited</span>
          {reply.sources.map((id) => (
            <Chip key={id} mono>
              {id}
            </Chip>
          ))}
        </div>
      )}
      <TrajectoryDisclosure
        reply={{
          trajectory: reply.trajectory,
          verified: reply.verified,
          context: isPack(reply.context) ? reply.context : null,
        }}
      />
      <RawJson raw={reply.raw} />
      <details className="mt-3 text-[12px]">
        <summary className="cursor-pointer font-semibold text-primary">How Chief decided</summary>
        <pre className="mt-2 overflow-x-auto rounded-[12px] bg-muted p-3 font-mono text-[11px] leading-5 whitespace-pre-wrap text-[#424245]">
          {reply.trace.length > 0 ? reply.trace.join("\n") : "No trace: nothing about this task was read."}
        </pre>
      </details>
      <p className="mt-3 text-[11px] text-muted-foreground">Cost: {reply.cost_line}</p>
    </div>
  );
}
