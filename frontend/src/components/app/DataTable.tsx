import { cn } from "@/lib/cn";


/** Table that scrolls inside its card. Cells are API strings, shown untouched. */
export function DataTable({
  columns,
  rows,
  flagged,
  caption,
  className,
}: {
  columns: string[];
  rows: string[][];
  /** (rowIndex, columnName) → highlight this cell. */
  flagged?: (row: number, column: string) => boolean;
  caption?: string;
  className?: string;
}) {
  return (
    <div
      className={cn("overflow-auto rounded-[16px] shadow-[inset_0_0_0_1px_var(--line)]", className)}
      tabIndex={0}
      role="region"
      aria-label={caption ?? "Data table"}
    >
      <table className="w-full border-collapse text-left text-ui">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead className="sticky top-0 z-[1] bg-surface">
          <tr>
            {columns.map((c) => (
              <th
                key={c}
                scope="col"
                className="whitespace-nowrap border-b border-line px-3 py-2.5 font-mono text-meta font-medium text-fg-2"
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line last:border-0">
              {r.map((cell, j) => {
                const flag = flagged?.(i, columns[j]);
                return (
                  <td
                    key={j}
                    className={cn("whitespace-nowrap px-3 py-2.5 tabular-nums text-fg", flag && "cell-flag font-medium")}
                  >
                    {cell === "" ? <span className="text-fg-3">(blank)</span> : cell}
                    {flag && <span className="sr-only"> (needs your check)</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
