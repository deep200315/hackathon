import { ApiError, START_BACKEND_COMMAND } from "@/lib/api";

export function ApiProblem({ error }: { error: ApiError }) {
  const unreachable = error.status === 0;
  return (
    <div role="alert" className="rounded-[18px] bg-[#fff4e5] p-5 text-[14px] text-[#7a4300] shadow-sm">
      <p className="font-semibold">
        {unreachable ? "The Chief backend is not running." : "The backend refused that request."}
      </p>
      <p className="mt-1">{error.message}</p>
      {unreachable && (
        <p className="mt-3">
          Start it with{" "}
          <code className="rounded-md bg-white/70 px-1.5 py-0.5 font-mono text-[13px]">
            {START_BACKEND_COMMAND}
          </code>
        </p>
      )}
    </div>
  );
}
