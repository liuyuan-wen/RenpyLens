import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from "react";
import { ChevronUp, ChevronDown } from "lucide-react";

interface Column {
  id: string;
  label: string;
  weight: number;
  minWidth: number;
  sort?: {
    direction?: "ascending" | "descending";
    ascendingLabel: string;
    descendingLabel: string;
    onChange: (direction: "ascending" | "descending") => void;
  };
}

type Widths = Record<string, number>;
type Drag = {
  index: number;
  startX: number;
  widths: Widths;
  pointerId: number;
  handle: HTMLSpanElement;
};

/** Balance adjacent columns, growing the table when the next column reaches its minimum. */
export function ResizableTable({
  columns,
  widths,
  onWidthsChange,
  actionsLabel,
  className,
  children,
}: {
  columns: Column[];
  widths: Widths;
  onWidthsChange: (widths: Widths) => void;
  actionsLabel: string;
  className: string;
  children: ReactNode;
}) {
  const table = useRef<HTMLTableElement>(null);
  const drag = useRef<Drag | null>(null);
  const [preview, setPreview] = useState<Widths | null>(null);
  const [focusedWidths, setFocusedWidths] = useState<Widths>({});
  const [availableWidth, setAvailableWidth] = useState(
    columns.reduce((total, column) => total + column.minWidth, 44),
  );
  const current = preview ?? widths;
  const minimumWidth = columns.reduce(
    (sum, column) => sum + column.minWidth,
    44,
  );
  const totalWeight = columns.reduce((sum, column) => sum + column.weight, 0);
  const resolved = Object.fromEntries(
    columns.map((column) => [
      column.id,
      Math.max(
        column.minWidth,
        current[column.id] ??
          column.minWidth +
            (Math.max(0, availableWidth - minimumWidth) * column.weight) /
              totalWeight,
      ),
    ]),
  );
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      setAvailableWidth(
        Math.max(
          columns.reduce((total, column) => total + column.minWidth, 44),
          entry.contentRect.width,
        ),
      );
    });
    observer.observe(table.current!.parentElement!);
    return () => observer.disconnect();
  }, []);
  const measure = (): Widths =>
    Object.fromEntries(
      columns.map((column, index) => [
        column.id,
        table.current!.tHead!.rows[0].cells[index].getBoundingClientRect()
          .width,
      ]),
    );
  const resize = (start: Widths, index: number, delta: number): Widths => {
    const left = columns[index],
      right = columns[index + 1];
    const movement = Math.max(left.minWidth - start[left.id], delta);
    return {
      ...start,
      [left.id]: start[left.id] + movement,
      [right.id]: Math.max(right.minWidth, start[right.id] - movement),
    };
  };
  const release = () => {
    const active = drag.current;
    drag.current = null;
    if (active?.handle.hasPointerCapture(active.pointerId))
      active.handle.releasePointerCapture(active.pointerId);
  };
  const cancel = () => {
    release();
    setPreview(null);
  };
  useEffect(() => {
    window.addEventListener("blur", cancel);
    return () => {
      window.removeEventListener("blur", cancel);
      release();
    };
  }, []);
  const start = (event: PointerEvent<HTMLSpanElement>, index: number) => {
    if (event.button !== 0) return;
    event.preventDefault();
    const measured = measure();
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = {
      index,
      startX: event.clientX,
      widths: measured,
      pointerId: event.pointerId,
      handle: event.currentTarget,
    };
    setPreview(measured);
  };
  const move = (event: PointerEvent<HTMLSpanElement>) => {
    const active = drag.current;
    if (!active || active.pointerId !== event.pointerId) return;
    setPreview(
      resize(active.widths, active.index, event.clientX - active.startX),
    );
  };
  const finish = (event: PointerEvent<HTMLSpanElement>) => {
    const active = drag.current;
    if (!active || active.pointerId !== event.pointerId) return;
    const next = resize(
      active.widths,
      active.index,
      event.clientX - active.startX,
    );
    release();
    setFocusedWidths(next);
    setPreview(null);
    if (event.clientX !== active.startX) onWidthsChange(next);
  };
  const keyboard = (event: KeyboardEvent<HTMLSpanElement>, index: number) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const next = resize(measure(), index, event.key === "ArrowLeft" ? -10 : 10);
    setFocusedWidths(next);
    onWidthsChange(next);
  };
  return (
    <table
      ref={table}
      className={`resizable-table ${className}${preview ? " is-resizing" : ""}`}
      style={{
        minWidth: minimumWidth,
        width: Math.max(
          availableWidth,
          columns.reduce((sum, column) => sum + resolved[column.id], 44),
        ),
      }}
    >
      <colgroup>
        {columns.map((column) => (
          <col
            key={column.id}
            style={{
              width: resolved[column.id],
            }}
          />
        ))}
        <col style={{ width: 44 }} />
      </colgroup>
      <thead>
        <tr>
          {columns.map((column, index) => (
            <th key={column.id} scope="col" aria-sort={column.sort ? column.sort.direction ?? "none" : undefined}>
              <span className="resizable-table-heading">
              <span className="resizable-table-label" title={column.label}>
                {column.label}
              </span>
              {column.sort && <span className="table-sort-buttons">
                <button type="button" aria-label={column.sort.ascendingLabel} title={column.sort.ascendingLabel}
                  aria-pressed={column.sort.direction === "ascending"} onClick={() => column.sort!.onChange("ascending")}>
                  <ChevronUp size={13} aria-hidden="true" />
                </button>
                <button type="button" aria-label={column.sort.descendingLabel} title={column.sort.descendingLabel}
                  aria-pressed={column.sort.direction === "descending"} onClick={() => column.sort!.onChange("descending")}>
                  <ChevronDown size={13} aria-hidden="true" />
                </button>
              </span>}
              </span>
              {index < columns.length - 1 && (
                <span
                  className={`column-resize-handle${drag.current?.index === index ? " is-active" : ""}`}
                  role="separator"
                  aria-label={column.label}
                  aria-orientation="vertical"
                  aria-valuemin={column.minWidth}
                  aria-valuenow={Math.round(
                    preview?.[column.id] ??
                      focusedWidths[column.id] ??
                      widths[column.id] ??
                      column.minWidth,
                  )}
                  tabIndex={0}
                  onFocus={() => setFocusedWidths(measure())}
                  onKeyDown={(event) => keyboard(event, index)}
                  onPointerDown={(event) => start(event, index)}
                  onPointerMove={move}
                  onPointerUp={finish}
                  onPointerCancel={cancel}
                  onLostPointerCapture={cancel}
                />
              )}
            </th>
          ))}
          <th scope="col" className="resizable-table-actions">
            <span className="sr-only">{actionsLabel}</span>
          </th>
        </tr>
      </thead>
      <tbody>{children}</tbody>
    </table>
  );
}
