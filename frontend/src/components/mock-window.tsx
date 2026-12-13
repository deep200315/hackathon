export function MockWindow({
  url,
  children,
}: {
  url: string;
  children: React.ReactNode;
}) {
  return (
    <div className="overflow-hidden rounded-[18px] bg-white shadow-lg">
      <div className="flex items-center gap-2 border-b border-[#e8e8ed] bg-[#fbfbfd] px-4 py-3">
        <span className="size-2.5 rounded-full bg-[#d2d2d7]" />
        <span className="size-2.5 rounded-full bg-[#d2d2d7]" />
        <span className="size-2.5 rounded-full bg-[#d2d2d7]" />
        <span className="mx-auto rounded-full bg-muted px-4 py-0.5 font-mono text-[11px] text-muted-foreground">
          {url}
        </span>
      </div>
      <div className="space-y-4 bg-muted p-5">{children}</div>
    </div>
  );
}
