import { ArrowUpRight } from "lucide-react";
import type { ReactNode } from "react";
import { AFDIAN_URL, MEMBER_URL } from "../links";
import { Button } from "../ui";
import { AfdianIcon, PatreonIcon } from "./BrandIcons";
import { useText } from "../state";

export function MembershipLinks({ onOpen, highlight = false, children }: {
  onOpen: (url: string) => void;
  highlight?: boolean;
  children?: ReactNode;
}) {
  const t = useText();
  return (
    <div className="actions membership-links">
      {children}
      <Button variant={highlight ? "primary" : "default"} onClick={() => onOpen(MEMBER_URL)}>
        <PatreonIcon width={16} height={16} />
        Patreon
        <ArrowUpRight size={14} />
      </Button>
      <Button variant={highlight ? "primary" : "default"} onClick={() => onOpen(AFDIAN_URL)}>
        <AfdianIcon width={16} height={16} />
        {t("membership.afdian")}
        <ArrowUpRight size={14} />
      </Button>
    </div>
  );
}
