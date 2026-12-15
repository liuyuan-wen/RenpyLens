import { PluginActions, PluginSections } from "../../../desktop/src/features/plugin-contributions";
import { PluginPanel } from "../../../desktop/src/features/plugins";
import { GameFontsPanel } from "../../../desktop/src/features/fonts";
import { capabilityProvider } from '../../../desktop/src/features/availability';
import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import {
  Search,
  ArrowUpRight,
  ArrowDownLeft,
  ScanText,
  Languages,
  Square,
  PackageOpen,
  RotateCw,
  Trash2,
  Eraser,
  Plus,
  UserRoundPlus,
  Copy,
} from "lucide-react";
import { call, native } from "../../../desktop/src/api";
import { useApplication, useText } from "../../../desktop/src/state";
import { useShortcutHandlers, useShortcutTitle } from "../../../desktop/src/shortcuts";
import type {
  Character,
  TextEntry,
  TextPage,
  Plugin,
  LibraryGame,
  Scope,
} from "../../../desktop/src/domain";
import { OpenConfigDirectoryButton } from "../../../desktop/src/components/OpenConfigDirectoryButton";
import { PageNavigation } from "../../../desktop/src/components/PageNavigation";
import DeleteGameDialog from "../../../desktop/src/components/DeleteGameDialog";
import { useGameCleanup } from "../../../desktop/src/features/game-cleanup";
import {
  CharacterPanel,
  CharacterFilterControl,
  CharacterSortControl,
  initialCharacterFilters,
  useCharacterProfiles,
  type CharacterPanelHandle,
  type CharacterSort,
} from "../../../desktop/src/components/CharacterPanel";
import {
  PageHeader,
  Button,
  Input,
  Textarea,
  Select,
  ManagedSelect,
  Dialog,
  Field,
  Empty,
  Loading,
  ErrorState,
  Switch,
  Menu,
} from "../../../desktop/src/ui";

import { initial, type ViewState } from "../../../desktop/src/features/workbench/view";
import { useTextEditor } from "../../../desktop/src/features/workbench/useTextEditor";
import { WorkbenchEntryRow, WorkbenchSplit } from "../../../desktop/src/features/workbench/WorkbenchSplit";
import type { CommandParams } from "../../../packages/protocol";
const TEXT_ROW_HEIGHT = 72;
const CURRENT_GAME = "@current";
const tabLabels = {
  translation: "characters.translation_tab",
  interface: "workbench.interface_tab",
  characters: "characters.title",
  fonts: "fonts.workbench_tab",
} satisfies Record<ViewState["tab"], string>;

function speakerInfo(entry: TextEntry, profiles?: Character[]) {
  const { speaker, character_id } = entry;
  const spelling = (profile: Character) => profile.display_name === speaker
    ? profile.translated_name
    : profile.aliases?.find((alias) => alias.source === speaker)?.translation;
  let profile = character_id
    ? profiles?.find((item) => item.character_id === character_id) ??
      profiles?.find((item) => item.variable_ids?.includes(character_id) || item.promoted_from === character_id)
    : undefined;
  if (!profile && speaker && (!character_id || character_id.startsWith("name:"))) {
    const matches = profiles?.filter((item) =>
      (!item.entity_type || item.entity_type === "person" || item.entity_type === "unknown") &&
      (item.display_name === speaker || item.aliases?.some((alias) => alias.source === speaker)),
    );
    if (matches?.length === 1) profile = matches[0];
  }
  const translated = profile && spelling(profile)?.trim();
  return { profile, label: translated ? `${speaker} · ${translated}` : speaker };
}

