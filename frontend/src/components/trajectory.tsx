"use client";

import { useId, useState } from "react";
import {
  ArrowUpRight,
  BookLock,
  ChevronRight,
  CornerDownRight,
  Flag,
  GitBranch,
  Inbox,
  Package,
  PenLine,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserRound,
  Wrench,
  Replace,
  type LucideIcon,
} from "lucide-react";
import { Chip } from "@/components/chip";
import { JsonView } from "@/components/json-view";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { AskResponse, ContextPack, StepKind, TrajectoryStep } from "@/lib/api";
import { cn } from "@/lib/utils";

const KIND: Record<StepKind, { label: string; icon: LucideIcon }> = {
  identity: { label: "Identity", icon: UserRound },
  route: { label: "Route", icon: GitBranch },
  correction_check: { label: "Correction check", icon: RotateCcw },
  memory_pack: { label: "Memory pack", icon: Package },
  tool_call: { label: "Tool call", icon: Wrench },
  tool_result: { label: "Tool result", icon: CornerDownRight },
  model_call: { label: "Model call", icon: Sparkles },
  model_draft: { label: "Model draft", icon: PenLine },
  verify: { label: "Verify", icon: ShieldCheck },
  fallback: { label: "Fallback", icon: Replace },
  firewall: { label: "Firewall", icon: ShieldAlert },
  outbox: { label: "Outbox (simulated)", icon: Inbox },
  ledger: { label: "Ledger", icon: BookLock },
  final: { label: "Final", icon: Flag },
};

