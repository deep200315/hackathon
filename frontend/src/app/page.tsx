"use client";

import { useRef, useState } from "react";
import { ApiProblem } from "@/components/api-problem";
import { ChatPanel, type ChatMessage, type Draft } from "@/components/chat-panel";
import { ControlPanel } from "@/components/control-panel";
import { MemoryPanel } from "@/components/memory-panel";
import {
  ApiError,
  ask,
  forget,
  getHealth,
  getRiders,
  getTimeline,
  getTurns,
  resetSession,
  type Mode,
  type Size,
} from "@/lib/api";
import { DEFAULT_MINUTE, FIRST_MINUTE, LAST_MINUTE, formatMinute, newSessionId } from "@/lib/clock";
import { useRemote } from "@/lib/use-remote";
import { downloadJson } from "@/lib/utils";

export default function ConsolePage() {
  const [size, setSize] = useState<Size>("1000");
  const [chosen, setChosen] = useState<string | null>(null);
  const [minute, setMinute] = useState(DEFAULT_MINUTE);
  const [sessionId, setSessionId] = useState(newSessionId);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const [chosenMode, setMode] = useState<Mode | null>(null);
  const [memoryVersion, setMemoryVersion] = useState(0);
  const nextId = useRef(0);

  const health = useRemote("health", getHealth);
  const riders = useRemote(`riders-${size}`, () => getRiders(size));
  const login = riders.data?.find((rider) => rider.login === chosen)?.login ?? riders.data?.[0]?.login ?? null;
  const mode: Mode = chosenMode ?? (health.data?.model.configured ? "ai" : "rules");
  const timeline = useRemote(`timeline-${size}-${login}`, () =>
    login === null ? Promise.resolve([]) : getTimeline(size, login, formatMinute(FIRST_MINUTE), formatMinute(LAST_MINUTE)),
  );

  const append = (...drafts: Draft[]) =>
    setMessages((current) => [...current, ...drafts.map((draft) => ({ ...draft, id: nextId.current++ }) as ChatMessage)]);

  const startFresh = () => {
    setSessionId(newSessionId());
    setMessages([]);
  };

  const converse = async (rider: Draft | null, work: (at: string, login: string) => Promise<Draft>) => {
    if (login === null) return;
    const at = formatMinute(minute);
    if (rider) append(rider);
    setBusy(true);
    try {
      append(await work(at, login));
    } catch (error) {
      append({ kind: "error", error: error instanceof ApiError ? error : new ApiError(String(error), 0) });
    } finally {
      setBusy(false);
      setMemoryVersion((value) => value + 1);
    }
  };

  const send = (text: string) =>
    converse({ kind: "rider", at: formatMinute(minute), text }, async (at, who) => ({
      kind: "chief",
      reply: await ask({ session_id: sessionId, size, login: who, at, text, mode }),
    }));

  const forgetNote = () =>
    converse(null, async (at, who) => ({
      kind: "receipt",
      result: await forget({ session_id: sessionId, size, login: who, at }),
    }));

  const exportSession = async () => {
    try {
      downloadJson(`chief-session-${sessionId.slice(0, 8)}.json`, (await getTurns(sessionId)).turns);
    } catch (error) {
      append({ kind: "error", error: error instanceof ApiError ? error : new ApiError(String(error), 0) });
    }
  };

  const reset = async () => {
    await resetSession(sessionId).catch(() => undefined);
    startFresh();
  };

  return (
    <>
      <section className="bg-muted py-12">
        <div className="mx-auto max-w-[1280px] px-6">
          {health.error ? (
            <ApiProblem error={health.error} />
          ) : (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
              <ControlPanel
                health={health.data}
                riders={riders}
                timeline={timeline}
                size={size}
                login={login}
                minute={minute}
                mode={mode}
                onMode={setMode}
                onSize={(next) => {
                  setSize(next);
                  setChosen(null);
                  startFresh();
                }}
                onLogin={(next) => {
                  setChosen(next);
                  startFresh();
                }}
                onMinute={setMinute}
              />
              <ChatPanel
                messages={messages}
                busy={busy}
                disabled={login === null}
                onSend={send}
                onForget={forgetNote}
                onReset={reset}
                onExport={health.data?.turn_log ? exportSession : undefined}
              />
            </div>
          )}
          {riders.error && !health.error && (
            <div className="mt-6">
              <ApiProblem error={riders.error} />
            </div>
          )}
        </div>
      </section>

      <MemoryPanel sessionId={sessionId} size={size} login={login} at={formatMinute(minute)} version={memoryVersion} />
    </>
  );
}
