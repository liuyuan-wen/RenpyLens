import { useRef, type ComponentProps, type ReactNode, type RefObject } from "react";
import { useText } from "../../state";
import { Button, useSplitPane } from "../../ui";

const MIN_LIST_WIDTH = 200;
const MIN_EDITOR_WIDTH = 230;

export function WorkbenchSplit({
  listId,
  listRef,
  listBusy,
  onListScroll,
  ratio = 1 / 2.05,
  onRatioChange,
  list,
  children,
}: {
  listId: string;
  listRef: RefObject<HTMLDivElement | null>;
  listBusy?: boolean;
  onListScroll?: (offset: number) => void;
  ratio?: number;
  onRatioChange: (ratio: number) => void;
  list: ReactNode;
  children: ReactNode;
}) {
  const t = useText();
  const container = useRef<HTMLDivElement>(null);
  const split = useSplitPane({
    container,
    startPane: listRef,
    ratio,
    onChange: onRatioChange,
    minStart: MIN_LIST_WIDTH,
    minEnd: MIN_EDITOR_WIDTH,
  });
  return (
    <div
      ref={container}
      className={`workbench-content${split.dragging ? " is-resizing" : ""}`}
      style={{
        gridTemplateColumns: `minmax(${MIN_LIST_WIDTH}px, ${split.ratio}fr) 8px minmax(${MIN_EDITOR_WIDTH}px, ${1 - split.ratio}fr)`,
      }}
    >
      <div
        id={listId}
        className="text-list"
        ref={listRef}
        aria-busy={listBusy}
        onScroll={(event) => onListScroll?.(event.currentTarget.scrollTop)}
      >
        {list}
      </div>
      <div
        className="workbench-divider"
        {...split.separator}
        aria-label={t("workbench.resize_panes")}
        aria-controls={listId}
      />
      {children}
    </div>
  );
}

export function WorkbenchEntryRow({
  detail,
  source,
  translation,
  ...button
}: ComponentProps<typeof Button> & {
  detail?: string;
  source: string;
  translation?: string;
}) {
  return (
    <Button variant="item" className="text-row" {...button}>
      {detail && <small>{detail}</small>}
      <p>{source}</p>
      {translation !== undefined && <p>{translation || "—"}</p>}
    </Button>
  );
}
