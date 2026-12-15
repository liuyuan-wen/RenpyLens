import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { BuiltinKeyInfo } from "../../../packages/protocol";
import type { InitialState } from "../domain";
import { call } from "../api";
import { capabilityProvider } from "../features/availability";
import { applicationKey, dailyQuotaKey, useText } from "../state";
import { Button, Dialog } from "../ui";

type Info = Partial<BuiltinKeyInfo>;
const free = (info: Info) => info.plan === "free" || info.is_hwid_key;
const savedKey = (data?: InitialState) =>
  String(data?.settings.builtin_api_key ?? "").trim();

async function reminderId(key: string) {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(key),
  );
  return (
    "builtin-expiry:" +
    Array.from(new Uint8Array(digest, 0, 16), (byte) =>
      byte.toString(16).padStart(2, "0"),
    ).join("")
  );
}

// Keep the latest notified period per credential, including when switching back.
// An error event has no deadline. Bind the first subsequent expiry to that notice.
function claimExpiry(id: string, expiresAt?: string | null) {
  const previous = localStorage.getItem(id);
  const deadline = Date.parse(expiresAt ?? "");
  if (!Number.isFinite(deadline)) {
    if (previous !== null) return false;
    localStorage.setItem(id, "pending");
    return true;
  }
  if (previous !== null && Number(previous) >= deadline) return false;
  localStorage.setItem(id, String(deadline));
  return previous !== "pending";
}

export function useBuiltinExpiry(
  data: InitialState | undefined,
  separate: boolean,
) {
  const query = useQueryClient();
  const [shownFor, setShownFor] = useState("");
  const [signal, setSignal] = useState<{ key?: string }>();
  const handled = useRef<typeof signal>(undefined);
  const onExpired = useCallback(() => {
    const snapshot = query.getQueryData<InitialState>(applicationKey);
    setSignal({ key: snapshot && savedKey(snapshot) });
  }, [query]);
  const key = savedKey(data);
  const ready = !!data;
  const info = data?.settings.builtin_key_info as Info | undefined;
  const eligible = !separate && !!key && !free(info ?? {});
  const provider = capabilityProvider(data, "builtin.channel");
  const generation = provider && provider.plugin_id + ":" + provider.generation;
  const state = info?.state;
  const expiresAt = info?.expires_at;

  useEffect(() => {
    if (!ready) return;
    if (!eligible || (signal?.key !== undefined && signal.key !== key)) {
      handled.current = signal;
    }
    setShownFor((previous) => (eligible && previous === key ? previous : ""));
    if (!eligible) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const runtime = signal && signal !== handled.current;
    // Core events can replace the cache before React commits the next render.
    const current = () => {
      const snapshot = query.getQueryData<InitialState>(applicationKey);
      const latest = snapshot?.settings.builtin_key_info as Info | undefined;
      return (
        !cancelled &&
        savedKey(snapshot) === key &&
        !free(latest ?? {}) &&
        latest?.state === state &&
        latest?.expires_at === expiresAt
      );
    };
    const check = async (id: string) => {
      if (!current()) return;
      if (runtime) {
        handled.current = signal;
        if (!claimExpiry(id, expiresAt)) return;
        setShownFor(key);
        void query.invalidateQueries({ queryKey: dailyQuotaKey });
      }
      // Share the Services page request. The daily quota has no membership fields.
      let result: Info = { state, expires_at: expiresAt };
      if (generation) {
        try {
          const verified = await query.fetchQuery({
            queryKey: ["builtin-key-info", key, generation],
            queryFn: () => call("translation.key_info"),
            retry: false,
            staleTime: 0,
          });
          if (verified?.state) result = verified;
        } catch {
          // Offline, only an explicit expired state is sufficient.
        }
      }
      if (!current() || free(result)) return;
      if (result.state === "expired" && claimExpiry(id, result.expires_at))
        setShownFor(key);
    };
    const schedule = (id: string) => {
      if (!current()) return;
      // A legacy date without a time includes the entire UTC day.
      const deadline =
        Date.parse(expiresAt ?? "") +
        (/^\d{4}-\d{2}-\d{2}$/.test(expiresAt ?? "") ? 86_400_000 : 0);
      const wait = deadline - Date.now();
      if (
        runtime ||
        state === "expired" ||
        !state ||
        (state === "active" && wait <= 0)
      ) {
        void check(id);
      } else if (state === "active" && wait > 0) {
        // A confirmed future lease after an undated error re-arms the reminder.
        if (localStorage.getItem(id) === "pending") localStorage.removeItem(id);
        if (generation)
          timer = setTimeout(() => schedule(id), Math.min(wait, 2_147_483_647));
      }
    };
    void reminderId(key).then(schedule);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [ready, eligible, key, generation, state, expiresAt, signal, query]);

  return {
    open: eligible && shownFor === key,
    close: () => setShownFor(""),
    onExpired,
  };
}

export function BuiltinExpiryDialog({
  open,
  onClose,
  onServices,
}: {
  open: boolean;
  onClose: () => void;
  onServices: () => void;
}) {
  const t = useText();
  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        if (!value) onClose();
      }}
      className="builtin-expiry-dialog"
      title={t("membership.expiry_title")}
      description={t("membership.expiry_message")}
      footer={
        <>
          <Button onClick={onClose}>{t("membership.acknowledge")}</Button>
          <Button
            variant="primary"
            onClick={() => {
              onClose();
              onServices();
            }}
          >
            {t("membership.open_services")}
          </Button>
        </>
      }
    >
      {null}
    </Dialog>
  );
}
