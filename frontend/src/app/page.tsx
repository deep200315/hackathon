import { Check } from "lucide-react";
import { GenerateCard } from "@/components/generate-card";
import { StatusSection } from "@/components/status-section";

const strip = ["Next.js 16", "FastAPI", "Supabase", "Cloudflare", "Typed end to end"];

export default function Home() {
  return (
    <>
      <header className="sticky top-0 z-40 border-b border-[#e8e8ed] bg-[rgba(251,251,253,0.8)] backdrop-blur-xl backdrop-saturate-150">
        <div className="mx-auto flex h-14 max-w-[1280px] items-center justify-between px-6">
          <a href="#" className="text-[17px] font-semibold tracking-[-0.02em]">
            Hackstack
          </a>
          <nav className="flex items-center gap-6 text-[14px] text-[#424245]">
            <a href="#status" className="hover:text-foreground">Status</a>
            <a href="#generate" className="hover:text-foreground">Generate</a>
            <a
              href="#generate"
              className="inline-flex h-9 items-center rounded-full bg-primary px-5 text-[14px] font-semibold text-primary-foreground transition-colors hover:bg-[#0b6366]"
            >
              Try it
            </a>
          </nav>
        </div>
      </header>

      <main>
        <section className="bg-background pb-12 pt-[clamp(72px,10vw,140px)] text-center">
          <div className="mx-auto max-w-[900px] px-6">
            <h1 className="text-[clamp(44px,5.5vw,66px)]">
              Ship it. <span className="text-primary">Tonight.</span>
            </h1>
            <p className="mx-auto mt-5 max-w-[620px] text-[clamp(17px,2vw,21px)] text-muted-foreground">
              A frontend, an API and a database, already talking. Start building the part that matters.
            </p>
            <div className="mt-8 flex flex-wrap justify-center gap-3">
              <a
                href="#generate"
                className="inline-flex h-11 items-center rounded-full bg-primary px-6 text-[16px] font-semibold text-primary-foreground transition-colors hover:bg-[#0b6366]"
              >
                Generate something
              </a>
              <a
                href="#status"
                className="inline-flex h-11 items-center rounded-full border border-primary px-6 text-[16px] font-semibold text-primary transition-colors hover:bg-teal-tint"
              >
                Check status
              </a>
            </div>
            <ul className="mt-10 flex flex-wrap justify-center gap-x-6 gap-y-2 text-[13px] text-[#424245]">
              {strip.map((s) => (
                <li key={s} className="inline-flex items-center gap-1.5">
                  <Check className="size-4 text-primary" />
                  {s}
                </li>
              ))}
            </ul>
          </div>
        </section>

        <StatusSection />
        <GenerateCard />
      </main>

      <footer className="bg-muted py-10 text-center text-[13px] text-muted-foreground">
        Hackstack. Built for hackathons.
      </footer>
    </>
  );
}
