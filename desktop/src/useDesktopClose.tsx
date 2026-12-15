import { createContext, useRef, useState, type RefObject } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { call, native } from "./api";
import { useApplication, useSettings, useText } from "./state";
import { Button, Checkbox, Dialog, ErrorState, Field, Select } from "./ui";
import type { InitialState, Settings, TextEntry } from "./domain";

export type CloseIntent = "close" | "quit" | "replace";
type Draft = { selected: TextEntry; draft: string };
type Phase = "idle" | "request" | "choice" | "confirm" | "exiting";
export const UpdateApplyContext = createContext<((jobId: string) => Promise<void>) | null>(null);

/** Window hiding never enters the application's shutdown/session handoff path. */
export function useDesktopClose({
  separate,
  disconnected,
  workbenchFlush,
  notify,
}: {
  separate: boolean;
  disconnected: boolean;
  workbenchFlush: RefObject<(() => Promise<boolean>) | null>;
  notify: (message: string) => void;
}) {
  const { data } = useApplication(),
    settings = useSettings(),
    query = useQueryClient(),
    t = useText();
  const phase = useRef<Phase>("idle"),
    intent = useRef<CloseIntent>("quit"),
    closeDraft = useRef<Draft | null>(null);
  const [choiceOpen, setChoiceOpen] = useState(false),
    [confirmOpen, setConfirmOpen] = useState(false),
    [choice, setChoice] = useState<"tray" | "quit">("tray"),
    [remember, setRemember] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");

  const save = async () => {
    if (workbenchFlush.current && !(await workbenchFlush.current()))
      throw new Error(t("desktop.close.save_failed"));
    return !data || disconnected || (await settings.flush());
  };
  const hide = async () => {
    const status = await native.window("tray_status");
    if (!status.available) throw new Error(t("desktop.tray.unavailable"));
    if (!(await save())) return false;
    if (disconnected && Object.keys(settings.drafts).length)
      throw new Error(t("desktop.close.save_failed"));
    await native.window("hide_main");
    return true;
  };
  const finish = async (saveDraft = false) => {
    if (phase.current === "exiting") return;
    phase.current = "exiting";
    setBusy(true);
    setError("");
    try {
      if (!disconnected && !(await save())) {
        phase.current = "confirm";
        setConfirmOpen(true);
        return;
      }
      let saved: TextEntry | null = null;
      const draft = closeDraft.current;
      if (saveDraft && draft) {
        const entry = draft.selected;
        saved = await call("texts.save", {
          game_id: entry.game_id,
          target_lang: entry.target_lang,
          source: entry.source,
        id: entry.id,
          translation: draft.draft,
          expected_version: entry.version,
        });
      }
      if (intent.current === "replace") {
        const view = await native.window("workbench_ready");
        const transferred = { ...view };
        if (draft) {
          transferred.selected = saved ?? draft.selected;
          transferred.draft = saved?.translation ?? draft.selected.translation;
        }
        await call("instance.prepare", { view: transferred });
        await native.window("replace");
      } else {
        if (data && !disconnected) await call("shutdown");
        await native.window("quit");
      }
    } catch (err) {
      setError(String(err));
      phase.current = "confirm";
      setConfirmOpen(true);
      await native.window("show_main");
    } finally {
      setBusy(false);
    }
  };
  const beginQuit = async (nextIntent: CloseIntent) => {
    intent.current = nextIntent;
    await native.window("show_main");
    if (!disconnected && !(await save())) return false;
    const stored = await native.window("workbench_ready");
    closeDraft.current =
      stored?.selected && stored.draft !== stored.selected.translation
        ? { selected: stored.selected, draft: stored.draft || "" }
        : null;
    const task = query.getQueryData<InitialState>(["application"])?.task;
    if (
      closeDraft.current ||
      (disconnected && Object.keys(settings.drafts).length) ||
      (task && ["running", "cancelling"].includes(task.state))
    ) {
      phase.current = "confirm";
      setConfirmOpen(true);
    } else await finish();
    return true;
  };
  const requestClose = async (nextIntent: CloseIntent = "close") => {
    if (
      phase.current !== "idle" &&
      !(phase.current === "choice" && nextIntent !== "close")
    )
      return;
    phase.current = "request";
    setBusy(true);
    setError("");
    try {
      if (separate && nextIntent === "close") {
        if (await save()) await native.window("dock_workbench");
        return;
      }
      if (nextIntent !== "close") {
        setChoiceOpen(false);
        await beginQuit(nextIntent);
        return;
      }
      if (data && !disconnected && !(await settings.flush())) return;
      const action =
        (query.getQueryData<InitialState>(["application"]) ?? data)?.settings
          .close_action || "ask";
      if (action === "ask") {
        setChoice("tray");
        setRemember(false);
        setChoiceOpen(true);
        phase.current = "choice";
      } else if (action === "tray") await hide();
      else await beginQuit("quit");
    } catch (err) {
      notify(String(err));
      await native.window("show_main");
    } finally {
      if (phase.current === "request") phase.current = "idle";
      setBusy(false);
    }
  };
  const choose = async () => {
    if (phase.current !== "choice") return;
    phase.current = "request";
    setBusy(true);
    setError("");
    let completed = false;
    try {
      if (remember) {
        if (!(await settings.flush())) return;
        // A rejected confirmation must not leave a choice queued for a later save.
        const result = await call("settings.patch", {
          fields: { close_action: choice },
        });
        query.setQueryData<InitialState>(["application"], (old) =>
          old ? { ...old, settings: result.values } : old,
        );
      }
      completed = choice === "tray" ? await hide() : await beginQuit("quit");
      if (completed) setChoiceOpen(false);
    } catch (err) {
      setError(String(err));
    } finally {
      if (phase.current === "request")
        phase.current = completed ? "idle" : "choice";
      setBusy(false);
    }
  };
  const cancelChoice = (open: boolean) => {
    if (busy) return;
    setChoiceOpen(open);
    if (!open) phase.current = "idle";
  };
  const cancelConfirm = (open: boolean) => {
    if (busy) return;
    setConfirmOpen(open);
    if (!open) phase.current = "idle";
  };
  const draft = closeDraft.current;
  const dialogs = (
    <>
      <Dialog
        open={choiceOpen}
        onOpenChange={cancelChoice}
        title={t("desktop.close.title")}
        className="close-behavior-dialog"
        footer={
          <>
            <Button disabled={busy} onClick={() => cancelChoice(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              variant="primary"
              disabled={busy}
              onClick={() => void choose()}
            >
              {t("common.confirm")}
            </Button>
          </>
        }
      >
        <Field label={t("desktop.close.action")}>
          <Select
            label={t("desktop.close.action")}
            value={choice}
            onChange={(value) => setChoice(value as "tray" | "quit")}
            disabled={busy}
            options={["tray", "quit"].map((value) => ({
              value,
              label: t(`desktop.close.${value}`),
            }))}
          />
        </Field>
        <label className="close-remember">
          <Checkbox
            checked={remember}
            disabled={busy || !data || disconnected}
            onChange={(event) => setRemember(event.target.checked)}
          />
          {t("desktop.close.remember")}
        </label>
        {(error || settings.error) && (
          <ErrorState message={error || settings.error} />
        )}
      </Dialog>
      <Dialog
        open={confirmOpen}
        onOpenChange={cancelConfirm}
        title={t(
          intent.current === "replace"
            ? "desktop.replacing"
            : "desktop.close.quit",
        )}
        description={t(
          draft || (disconnected && Object.keys(settings.drafts).length)
            ? "desktop.close_unsaved"
            : "desktop.close_task",
        )}
        footer={
          <>
            <Button disabled={busy} onClick={() => cancelConfirm(false)}>
              {t("common.cancel")}
            </Button>
            <Button disabled={busy} onClick={() => void finish()}>
              {t(draft ? "common.discard" : "desktop.close.quit")}
            </Button>
            {draft && !disconnected && (
              <Button
                variant="primary"
                disabled={busy}
                onClick={() => void finish(true)}
              >
                {t("workbench.save_translation")}
              </Button>
            )}
          </>
        }
      >
        {(error || settings.error) && (
          <ErrorState message={error || settings.error} />
        )}
      </Dialog>
    </>
  );
  const applyUpdate = async (jobId: string) => {
    if (phase.current !== "idle" || separate || disconnected || !data)
      throw new Error(t("desktop.close.save_failed"));
    phase.current = "request";
    try {
      if (!(await save())) throw new Error(t("desktop.close.save_failed"));
      // The existing save-request handshake includes the detached workbench.
      try { await native.window("update_save", {}); }
      catch { throw new Error(t("desktop.close.save_failed")); }
      const stored = await native.window("workbench_ready");
      if (stored?.selected && stored.draft !== stored.selected.translation) {
        const entry = stored.selected;
        await call("texts.save", { game_id: entry.game_id, target_lang: entry.target_lang,
          source: entry.source, id: entry.id, translation: stored.draft || "", expected_version: entry.version });
      }
      await call("updates.apply", { job_id: jobId });
      phase.current = "exiting";
    } finally {
      if (phase.current === "request") phase.current = "idle";
    }
  };
  return { requestClose, applyUpdate, dialogs };
}
