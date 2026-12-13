"use client";

import { ApiProblem } from "@/components/api-problem";
import { MockWindow } from "@/components/mock-window";
import { ReplyCard } from "@/components/reply-card";
import { ask, type AskResponse } from "@/lib/api";
import { newSessionId } from "@/lib/clock";
import { useRemote } from "@/lib/use-remote";

const QUESTION = "I'm at Gate 4. Where should I go?";
const SIZE = "10000";
const AT = "09:00";
const RIDERS = [
  { label: "Mira Sen", login: "mira.sen@tamarind.example" },
  { label: "Robin Kaur", login: "robin.kaur.f8a80e2@tamarind.example" },
];

function RiderWindow({ label, login }: { label: string; login: string }) {
  const answer = useRemote<AskResponse>(`compare-${login}`, () =>
    ask({ session_id: newSessionId(), size: SIZE, login, at: AT, text: QUESTION }),
  );
  return (
    <MockWindow url={`chief.local · ${label} · ${AT}`}>
      <div className="flex justify-end">
        <div className="max-w-[360px] rounded-[18px] rounded-br-md bg-[#0a1a5c] px-4 py-2.5 text-[15px] text-white">
          {QUESTION}
        </div>
      </div>
      {answer.error && <ApiProblem error={answer.error} />}
      {answer.loading && !answer.error && <p className="text-[13px] text-muted-foreground">Chief is checking…</p>}
      {answer.data && (
        <>
          <p className="text-[34px] leading-[1.1] font-semibold tracking-[-0.025em] text-primary">
            {answer.data.decision.gate === null ? "No gate yet" : `Gate ${answer.data.decision.gate}`}
          </p>
          <ReplyCard reply={answer.data} />
        </>
      )}
    </MockWindow>
  );
}

export default function ComparePage() {
  return (
    <>
      <section className="bg-background pb-12 pt-[clamp(56px,7vw,96px)] text-center">
        <div className="mx-auto max-w-[900px] px-6">
          <p className="text-[12px] font-semibold tracking-[0.08em] text-primary uppercase">Same question at 09:00</p>
          <h1 className="mt-3 text-[clamp(44px,5.5vw,66px)]">
            Two riders. <span className="text-primary">Two buses.</span>
          </h1>
          <p className="mx-auto mt-5 max-w-[620px] text-[clamp(17px,2vw,21px)] text-muted-foreground">
            Both stand at Gate 4 in the 10,000-person company. Chief reads each rider&apos;s own pass, so the answers
            differ.
          </p>
        </div>
      </section>
      <section className="bg-muted py-12">
        <div className="mx-auto grid max-w-[1280px] gap-6 px-6 lg:grid-cols-2">
          {RIDERS.map((rider) => (
            <RiderWindow key={rider.login} {...rider} />
          ))}
        </div>
      </section>
    </>
  );
}
