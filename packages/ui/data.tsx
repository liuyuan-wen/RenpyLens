import * as React from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
export { ResizableTable } from "./ResizableTable";
export function VirtualList<T>({
  items,
  render,
  itemKey,
  estimateSize = 48,
}: {
  items: T[];
  render: (item: T) => React.ReactNode;
  itemKey: (item: T) => string;
  estimateSize?: number;
}) {
  const parent = React.useRef<HTMLDivElement>(null);
  const list = useVirtualizer({
    count: items.length,
    getScrollElement: () => parent.current,
    estimateSize: () => estimateSize,
    getItemKey: (i) => itemKey(items[i]),
    overscan: 5,
  });
  return (
    <div className="rl-virtual" ref={parent}>
      <div style={{ height: list.getTotalSize(), position: "relative" }}>
        {list.getVirtualItems().map((row) => (
          <div
            key={row.key}
            data-index={row.index}
            ref={list.measureElement}
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              width: "100%",
              transform: `translateY(${row.start}px)`,
            }}
          >
            {render(items[row.index])}
          </div>
        ))}
      </div>
    </div>
  );
}
export function DataTable<T>({
  rows,
  columns,
  rowKey,
}: {
  rows: T[];
  rowKey: (row: T) => string;
  columns: Array<{
    id: string;
    label: string;
    render: (row: T) => React.ReactNode;
  }>;
}) {
  return (
    <table className="rl-table">
      <thead>
        <tr>
          {columns.map((column) => (
            <th key={column.id} scope="col">
              {column.label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={rowKey(row)}>
            {columns.map((column) => (
              <td key={column.id}>{column.render(row)}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
export function SplitPane({
  first,
  second,
  label,
}: {
  first: React.ReactNode;
  second: React.ReactNode;
  label: string;
}) {
  const root = React.useRef<HTMLDivElement>(null),
    [size, setSize] = React.useState(50);
  const clamp = (value: number) => Math.max(15, Math.min(85, value));
  return (
    <div
      ref={root}
      className="rl-split"
      style={{ "--rl-split-size": `${size}%` } as React.CSSProperties}
    >
      <div>{first}</div>
      <div
        role="separator"
        aria-label={label}
        aria-orientation="vertical"
        aria-valuenow={size}
        aria-valuemin={15}
        aria-valuemax={85}
        tabIndex={0}
        onKeyDown={(e) => {
          if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
            e.preventDefault();
            setSize(clamp(size + (e.key === "ArrowLeft" ? -2 : 2)));
          }
        }}
        onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={(e) => {
          if (e.currentTarget.hasPointerCapture(e.pointerId)) {
            const rect = root.current!.getBoundingClientRect();
            setSize(clamp(((e.clientX - rect.left) / rect.width) * 100));
          }
        }}
        onPointerUp={(e) => {
          if (e.currentTarget.hasPointerCapture(e.pointerId))
            e.currentTarget.releasePointerCapture(e.pointerId);
        }}
      />{" "}
      <div>{second}</div>
    </div>
  );
}