export default function Workbench({
  registerFlush,
}: {
  registerFlush?: (flush: (() => Promise<boolean>) | null) => void;
}) {
  const t = useText(),
    { data, refetch } = useApplication(),
    query = useQueryClient();
  const [view, setView] = useState<ViewState>(() => {
    try {
      return {
        ...initial,
        ...JSON.parse(sessionStorage.getItem("workbench") || "{}"),
      };
    } catch {
      return initial;
    }
  });
  const shortcutTitle = useShortcutTitle();
  const fontsAvailable=!!capabilityProvider(data,'fonts.adaptation');
  const availableTabs: ViewState["tab"][] = ["characters", "interface", "translation"];
  if (fontsAvailable) availableTabs.push("fonts");
  const searchInput = useRef<HTMLInputElement>(null);
  const translationInput = useRef<HTMLTextAreaElement>(null);
  const currentView = useRef(view);
  const update = useCallback((patch: Partial<ViewState>) => {
    currentView.current = { ...currentView.current, ...patch };
    setView(currentView.current);
  }, []);
  const resizePanes = useCallback((splitRatio: number) => update({ splitRatio }), [update]);
  const [characterSort, setCharacterSort] = useState<CharacterSort>(null);
  const [characterSearch, setCharacterSearch] = useState("");
  const [characterFilters, setCharacterFilters] = useState(initialCharacterFilters);
  const {
    saveError,
    saveTimer,
    composing,
    retranslationPreview,
    flushTranslation,
    retranslate,
  } = useTextEditor(currentView, update);
  const ready = useRef(false);
  const cleanup = useGameCleanup();
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [focusedCharacter, setFocusedCharacter] = useState<string | null>(null),
    [hydrated, setHydrated] = useState(false),
    [moving, setMoving] = useState(false),
    [cancellingTask, setCancellingTask] = useState<string | null>(null),
    [destructive, setDestructive] = useState<{
      kind: "clear" | "delete";
      gameId: string;
    } | null>(null),
    [includeManual, setIncludeManual] = useState(false),
    [includeNames, setIncludeNames] = useState(true);
  const list = useRef<HTMLDivElement>(null),
    detached =
      new URLSearchParams(location.search).get("window") === "workbench";
  const game = view.game || data?.scope.game_id || "";
  useEffect(() => {
    setCharacterSearch("");
    setCharacterFilters(initialCharacterFilters);
  }, [game]);
  const activeGame = useRef(game);
  activeGame.current = game;
  const selectCharacter = useCallback((characterId: string | null) => {
    if ((currentView.current.game || activeGame.current) === game)
      update({ characterId, game });
  }, [game, update]);
  const failures = useQuery({
    queryKey: ["translation-failures", game, data?.settings.target_lang],
    queryFn: () => call("tasks.failures"),
    enabled: Boolean(game && data?.scope.game_id === game),
  });
  const gameCapabilities =
    data?.game?.cache_id === game
      ? data.game.capabilities
      : data?.games.find((saved) => saved.game_id === game)?.capabilities;
  const canScan =
    !gameCapabilities ||
    gameCapabilities.offline_scan ||
    gameCapabilities.runtime_scan;
  const characterPanel = useRef<CharacterPanelHandle>(null);
  const flushCharacters = useCallback(async () => {
    const saved = (await characterPanel.current?.flush()) ?? true;
    if (!saved) update({ tab: "characters" });
    return saved;
  }, [update]);
  const flushWorkbench = useCallback(async () => {
    if (!(await flushTranslation()) || !(await flushCharacters())) return false;
    sessionStorage.setItem("workbench", JSON.stringify(currentView.current));
    try {
      await native.window("store_workbench", currentView.current);
      return true;
    } catch (err) {
      setError(String(err));
      return false;
    }
  }, [flushTranslation, flushCharacters]);
  useEffect(() => {
    registerFlush?.(flushWorkbench);
    return () => registerFlush?.(null);
  }, [registerFlush, flushWorkbench]);
  useEffect(() => {
    if (
      hydrated &&
      view.selected &&
      view.draft !== view.selected.translation &&
      !composing.current
    )
      saveTimer.current = setTimeout(() => void flushTranslation(), 600);
    return () => clearTimeout(saveTimer.current);
  }, [hydrated, view.selected, view.draft, flushTranslation]);
  useEffect(
    () => () => {
      if (ready.current) void flushTranslation();
    },
    [flushTranslation],
  );
  const characterTab = view.tab === "characters";
  const translationTab = view.tab === "translation";
  const interfaceTab = view.tab === "interface";
  const legacyArchive = translationTab && view.legacyArchive === true;
  const textLanguage = legacyArchive ? "" : data?.settings.target_lang;
  const speakerProfiles = useCharacterProfiles(game, translationTab);
  const textPanel = view.textTab ?? (interfaceTab ? "interface" : "translation");
  const textTab = translationTab || interfaceTab;
  const textCategory = legacyArchive ? undefined : textPanel === "interface" ? "interface" : "story";
  const [search, setSearch] = useState(view.search);
  useEffect(() => {
    const timer = setTimeout(() => setSearch(view.search), 250);
    return () => clearTimeout(timer);
  }, [view.search]);
  const textPage = (page: number, pattern: string, status: ViewState["status"]) => {
    const fields: Partial<CommandParams["texts.query"]> = textCategory === "interface"
      ? { entry_type: "interface", association: "unlinked" }
      : { entry_type: textCategory };
    return {
      queryKey: ["texts", game, textLanguage, page, pattern, status, fields.entry_type],
      queryFn: ({ signal }: { signal: AbortSignal }) => call("texts.query", {
        game_id: game,
        target_lang: textLanguage!,
        offset: page * 200,
        limit: 200,
        search: pattern,
        status,
        ...fields,
      }, { signal }),
    };
  };
  const texts = useQuery({
    ...textPage(view.page, search, view.status),
    enabled: Boolean(game && data),
    placeholderData: (previous, previousQuery) => {
      const [, oldGame, oldLanguage, , oldSearch, oldStatus, oldCategory] =
        previousQuery?.queryKey ?? [];
      return oldGame === game &&
        oldLanguage === textLanguage &&
        oldSearch === search &&
        oldStatus === view.status &&
        oldCategory === textCategory
        ? previous
        : undefined;
    },
    staleTime: 30 * 1000,
  });
  const archiveAvailable = translationTab && (legacyArchive || texts.data?.legacy_available);
  useEffect(() => {
    if (hydrated && translationTab && view.legacyArchive === undefined &&
        !view.selected && !search && !view.search && view.status === "all" &&
        !texts.isFetching && !texts.isPlaceholderData &&
        texts.data?.legacy_available && texts.data.total === 0)
      update({ legacyArchive: true, page: 0, scroll: 0 });
  }, [hydrated, translationTab, view.legacyArchive, view.selected, search, view.search, view.status,
      texts.isFetching, texts.isPlaceholderData, texts.data, update]);
  const library = useQuery({
    queryKey: ["library", "installations"],
    queryFn: () => call("games.library"),
    staleTime: 5 * 60 * 1000,
    enabled: Boolean(texts.data),
  });
  const gameVersions = new Map(
    library.data?.map((item) => [item.game_id, item.game_version]),
  );
  const plugins = useQuery({
    queryKey: ["plugins"],
    queryFn: () => call("plugins.list"),
  });
  const virtual = useVirtualizer({
    count: texts.data?.entries.length || 0,
    getScrollElement: () => list.current,
    estimateSize: () => TEXT_ROW_HEIGHT,
    overscan: 5,
    initialOffset: view.scroll,
  });
  const scrollAddress = (page: number, pattern: string, status: ViewState["status"]) =>
    JSON.stringify([game, textLanguage, textPanel, page, pattern, status]);
  const scrollScope = scrollAddress(view.page, view.search, view.status);
  const restoredScroll = useRef<string | null>(null);
  const shortcutScroll = useRef<{ scope: string; offset: number } | null>(null);
  useEffect(() => {
    if (
      texts.data &&
      !texts.isPlaceholderData &&
      list.current &&
      shortcutScroll.current?.scope === scrollScope
    ) {
      list.current.scrollTop = shortcutScroll.current.offset;
      restoredScroll.current = scrollScope;
      shortcutScroll.current = null;
      return;
    }
    if (
      !hydrated ||
      !texts.data ||
      texts.isPlaceholderData ||
      !list.current ||
      restoredScroll.current === scrollScope
    )
      return;
    list.current.scrollTop = restoredScroll.current === null ? view.scroll : 0;
    restoredScroll.current = scrollScope;
  }, [hydrated, texts.data, texts.isPlaceholderData, scrollScope, view.scroll]);
  useEffect(() => {
    if (!hydrated) return;
    if (view.tab === 'fonts' && !fontsAvailable) return;
    sessionStorage.setItem("workbench", JSON.stringify(view));
    void native.window("store_workbench", view).catch(() => {});
  }, [view, hydrated]);
  useEffect(()=>{
    if (!data || !hydrated || fontsAvailable || view.tab !== 'fonts') return;
    update({tab:textPanel});
    requestAnimationFrame(()=>document.getElementById(`workbench-tab-${textPanel}`)?.focus());
  },[data,hydrated,fontsAvailable,view.tab,textPanel,update]);
  useEffect(() => {
    let disposed = false;
    void native
      .window("workbench_ready")
      .then((state) => {
        if (disposed) return;
        if (state && typeof state === "object" && "selected" in state)
          update({ characterId: null, legacyArchive: undefined, ...state } as ViewState);
        ready.current = true;
        setHydrated(true);
      })
      .catch(() => {
        if (!disposed) {
          ready.current = true;
          setHydrated(true);
        }
      });
    return () => {
      disposed = true;
    };
  }, []);
  useEffect(() => {
    if (hydrated) {
      const frame = requestAnimationFrame(
        () => void native.window("workbench_received").catch(() => {}),
      );
      return () => cancelAnimationFrame(frame);
    }
  }, [hydrated]);
  useEffect(() => {
    if (texts.data?.entries) {
      for (const entry of query
        .getQueryCache()
        .findAll({ queryKey: ["texts"] })) {
        if (!entry.isActive() && Date.now() - entry.state.dataUpdatedAt > 60000)
          query.removeQueries({ queryKey: entry.queryKey, exact: true });
      }
    }
  }, [texts.data]);
  const previousInterfacePage = useRef<{ address: string; entries: TextEntry[] } | null>(null);
  const interfacePageAddress = scrollAddress(view.page, search, view.status);
  useEffect(() => {
    if (textPanel !== "interface" || !hydrated || !texts.data ||
        texts.isPlaceholderData || busy || composing.current) return;
    const prior = previousInterfacePage.current;
    previousInterfacePage.current = { address: interfacePageAddress, entries: texts.data.entries };
    const { selected, draft } = currentView.current;
    if (selected?.entry_type !== "interface" || draft !== selected.translation) return;
    const sameEntry = (entry: TextEntry) => entry.id === selected.id &&
      entry.game_id === selected.game_id && entry.target_lang === selected.target_lang;
    const latest = texts.data.entries.find(sameEntry);
    if (latest && (latest.version !== selected.version || latest.translation !== selected.translation)) {
      update({ selected: latest, draft: latest.translation });
    } else if (!latest && (selected.interface_name?.linked ||
        prior?.address === interfacePageAddress && prior.entries.some(sameEntry))) {
      update({ selected: null, draft: "" });
    }
  }, [textPanel, interfacePageAddress, texts.data, texts.isPlaceholderData, hydrated, busy, composing, update]);
  const run = async (operation: () => Promise<unknown>) => {
    setError("");
    setBusy(true);
    try {
      await operation();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  };
  const revealCharacter = (characterId: string, gameId: string) => {
    setCharacterSearch("");
    setCharacterFilters(initialCharacterFilters);
    setFocusedCharacter(characterId);
    update({ game: gameId, tab: "characters", characterId, selected: null, draft: "" });
  };
  const select = async (entry: TextEntry, located = false) => {
    if ((entry.game_id !== game || (located && entry.interface_name?.linked)) &&
        !(await flushCharacters())) return false;
    if (!(await flushTranslation())) return false;
    if (entry.game_id !== game)
      await call("texts.scope", { game_id: entry.game_id });
    if (located && entry.interface_name?.linked) {
      revealCharacter(entry.interface_name.linked.character_id, entry.game_id);
      return true;
    }
    const selected =
      currentView.current.selected?.id === entry.id
        ? currentView.current.selected
        : entry;
    const locatedTab = entry.entry_type === "interface" ? "interface" : "translation";
    update({
      game: entry.game_id,
      ...(entry.game_id !== game ? { characterId: null } : {}),
      selected,
      draft: selected.translation,
      ...(located
        ? {
            tab: locatedTab,
            textTab: locatedTab,
            legacyArchive: entry.target_lang === "",
            search: entry.source,
            status: "all",
            page: 0,
            scroll: 0,
          }
        : {}),
    });
    return true;
  };
  const selection = useRef(select);
  selection.current = select;
  const locateGame = useRef(
    async (_gameId: string, _tab: ViewState["tab"]) => {},
  );
  locateGame.current = async (gameId, tab) => {
    if (!(await flushWorkbench())) return;
    await call("texts.scope", { game_id: gameId });
    update({ ...initial, game: gameId, tab, textTab: tab === "interface" ? "interface" : "translation" });
    await refetch();
  };
  useEffect(() => {
    if (
      hydrated &&
      data &&
      view.game &&
      !data.games.some((item) => item.game_id === view.game)
    ) {
      clearTimeout(saveTimer.current);
      update({ ...initial, textTab: "translation" });
    }
  }, [hydrated, data?.games, view.game, update]);
  useEffect(() => {
    if (!hydrated) return;
    let disposed = false;
    let off: (() => void) | undefined;
    const locate = async () => {
      const entry = await native.window("take_workbench_location");
      if (entry && !disposed) {
        if ("source" in entry) await selection.current(entry, true);
        else await locateGame.current(entry.game_id, entry.tab);
      }
    };
    import("../../../desktop/src/api")
      .then(async ({ listenNative: listen }) => {
        const stop = await listen("workbench-located", () => {
          void locate().catch((err) => setError(String(err)));
        });
        if (disposed) {
          stop();
          return;
        }
        off = stop;
        await locate();
      })
      .catch(() => {});
    return () => {
      disposed = true;
      off?.();
    };
  }, [hydrated]);
  const changeGame = async (value: string) => {
    if (!(await flushTranslation()) || !(await flushCharacters())) return;
    await call("texts.scope", { game_id: value });
    setFocusedCharacter(null);
    update({ game: value, page: 0, selected: null, characterId: null, draft: "", scroll: 0, legacyArchive: undefined });
    await refetch();
  };
  const moveToNames = () =>
    run(async () => {
      if (!(await flushTranslation()) || !(await flushCharacters())) return;
      const entry = currentView.current.selected;
      if (entry?.entry_type !== "interface") return;
      const { character_id } = await call("texts.move_to_names", {
        game_id: entry.game_id,
        target_lang: entry.target_lang,
        id: entry.id,
        expected_version: entry.version,
      });
      if (currentView.current.selected?.id === entry.id && activeGame.current === entry.game_id)
        revealCharacter(character_id, entry.game_id);
      await Promise.all([
        query.invalidateQueries({ queryKey: ["texts", entry.game_id, entry.target_lang] }),
        query.invalidateQueries({ queryKey: ["characters", entry.game_id] }),
      ]);
    });
  const start = (
    kind: "scan" | "full_translate" | "retry_failed" | "plugin",
    options: Record<string, unknown> = {},
  ) =>
    run(async () => {
      if (!(await flushTranslation())) return;
      await call("texts.scope", { game_id: game });
      await call("tasks.start", {
        kind,
        options: { current_source: view.selected?.source || "", ...options },
      });
    });
  const transfer = () =>
    run(async () => {
      if (!(await flushWorkbench())) return;
      setMoving(true);
      try {
        await native.window(
          detached ? "dock_workbench" : "detach_workbench",
          currentView.current,
        );
      } finally {
        setMoving(false);
      }
    });
  const retranslateSelected = () =>
    run(() => retranslate(() => texts.refetch()));
  const switchArchive = () => run(async () => {
    if (!(await flushTranslation())) return;
    setSearch("");
    update({ legacyArchive: !legacyArchive, search: "", status: "all",
      page: 0, scroll: 0, selected: null, draft: "" });
  });
  const copyArchivedTranslation = () => run(async () => {
    const translation = currentView.current.draft;
    if (translation) await navigator.clipboard.writeText(translation);
  });
  const deleteSelected = () => run(async () => {
    if (!(await flushTranslation())) return;
    const entry = currentView.current.selected;
    if (!entry) return;
    await call('texts.delete', {game_id: entry.game_id, target_lang: entry.target_lang,
      id: entry.id, expected_version: entry.version});
    update({selected: null, draft: ''});
    await texts.refetch();
  });
  const changeTab = (tab: ViewState["tab"]) =>
    run(async () => {
      if (!(await flushWorkbench())) return;
      setFocusedCharacter(null);
      if ((tab === "translation" || tab === "interface") && tab !== textPanel) {
        setSearch("");
        update({ tab, textTab: tab, search: "", status: "all",
          page: 0, scroll: 0, selected: null, draft: "" });
      } else {
        update({ tab, textTab: textPanel });
      }
      document.querySelector<HTMLButtonElement>(`[data-tab="${tab}"]`)?.focus();
    });
  const movePage = (direction: number) =>
    run(async () => {
      if (!(await flushTranslation())) return;
      update({ page: currentView.current.page + direction, scroll: 0 });
    });
  const moveEntry = (direction: number) =>
    run(async () => {
      if (!(await flushTranslation())) return;
      const snapshot = currentView.current;
      let pageNumber = snapshot.page;
      const fetchPage = (page: number) =>
        query.fetchQuery({
          ...textPage(page, snapshot.search, snapshot.status),
          staleTime: 0,
        });
      let page = await fetchPage(pageNumber);
      const selected = page.entries.findIndex(
        (entry) => entry.id === snapshot.selected?.id,
      );
      let index =
        selected < 0
          ? direction > 0
            ? 0
            : page.entries.length - 1
          : selected + direction;
      if (index < 0) {
        if (!pageNumber) return;
        page = await fetchPage(--pageNumber);
        index = page.entries.length - 1;
      } else if (index >= page.entries.length) {
        if ((pageNumber + 1) * 200 >= page.total) return;
        page = await fetchPage(++pageNumber);
        index = 0;
      }
      const current = currentView.current;
      if (
        current.game !== snapshot.game ||
        current.search !== snapshot.search ||
        current.status !== snapshot.status ||
        current.page !== snapshot.page ||
        current.selected?.id !== snapshot.selected?.id
      )
        return;
      const entry = page.entries[index];
      if (!entry || !(await select(entry))) return;
      shortcutScroll.current = {
        scope: scrollAddress(pageNumber, snapshot.search, snapshot.status),
        offset: index * TEXT_ROW_HEIGHT,
      };
      update({ page: pageNumber, scroll: index * TEXT_ROW_HEIGHT });
    });
  const taskActive = ["running", "cancelling"].includes(data?.task.state ?? "");
  const textReady =
    Boolean(data && game) &&
    textTab &&
    !busy &&
    !moving &&
    !texts.isFetching;
  const hasSelection = textReady && Boolean(view.selected);
  const canRetranslate = hasSelection && Boolean(view.selected?.target_lang) && !legacyArchive &&
    !taskActive && !view.selected?.interface_name?.linked?.is_manual;
  const taskReady =
    Boolean(data && game) && translationTab && !legacyArchive && !busy && !moving && !taskActive;
  const canStartScan = taskReady && Boolean(canScan);
  const canRetry =
    taskReady &&
    Boolean(
      failures.data?.count &&
      failures.data.scope.game_id === game &&
      failures.data.scope.target_lang === data?.settings.target_lang,
    );
  useShortcutHandlers({
    ...Object.fromEntries(
      (data?.runtime?.contributions.shortcuts ?? [])
        .filter((row) => row.scope === "workbench")
        .map((row) => [
          row.id,
          {
            enabled: Boolean(game) && !legacyArchive && !taskActive,
            run: () =>
              start("plugin", {
                plugin_id: row.plugin_id,
                command_id: row.command_id,
              }),
          },
        ]),
    ),
    application_search: {
      enabled: Boolean(game) && (textTab || characterTab) && !moving,
      run: () => searchInput.current?.focus(),
    },
    workbench_retranslate: {
      enabled: canRetranslate,
      run: retranslateSelected,
    },
    workbench_previous: { enabled: textReady, run: () => moveEntry(-1) },
    workbench_next: { enabled: textReady, run: () => moveEntry(1) },
    workbench_edit: {
      enabled: hasSelection,
      run: () => translationInput.current?.focus(),
    },
  });
  if (!data) return <Loading />;
  const searchLabel = t(characterTab ? "characters.search" : "workbench.search");
  const displaySpeaker = (entry: TextEntry) => speakerInfo(entry,
    entry.game_id === game && entry.target_lang === data.settings.target_lang ? speakerProfiles.data : undefined,
  );
  const selectedSpeaker = view.selected ? displaySpeaker(view.selected) : undefined;
  const openSpeaker = async () => {
    const entry = view.selected;
    if (!entry || !(await flushCharacters()) || !(await flushTranslation())) return;
    if (currentView.current.selected?.id !== entry.id || currentView.current.game !== entry.game_id) return;
    if (selectedSpeaker?.profile) revealCharacter(selectedSpeaker.profile.character_id, entry.game_id);
    else {
      setCharacterSearch(entry.speaker);
      setCharacterFilters(initialCharacterFilters);
      update({ tab: "characters", characterId: null, selected: null, draft: "" });
    }
  };
  const rowLabel = (entry: TextEntry) => {
    const speaker = displaySpeaker(entry).label;
    if (speaker || entry.entry_type === "dialogue") return speaker;
    if (entry.entry_type === "choice") return t("workbench.choice");
    if (entry.entry_type === "ocr") return t("overlay.ocr");
    if (entry.entry_type !== "interface") return entry.entry_type;
    const context = entry.context_key?.match(/^rpgmaker\/(actor|map)\/(\d+)(?:\/|$)/);
    const usage = context ? `${t(context[1] === "actor" ? "characters.type_person" : "characters.type_place")} #${context[2]}` : "";
    return usage || t("workbench.interface_tab");
  };
  const task = data.task,
    active = ["running", "cancelling"].includes(task.state),
    cancelling = task.state === "cancelling" || cancellingTask === task.id;
  const taskStats =
    task.scope?.game_id === game &&
    task.scope?.target_lang === data.settings.target_lang
      ? task.translation_stats
      : undefined;
  const taskLabel = cancelling
    ? t("workbench.cancelling")
    : task.message ||
      t(
        task.kind === "plugin"
          ? "plugins.running"
          : task.kind === "scan"
            ? "workbench.scanning"
            : "bulk.translating",
      );
  const cancel = () => {
    setError("");
    setCancellingTask(task.id);
    void call("tasks.cancel").catch((err) => {
      setCancellingTask((current) => (current === task.id ? null : current));
      setError(String(err));
    });
  };
  return (
    <div className="workbench" inert={moving}>
      <PageHeader
        title={t("desktop.nav.workbench")}
        actions={
          <>
            <OpenConfigDirectoryButton onError={setError} />
            <Button
              title={t(detached ? "desktop.dock" : "desktop.detach")}
              disabled={busy}
              onClick={() => void transfer()}
            >
              {detached ? (
                <ArrowDownLeft size={14} />
              ) : (
                <ArrowUpRight size={14} />
              )}{" "}
              {t(detached ? "desktop.dock" : "desktop.detach")}
            </Button>
          </>
        }
      />
      <div
        className="workbench-tabs"
        role="tablist"
        aria-label={t("desktop.nav.workbench")}
        onKeyDown={(event) => {
          if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
            event.preventDefault();
            const tabs = availableTabs;
            const next = event.key === "Home" ? tabs[0] : event.key === "End" ? tabs[tabs.length-1] :
              tabs[(tabs.indexOf(view.tab) + (event.key === "ArrowRight" ? 1 : tabs.length-1)) % tabs.length];
            if (!busy) void changeTab(next);
          }
        }}
      >
        {availableTabs.map((tab) => (
          <Button
            key={tab}
            role="tab"
            variant="ghost"
            id={`workbench-tab-${tab}`}
            data-tab={tab}
            aria-controls={`workbench-panel-${tab}`}
            aria-selected={
              view.tab === tab
            }
            tabIndex={
              view.tab === tab ? 0 : -1
            }
            title={t(tabLabels[tab])}
            onClick={() => {
              if (!busy) void changeTab(tab);
            }}
          >
            {t(tabLabels[tab])}
          </Button>
        ))}
      </div>
      <div
        className={`workbench-toolbar${characterTab ? " workbench-characters-toolbar" : ""}${game && interfaceTab ? " workbench-interface-toolbar" : ""}`}
      >
        <ManagedSelect
          className="workbench-game-select"
          label={t("workbench.choose_game")}
          value={game}
          disabled={busy}
          options={[
            {
              value: CURRENT_GAME,
              label: t("workbench.current_game_option"),
              removable: false,
              disabled: !data.game,
            },
            ...data.games.map((item) => {
              const version = gameVersions.get(item.game_id);
              const versionLabel =
                version && (/^\d/.test(version) ? `v${version}` : version);
              return {
                value: item.game_id,
                label: versionLabel
                  ? `${item.title} ${versionLabel}`
                  : item.title,
                removable: true,
              };
            }),
          ]}
          onSelect={async (value) => {
            await run(() =>
              changeGame(value === CURRENT_GAME ? data.game!.cache_id : value),
            );
            return true;
          }}
          onRemove={async (gameId) => {
            setError("");
            setDestructive({ kind: "delete", gameId });
            return true;
          }}
          closeOnRemove
          removeIcon={<Trash2 size={14} />}
          messages={{
            remove: t("workbench.delete_game"),
            choose: t("workbench.choose_game"),
          }}
        />
        {game && (characterTab || textTab) && (
          <div className="workbench-search-controls">
            <div className="search">
              <Search size={13} />
              <Input
                ref={searchInput}
                title={shortcutTitle("application_search", searchLabel)}
                aria-label={searchLabel}
                placeholder={searchLabel}
                value={characterTab ? characterSearch : view.search}
                onChange={(event) => {
                  const search = event.currentTarget.value;
                  if (characterTab) setCharacterSearch(search);
                  else update({ search, page: 0 });
                }}
              />
            </div>
            {characterTab && (
              <CharacterFilterControl game={game} value={characterFilters} onChange={setCharacterFilters} />
            )}
          </div>
        )}
        {game && characterTab && (
          <div className="workbench-toolbar-actions">
            <CharacterSortControl value={characterSort} onChange={setCharacterSort} />
            <Button
              title={t("characters.add")}
              disabled={busy}
              onClick={() => void characterPanel.current?.add()}
            >
              <Plus size={14} />
              {t("characters.add")}
            </Button>
          </div>
        )}
        {game && textTab && (
          <div className="workbench-toolbar-actions">
            {archiveAvailable && (
              <Button aria-pressed={legacyArchive} disabled={busy} onClick={() => void switchArchive()}>
                {t("workbench.v1_archive")}
              </Button>
            )}
            <Select
              label={t("workbench.filter")}
              value={view.status}
              onChange={(value) =>
                update({ status: value as ViewState["status"], page: 0 })
              }
              options={["all", "missing", "manual"].map((value) => ({
                value,
                label: t(`workbench.filter_${value}`),
              }))}
            />
          </div>
        )}
      </div>
      {error && <ErrorState message={error} onDismiss={() => setError("")} />}
      {!game ? (
        <div
          className="workbench-empty"
          id={`workbench-panel-${view.tab}`}
          role="tabpanel"
          aria-labelledby={`workbench-tab-${view.tab}`}
        >
          <Empty
            icon={<Languages size={24} />}
            title={t("workbench.choose_game")}
          />
        </div>
      ) : (
        <>
          <div
            className="workbench-translation"
            id={`workbench-panel-${textPanel}`}
            role="tabpanel"
            aria-labelledby={`workbench-tab-${textPanel}`}
            hidden={!textTab}
          >
            {legacyArchive && <p className="subtle">{t("workbench.v1_archive_help")}</p>}
            {!legacyArchive && <div hidden={!translationTab}>
            <div
              className="actions"
              style={{ marginBottom: 12, flexWrap: "wrap" }}
            >
              <Button
                title={t(canScan ? "workbench.scan" : "bulk.scan_unavailable")}
                disabled={!canStartScan}
                onClick={() => void start("scan")}
              >
                <ScanText size={14} />
                {t("workbench.scan")}
              </Button>
              <Button
                title={t(
                  canScan ? "workbench.bulk_tip" : "bulk.scan_unavailable",
                )}
                disabled={!canStartScan}
                onClick={() => void start("full_translate")}
              >
                <Languages size={14} />
                {t("workbench.bulk")}
              </Button>
              {Boolean(
                failures.data?.count &&
                failures.data.scope.game_id === game &&
                failures.data.scope.target_lang === data.settings.target_lang,
              ) && (
                <Button
                  disabled={!canRetry}
                  title={t("workbench.retry_failed")}
                  onClick={() => void start("retry_failed")}
                >
                  <RotateCw size={14} />
                  {t("workbench.retry_failed")}
                </Button>
              )}
              <PluginActions placement="workbench" context={{game_id:game}} />
            </div>
            <PluginSections placement="workbench" context={{game_id:game}} />
            {taskStats && (
              <div role="status" className="task-label">
                {t("bulk.summary", taskStats)}
              </div>
            )}
            {active && (
              <div className="task-progress">
                <div className="task-label">
                  <span>
                    {taskLabel} {task.progress}/{task.total || "…"}
                  </span>
                  <Button
                    title={t("common.cancel")}
                    disabled={cancelling}
                    onClick={cancel}
                  >
                    <Square size={14} />
                    {t("common.cancel")}
                  </Button>
                </div>
                <div className="progress-track">
                  <div
                    style={{
                      width: `${task.total ? (task.progress / task.total) * 100 : 0}%`,
                    }}
                  />
                </div>
              </div>
            )}
            {task.error && (
              <ErrorState key={task.id} message={task.error} />
            )}
            </div>}
            {saveError && (
              <ErrorState
                message={saveError}
                retry={() => void flushTranslation()}
              />
            )}
            {texts.isLoading ? (
              <Loading />
            ) : texts.error ? (
              <ErrorState
                message={String(texts.error)}
                retry={() => void texts.refetch()}
              />
            ) : (
              <WorkbenchSplit
                listId="workbench-text-list"
                listRef={list}
                listBusy={texts.isFetching}
                onListScroll={(scroll) => update({ scroll })}
                ratio={view.splitRatio}
                onRatioChange={resizePanes}
                list={<>
                  <div
                    style={{
                      height: virtual.getTotalSize(),
                      position: "relative",
                    }}
                  >
                    {virtual.getVirtualItems().map((row) => {
                      const entry = texts.data!.entries[row.index];
                      const label = rowLabel(entry);
                      return (
                        <WorkbenchEntryRow
                          key={entry.id}
                          aria-selected={view.selected?.id === entry.id}
                          detail={entry.is_manual ? [label, t("workbench.tag_manual")].filter(Boolean).join(" · ") : label}
                          source={entry.source}
                          translation={entry.translation}
                          style={{
                            position: "absolute",
                            height: row.size,
                            top: 0,
                            left: 0,
                            transform: `translateY(${row.start}px)`,
                          }}
                          onClick={() => void run(() => select(entry))}
                        />
                      );
                    })}
                  </div>
                  {!texts.data?.total && <Empty title={t("workbench.empty")} />}
                </>}
              >
                {view.selected ? (
                  <div className="text-editor">
                    <div className="text-editor-heading">
                      <div className="text-source-heading">
                        <h3>{t("workbench.source")}</h3>
                        {selectedSpeaker?.label && (
                          <Button variant="item" className="text-speaker" title={t("characters.title")}
                            disabled={busy || moving} onClick={() => void openSpeaker()}>
                            {selectedSpeaker.label}
                          </Button>
                        )}
                      </div>
                      <div className="actions">
                        {interfaceTab && view.selected.entry_type === "interface" && (
                          <Button disabled={busy || moving || taskActive} onClick={() => void moveToNames()}>
                            <UserRoundPlus size={14} />
                            {t("workbench.move_to_names")}
                          </Button>
                        )}
                        {legacyArchive ? (
                          <Button disabled={busy || !view.draft} onClick={() => void copyArchivedTranslation()}>
                            <Copy size={14} />
                            {t("workbench.copy_archived_translation")}
                          </Button>
                        ) : <Button
                          disabled={!canRetranslate}
                          title={shortcutTitle("workbench_retranslate", t("overlay.retranslate"))}
                          onClick={() => void retranslateSelected()}
                        >
                          <RotateCw size={14} />
                          {t("overlay.retranslate")}
                        </Button>}
                        <Button variant="ghost" disabled={!hasSelection || taskActive}
                          title={t('common.delete')} onClick={() => void deleteSelected()}>
                          <Trash2 size={14} />
                        </Button>
                      </div>
                    </div>
                    {!legacyArchive && <>
                      <div className="actions"><PluginActions placement="texts" context={{game_id:game,sources:[view.selected.source],ids:[view.selected.id]}} /></div>
                      <PluginSections placement="texts" context={{game_id:game,sources:[view.selected.source],ids:[view.selected.id]}} />
                    </>}
                    <p className="text-source">{view.selected.source}</p>
                    <div className="translation-heading">
                      <h3>{t("workbench.translation")}</h3>
                      {view.selected.is_manual && (
                        <span className="badge">
                          {t("workbench.tag_manual")}
                        </span>
                      )}
                    </div>
                    <Textarea
                      ref={translationInput}
                      title={shortcutTitle(
                        "workbench_edit",
                        t("workbench.translation"),
                      )}
                      aria-label={t("workbench.translation")}
                      value={
                        retranslationPreview?.entryId === view.selected.id
                          ? retranslationPreview.text
                          : view.draft
                      }
                      disabled={busy}
                      onChange={(e) => update({ draft: e.target.value })}
                      onBlur={() => void flushTranslation()}
                      onCompositionStart={() => {
                        composing.current = true;
                        clearTimeout(saveTimer.current);
                      }}
                      onCompositionEnd={(e) => {
                        composing.current = false;
                        update({ draft: e.currentTarget.value });
                        saveTimer.current = setTimeout(
                          () => void flushTranslation(),
                          600,
                        );
                      }}
                    />
                  </div>
                ) : (
                  <Empty title={t("workbench.select_entry")} />
                )}
              </WorkbenchSplit>
            )}
            {game && (
              <div className="pagination">
                <PageNavigation
                  canGoBack={textReady && view.page > 0}
                  canGoForward={
                    textReady && (view.page + 1) * 200 < (texts.data?.total || 0)
                  }
                  onMove={(direction) => void movePage(direction)}
                >
                  {texts.data?.total || 0} ·{" "}
                  {Math.floor((texts.data?.offset ?? view.page * 200) / 200) + 1}
                  /{Math.max(1, Math.ceil((texts.data?.total || 0) / 200))}
                </PageNavigation>
                {translationTab && !legacyArchive && <div className="actions">
                  <Button
                    disabled={!game || busy}
                    onClick={() =>
                      setDestructive({ kind: "clear", gameId: game })
                    }
                  >
                    <Eraser size={14} />
                    {t("workbench.clear_translations")}
                  </Button>
                  <Button
                    variant="danger"
                    disabled={!game || busy}
                    onClick={() => {
                      setError("");
                      setDestructive({ kind: "delete", gameId: game });
                    }}
                  >
                    <Trash2 size={14} />
                    {t("workbench.delete_game")}
                  </Button>
                </div>}
              </div>
            )}
          </div>
          <div
            className="workbench-character-content"
            id="workbench-panel-characters"
            role="tabpanel"
            aria-labelledby="workbench-tab-characters"
            hidden={!characterTab}
          >
            <CharacterPanel
              key={game}
              ref={characterPanel}
              game={game}
              active={characterTab}
              selectedId={view.characterId}
              onSelect={selectCharacter}
              focusedCharacter={focusedCharacter}
              search={characterSearch}
              filters={characterFilters}
              sort={characterSort}
              splitRatio={view.splitRatio}
              onSplitRatioChange={resizePanes}
            />
          </div>
          <div className="workbench-font-content" id="workbench-panel-fonts" role="tabpanel"
            aria-labelledby="workbench-tab-fonts" hidden={view.tab !== "fonts"}>
            {fontsAvailable && <GameFontsPanel key={game} game={game} active={view.tab === "fonts"} />}
          </div>
        </>
      )}
      {destructive?.kind === "delete" && (
        <DeleteGameDialog
          name={
            data.games.find((item) => item.game_id === destructive.gameId)
              ?.title || destructive.gameId
          }
          busy={busy || cleanup.feedback.busy}
          error={error}
          feedback={cleanup.feedback}
          onClose={() => { cleanup.reset(); setDestructive(null); }}
          onConfirm={(options) =>
            void run(async () => {
              if (!(await cleanup.execute([{ method: "games.delete", params: {
                game_id: destructive.gameId,
              } }], options, async () => destructive.gameId !== game || await flushWorkbench()))) return;
              if (destructive.gameId === game) {
                if (options.remove_from_library) update({ ...initial, textTab: "translation" });
                else update({ selected: null, characterId: null, draft: "" });
              }
              await refetch();
              setDestructive(null);
            })
          }
        />
      )}
      <Dialog
        open={destructive?.kind === "clear"}
        onOpenChange={(open) => {
          if (!open && !busy) setDestructive(null);
        }}
        title={t("dialog.clear_cache_title")}
        description={t("dialog.clear_cache_question", {
          name: data.games.find((item) => item.game_id === game)?.title || game,
          language: data.settings.target_lang,
        })}
        footer={
          <>
            <Button disabled={busy} onClick={() => setDestructive(null)}>
              {t("common.cancel")}
            </Button>
            <Button
              variant="danger"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  if (!(await flushTranslation())) return;
                  if (includeNames && !(await flushCharacters())) return;
                  await call("texts.scope", { game_id: game });
                  await call("texts.clear", {
                    include_manual: includeManual,
                    include_names: includeNames,
                  });
                  update({ selected: null, draft: "" });
                  await texts.refetch();
                  setDestructive(null);
                })
              }
            >
              {t("dialog.clear_cache_confirm")}
            </Button>
          </>
        }
      >
        {error && <ErrorState message={error} />}
        {destructive?.kind === "clear" && (
          <>
            <Field label={t("dialog.clear_cache_names")} hint={t("dialog.clear_cache_names_tip")}>
              <Switch
                label={t("dialog.clear_cache_names")}
                checked={includeNames}
                onChange={setIncludeNames}
              />
            </Field>
            <Field label={t("dialog.clear_cache_manual")}
              hint={includeNames ? t("dialog.clear_cache_manual_tip") : undefined}>
              <Switch
                label={t("dialog.clear_cache_manual")}
                checked={includeManual}
                onChange={setIncludeManual}
              />
            </Field>
          </>
        )}
      </Dialog>
    </div>
  );
}
