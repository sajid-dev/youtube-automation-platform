import { Empty, Section } from "@/components/ui/page";
import { formatDateTime, label } from "@/lib/format";
import type { ComplianceCheck } from "@/server/queries/review";

// The content check's results (spec 028, FR-2815). Everything is plain text: a finding's URL is one the check
// refused, so it is never a link.
export function CompliancePanel({ checks }: { checks: ComplianceCheck[] }) {
  const latest = checks[0];
  return (
    <Section title="Content check">
      {!latest ? <Empty>This video has not been checked yet, so it cannot be approved or uploaded.</Empty> : (
        <div className="flex flex-col gap-3" data-testid="compliance">
          <p className={latest.verdict === "pass" ? "text-success" : "text-destructive"}>
            {latest.verdict === "pass" ? "Passed" : "Did not pass"} on {formatDateTime(latest.created_at)}.
          </p>
          {checks.filter((c) => c.findings.length > 0).map((c) => (
            <div key={c.id}>
              <p className="text-muted-foreground">Round {c.round}, {formatDateTime(c.created_at)}:</p>
              <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground">
                {c.findings.map((f, i) => (
                  <li key={i}>
                    {label(f.category)} in the {f.target}{f.scene_no ? ` (scene ${f.scene_no})` : ""}: {f.detail} Fix: {f.fix}
                    {f.url ? <> Address: <code className="break-all">{f.url}</code></> : null}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}
