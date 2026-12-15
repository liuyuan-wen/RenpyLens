import { useState } from "react";
import type {
  GameCleanupOptions,
} from "../../../packages/protocol";
import { Loader2 } from "lucide-react";
import type { CleanupOptions as DeleteOptions, CleanupFeedback } from "../features/game-cleanup";
import { useApplication, useSettings, useText } from "../state";
import { Button, Dialog, ErrorState, Field, Switch } from "../ui";

export default function DeleteGameDialog({
  name,
  count,
  busy,
  error,
  onClose,
  onConfirm,
  playerRecords = false,
  feedback,
  onStop,
}: {
  name?: string;
  count?: number;
  busy: boolean;
  error: string;
  onClose: () => void;
  onConfirm: (options: DeleteOptions) => void;
  playerRecords?: boolean;
  feedback?: CleanupFeedback;
  onStop?: () => void;
}) {
  const t = useText();
  const { data } = useApplication();
  const { drafts, patch } = useSettings();
  const translationOptions: GameCleanupOptions = {
    delete_translations: true,
    delete_manual: false,
    delete_characters: true,
    ...((drafts.game_cleanup_options ?? data?.settings.game_cleanup_options) as
      GameCleanupOptions | undefined),
  };
  const [otherOptions, setOtherOptions] = useState({
    uninstall_hook: true,
    remove_from_library: false,
  });
  const options: DeleteOptions = { ...translationOptions, ...otherOptions };
  const translationSwitch = (
    key: keyof GameCleanupOptions,
    label: string,
    hint?: string,
  ) => (
    <Field label={t(label)} hint={hint && t(hint)}>
      <Switch
        label={t(label)}
        checked={translationOptions[key]}
        disabled={busy}
        onChange={(value) =>
          patch(
            "game_cleanup_options",
            {
              ...translationOptions,
              [key]: value,
            },
            true,
          )
        }
      />
    </Field>
  );
  return (
    <Dialog
      open
      className="delete-game-dialog"
      dismissible={!busy}
      onOpenChange={(open) => {
        if (!open && !busy) onClose();
      }}
      title={t(
        count === undefined ? "workbench.delete_game" : "library.delete_all",
      )}
      description={t(
        count === undefined
          ? "workbench.delete_game_options_confirm"
          : "library.delete_all_confirm",
        { name: name || "", count: count || 0 },
      )}
      footer={
        <>
          <Button disabled={busy} onClick={onClose}>
            {t("common.cancel")}
          </Button>
          {busy && onStop && feedback && feedback.batch.total > 1 && (
            <Button disabled={feedback.stopRequested} onClick={onStop}>
              {t("cleanup.stop_after_current")}
            </Button>
          )}
          <Button
            variant="danger"
            disabled={busy}
            onClick={() =>
              onConfirm({
                ...options,
                delete_manual:
                  options.delete_translations && options.delete_manual,
                delete_characters:
                  options.delete_translations && options.delete_characters,
              })
            }
          >
            {t(busy ? "cleanup.running" : "workbench.delete_confirm")}
          </Button>
        </>
      }
    >
      {(busy || feedback?.stopped || feedback?.unknown || feedback?.progress?.state === "failed") && (
        <div className="cleanup-feedback" role="status" aria-live="polite" aria-busy={busy}>
          {busy && <Loader2 size={16} className="spin" aria-hidden="true" />}
          <div>
            <p>{feedback?.uncertain ? t("cleanup.unconfirmed")
              : feedback?.unknown ? t("cleanup.unknown")
              : feedback?.stopped ? t("cleanup.stopped", { current: feedback.batch.completed, total: feedback.batch.total })
              : feedback?.progress?.state === "failed"
                ? t("cleanup.failed", { stage: t(`cleanup.${feedback.progress.phase}`) })
                : t(`cleanup.${feedback?.progress?.phase || "preparing"}`)}</p>
            {feedback && feedback.batch.total > 1 && !feedback.stopped && (
              <p className="muted">{t("cleanup.works", {
                current: Math.min(feedback.batch.completed + 1, feedback.batch.total), total: feedback.batch.total,
              })}</p>
            )}
            {feedback?.progress && feedback.progress.total > 1 && (
              <p className="muted">{t("cleanup.versions", {
                current: feedback.progress.current, total: feedback.progress.total,
              })}</p>
            )}
            {feedback && feedback.elapsed >= 2 && (
              <p className="muted">{t("cleanup.elapsed", { seconds: feedback.elapsed })}</p>
            )}
          </div>
        </div>
      )}
      <div className="delete-game-options">
        <div className="delete-game-translations">
          {translationSwitch(
            "delete_translations",
            "workbench.delete_translations",
          )}
          {options.delete_translations && (
            <div
              className="delete-game-suboptions"
              role="group"
              aria-label={t("workbench.delete_translations")}
            >
              {translationSwitch(
                "delete_characters",
                "workbench.delete_characters",
              )}
              {translationSwitch(
                "delete_manual",
                "workbench.delete_manual",
                "workbench.delete_manual_tip",
              )}
            </div>
          )}
        </div>
        {(
          [
            ["uninstall_hook", "workbench.delete_hook"],
            ["remove_from_library", "workbench.remove_from_library"],
          ] as const
        ).map(([key, label]) => (
          <Field key={key} label={t(label)}>
            <Switch
              label={t(label)}
              checked={options[key]}
              disabled={busy}
              onChange={(value) =>
                setOtherOptions((current) => ({ ...current, [key]: value }))
              }
            />
          </Field>
        ))}
      </div>
      {error && <ErrorState message={error} />}
      {playerRecords && options.remove_from_library && (
        <p>{t("details.delete_records")}</p>
      )}
    </Dialog>
  );
}
