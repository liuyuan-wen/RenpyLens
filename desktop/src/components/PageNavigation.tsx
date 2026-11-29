import type { ReactNode } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useText } from "../state";
import { Button } from "../ui";

export function PageNavigation({ children, canGoBack, canGoForward, onMove }: {
  children: ReactNode;
  canGoBack: boolean;
  canGoForward: boolean;
  onMove: (direction: -1 | 1) => void;
}) {
  const t = useText();
  return <div className="actions">
    <span>{children}</span>
    <Button size="icon" disabled={!canGoBack} title={t("common.previous")}
      aria-label={t("common.previous")} onClick={() => onMove(-1)}>
      <ChevronLeft size={14} />
    </Button>
    <Button size="icon" disabled={!canGoForward} title={t("common.next")}
      aria-label={t("common.next")} onClick={() => onMove(1)}>
      <ChevronRight size={14} />
    </Button>
  </div>;
}
