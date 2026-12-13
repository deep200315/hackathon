import { Bell, Bus, Check, CircleAlert, IndianRupee, Lock, Pause, Send, TriangleAlert } from "lucide-react";
import { ApiProblem } from "@/components/api-problem";
import { Chip } from "@/components/chip";
import { RawJson } from "@/components/json-view";
import { Badge } from "@/components/ui/badge";
import type { RenewalAction, RenewalAnswer, RenewalName, RenewalQuestion, RenewalRow } from "@/lib/api";
import {
  ACTION_TEXT,
  ACTION_TONE,
  STATE_TEXT,
  STATE_TONE,
  TONE_CLASS,
  type Tone,
  clockOfIso,
  firstName,
  formatBps,
  formatInr,
  formatInrChange,
  hoverLabel,
  minuteOf,
  personLabel,
  reminderText,
} from "@/lib/renewal";
import type { Remote } from "@/lib/use-remote";
import { cn } from "@/lib/utils";

type Names = Record<string, RenewalName>;

/** A row the viewer may see: every group present except price, which stays null without a valid offer. */
interface Visible {
  agreement: NonNullable<RenewalRow["agreement"]>;
  price: RenewalRow["price"];
  approval: NonNullable<RenewalRow["approval"]>;
  followup: NonNullable<RenewalRow["followup"]>;
  next: NonNullable<RenewalRow["next"]>;
}

function visibleRow({ agreement, price, approval, followup, next }: RenewalRow): Visible | null {
  return agreement && approval && followup && next ? { agreement, price, approval, followup, next } : null;
}

const ACTION_ICON: Record<RenewalAction, typeof Send> = {
  request_hold: Send,
  pause_contact: Pause,
  review_price: Check,
  escalate: TriangleAlert,
  closed: Check,
};

const KIND_LABEL: Record<RenewalName["kind"], string> = {
  staff: "Person",
  task: "Task",
  document: "Document",
  mail: "Email",
  chat: "Team chat",
  signoff: "Sign-off",
  policy: "Policy",
  handoff: "Hand-off",
  reminder: "Reminder",
};

function IdChip({ id, names }: { id: string; names: Names }) {
  return (
    <Chip mono title={hoverLabel(names[id], id)} className="cursor-help">
      {id}
    </Chip>
  );
}

function Pill({ tone, children }: { tone: Tone; children: React.ReactNode }) {
  return <Badge className={cn("h-6 gap-1 px-2.5 text-[12px]", TONE_CLASS[tone])}>{children}</Badge>;
}

function LaneHeading({ icon: Icon, children }: { icon: typeof Bus; children: React.ReactNode }) {
  return (
    <p className="flex items-center gap-1.5 text-[12px] font-semibold tracking-[0.08em] text-primary uppercase">
      <Icon className="size-3.5" />
      {children}
    </p>
  );
}

