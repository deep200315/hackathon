"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { Button } from "@/components/ui/button";

const TOKEN = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/g;

/** Pretty JSON with light syntax colours: keys teal, strings dark, numbers navy, literals grey. */
export function JsonView({ value, className }: { value: unknown; className?: string }) {
  const text = JSON.stringify(value, null, 2) ?? "null";
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(TOKEN)) {
    const at = match.index ?? 0;
    if (at > last) parts.push(text.slice(last, at));
    const [whole, string, colon, literal] = match;
    let colour = "text-[#0a1a5c]";
    if (string !== undefined) colour = colon ? "text-primary" : "text-[#1a6b3c]";
    else if (literal !== undefined) colour = "text-[#8a5a00]";
    parts.push(
      <span key={at} className={colour}>
        {colon ? string : whole}
      </span>,
    );
    if (colon) parts.push(colon);
    last = at + whole.length;
  }
  parts.push(text.slice(last));
  return (
    <pre
      className={
        className ??
        "max-h-80 overflow-auto rounded-[12px] bg-muted p-3 font-mono text-[11px] leading-5 whitespace-pre text-[#424245]"
      }
    >
      <code>{parts}</code>
    </pre>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };
  return (
    <Button
      type="button"
      variant="outline"
      onClick={copy}
      className="h-7 rounded-full px-3 text-[12px] font-semibold"
    >
      {copied ? <Check /> : <Copy />}
      <span aria-live="polite">{copied ? "Copied" : label}</span>
    </Button>
  );
}

export function RawJson({ raw }: { raw: Record<string, unknown> }) {
  return (
    <details className="group mt-3 text-[12px]">
      <summary className="cursor-pointer font-semibold text-primary">Raw JSON</summary>
      <div className="mt-2 space-y-2">
        <div className="flex justify-end">
          <CopyButton text={JSON.stringify(raw, null, 2)} label="Copy JSON" />
        </div>
        <JsonView value={raw} />
      </div>
    </details>
  );
}
