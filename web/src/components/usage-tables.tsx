import { Table } from "@/components/ui/table";
import { formatUsd } from "@/lib/format";
import { formatCount, otherUnits } from "@/lib/usage";
import type { UsageModelRow } from "@/server/queries/usage";

/** Model calls summed per model (FR-1412): the usage page's period and one run's page. */
export function ModelTable({ rows, testId }: { rows: UsageModelRow[]; testId: string }) {
  return (
    <Table data-testid={testId}>
      <thead><tr>
        <th>Model</th><th>Provider</th><th>Capability</th><th className="num">Calls</th><th className="num">Input tokens</th>
        <th className="num">Output tokens</th><th>Other units</th><th className="num">Cost</th>
      </tr></thead>
      <tbody>{rows.map((m) => (
        <tr key={`${m.provider}/${m.model}/${m.capability}`} data-model={m.model}>
          <td className="font-medium">{m.model}</td><td>{m.provider}</td><td>{m.capability}</td><td className="num">{m.calls}</td>
          <td className="num">{formatCount(m.input_tokens)}</td><td className="num">{formatCount(m.output_tokens)}</td>
          <td className="text-xs">{otherUnits(m)}</td><td className="num">{formatUsd(m.charged_usd)}</td>
        </tr>
      ))}</tbody>
    </Table>
  );
}
