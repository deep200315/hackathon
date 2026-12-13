import { ApiProblem } from "@/components/api-problem";
import { ChoiceChip, SIZE_LABEL, SIZES } from "@/components/control-panel";
import type { Health, RenewalAction, RenewalCase, RenewalCell, RenewalPerson, Size } from "@/lib/api";
import { formatMinute } from "@/lib/clock";
import {
  ACTION_LABEL,
  ACTIONS,
  RENEWAL_FIRST_MINUTE,
  RENEWAL_LAST_MINUTE,
  STATE_TEXT,
  minuteOf,
} from "@/lib/renewal";
import type { Remote } from "@/lib/use-remote";
import { cn } from "@/lib/utils";

/** Strip colours by action (checked with the dataviz palette validator; every cell also has a text label). */
const ACTION_STYLE: Record<RenewalAction, string> = {
  request_hold: "bg-primary",
  pause_contact: "bg-[#f2a600]",
  review_price: "bg-[#6a4ce2]",
  escalate: "bg-[#b3261e]",
  closed: "bg-[#6cc28e]",
};
const NO_ACCESS_STYLE = "border border-[#e8e8ed] bg-[#f5f5f7]";

/** The people who ask about this case, once each, in question order. */
export function viewersOf(item: RenewalCase | null): RenewalPerson[] {
  const seen = new Map<string, RenewalPerson>();
  for (const question of item?.questions ?? []) {
    if (!seen.has(question.viewer.id)) seen.set(question.viewer.id, question.viewer);
  }
  return [...seen.values()];
}

function describeCell(cell: RenewalCell): string {
  if (cell.action === null) return `${cell.at} · no access, nothing shown`;
  const state = cell.followup_state ? ` · promise ${STATE_TEXT[cell.followup_state].toLowerCase()}` : "";
  return `${cell.at} · ${ACTION_LABEL[cell.action]}${state}${cell.receipt ? " · HOLD received" : ""}`;
}

function MinuteStrip({
  timeline,
  minute,
  cutoff,
  onPick,
}: {
  timeline: Remote<RenewalCell[]>;
  minute: number;
  cutoff: string | null;
  onPick: (minute: number) => void;
}) {
  if (timeline.error) return <ApiProblem error={timeline.error} />;
  const cells = timeline.data ?? [];
  const current = cells.find((cell) => cell.at === formatMinute(minute));
  const cutoffIndex = cutoff === null ? -1 : cells.findIndex((cell) => cell.at === cutoff);
  return (
    <div aria-busy={timeline.loading}>
      <div className="relative pt-5">
        {cutoffIndex >= 0 && (
          <div
            className="pointer-events-none absolute top-0 bottom-0 z-10 flex flex-col items-center"
            style={{ left: `${((cutoffIndex + 0.5) / cells.length) * 100}%`, transform: "translateX(-50%)" }}
          >
            <span className="rounded-full bg-[#1d1d1f] px-1.5 text-[10px] leading-4 font-semibold text-white">
              Cut-off {cutoff}
            </span>
            <span className="w-[2px] flex-1 bg-[#1d1d1f]" />
          </div>
        )}
        <div
          className="grid overflow-hidden rounded-[6px]"
          style={{ gridTemplateColumns: `repeat(${Math.max(cells.length, 1)}, minmax(0, 1fr))` }}
        >
          {cells.map((cell) => {
            const label = describeCell(cell);
            return (
              <button
                key={cell.at}
                type="button"
                title={label}
                aria-label={label}
                aria-pressed={cell === current}
                onClick={() => onPick(minuteOf(cell.at))}
                className={cn(
                  "h-9 transition-opacity hover:opacity-80",
                  cell.action === null ? NO_ACCESS_STYLE : ACTION_STYLE[cell.action],
                  cell === current && "relative z-[1] outline-2 -outline-offset-1 outline-[#1d1d1f]",
                )}
              />
            );
          })}
        </div>
      </div>
      <div className="mt-2 flex justify-between text-[11px] text-muted-foreground">
        <span>{cells[0]?.at}</span>
        <span>{cells[cells.length - 1]?.at}</span>
      </div>
      <p className="mt-1 min-h-5 text-[12px] text-[#424245]">{current ? describeCell(current) : " "}</p>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
        {ACTIONS.map((action) => (
          <li key={action} className="inline-flex items-center gap-1.5">
            <span className={cn("size-3 rounded-[3px]", ACTION_STYLE[action])} />
            {ACTION_LABEL[action]}
          </li>
        ))}
        <li className="inline-flex items-center gap-1.5">
          <span className={cn("size-3 rounded-[3px]", NO_ACCESS_STYLE)} />
          No access
        </li>
      </ul>
    </div>
  );
}

