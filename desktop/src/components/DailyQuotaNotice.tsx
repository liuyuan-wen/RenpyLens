import type { ReactNode } from "react";
import type { DailyQuotaState } from "../../../packages/protocol";
import { useText } from "../state";

export function DailyQuotaNotice({state,compact=false,children}: {
  state?: DailyQuotaState; compact?: boolean; children?: ReactNode;
}) {
  const t=useText();
  if (!state?.blocked)return null;
  return <div className="daily-quota-notice" role="status">
    <span>{t("rate.daily_tokens")}</span>
    {state.reset_local && <span>{t("rate.daily_tokens_reset",{time:state.reset_local})}</span>}
    {!compact && <>
      {state.current_limit!=null && <span>{t("rate.daily_tokens_limit",{limit:state.current_limit})}</span>}
      <span>{t("rate.daily_tokens_cache")}</span>
      <span>{t("rate.daily_quota_gift_note")}</span>
    </>}
    {children}
  </div>;
}
