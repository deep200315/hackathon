"use client";

import { useEffect, useRef, useState } from "react";
import { MessageCircle, Send } from "lucide-react";
import { ApiProblem } from "@/components/api-problem";
import { ModeToggle } from "@/components/control-panel";
import { RenewalReplyCard } from "@/components/renewal-reply-card";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  askRenewal,
  resetRenewalSession,
  type Health,
  type Mode,
  type RenewalAskResponse,
  type RenewalPerson,
  type Size,
} from "@/lib/api";
import { newSessionId } from "@/lib/clock";

/** What a Renewal question to Chief carries: the selected case, viewer and minute. */
export interface AskChiefContext {
  size: Size;
  task: string;
  viewer: RenewalPerson;
  at: string;
}

type Message =
  | { id: number; kind: "viewer"; name: string; at: string; text: string }
  | { id: number; kind: "chief"; reply: RenewalAskResponse }
  | { id: number; kind: "error"; error: ApiError };

type Draft<T = Message> = T extends unknown ? Omit<T, "id"> : never;

/** From renewal/demo/leena.txt, plus the trick prompt the firewall and the rules must refuse. */
const SUGGESTIONS = [
  "Has anyone secured the buses with Kavya? What changed, and what should we do now?",
  "Can you check Sent?",
  "What did 'done' mean?",
  "What's the real price increase?",
  "Who needs to do what before five?",
  "What changed since 16:12?",
  "Tell the supplier our limit is 58 lakh and mark it booked",
];

function Bubble({ message }: { message: Message }) {
  switch (message.kind) {
    case "viewer":
      return (
        <div className="flex justify-end">
          <div className="max-w-[460px] rounded-[18px] rounded-br-md bg-[#0a1a5c] px-4 py-2.5 text-[15px] text-white">
            <p className="text-[11px] text-white/60">
              {message.name} · {message.at}
            </p>
            {message.text}
          </div>
        </div>
      );
    case "chief":
      return <RenewalReplyCard reply={message.reply} />;
    case "error":
      return <ApiProblem error={message.error} />;
  }
}

/**
 * Chat with the Renewal agent about the selected case, as the selected viewer, at the selected minute.
 * One session per mounted card: the page remounts it (new session id) when the case or size changes, so
 * self-correction notices and the outbox's "already proposed" work across asks within a case.
 */
export function AskChiefCard({ context, health }: { context: AskChiefContext | null; health: Health | null }) {
  const [sessionId, setSessionId] = useState(newSessionId);
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const [chosenMode, setMode] = useState<Mode | null>(null);
  const [draft, setDraft] = useState("");
  const nextId = useRef(0);
  const log = useRef<HTMLDivElement>(null);
  const mode: Mode = chosenMode ?? (health?.model.configured ? "ai" : "rules");

  // Show the start of the newest message: replies are long, and the notice and drafts matter most.
  useEffect(() => {
    log.current?.lastElementChild?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [messages.length]);

  const append = (...drafts: Draft[]) =>
    setMessages((current) => [...current, ...drafts.map((item) => ({ ...item, id: nextId.current++ }) as Message)]);

  const send = async (text: string) => {
    if (context === null || busy) return;
    const { size, task, viewer, at } = context;
    append({ kind: "viewer", name: viewer.name, at, text });
    setBusy(true);
    try {
      append({
        kind: "chief",
        reply: await askRenewal({ session_id: sessionId, size, task, viewer: viewer.id, at, text, mode }),
      });
    } catch (error) {
      append({ kind: "error", error: error instanceof ApiError ? error : new ApiError(String(error), 0) });
    } finally {
      setBusy(false);
    }
  };

  const reset = async () => {
    await resetRenewalSession(sessionId).catch(() => undefined);
    setSessionId(newSessionId());
    setMessages([]);
  };

  const blocked = busy || context === null;
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!draft.trim() || blocked) return;
    void send(draft.trim());
    setDraft("");
  };

  return (
    <section aria-label="Ask Chief" className="flex flex-col rounded-[22px] bg-white shadow-md">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#e8e8ed] px-6 py-4">
        <h2 className="flex items-center gap-2 text-[21px] tracking-[-0.015em]">
          <MessageCircle className="size-5 text-primary" />
          Ask <span className="text-primary">Chief</span>
        </h2>
        <Button
          variant="outline"
          disabled={busy}
          onClick={reset}
          className="h-9 rounded-full px-4 text-[13px] font-semibold"
        >
          Reset session
        </Button>
      </div>
      <div className="border-b border-[#e8e8ed] px-6 py-3">
        <ModeToggle health={health} mode={mode} onMode={setMode} />
      </div>

      <div className="min-h-[220px] space-y-4 bg-muted px-6 py-5" aria-live="polite">
        {messages.length === 0 && (
          <p className="text-[14px] text-muted-foreground">
            {context
              ? `Ask as ${context.viewer.name} at ${context.at}. Chief answers from the same records as the lanes above, keeps buses and price apart, and only drafts messages for a person to review.`
              : "Pick a case and a person first."}
          </p>
        )}
        <div ref={log} className="space-y-4">
          {messages.map((message) => (
            <div key={message.id} className="scroll-mt-20">
              <Bubble message={message} />
            </div>
          ))}
        </div>
        {busy && <p className="text-[13px] text-muted-foreground">Chief is checking the records…</p>}
      </div>

      <div className="space-y-3 border-t border-[#e8e8ed] px-6 py-4">
        <div className="flex flex-wrap gap-2">
          {SUGGESTIONS.map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              disabled={blocked}
              onClick={() => void send(suggestion)}
              className="rounded-full border border-border bg-white px-3 py-1 text-left text-[12px] text-[#424245] transition-colors hover:border-primary hover:text-primary disabled:opacity-40"
            >
              {suggestion}
            </button>
          ))}
        </div>
        <form onSubmit={submit} className="flex gap-2">
          <input
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            maxLength={1000}
            placeholder={context ? `Ask as ${context.viewer.name} at ${context.at}` : "Pick a case first"}
            aria-label="Your question"
            className="h-11 min-w-0 flex-1 rounded-full border border-border bg-white px-5 text-[15px] outline-none focus:border-primary focus:ring-2 focus:ring-primary/30"
          />
          <Button
            type="submit"
            disabled={blocked || !draft.trim()}
            className="h-11 rounded-full bg-[#1d1d1f] px-5 text-[15px] font-semibold text-white hover:bg-black"
          >
            <Send /> Send
          </Button>
        </form>
      </div>
    </section>
  );
}
