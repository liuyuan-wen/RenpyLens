import { useState } from "react";
import type {
  CommandParams,
  GameCleanupOptions,
} from "../../../packages/protocol";
import { useApplication, useSettings, useText } from "../state";
import { Button, Dialog, ErrorState, Field, Switch } from "../ui";

type DeleteOptions = Required<Omit<CommandParams["games.delete"], "game_id">>;

export default function DeleteGameDialog({
  name,
  count,
  busy,
  error,
  onClose,
  onConfirm,
  playerRecords = false,
}: {
  name?: string;
  count?: number;
  busy: boolean;
  error: string;
  onClose: () => void;
  onConfirm: (options: DeleteOptions) => void;
  playerRecords?: boolean;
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
            {t("workbench.delete_confirm")}
          </Button>
        </>
      }
    >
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
