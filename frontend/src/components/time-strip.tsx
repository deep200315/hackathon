import { ApiProblem } from "@/components/api-problem";
import type { Remote } from "@/lib/use-remote";
import { formatMinute } from "@/lib/clock";
import type { GateState, TimelineCell } from "@/lib/api";
import { cn } from "@/lib/utils";

const CELL_STYLE: Record<GateState, string> = {
  confirmed: "bg-primary",
  unconfirmed: "bg-[#c7c7cc]",
  conflicting: "border-2 border-[#d98b00] bg-white",
  unknown: "bg-[#e8e8ed]",
  none: "bg-[#f5f5f7] border border-[#e8e8ed]",
};

const LEGEND: { state: GateState; label: string }[] = [
  { state: "confirmed", label: "Gate confirmed" },
  { state: "unconfirmed", label: "Still checking" },
  { state: "conflicting", label: "Sources disagree" },
  { state: "none", label: "Nothing to board" },
];

function describe(cell: TimelineCell): string {
  const gate = cell.gate === null ? "" : ` · Gate ${cell.gate}`;
  return `${cell.at} · ${cell.state}${gate}`;
}

export function TimeStrip({
  timeline,
  minute,
  onPick,
}: {
  timeline: Remote<TimelineCell[]>;
  minute: number;
  onPick: (minute: number) => void;
}) {
  if (timeline.error) return <ApiProblem error={timeline.error} />;
  const cells = timeline.data ?? [];
  const current = cells.find((cell) => cell.at === formatMinute(minute));
  const first = cells[0]?.at;
  return (
    <div aria-busy={timeline.loading}>
      <div
        className="grid gap-[2px]"
        style={{ gridTemplateColumns: `repeat(${Math.max(cells.length, 1)}, minmax(0, 1fr))` }}
      >
        {cells.map((cell) => {
          const selected = cell === current;
          return (
            <button
              key={cell.at}
              type="button"
              title={describe(cell)}
              aria-label={describe(cell)}
              aria-pressed={selected}
              onClick={() => onPick(Number(cell.at.slice(0, 2)) * 60 + Number(cell.at.slice(3)))}
              className={cn(
                "h-9 rounded-[4px] transition-opacity hover:opacity-80",
                CELL_STYLE[cell.state],
                selected && "outline-2 outline-offset-2 outline-[#1d1d1f]",
              )}
            />
          );
        })}
      </div>
      <div className="mt-2 flex justify-between text-[11px] text-muted-foreground">
        <span>{first}</span>
        <span>{cells[cells.length - 1]?.at}</span>
      </div>
      <p className="mt-2 min-h-5 text-[12px] text-[#424245]">
        {current
          ? `${describe(current)}${current.sheet_id ? ` · sheet ${current.sheet_id}` : ""}${current.marshal_id ? ` · marshal ${current.marshal_id}` : ""}`
          : " "}
      </p>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
        {LEGEND.map(({ state, label }) => (
          <li key={state} className="inline-flex items-center gap-1.5">
            <span className={cn("size-3 rounded-[3px]", CELL_STYLE[state])} />
            {label}
          </li>
        ))}
      </ul>
    </div>
  );
}
