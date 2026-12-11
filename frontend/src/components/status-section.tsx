"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, CircleDashed, Loader2, RefreshCw, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { getHealth, type HealthResponse } from "@/lib/api";
import { createClient, isSupabaseConfigured } from "@/lib/supabase/client";
import { cn } from "@/lib/utils";

type State = "checking" | "ok" | "off" | "error";

interface Check {
  state: State;
  label: string;
  detail?: string;
}

const checking: Check = { state: "checking", label: "Checking" };

function Pill({ name, check }: { name: string; check: Check }) {
  const Icon =
    check.state === "ok"
      ? CheckCircle2
      : check.state === "error"
        ? XCircle
        : check.state === "off"
          ? CircleDashed
          : Loader2;
  return (
    <div className="flex items-center justify-between gap-4 rounded-[22px] bg-card p-5 shadow-md">
      <div className="min-w-0">
        <p className="text-[12px] font-semibold uppercase tracking-[0.08em] text-primary">{name}</p>
        <p className="mt-1 truncate text-[13px] text-muted-foreground">
          {check.detail ?? " "}
        </p>
      </div>
      <span
        className={cn(
          "inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-[13px] font-semibold",
          check.state === "ok" && "bg-success-tint text-success",
          check.state === "error" && "bg-destructive/10 text-destructive",
          check.state === "off" && "bg-muted text-muted-foreground",
          check.state === "checking" && "bg-teal-tint text-primary",
        )}
      >
        <Icon className={cn("size-4", check.state === "checking" && "animate-spin")} />
        {check.label}
      </span>
    </div>
  );
}

async function checkSupabase(): Promise<Check> {
  if (!isSupabaseConfigured) {
    return { state: "off", label: "Not configured", detail: "Set NEXT_PUBLIC_SUPABASE_* in .env.local" };
  }
  try {
    const client = createClient();
    if (!client) return { state: "off", label: "Not configured" };
    const { error } = await client.auth.getSession();
    if (error) return { state: "error", label: "Error", detail: error.message };
    return { state: "ok", label: "Connected", detail: "Auth session check passed" };
  } catch (e) {
    return { state: "error", label: "Error", detail: e instanceof Error ? e.message : "Unknown error" };
  }
}

async function checkApi(): Promise<{ api: Check; backendSupabase: Check }> {
  try {
    const h: HealthResponse = await getHealth();
    const backendSupabase: Check =
      h.supabase === "connected"
        ? { state: "ok", label: "Connected", detail: "Reported by the API" }
        : h.supabase === "not_configured"
          ? { state: "off", label: "Not configured", detail: "Set SUPABASE_* in backend/.env" }
          : { state: "error", label: "Error", detail: h.supabase_detail ?? "Backend cannot reach Supabase" };
    return { api: { state: "ok", label: "Connected", detail: `v${h.version}` }, backendSupabase };
  } catch (e) {
    const msg = e instanceof Error ? e.message : "Unknown error";
    return {
      api: { state: "error", label: "Error", detail: msg },
      backendSupabase: { state: "off", label: "Unknown", detail: "API unreachable" },
    };
  }
}

export function StatusSection() {
  const [supabase, setSupabase] = useState<Check>(checking);
  const [api, setApi] = useState<Check>(checking);
  const [backendSupabase, setBackendSupabase] = useState<Check>(checking);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    setBusy(true);
    setSupabase(checking);
    setApi(checking);
    setBackendSupabase(checking);
    const [s, a] = await Promise.all([checkSupabase(), checkApi()]);
    setSupabase(s);
    setApi(a.api);
    setBackendSupabase(a.backendSupabase);
    setBusy(false);
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);

  return (
    <section id="status" className="bg-muted py-[clamp(72px,9vw,120px)]">
      <div className="mx-auto max-w-[1080px] px-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-[12px] font-semibold uppercase tracking-[0.08em] text-primary">Status</p>
            <h2 className="mt-2 text-[clamp(32px,4vw,48px)]">All wired up.</h2>
            <p className="mt-3 max-w-[560px] text-[17px] text-muted-foreground">
              Live checks against Supabase and your FastAPI service.
            </p>
          </div>
          <Button variant="outline" size="lg" className="h-10 rounded-full px-5 text-[14px]" onClick={refresh} disabled={busy}>
            <RefreshCw className={cn("size-4", busy && "animate-spin")} />
            Refresh
          </Button>
        </div>
        <div className="mt-10 grid gap-4 md:grid-cols-3">
          <Pill name="Supabase (browser)" check={supabase} />
          <Pill name="FastAPI" check={api} />
          <Pill name="Supabase (via API)" check={backendSupabase} />
        </div>
      </div>
    </section>
  );
}