export function RenewalControls(props: {
  health: Health | null;
  cases: Remote<RenewalCase[]>;
  timeline: Remote<RenewalCell[]>;
  size: Size;
  selected: RenewalCase | null;
  viewer: string | null;
  minute: number;
  cutoff: string | null;
  onSize: (size: Size) => void;
  onCase: (task: string) => void;
  onViewer: (viewer: string) => void;
  onMinute: (minute: number) => void;
}) {
  const { health, cases, selected, viewer, minute } = props;
  const stops = [...new Set((selected?.questions ?? []).map((question) => question.at))];
  return (
    <section aria-label="Controls" className="space-y-6 rounded-[22px] bg-white p-6 shadow-md lg:sticky lg:top-20">
      <div>
        <h3 className="text-[13px] text-muted-foreground">Company size</h3>
        <div className="mt-2 flex gap-2">
          {SIZES.map((option) => (
            <ChoiceChip
              key={option}
              selected={option === props.size}
              disabled={health !== null && !health.renewal_sizes.includes(option)}
              onClick={() => props.onSize(option)}
            >
              {SIZE_LABEL[option]}
            </ChoiceChip>
          ))}
        </div>
      </div>

      <div>
        <label htmlFor="renewal-case" className="text-[13px] text-muted-foreground">
          Renewal case
        </label>
        {cases.error ? (
          <div className="mt-2">
            <ApiProblem error={cases.error} />
          </div>
        ) : (
          <select
            id="renewal-case"
            value={selected?.task ?? ""}
            disabled={cases.loading}
            onChange={(event) => props.onCase(event.target.value)}
            className="mt-2 w-full truncate rounded-full border border-border bg-white px-4 py-2 text-[13px] text-foreground outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
          >
            {cases.loading && <option value="">Loading cases…</option>}
            {(cases.data ?? []).map((item) => (
              <option key={item.task} value={item.task}>
                {item.title} · {item.agreement_title}
              </option>
            ))}
          </select>
        )}
        {selected && (
          <p className="mt-2 text-[12px] text-muted-foreground">
            Promised by {selected.owner.name} ({selected.owner.role}) for {selected.due}.
          </p>
        )}
      </div>

      <div>
        <h3 className="text-[13px] text-muted-foreground">Who is asking</h3>
        <div className="mt-2 flex flex-wrap gap-2">
          {viewersOf(selected).map((person) => (
            <ChoiceChip key={person.id} selected={person.id === viewer} onClick={() => props.onViewer(person.id)}>
              {person.name} <span className="font-normal opacity-70">· {person.role}</span>
            </ChoiceChip>
          ))}
        </div>
      </div>

      <div>
        <div className="flex items-baseline justify-between">
          <label htmlFor="renewal-minute" className="text-[13px] text-muted-foreground">
            Time
          </label>
          <output htmlFor="renewal-minute" className="text-[22px] font-semibold tracking-[-0.02em] tabular-nums">
            {formatMinute(minute)}
          </output>
        </div>
        <input
          id="renewal-minute"
          type="range"
          min={RENEWAL_FIRST_MINUTE}
          max={RENEWAL_LAST_MINUTE}
          step={1}
          value={minute}
          onChange={(event) => props.onMinute(Number(event.target.value))}
          className="mt-2 w-full accent-[#0f8083]"
        />
        {stops.length > 0 && (
          <div className="mt-2">
            <p className="text-[12px] text-muted-foreground">Questions asked at</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {stops.map((stop) => (
                <button
                  key={stop}
                  type="button"
                  aria-pressed={minuteOf(stop) === minute}
                  onClick={() => props.onMinute(minuteOf(stop))}
                  className={cn(
                    "rounded-full border px-2.5 py-0.5 text-[12px] tabular-nums transition-colors",
                    minuteOf(stop) === minute
                      ? "border-primary bg-teal-tint font-semibold text-primary"
                      : "border-border bg-white text-[#424245] hover:border-[#6e6e73]",
                  )}
                >
                  {stop}
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="mt-4">
          <MinuteStrip timeline={props.timeline} minute={minute} cutoff={props.cutoff} onPick={props.onMinute} />
        </div>
      </div>
    </section>
  );
}
