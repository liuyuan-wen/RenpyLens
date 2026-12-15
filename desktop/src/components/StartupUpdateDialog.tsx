import { useContext, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight } from "lucide-react";
import type { CommandResults } from "../../../packages/protocol";
import type { InitialState } from "../domain";
import { call, native, updateReason } from "../api";
import {
  mergeUpdateStatus,
  updateOfferKey,
  useApplication,
  useText,
  useUpdateStatus,
} from "../state";
import { UpdateApplyContext } from "../useDesktopClose";
import { Button, Dialog, ErrorState } from "../ui";

type Offer = CommandResults["updates.online_check"];

function formatUpdateSize(bytes: number, locale = "en-US") {
  const unit = bytes >= 1024 ** 2 ? "MiB" : bytes >= 1024 ? "KiB" : "B";
  const divisor = unit === "MiB" ? 1024 ** 2 : unit === "KiB" ? 1024 : 1;
  return `${new Intl.NumberFormat(locale.replace("_", "-"), { maximumFractionDigits: 1 }).format(bytes / divisor)} ${unit}`;
}

function actionableOffer(value: Offer | undefined): value is Offer {
  if (!value) return false;
  if (value.status === "available") return true;
  return (
    value.status === "manual_only" &&
    Boolean(value.target_version) &&
    value.reason !== "source_mode"
  );
}

export function useStartupUpdate(
  data: InitialState | undefined,
  separate: boolean,
) {
  const query = useQueryClient();
  const [open, setOpen] = useState(false);
  const checked = useRef(false);
  const ready = Boolean(data);

  useEffect(() => {
    if (!ready || separate || checked.current) return;
    checked.current = true;
    let cancelled = false;
    void call("updates.online_check")
      .then((value) => {
        if (cancelled || !actionableOffer(value)) return;
        query.setQueryData<Offer>(updateOfferKey, value);
        setOpen(true);
      })
      .catch(() => {
        // Silent on startup network or offline errors.
      });
    return () => {
      cancelled = true;
    };
  }, [ready, separate, query]);

  return {
    open,
    close: () => setOpen(false),
  };
}

export function StartupUpdateDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const t = useText();
  const { data } = useApplication();
  const query = useQueryClient();
  const status = useUpdateStatus().data;
  const { data: offer } = useQuery<Offer>({
    queryKey: updateOfferKey,
    queryFn: () => call("updates.online_check"),
    enabled: false,
  });
  const applyUpdate = useContext(UpdateApplyContext);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const autoApplyJob = useRef("");
  const appliedJob = useRef("");

  const active = Boolean(
    status &&
      ["downloading", "verifying", "staging", "cancelling", "applying"].includes(
        status.phase,
      ),
  );
  const ready = status?.phase === "ready";
  const reason =
    error ||
    (status?.reason === "cancelled" ? undefined : status?.reason) ||
    offer?.reason;
  const kind = status?.kind ?? offer?.preferred_kind ?? "full";
  const pkg = offer?.packages.find((item) => item.kind === kind);
  const summary = (
    offer?.notes_summary?.[data?.locale || ""] ??
    offer?.notes_summary?.default ??
    ""
  ).slice(0, 4096);
  const size = (value: number) => formatUpdateSize(value, data?.locale);

  const run = async (operation: () => Promise<unknown>) => {
    setPending(true);
    setError("");
    try {
      await operation();
    } catch (err) {
      setError(updateReason(err));
    } finally {
      setPending(false);
    }
  };

  useEffect(() => {
    if (
      !open ||
      !ready ||
      !status?.job_id ||
      !applyUpdate ||
      autoApplyJob.current !== status.job_id ||
      appliedJob.current === status.job_id
    ) {
      return;
    }
    appliedJob.current = status.job_id;
    void run(() => applyUpdate(status.job_id!));
  }, [open, ready, status?.job_id, applyUpdate]);

  if (!offer) return null;

  const start = (choice: "patch" | "full") =>
    run(async () => {
      if (!offer.offer_id) return;
      appliedJob.current = "";
      const next = await call("updates.download_start", {
        offer_id: offer.offer_id,
        kind: choice,
      });
      autoApplyJob.current = next.job_id || "";
      mergeUpdateStatus(query, next);
    });

  const cancel = () =>
    run(async () => {
      if (!status?.job_id) return;
      autoApplyJob.current = "";
      mergeUpdateStatus(
        query,
        await call("updates.cancel", { job_id: status.job_id }),
      );
    });

  const reasonKey = `desktop.update.reason.${reason}`;
  const reasonText =
    reason &&
    (t(reasonKey) !== reasonKey
      ? t(reasonKey)
      : reason === t("desktop.close.save_failed")
        ? reason
        : t("desktop.update.reason.unknown"));

  const version = offer.target_version || status?.target_version || "";

  let footer;
  if (active) {
    footer = (
      <>
        {status?.job_id && status.phase !== "applying" && (
          <Button
            disabled={pending || status.phase === "cancelling"}
            onClick={() => void cancel()}
          >
            {t("common.cancel")}
          </Button>
        )}
        <Button variant="ghost" onClick={onClose}>
          {t("common.close")}
        </Button>
      </>
    );
  } else if (ready && status?.job_id) {
    footer = (
      <>
        <Button onClick={onClose} disabled={pending}>
          {t("desktop.update.later")}
        </Button>
        <Button
          variant="primary"
          disabled={pending || !applyUpdate}
          onClick={() => void run(() => applyUpdate!(status.job_id!))}
        >
          {t("desktop.update.restart")}
        </Button>
      </>
    );
  } else if (offer.status === "available") {
    const fallbackFull = reason === "patch_base_changed";
    footer = (
      <>
        <Button onClick={onClose} disabled={pending}>
          {t("desktop.update.later")}
        </Button>
        <Button
          variant="primary"
          disabled={pending}
          onClick={() => void start(fallbackFull ? "full" : kind)}
        >
          {t(
            fallbackFull
              ? "desktop.update.download_full"
              : "desktop.update.update_now",
          )}
        </Button>
      </>
    );
  } else {
    footer = (
      <>
        <Button onClick={onClose}>{t("desktop.update.later")}</Button>
        <Button
          variant="primary"
          onClick={() => {
            onClose();
            void native.open(
              offer.release_url ||
                "https://github.com/liuyuan-wen/RenpyLens/releases/latest",
            );
          }}
        >
          {t("desktop.update.manual")}
          <ArrowUpRight size={14} />
        </Button>
      </>
    );
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        if (!value) onClose();
      }}
      className="startup-update-dialog"
      title={t("desktop.update_available", { version })}
      footer={footer}
    >
      <div className="online-update">
        {summary && <p className="update-notes">{summary}</p>}
        {offer.status === "available" && !active && !ready && pkg && (
          <p className="muted">
            {t(`desktop.update.${kind}`)} · {size(pkg.size)}
          </p>
        )}
        {active && status && (
          <div className="update-transfer">
            <p role="status" aria-live="polite">
              {t(`desktop.update.phase.${status.phase}`)}
            </p>
            <progress
              aria-label={t("desktop.update.progress")}
              max={status.total_bytes || 1}
              value={status.received_bytes}
            />
            <p className="muted">
              {t("desktop.update.bytes", {
                received: size(status.received_bytes),
                total: size(status.total_bytes),
              })}
            </p>
          </div>
        )}
        {ready && (
          <p role="status">{t("desktop.update.ready", { version })}</p>
        )}
        {reasonText && <ErrorState message={reasonText} />}
      </div>
    </Dialog>
  );
}
