"use client";

import { useState } from "react";
import { ApiProblem } from "@/components/api-problem";
import { AskChiefCard } from "@/components/ask-chief-card";
import { RenewalControls, viewersOf } from "@/components/renewal-controls";
import { RenewalDesk } from "@/components/renewal-desk";
import {
  getHealth,
  getRenewalAnswer,
  getRenewalCases,
  getRenewalTimeline,
  type RenewalAnswer,
  type RenewalCell,
  type Size,
} from "@/lib/api";
import { formatMinute } from "@/lib/clock";
import {
  RENEWAL_DEFAULT_MINUTE,
  RENEWAL_FIRST_MINUTE,
  RENEWAL_LAST_MINUTE,
  clockOfIso,
} from "@/lib/renewal";
import { useRemote } from "@/lib/use-remote";

export default function RenewalPage() {
  const [size, setSize] = useState<Size>("1000");
  const [chosenTask, setTask] = useState<string | null>(null);
  const [chosenViewer, setViewer] = useState<string | null>(null);
  const [minute, setMinute] = useState(RENEWAL_DEFAULT_MINUTE);

  const health = useRemote("health", getHealth);
  const cases = useRemote(`renewal-cases-${size}`, () => getRenewalCases(size));
  const selected = cases.data?.find((item) => item.task === chosenTask) ?? cases.data?.[0] ?? null;
  const viewer = viewersOf(selected).find((person) => person.id === chosenViewer) ?? viewersOf(selected)[0] ?? null;
  const at = formatMinute(minute);

  // The answer of the previous minute stays on screen while the next loads, but only for the same viewer and case.
  const scope = `${size}|${selected?.task ?? ""}|${viewer?.id ?? ""}`;
  const answer = useRemote<RenewalAnswer | null>(
    `renewal-answer|${scope}|${at}`,
    () => (selected && viewer ? getRenewalAnswer(size, selected.task, viewer.id, at) : Promise.resolve(null)),
    scope,
  );
  const timeline = useRemote<RenewalCell[]>(`renewal-timeline|${scope}`, () =>
    selected && viewer
      ? getRenewalTimeline(
          size,
          selected.task,
          viewer.id,
          formatMinute(RENEWAL_FIRST_MINUTE),
          formatMinute(RENEWAL_LAST_MINUTE),
        )
      : Promise.resolve([]),
  );
  const agreement = answer.data?.authorised ? answer.data.row.agreement : null;
  const question = selected?.questions.find((item) => item.viewer.id === viewer?.id && item.at === at) ?? null;

  return (
    <>
      <section className="bg-background pb-12 pt-[clamp(56px,7vw,96px)] text-center">
        <div className="mx-auto max-w-[900px] px-6">
          <p className="text-[12px] font-semibold tracking-[0.08em] text-primary uppercase">Renewal</p>
          <h1 className="mt-3 text-[clamp(44px,5.5vw,66px)]">
            Are the 12 buses <span className="text-primary">booked?</span>
          </h1>
          <p className="mx-auto mt-5 max-w-[620px] text-[clamp(17px,2vw,21px)] text-muted-foreground">
            4:12 pm. 48 minutes until the supplier releases the buses.
          </p>
        </div>
      </section>

      <section className="bg-muted py-12">
        <div className="mx-auto max-w-[1280px] px-6">
          {health.error ? (
            <ApiProblem error={health.error} />
          ) : (
            <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,400px)_minmax(0,1fr)]">
              <RenewalControls
                health={health.data}
                cases={cases}
                timeline={timeline}
                size={size}
                selected={selected}
                viewer={viewer?.id ?? null}
                minute={minute}
                cutoff={agreement ? clockOfIso(agreement.cutoff) : null}
                onSize={(next) => {
                  setSize(next);
                  setTask(null);
                  setViewer(null);
                }}
                onCase={(task) => {
                  setTask(task);
                  setViewer(null);
                }}
                onViewer={setViewer}
                onMinute={setMinute}
              />
              <div className="space-y-6">
                <RenewalDesk answer={answer} minute={minute} question={question} />
                {/* A new case or size remounts the chat, which starts a fresh agent session. */}
                <AskChiefCard
                  key={`${size}|${selected?.task ?? ""}`}
                  health={health.data}
                  context={selected && viewer ? { size, task: selected.task, viewer, at } : null}
                />
              </div>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
