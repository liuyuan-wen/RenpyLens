import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { call, subscribe } from "../../api";
import type { TextPage } from "../../domain";
import type { ViewState } from "./view";

/** Save and preview one selected text, keeping pending IME edits and versions intact. */
export function useTextEditor(
  currentView: RefObject<ViewState>,
  update: (patch: Partial<ViewState>) => void,
) {
  const query = useQueryClient();
  const [saveError, setSaveError] = useState("");
  const saveTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const saveFlight = useRef<Promise<boolean> | null>(null);
  const composing = useRef(false);
  const [retranslationPreview, setRetranslationPreview] = useState<{
    entryId: string;
    text: string;
  } | null>(null);
  const retranslation = useRef<{ id: string; off?: () => void } | null>(null);
  useEffect(
    () => () => {
      retranslation.current?.off?.();
      retranslation.current = null;
    },
    [],
  );
  const flushTranslation = useCallback((): Promise<boolean> => {
    clearTimeout(saveTimer.current);
    if (saveFlight.current) return saveFlight.current;
    saveFlight.current = (async () => {
      setSaveError("");
      try {
        while (true) {
          const { selected, draft } = currentView.current;
          if (!selected || draft === selected.translation) return true;
          if (composing.current) return false;
          const saved = await call("texts.save", {
            game_id: selected.game_id,
            target_lang: selected.target_lang,
            source: selected.source,
            id: selected.id,
            translation: draft,
            expected_version: selected.version,
            ...(selected.interface_name?.linked
              ? { expected_name_revision: selected.interface_name.linked.revision }
              : {}),
          });
          update({
            selected: saved,
            ...(currentView.current.draft === draft ? { draft: saved.translation } : {}),
          });
          query.setQueriesData<TextPage>(
            { queryKey: ["texts", saved.game_id, saved.target_lang] },
            (page) =>
              page && {
                ...page,
                entries: page.entries.map((entry) =>
                  entry.id === saved.id ? saved : entry,
                ),
              },
          );
          void query.invalidateQueries({
            queryKey: ["texts", saved.game_id, saved.target_lang],
          });
          if (saved.interface_name?.linked) {
            void query.invalidateQueries({ queryKey: ["characters", saved.game_id] });
          }
        }
      } catch (err) {
        setSaveError(String(err));
        update({ tab: currentView.current.textTab ?? (currentView.current.tab === "interface" ? "interface" : "translation") });
        return false;
      }
    })().finally(() => {
      saveFlight.current = null;
    });
    return saveFlight.current;
  }, [query, update]);
  const retranslate = async (refresh: () => Promise<unknown>) => {
    if (!(await flushTranslation())) return;
    const entry = currentView.current.selected;
    if (!entry) return;
    const request = {
      id: crypto.randomUUID(),
      off: undefined as (() => void) | undefined,
    };
    retranslation.current = request;
    try {
      request.off = await subscribe((...[method, params]) => {
        if (
          method !== "retranslation_progress" ||
          retranslation.current !== request
        )
          return;
        const event = params;
        const selected = currentView.current.selected;
        if (
          event.request_id === request.id &&
          selected?.id === entry.id &&
          event.game_id === entry.game_id &&
          event.target_lang === entry.target_lang &&
          event.id === entry.id
        ) {
          setRetranslationPreview(
            event.state === "reset"
              ? null
              : { entryId: entry.id, text: event.text },
          );
        }
      });
      if (retranslation.current !== request) return;
      const translated = await call("texts.retranslate", {
        game_id: entry.game_id,
        target_lang: entry.target_lang,
        source: entry.source,
        id: entry.id,
        expected_version: entry.version,
        ...(entry.interface_name?.linked
          ? { expected_name_revision: entry.interface_name.linked.revision }
          : {}),
        request_id: request.id,
      });
      if (
        retranslation.current === request &&
        currentView.current.selected?.id === entry.id
      ) {
        update({ selected: translated, draft: translated.translation });
      }
      await refresh();
    } finally {
      request.off?.();
      if (retranslation.current === request) {
        retranslation.current = null;
        setRetranslationPreview(null);
      }
    }
  };
  return {
    saveError,
    saveTimer,
    composing,
    retranslationPreview,
    flushTranslation,
    retranslate,
  };
}
