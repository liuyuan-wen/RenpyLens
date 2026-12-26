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
  const editorId = useRef<string | null>(null);
  if (editorId.current === null) editorId.current = crypto.randomUUID();
  const revision = useRef(0);
  const editRevision = useRef(0);
  const focused = useRef(false);
  const mounted = useRef(true);
  type Entry = NonNullable<ViewState["selected"]>;
  type Presence = Pick<Entry, "game_id" | "target_lang" | "id" | "version">;
  const active = useRef<(Presence & { dirty: boolean; editing: boolean }) | null>(null);

  const report = useCallback((entry: Presence, dirty: boolean, editing: boolean, force = false) => {
    const { game_id, target_lang, id, version } = entry;
    const previous = active.current;
    const nextRevision = ++revision.current;
    if (!force && previous?.game_id === game_id && previous.target_lang === target_lang &&
        previous.id === id && previous.version === version &&
        previous.dirty === dirty && previous.editing === editing) return;
    active.current = dirty || editing ? { game_id, target_lang, id, version, dirty, editing } : null;
    void call("texts.draft_state", {
      game_id, target_lang, id, expected_version: version, editor_id: editorId.current!,
      revision: nextRevision, dirty, editing,
    }).catch(() => {
      // The next focus or ready event republishes the current state.
    });
  }, []);

  useEffect(() => {
    mounted.current = true;
    const resync = () => {
      const row = active.current;
      if (mounted.current && row) report(row, row.dirty, row.editing, true);
    };
    const subscription = subscribe((...[method]) => {
      if (method === "ready") resync();
    }).catch(() => undefined);
    window.addEventListener("focus", resync);
    return () => {
      mounted.current = false;
      window.removeEventListener("focus", resync);
      void subscription.then((off) => off?.());
      const row = active.current ?? currentView.current.selected;
      if (row) report(row, false, false);
    };
  }, [currentView, report]);

  // Restored drafts and selection changes may arrive without a DOM input event.
  const { selected, draft } = currentView.current;
  useEffect(() => {
    const previous = active.current;
    if (!selected) {
      focused.current = false;
      if (previous) report(previous, false, false);
    } else if (draft !== selected.translation || focused.current || previous) {
      report(selected, composing.current || draft !== selected.translation ||
        (!!saveFlight.current && !!previous?.dirty), focused.current);
    }
  }, [selected, draft, report]);

  const focusTranslation = () => {
    focused.current = true;
    const { selected, draft } = currentView.current;
    if (selected) report(selected, !!active.current?.dirty || draft !== selected.translation, true, true);
  };
  const markInput = (editing = true) => {
    editRevision.current++;
    focused.current = editing;
    const { selected } = currentView.current;
    if (selected) report(selected, true, editing);
  };
  const changeTranslation = (draft: string) => {
    markInput();
    update({ draft });
  };
  const startComposition = () => {
    composing.current = true;
    clearTimeout(saveTimer.current);
    markInput();
  };
  const endComposition = (draft: string) => {
    composing.current = false;
    markInput(focused.current);
    update({ draft });
    clearTimeout(saveTimer.current);
    if (focused.current) {
      saveTimer.current = setTimeout(() => void flushTranslation(), 600);
    } else {
      void flushTranslation();
    }
  };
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
    if (composing.current) return Promise.resolve(false);
    saveFlight.current = (async () => {
      setSaveError("");
      try {
        let newerEdit = false;
        while (true) {
          const { selected, draft } = currentView.current;
          if (!selected) return true;
          if (composing.current) return false;
          if (!newerEdit && draft === selected.translation) {
            if (mounted.current && active.current?.dirty)
              report(selected, false, focused.current);
            return true;
          }
          const savingRevision = editRevision.current;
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
          const current = currentView.current.selected;
          if (current?.id !== selected.id || current.game_id !== selected.game_id ||
              current.target_lang !== selected.target_lang) return false;
          // Even if the text changed back, this response belongs to the earlier edit.
          newerEdit = savingRevision !== editRevision.current || currentView.current.draft !== draft;
          update({
            selected: saved,
            ...(newerEdit ? {} : { draft: saved.translation }),
          });
          if (mounted.current) report(saved, newerEdit, focused.current);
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
  }, [query, update, currentView, report]);
  const blurTranslation = () => {
    focused.current = false;
    const { selected, draft } = currentView.current;
    if (selected) report(selected, !!active.current?.dirty || draft !== selected.translation, false);
    return flushTranslation();
  };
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
    focusTranslation,
    changeTranslation,
    startComposition,
    endComposition,
    blurTranslation,
    saveError,
    saveTimer,
    composing,
    retranslationPreview,
    flushTranslation,
    retranslate,
  };
}
