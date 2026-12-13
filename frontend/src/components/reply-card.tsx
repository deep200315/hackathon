import { Check, History, ShieldAlert, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Chip } from "@/components/chip";
import { RawJson } from "@/components/json-view";
import { TrajectoryDisclosure } from "@/components/trajectory";
import type { AskResponse, Correction } from "@/lib/api";

function StatusPill({ reply }: { reply: AskResponse }) {
  if (!reply.verified) {
    return (
      <Badge className="h-6 gap-1 bg-[#fff4e5] px-2.5 text-[12px] text-[#7a4300]">
        <ShieldAlert /> Verifier replaced the model&apos;s draft
      </Badge>
    );
  }
  if (reply.abstained) {
    return (
      <Badge className="h-6 gap-1 bg-[#fff4e5] px-2.5 text-[12px] text-[#7a4300]">
        <TriangleAlert /> I&apos;m not sure — ask the desk
      </Badge>
    );
  }
  return (
    <Badge className="h-6 gap-1 bg-success-tint px-2.5 text-[12px] text-success">
      <Check /> Checked ✓
    </Badge>
  );
}

function CorrectionBanner({ corrections }: { corrections: Correction[] }) {
  return (
    <div role="status" className="mb-3 space-y-2">
      {corrections.map((notice) => (
        <div key={notice.episode_id} className="rounded-[12px] bg-[#fff4e5] p-3 text-[13px] text-[#7a4300]">
          <p className="flex items-center gap-1.5 font-semibold">
            <History className="size-3.5" />
            {notice.kind === "correction" ? "Correction" : "Update"}
          </p>
          <p className="mt-1">{notice.text}</p>
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[12px]">
            <span>
              Was <strong>{notice.was}</strong>, now <strong>{notice.now}</strong>
            </span>
            <Chip mono className="border-[#e8c78f]">
              {notice.fact_id}
            </Chip>
            <span>{notice.because}</span>
          </div>
        </div>
      ))}
    </div>
  );
}

export function ReplyCard({ reply }: { reply: AskResponse }) {
  return (
    <div className="max-w-[560px] rounded-[18px] rounded-bl-md bg-white p-4 shadow-sm">
      {reply.corrections.length > 0 && <CorrectionBanner corrections={reply.corrections} />}
      <p className="text-[15px] text-foreground">{reply.text}</p>
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        <StatusPill reply={reply} />
        <Chip>{reply.path === "rule" ? "rule path" : "model path"}</Chip>
        {reply.model && <Chip mono>{reply.model}</Chip>}
        {reply.sources.map((id) => (
          <Chip key={id} mono>
            {id}
          </Chip>
        ))}
      </div>
      {reply.not_trusted.length > 0 && (
        <div className="mt-3 rounded-[12px] bg-muted p-3">
          <p className="text-[12px] font-semibold text-[#424245]">Seen but not trusted</p>
          <ul className="mt-1 space-y-1 text-[12px] text-muted-foreground">
            {reply.not_trusted.map((line) => (
              <li key={line}>{line.replace("seen but not trusted ", "")}</li>
            ))}
          </ul>
        </div>
      )}
      {reply.model_unavailable && (
        <p className="mt-3 text-[12px] text-[#7a4300]">
          AI mode was asked for but no model is configured, so the rules answered.
        </p>
      )}
      <TrajectoryDisclosure reply={reply} />
      <RawJson raw={reply.raw} />
      <details className="mt-3 text-[12px]">
        <summary className="cursor-pointer font-semibold text-primary">How Chief decided</summary>
        <pre className="mt-2 overflow-x-auto rounded-[12px] bg-muted p-3 font-mono text-[11px] leading-5 whitespace-pre-wrap text-[#424245]">
          {reply.trace.join("\n")}
        </pre>
      </details>
      <p className="mt-3 text-[11px] text-muted-foreground">{reply.cost_line}</p>
    </div>
  );
}
