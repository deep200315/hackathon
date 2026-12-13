import type { FollowupState, RenewalAction, RenewalName, RenewalRow } from "@/lib/api";

/** The Renewal day runs from 15:00 to 17:30 India time on 2026-12-14. */
export const RENEWAL_FIRST_MINUTE = 15 * 60;
export const RENEWAL_LAST_MINUTE = 17 * 60 + 30;
export const RENEWAL_DEFAULT_MINUTE = 16 * 60 + 12;

/** "16:12" -> minutes after midnight. */
export function minuteOf(clock: string): number {
  return Number(clock.slice(0, 2)) * 60 + Number(clock.slice(3, 5));
}

/** "2026-12-14T17:00+05:30" (the engine always writes India time) -> "17:00". */
export function clockOfIso(iso: string): string {
  return iso.slice(11, 16);
}

export function firstName(name: string): string {
  return name.split(" ")[0] || name;
}

const INR = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

/** Whole rupees in Indian grouping: ₹48,00,000. */
export function formatInr(rupees: number): string {
  return `${rupees < 0 ? "−" : ""}₹${INR.format(Math.abs(rupees))}`;
}

/** Signed rupees for a change: +₹5,28,000. */
export function formatInrChange(rupees: number): string {
  return rupees < 0 ? formatInr(rupees) : `+${formatInr(rupees)}`;
}

/** Basis points as a percentage with two decimals, using integer arithmetic: 1000 -> "10.00%". */
export function formatBps(bps: number): string {
  const magnitude = Math.abs(bps);
  return `${bps < 0 ? "−" : ""}${Math.trunc(magnitude / 100)}.${String(magnitude % 100).padStart(2, "0")}%`;
}

/** What Leena should do next, in plain words (one line per row of the engine's decision table). */
export const ACTION_TEXT: Record<RenewalAction, string> = {
  request_hold: "Send a capacity-only HOLD request now",
  pause_contact: "Resolve the VP's pause internally first",
  review_price: "Price approved by both — ready for human review",
  escalate: "Missed the window — escalate internally; don't claim the buses are secured",
  closed: "Reservation complete; price is still a separate decision",
};

/** Short names for the minute strip legend. */
export const ACTION_LABEL: Record<RenewalAction, string> = {
  request_hold: "Request hold",
  pause_contact: "Pause contact",
  review_price: "Review price",
  escalate: "Escalate",
  closed: "Closed",
};

export const ACTIONS: RenewalAction[] = ["request_hold", "pause_contact", "review_price", "escalate", "closed"];

export const STATE_TEXT: Record<FollowupState, string> = {
  open: "Open",
  overdue: "Overdue",
  kept: "Kept",
  late: "Late",
  expired: "Expired",
};

export type Tone = "teal" | "good" | "warn" | "bad" | "muted";

export const STATE_TONE: Record<FollowupState, Tone> = {
  open: "teal",
  overdue: "warn",
  kept: "good",
  late: "warn",
  expired: "bad",
};

export const ACTION_TONE: Record<RenewalAction, Tone> = {
  request_hold: "teal",
  pause_contact: "warn",
  review_price: "teal",
  escalate: "bad",
  closed: "good",
};

export const TONE_CLASS: Record<Tone, string> = {
  teal: "bg-teal-tint text-primary",
  good: "bg-success-tint text-success",
  warn: "bg-[#fff4e5] text-[#7a4300]",
  bad: "bg-[#fdecee] text-[#9b1c2c]",
  muted: "bg-muted text-muted-foreground",
};

/** The reminder Chief would prepare (never sends), in plain words. */
export function reminderText(row: RenewalRow, ownerName: string): string {
  const next = row.next;
  if (next === null) return "";
  const ring = next.ring ? clockOfIso(next.ring) : null;
  switch (next.reminder) {
    case "keep":
      return `Keep the reminder for ${ring}`;
    case "replace":
      return `Move the reminder to ${firstName(ownerName)}${ring ? ` (rings ${ring})` : ""}`;
    case "create":
      return `Set a reminder for ${firstName(ownerName)}${ring ? ` at ${ring}` : ""}`;
    case "cancel":
      return "Cancel the reminder";
    default:
      return "No reminder needed";
  }
}

/** "Nisha Paul · backup" for a staff id, or the id itself when it has no name. */
export function personLabel(names: Record<string, RenewalName>, id: string): string {
  const name = names[id];
  if (!name) return id;
  return name.role ? `${name.label} · ${name.role}` : name.label;
}

/** Hover text for any record id: "Document · Copperleaf Coaches / Renewal FINAL r2 · issued". */
export function hoverLabel(name: RenewalName | undefined, id: string): string {
  if (!name) return id;
  const kind = name.kind.charAt(0).toUpperCase() + name.kind.slice(1);
  return [kind, name.label, name.role ?? name.status].filter(Boolean).join(" · ");
}
