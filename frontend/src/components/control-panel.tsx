import { TimeStrip } from "@/components/time-strip";
import type { Health, Mode, Rider, Size, TimelineCell } from "@/lib/api";
import { FIRST_MINUTE, LAST_MINUTE, formatMinute } from "@/lib/clock";
import type { Remote } from "@/lib/use-remote";
import { cn } from "@/lib/utils";

export const SIZE_LABEL: Record<Size, string> = { "1000": "1,000", "10000": "10,000" };
export const SIZES: Size[] = ["1000", "10000"];

export function modelLabel(health: Health | null): string {
  return health === null ? "checking…" : health.model.configured ? health.model.name : "offline";
}

export function ModeToggle({ health, mode, onMode }: { health: Health | null; mode: Mode; onMode: (mode: Mode) => void }) {
  const aiOff = health === null || !health.model.configured;
  const hint = "AI agent needs a Gemini key: set GEMINI_API_KEY in backend/.env and restart the backend.";
  const options: { value: Mode; label: string }[] = [
    { value: "ai", label: "AI agent" },
    { value: "rules", label: "Rules only" },
  ];
  return (
    <div>
      <h3 className="text-[13px] text-muted-foreground">Mode</h3>
      <div role="group" aria-label="Answer mode" className="mt-2 inline-flex rounded-full bg-muted p-1">
        {options.map(({ value, label }) => {
          const disabled = value === "ai" && aiOff;
          return (
            <button
              key={value}
              type="button"
              aria-pressed={mode === value}
              disabled={disabled}
              title={disabled ? hint : undefined}
              aria-describedby={disabled ? "ai-hint" : undefined}
              onClick={() => onMode(value)}
              className={cn(
                "rounded-full px-4 py-1.5 text-[13px] transition-colors outline-none focus-visible:ring-2 focus-visible:ring-primary/40 disabled:cursor-not-allowed disabled:opacity-40",
                mode === value ? "bg-white font-semibold text-primary shadow-sm" : "text-[#424245] hover:text-foreground",
              )}
            >
              {label}
            </button>
          );
        })}
      </div>
      <p className="mt-2 text-[12px] text-muted-foreground">
        Model: <span className="font-semibold text-foreground">{modelLabel(health)}</span>
        {aiOff && health !== null && (
          <span id="ai-hint"> · {hint}</span>
        )}
      </p>
    </div>
  );
}

export function ChoiceChip({
  selected,
  onClick,
  disabled,
  children,
}: {
  selected: boolean;
  onClick: () => void;
  disabled?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "rounded-full border px-3.5 py-1.5 text-[13px] transition-colors disabled:opacity-40",
        selected
          ? "border-primary bg-teal-tint font-semibold text-primary"
          : "border-border bg-white text-[#424245] hover:border-[#6e6e73]",
      )}
    >
      {children}
    </button>
  );
}

export function ControlPanel(props: {
  health: Health | null;
  riders: Remote<Rider[]>;
  timeline: Remote<TimelineCell[]>;
  size: Size;
  login: string | null;
  minute: number;
  mode: Mode;
  onMode: (mode: Mode) => void;
  onSize: (size: Size) => void;
  onLogin: (login: string) => void;
  onMinute: (minute: number) => void;
}) {
  const { health, riders, timeline, size, login, minute } = props;
  const selected = riders.data?.find((rider) => rider.login === login);
  return (
    <section aria-label="Controls" className="space-y-6 rounded-[22px] bg-white p-6 shadow-md">
      <ModeToggle health={health} mode={props.mode} onMode={props.onMode} />

      <div>
        <h3 className="text-[13px] text-muted-foreground">Company size</h3>
        <div className="mt-2 flex gap-2">
          {SIZES.map((option) => (
            <ChoiceChip
              key={option}
              selected={option === size}
              disabled={health !== null && !health.sizes.includes(option)}
              onClick={() => props.onSize(option)}
            >
              {SIZE_LABEL[option]}
            </ChoiceChip>
          ))}
        </div>
      </div>

      <div>
        <h3 className="text-[13px] text-muted-foreground">Rider</h3>
        <div className="mt-2 flex flex-wrap gap-2">
          {(riders.data ?? []).map((rider) => (
            <ChoiceChip key={rider.login} selected={rider.login === login} onClick={() => props.onLogin(rider.login)}>
              {rider.label}
            </ChoiceChip>
          ))}
        </div>
        {selected && (
          <p className="mt-2 text-[12px] text-muted-foreground">
            {selected.note}
            {selected.route ? ` Route ${selected.route}.` : ""}
          </p>
        )}
      </div>

      <div>
        <div className="flex items-baseline justify-between">
          <label htmlFor="minute" className="text-[13px] text-muted-foreground">
            Time
          </label>
          <output htmlFor="minute" className="text-[22px] font-semibold tracking-[-0.02em] tabular-nums">
            {formatMinute(minute)}
          </output>
        </div>
        <input
          id="minute"
          type="range"
          min={FIRST_MINUTE}
          max={LAST_MINUTE}
          step={1}
          value={minute}
          onChange={(event) => props.onMinute(Number(event.target.value))}
          className="mt-2 w-full accent-[#0f8083]"
        />
        <div className="mt-3">
          <TimeStrip timeline={timeline} minute={minute} onPick={props.onMinute} />
        </div>
      </div>
    </section>
  );
}
