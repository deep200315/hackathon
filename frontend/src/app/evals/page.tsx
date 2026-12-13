"use client";

import { ApiProblem } from "@/components/api-problem";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { getEvals } from "@/lib/api";
import { useRemote } from "@/lib/use-remote";
import { cn } from "@/lib/utils";

function ResultPill({ passed }: { passed: boolean }) {
  return (
    <Badge
      className={cn(
        "h-6 px-2.5 text-[12px]",
        passed ? "bg-success-tint text-success" : "bg-destructive/10 text-destructive",
      )}
    >
      {passed ? "PASS" : "FAIL"}
    </Badge>
  );
}

const yesNo = (value: boolean) => (value ? "yes" : "no");

export default function EvalsPage() {
  const report = useRemote("evals", getEvals);
  return (
    <>
      <section className="bg-background pb-12 pt-[clamp(56px,7vw,96px)] text-center">
        <div className="mx-auto max-w-[900px] px-6">
          <p className="text-[12px] font-semibold tracking-[0.08em] text-primary uppercase">Offline evals</p>
          <h1 className="mt-3 text-[clamp(44px,5.5vw,66px)]">
            It checks <span className="text-primary">its work.</span>
          </h1>
          <p className="mx-auto mt-5 max-w-[620px] text-[clamp(17px,2vw,21px)] text-muted-foreground">
            Every case is judged against hand-written expectations. No network, no model.
          </p>
        </div>
      </section>

      <section className="bg-muted py-12">
        <div className="mx-auto max-w-[1280px] space-y-6 px-6">
          {report.error && <ApiProblem error={report.error} />}
          {report.loading && !report.error && <p className="text-[14px] text-muted-foreground">Running the cases…</p>}
          {report.data && (
            <>
              <div className="rounded-[22px] bg-white p-2 shadow-md">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Case</TableHead>
                      <TableHead>Path</TableHead>
                      <TableHead>Gate</TableHead>
                      <TableHead>Abstain</TableHead>
                      <TableHead>Verified</TableHead>
                      <TableHead>Result</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {report.data.cases.map((item) => (
                      <TableRow key={item.id}>
                        <TableCell>
                          <span className="font-mono text-[12px]">{item.id}</span>
                          {item.failures.map((failure) => (
                            <p key={failure} className="text-[12px] text-destructive">
                              {failure}
                            </p>
                          ))}
                        </TableCell>
                        <TableCell>{item.path}</TableCell>
                        <TableCell>{item.gate ?? "—"}</TableCell>
                        <TableCell>{yesNo(item.abstained)}</TableCell>
                        <TableCell>{yesNo(item.verified)}</TableCell>
                        <TableCell>
                          <ResultPill passed={item.passed} />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              <ul className="space-y-1 rounded-[22px] bg-white p-6 font-mono text-[12px] text-[#424245] shadow-sm">
                {report.data.summary.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </>
          )}
        </div>
      </section>
    </>
  );
}
