"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { modelLabel } from "@/components/control-panel";
import { getHealth } from "@/lib/api";
import { useRemote } from "@/lib/use-remote";
import { cn } from "@/lib/utils";

const LINKS = [
  { href: "/", label: "Console" },
  { href: "/#memory", label: "Memory" },
  { href: "/compare", label: "Mira vs Robin" },
  { href: "/evals", label: "Evals" },
  { href: "/renewal", label: "Renewal" },
];

export function SiteHeader() {
  const pathname = usePathname();
  const health = useRemote("health", getHealth);
  const offline = health.data !== null && !health.data.model.configured;
  return (
    <header className="sticky top-0 z-40 border-b border-[#e8e8ed] bg-[rgba(251,251,253,0.8)] backdrop-blur-xl backdrop-saturate-150">
      <div className="mx-auto flex h-14 max-w-[1280px] items-center justify-between px-6">
        <Link href="/" className="text-[17px] font-semibold tracking-[-0.02em]">
          Chief
        </Link>
        <nav aria-label="Main" className="flex items-center gap-1 text-[14px]">
          {LINKS.map(({ href, label }) => (
            <Link
              key={href}
              href={href}
              aria-current={pathname === href ? "page" : undefined}
              className={cn(
                "rounded-full px-4 py-1.5 transition-colors",
                pathname === href
                  ? "bg-teal-tint font-semibold text-primary"
                  : "text-[#424245] hover:text-foreground",
              )}
            >
              {label}
            </Link>
          ))}
          <span
            className={cn(
              "ml-2 hidden rounded-full border px-3 py-1 text-[12px] sm:inline",
              offline ? "border-border text-muted-foreground" : "border-primary/40 bg-teal-tint text-primary",
            )}
          >
            Model: {modelLabel(health.data)}
          </span>
        </nav>
      </div>
    </header>
  );
}
