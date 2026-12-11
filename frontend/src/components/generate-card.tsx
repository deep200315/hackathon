"use client";

import { useState } from "react";
import { Check, Loader2, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, generate, type GenerateResponse } from "@/lib/api";

const examples = ["A habit tracker for night owls", "An AI study buddy for med students", "A split-the-bill app"];

export function GenerateCard() {
  const [prompt, setPrompt] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<GenerateResponse | null>(null);

  async function onGenerate() {
    const text = prompt.trim();
    if (!text) {
      toast.error("Write a prompt first.");
      return;
    }
    setLoading(true);
    try {
      const res = await generate(text);
      setResult(res);
      toast.success(res.mocked ? "Mock result ready." : "Result ready.");
    } catch (e) {
      const msg =
        e instanceof ApiError
          ? e.status === 401
            ? "Unauthorized: check NEXT_PUBLIC_INTERNAL_API_KEY."
            : e.message
          : "Something went wrong.";
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section id="generate" className="bg-background py-[clamp(72px,9vw,120px)]">
      <div className="mx-auto grid max-w-[1080px] items-start gap-12 px-6 lg:grid-cols-2">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-[0.08em] text-primary">AI</p>
          <h2 className="mt-2 text-[clamp(32px,4vw,48px)]">
            Prompt in. <span className="text-primary">Structure out.</span>
          </h2>
          <p className="mt-3 text-[17px] text-muted-foreground">
            Type an idea. The API returns a typed object: title, summary, key points and tags.
          </p>
          <div className="mt-8 rounded-[22px] bg-card p-5 shadow-md">
            <Textarea
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="Describe your idea…"
              rows={5}
              maxLength={4000}
              className="resize-none rounded-[14px] text-[15px]"
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === "Enter") void onGenerate();
              }}
            />
            <div className="mt-3 flex flex-wrap gap-2">
              {examples.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => setPrompt(ex)}
                  className="rounded-full border border-border bg-background px-3 py-1 text-[13px] text-foreground transition-colors hover:border-primary hover:bg-teal-tint"
                >
                  {ex}
                </button>
              ))}
            </div>
            <Button
              onClick={onGenerate}
              disabled={loading}
              className="mt-4 h-11 rounded-full px-6 text-[15px] font-semibold hover:bg-[#0b6366]"
            >
              {loading ? <Loader2 className="size-4 animate-spin" /> : <Sparkles className="size-4" />}
              {loading ? "Generating…" : "Generate"}
            </Button>
          </div>
        </div>

        {/* Mock window */}
        <div className="overflow-hidden rounded-[18px] bg-card shadow-lg">
          <div className="flex items-center gap-2 border-b border-[#e8e8ed] bg-muted px-4 py-3">
            <span className="size-3 rounded-full bg-[#d2d2d7]" />
            <span className="size-3 rounded-full bg-[#d2d2d7]" />
            <span className="size-3 rounded-full bg-[#d2d2d7]" />
            <span className="mx-auto text-[12px] text-muted-foreground">result.json</span>
          </div>
          <div className="min-h-[320px] p-6">
            {loading ? (
              <div className="space-y-3" aria-busy="true">
                <div className="h-6 w-2/3 animate-pulse rounded-md bg-muted" />
                <div className="h-4 w-full animate-pulse rounded-md bg-muted" />
                <div className="h-4 w-5/6 animate-pulse rounded-md bg-muted" />
                <div className="h-4 w-4/6 animate-pulse rounded-md bg-muted" />
              </div>
            ) : result ? (
              <div>
                <h3 className="text-[21px]">{result.title}</h3>
                <p className="mt-2 text-[15px] text-[#424245]">{result.summary}</p>
                <ul className="mt-5 space-y-2">
                  {result.key_points.map((p, i) => (
                    <li key={i} className="flex items-start gap-2.5 text-[14px]">
                      <span className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-success-tint text-success">
                        <Check className="size-3.5" />
                      </span>
                      {p}
                    </li>
                  ))}
                </ul>
                <div className="mt-5 flex flex-wrap gap-2">
                  {result.tags.map((t) => (
                    <Badge key={t} variant="secondary" className="rounded-full bg-teal-tint px-2.5 text-primary">
                      {t}
                    </Badge>
                  ))}
                </div>
                <p className="mt-6 text-[12px] text-muted-foreground">
                  {result.model} · {result.mocked ? "mocked response" : "live response"}
                </p>
              </div>
            ) : (
              <div className="flex h-[272px] flex-col items-center justify-center text-center">
                <p className="text-[17px] font-semibold">Nothing yet.</p>
                <p className="mt-1 text-[14px] text-muted-foreground">Your result shows up here.</p>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