function Fact({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-[#e8e8ed] py-2.5 first:border-t-0">
      <dt className="text-[13px] text-muted-foreground">{term}</dt>
      <dd className="flex flex-wrap items-center justify-end gap-1.5 text-right text-[14px] text-foreground">
        {children}
      </dd>
    </div>
  );
}

// ---- buses ------------------------------------------------------------------------------------

function countdown(cutoff: string, minute: number): string {
  const left = minuteOf(cutoff) - minute;
  if (left > 0) return `${left} min until the supplier releases the buses at ${cutoff}`;
  if (left === 0) return `The window closes now (${cutoff})`;
  return `The ${cutoff} cut-off passed ${-left} min ago`;
}

function BusesLane({ row, names, minute }: { row: Visible; names: Names; minute: number }) {
  const { agreement, followup, next } = row;
  const cutoff = clockOfIso(agreement.cutoff);
  const reserved = followup.receipt !== null;
  const closed = !reserved && followup.state === "expired";
  const owner = names[followup.owner]?.label ?? followup.owner;
  const ActionIcon = ACTION_ICON[next.action];
  return (
    <section aria-label="Buses" className="flex flex-col rounded-[22px] bg-white p-6 shadow-md">
      <LaneHeading icon={Bus}>Buses</LaneHeading>
      <p
        className={cn(
          "mt-3 text-[34px] leading-[1.1] font-semibold tracking-[-0.025em]",
          reserved ? "text-success" : closed ? "text-[#9b1c2c]" : "text-foreground",
        )}
      >
        {reserved ? "Reserved ✓" : closed ? "Window closed" : "Not reserved yet"}
      </p>
      {reserved && followup.receipt && (
        <p className="mt-2 flex flex-wrap items-center gap-1.5 text-[13px] text-[#424245]">
          HOLD reached the desk <IdChip id={followup.receipt} names={names} />
        </p>
      )}
      {!reserved && (
        <p className="mt-2 text-[14px] text-[#424245] tabular-nums">{countdown(cutoff, minute)}</p>
      )}

      <dl className="mt-4">
        <Fact term="Follow-up owner now">
          <span className="font-semibold">{personLabel(names, followup.owner)}</span>
          {followup.handoff && (
            <Chip title={hoverLabel(names[followup.handoff], followup.handoff)} className="cursor-help">
              Handed off · <span className="ml-1 font-mono text-[11px]">{followup.handoff}</span>
            </Chip>
          )}
        </Fact>
        <Fact term="Promised by">
          <span className="tabular-nums">{clockOfIso(followup.due)}</span>
          <Pill tone={STATE_TONE[followup.state]}>{STATE_TEXT[followup.state]}</Pill>
        </Fact>
      </dl>

      <div className={cn("mt-4 rounded-[14px] p-4", TONE_CLASS[ACTION_TONE[next.action]])}>
        <p className="text-[12px] font-semibold tracking-[0.04em] uppercase opacity-80">Next step</p>
        <p className="mt-1 flex items-start gap-2 text-[16px] leading-snug font-semibold">
          <ActionIcon className="mt-0.5 size-4 shrink-0" />
          {ACTION_TEXT[next.action]}
        </p>
      </div>

      <p className="mt-3 flex flex-wrap items-center gap-1.5 text-[13px] text-[#424245]">
        <Bell className="size-3.5 text-muted-foreground" />
        {reminderText(row, owner)}
        {next.ledger && <IdChip id={next.ledger} names={names} />}
      </p>
      <p className="mt-auto pt-4 text-[11px] text-muted-foreground">
        Chief only prepares these steps. Nothing is sent, booked or scheduled.
      </p>
    </section>
  );
}

// ---- price ------------------------------------------------------------------------------------

interface Step {
  label: string;
  amount: number;
  note?: string;
}

/** Each row: what carried over (grey), what was added (teal) or removed (dashed), all from a zero baseline. */
function Waterfall({ steps }: { steps: Step[] }) {
  const max = Math.max(...steps.map((step) => step.amount), 1);
  const width = (amount: number) => `${(Math.max(amount, 0) / max) * 100}%`;
  return (
    <div>
      <ol className="space-y-3">
        {steps.map((step, index) => {
          const previous = index === 0 ? 0 : steps[index - 1].amount;
          const carried = Math.min(previous, step.amount);
          const change = step.amount - previous;
          return (
            <li key={step.label} title={`${step.label}: ${formatInr(step.amount)}`}>
              <div className="flex items-baseline justify-between gap-3 text-[12px]">
                <span className="text-[#424245]">{step.label}</span>
                <span className="text-[14px] font-semibold text-foreground tabular-nums">{formatInr(step.amount)}</span>
              </div>
              <div className="mt-1 flex h-2.5 gap-[2px]">
                {carried > 0 && (
                  <span
                    className={cn("h-full rounded-[4px]", index === 0 ? "bg-[#86868b]" : "bg-[#d2d2d7]")}
                    style={{ width: width(carried) }}
                  />
                )}
                {index > 0 && change > 0 && (
                  <span className="h-full rounded-[4px] bg-primary" style={{ width: width(change) }} />
                )}
                {index > 0 && change < 0 && (
                  <span
                    className="h-full rounded-[4px] border border-dashed border-[#86868b]"
                    style={{ width: width(-change) }}
                  />
                )}
              </div>
              {index > 0 && (
                <p className="mt-0.5 text-[11px] text-muted-foreground tabular-nums">
                  {formatInrChange(change)}
                  {step.note ? ` · ${step.note}` : ""}
                </p>
              )}
            </li>
          );
        })}
      </ol>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
        <li className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-3 rounded-[3px] bg-[#d2d2d7]" /> Carried over
        </li>
        <li className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-3 rounded-[3px] bg-primary" /> Added
        </li>
        <li className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-3 rounded-[3px] border border-dashed border-[#86868b]" /> Removed
        </li>
      </ul>
    </div>
  );
}

const DECISION_TONE: Record<string, Tone> = { approved: "good", exception: "good", cleared: "good", hold: "warn" };

function VoteChip({ role, id, names }: { role: string; id: string | null; names: Names }) {
  if (id === null) {
    return <Pill tone="muted">{role}: no vote yet</Pill>;
  }
  const decision = names[id]?.status ?? "unknown";
  return (
    <span title={hoverLabel(names[id], id)} className="cursor-help">
      <Pill tone={DECISION_TONE[decision] ?? "bad"}>
        {role}: {decision}
      </Pill>
    </span>
  );
}

function clearance(approval: Visible["approval"]): string {
  if (approval.cleared) return "Approved by both — ready for human review.";
  if (approval.over_limit) return "Not cleared: over the limit, so the VP must sign an exception and Finance must clear it.";
  return "Not cleared: the VP and Finance must both sign off on this offer.";
}

function PriceLane({ row, names }: { row: Visible; names: Names }) {
  const { agreement, approval, price } = row;
  const steps: Step[] = [
    { label: "Signed fleet charge, per year", amount: agreement.original },
    {
      label: "Today, with signed riders",
      amount: agreement.current,
      note: `${agreement.riders.length} rider${agreement.riders.length === 1 ? "" : "s"} in force`,
    },
  ];
  if (price) {
    steps.push(
      { label: "Offered, per year (fleet + dispatch)", amount: price.annual, note: "the real increase" },
      { label: "Year one, with mobilisation", amount: price.year_one, note: "one-off charge" },
    );
  }
  return (
    <section aria-label="Price" className="rounded-[22px] bg-white p-6 shadow-md">
      <LaneHeading icon={IndianRupee}>Price</LaneHeading>
      {price ? (
        <>
          <p className="mt-3 text-[34px] leading-[1.1] font-semibold tracking-[-0.025em] tabular-nums">
            {formatBps(price.bps)} <span className="text-[17px] font-normal text-muted-foreground">increase</span>
          </p>
          <p className="mt-1 text-[14px] text-[#424245] tabular-nums">
            {formatInrChange(price.increase)} a year over today&apos;s {formatInr(agreement.current)}
          </p>
        </>
      ) : (
        <p className="mt-3 text-[22px] leading-tight font-semibold">No valid supplier offer yet.</p>
      )}
      <div className="mt-3 flex flex-wrap gap-1.5">
        {price && (
          <Pill tone={approval.over_limit ? "warn" : "good"}>
            {approval.over_limit ? <CircleAlert /> : <Check />}
            {approval.over_limit ? "Over the limit" : "Within the limit"}
          </Pill>
        )}
        {approval.policy && <IdChip id={approval.policy} names={names} />}
      </div>

      <div className="mt-5">
        <Waterfall steps={steps} />
      </div>

      <dl className="mt-4">
        <Fact term="Sign-offs">
          <VoteChip role="VP" id={approval.vp} names={names} />
          <VoteChip role="Finance" id={approval.finance} names={names} />
        </Fact>
        <Fact term="VP instruction">
          {approval.instruction ? (
            <span title={hoverLabel(names[approval.instruction], approval.instruction)} className="cursor-help">
              <Pill tone={approval.paused ? "warn" : "muted"}>
                {approval.paused ? <Pause /> : null}
                {approval.paused ? "Paused" : "Not a pause"}
              </Pill>
            </span>
          ) : (
            <span className="text-[13px] text-muted-foreground">none</span>
          )}
        </Fact>
      </dl>
      {approval.instruction && names[approval.instruction] && (
        <p className="mt-1 text-[12px] text-muted-foreground">{names[approval.instruction].label}</p>
      )}
      <p className={cn("mt-3 rounded-[12px] p-3 text-[13px]", TONE_CLASS[approval.cleared ? "good" : "muted"])}>
        {clearance(approval)}
      </p>
    </section>
  );
}

// ---- agreement, evidence, no access -----------------------------------------------------------

function AgreementCard({ row, names }: { row: Visible; names: Names }) {
  const { agreement } = row;
  return (
    <section aria-label="Agreement" className="rounded-[22px] bg-white p-6 shadow-md">
      <h3 className="text-[21px] tracking-[-0.015em]">
        The signed agreement. <span className="text-primary">What it promises.</span>
      </h3>
      <p className="mt-1 text-[13px] text-muted-foreground">{names[agreement.source]?.label ?? agreement.source}</p>
      <dl className="mt-3 grid gap-x-8 sm:grid-cols-2">
        <Fact term="Lot">
          <span className="font-mono text-[13px]">{agreement.lot}</span>
        </Fact>
        <Fact term="Cut-off">
          <span className="tabular-nums">{clockOfIso(agreement.cutoff)}</span>
        </Fact>
        <Fact term="Booking desk">
          <span className="font-mono text-[12px] break-all">{agreement.desk}</span>
        </Fact>
        <Fact term="Agreement">
          <IdChip id={agreement.source} names={names} />
        </Fact>
      </dl>
      <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-[#e8e8ed] pt-3">
        <span className="text-[13px] text-muted-foreground">Signed riders in force</span>
        {agreement.riders.length === 0 && <span className="text-[13px]">none</span>}
        {agreement.riders.map((id) => (
          <IdChip key={id} id={id} names={names} />
        ))}
      </div>
    </section>
  );
}

function EvidenceCard({ answer }: { answer: RenewalAnswer }) {
  const entries = Object.entries(answer.names);
  return (
    <section aria-label="Evidence" className="rounded-[22px] bg-white p-6 shadow-md">
      <h3 className="text-[21px] tracking-[-0.015em]">
        Every record. <span className="text-primary">Named.</span>
      </h3>
      <p className="mt-1 text-[13px] text-muted-foreground">
        The records behind this answer. Hover an id for its full label.
      </p>
      <ul className="mt-3 divide-y divide-[#e8e8ed]">
        {entries.map(([id, name]) => (
          <li key={id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-[13px]">
            <span className="w-20 shrink-0 text-[11px] font-semibold tracking-[0.04em] text-muted-foreground uppercase">
              {KIND_LABEL[name.kind]}
            </span>
            <IdChip id={id} names={answer.names} />
            <span className="min-w-0 flex-1 truncate text-[#424245]" title={name.label}>
              {name.label}
            </span>
            {(name.status ?? name.role) && <Chip>{name.status ?? name.role}</Chip>}
          </li>
        ))}
      </ul>
      <details className="mt-4 text-[12px]">
        <summary className="cursor-pointer font-semibold text-primary">How this was decided</summary>
        <pre className="mt-2 overflow-x-auto rounded-[12px] bg-muted p-3 font-mono text-[11px] leading-5 whitespace-pre-wrap text-[#424245]">
          {answer.explain}
        </pre>
      </details>
      <RawJson raw={{ row: answer.row, authorised: answer.authorised, names: answer.names }} />
    </section>
  );
}

function NoAccessCard({ answer }: { answer: RenewalAnswer }) {
  const who = firstName(answer.viewer.name);
  const why =
    answer.access.state === "revoke" && answer.access.at
      ? `${who}'s access was revoked at ${answer.access.at}.`
      : answer.access.state === "none"
        ? `${who} was never given access to it.`
        : `${who} has no access to it right now.`;
  return (
    <section role="status" aria-label="No access" className="rounded-[22px] bg-white px-6 py-12 text-center shadow-md">
      <span className="mx-auto flex size-12 items-center justify-center rounded-full bg-muted text-muted-foreground">
        <Lock className="size-5" />
      </span>
      <h2 className="mt-4 text-[28px] tracking-[-0.02em]">{who} can&apos;t see this renewal.</h2>
      <p className="mx-auto mt-2 max-w-[460px] text-[15px] text-[#424245]">{why} Chief shows nothing about it.</p>
    </section>
  );
}

export function RenewalDesk({
  answer,
  minute,
  question,
}: {
  answer: Remote<RenewalAnswer | null>;
  minute: number;
  question: RenewalQuestion | null;
}) {
  if (answer.error) return <ApiProblem error={answer.error} />;
  const data = answer.data;
  if (data === null) {
    return <p className="text-[14px] text-muted-foreground">Chief is reading the records…</p>;
  }
  const { names } = data;
  const row = visibleRow(data.row);
  return (
    <div className="space-y-6" aria-busy={answer.loading}>
      {question && (
        <div className="flex justify-end">
          <div className="max-w-[520px] rounded-[18px] rounded-br-md bg-[#0a1a5c] px-4 py-2.5 text-[15px] text-white">
            <p className="text-[11px] opacity-70">
              {question.viewer.name} · {question.at}
            </p>
            {question.text}
          </div>
        </div>
      )}
      {!data.authorised ? (
        <NoAccessCard answer={data} />
      ) : row === null ? (
        <section role="status" className="rounded-[22px] bg-white p-6 text-center shadow-md">
          <h2 className="text-[24px]">Nothing on record yet.</h2>
          <p className="mt-2 text-[14px] text-[#424245]">The signed agreement is not visible at this time.</p>
        </section>
      ) : (
        <>
          <div className="grid gap-6 md:grid-cols-2">
            <BusesLane row={row} names={names} minute={minute} />
            <PriceLane row={row} names={names} />
          </div>
          <AgreementCard row={row} names={names} />
          <EvidenceCard answer={data} />
        </>
      )}
    </div>
  );
}
