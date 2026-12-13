import { cn } from "@/lib/utils";

export function Chip({
  children,
  mono = false,
  className,
  title,
}: {
  children: React.ReactNode;
  mono?: boolean;
  className?: string;
  /** Shown on hover, e.g. the human label behind a record id. */
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center rounded-full border border-border bg-white px-2.5 py-0.5 text-[12px] text-[#424245]",
        mono && "font-mono text-[11px]",
        className,
      )}
    >
      {children}
    </span>
  );
}