export function formatDuration(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms.toFixed(1)} ms`;
}

/** What the trajectory views need from a reply (Mira's or the Renewal agent's). */
export interface TrajectoryReply {
  trajectory: TrajectoryStep[];
  verified: boolean;
  /** Absent when nothing was packed, e.g. for a refused viewer. */
  context?: ContextPack | null;
}

export function summarise(reply: Pick<AskResponse, "trajectory" | "verified">): string {
  const steps = reply.trajectory;
  const modelCalls = steps.filter((step) => step.kind === "model_call").length;
  const tokens = steps.reduce((sum, step) => sum + (step.tokens ? step.tokens.in + step.tokens.out : 0), 0);
  const last = steps[steps.length - 1];
  const total = last ? last.started_ms + last.duration_ms : 0;
  return [
    `${steps.length} ${steps.length === 1 ? "step" : "steps"}`,
    `${modelCalls} model ${modelCalls === 1 ? "call" : "calls"}`,
    `${tokens.toLocaleString("en-US")} tokens`,
    formatDuration(total),
    reply.verified ? "verified" : "not verified",
  ].join(" · ");
}

function Step({ step, large }: { step: TrajectoryStep; large: boolean }) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const { label, icon: Icon } = KIND[step.kind];
  return (
    <li className="relative pl-9">
      <span
        aria-hidden
        className="absolute top-0.5 left-0 flex size-6 items-center justify-center rounded-full bg-teal-tint text-primary"
      >
        <Icon className="size-3.5" />
      </span>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panel}
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center gap-2 rounded-lg py-0.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
      >
        <ChevronRight className={cn("size-3.5 shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} />
        <span className="min-w-0 flex-1">
          <span className="text-[11px] font-semibold tracking-[0.06em] text-primary uppercase">{label}</span>
          <span className={cn("block truncate text-foreground", large ? "text-[14px]" : "text-[13px]")}>{step.title}</span>
        </span>
        <span className="shrink-0 text-right text-[11px] text-muted-foreground tabular-nums">
          {formatDuration(step.duration_ms)}
          {step.tokens && (
            <span className="block">
              {step.tokens.in}→{step.tokens.out} tok{step.cached ? " · cached" : ""}
            </span>
          )}
        </span>
      </button>
      <div id={panel} hidden={!open} className="mt-1 mb-2">
        {open && <JsonView value={step.detail} className="max-h-64 overflow-auto rounded-[12px] bg-muted p-3 font-mono text-[11px] leading-5 whitespace-pre-wrap text-[#424245]" />}
      </div>
    </li>
  );
}

export function Timeline({ steps, large = false }: { steps: TrajectoryStep[]; large?: boolean }) {
  return (
    <ol aria-label="Agent trajectory steps" className="relative space-y-2 before:absolute before:top-3 before:bottom-3 before:left-3 before:w-px before:bg-[#e8e8ed]">
      {steps.map((step) => (
        <Step key={step.n} step={step} large={large} />
      ))}
    </ol>
  );
}

export function ContextPackView({ context }: { context: ContextPack }) {
  const percent = context.budget > 0 ? Math.min(100, Math.round((context.used / context.budget) * 100)) : 0;
  return (
    <section aria-label="Context pack" className="space-y-3">
      <h3 className="text-[15px]">What entered the model&apos;s window</h3>
      <div>
        <div className="flex justify-between text-[12px] text-muted-foreground">
          <span>Context budget</span>
          <span className="tabular-nums">
            {context.used} / {context.budget} tokens
          </span>
        </div>
        <div
          role="progressbar"
          aria-label="Context tokens used"
          aria-valuemin={0}
          aria-valuemax={context.budget}
          aria-valuenow={context.used}
          className="mt-1 h-2 overflow-hidden rounded-full bg-muted"
        >
          <div className={cn("h-full rounded-full", percent > 90 ? "bg-[#c77700]" : "bg-primary")} style={{ width: `${percent}%` }} />
        </div>
      </div>
      <div>
        <p className="text-[12px] font-semibold text-[#424245]">Packed ({context.packed.length})</p>
        {context.packed.length === 0 ? (
          <p className="text-[12px] text-muted-foreground">Nothing packed.</p>
        ) : (
          <ul className="mt-1 space-y-1">
            {context.packed.map((item) => (
              <li key={item.id} className="flex items-center gap-2 text-[12px]">
                <Chip mono>{item.id}</Chip>
                <span className="text-muted-foreground">{item.kind}</span>
                {item.tokens !== undefined ? (
                  <span className="ml-auto text-muted-foreground tabular-nums">{item.tokens} tok</span>
                ) : (
                  item.text && (
                    <span className="ml-auto max-w-[60%] truncate text-muted-foreground" title={item.text}>
                      {item.text}
                    </span>
                  )
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <p className="text-[12px] font-semibold text-[#424245]">Dropped ({context.dropped.length})</p>
        {context.dropped.length === 0 ? (
          <p className="text-[12px] text-muted-foreground">Everything fit.</p>
        ) : (
          <div className="mt-1 flex flex-wrap gap-1.5">
            {context.dropped.map((id) => (
              <Chip key={id} mono>
                {id}
              </Chip>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

export function TrajectoryDisclosure({ reply }: { reply: TrajectoryReply }) {
  const [modal, setModal] = useState(false);
  return (
    <details className="mt-3 text-[12px]">
      <summary className="cursor-pointer font-semibold text-primary">
        Agent trajectory
        <span className="ml-2 font-normal text-muted-foreground">{summarise(reply)}</span>
      </summary>
      <div className="mt-3 space-y-3">
        <div className="flex justify-end">
          <Button
            type="button"
            variant="outline"
            onClick={() => setModal(true)}
            className="h-7 rounded-full px-3 text-[12px] font-semibold"
          >
            Open full view <ArrowUpRight />
          </Button>
        </div>
        <Timeline steps={reply.trajectory} />
      </div>
      <Dialog open={modal} onOpenChange={setModal}>
        <DialogContent className="max-h-[88vh] overflow-y-auto rounded-[22px] p-6 sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle className="text-[21px] tracking-[-0.015em]">Agent trajectory</DialogTitle>
            <DialogDescription>{summarise(reply)}</DialogDescription>
          </DialogHeader>
          <Timeline steps={reply.trajectory} large />
          {reply.context && <ContextPackView context={reply.context} />}
        </DialogContent>
      </Dialog>
    </details>
  );
}
