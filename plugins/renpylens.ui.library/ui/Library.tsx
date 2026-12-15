import { PluginActions, PluginSections } from "../../../desktop/src/features/plugin-contributions";
import LibraryCover from "../../../desktop/src/components/LibraryCover";
import { PageNavigation } from "../../../desktop/src/components/PageNavigation";
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { defaultRangeExtractor, useVirtualizer } from "@tanstack/react-virtual";
import {
  Plus,
  FolderSearch,
  Gamepad2,
  Play,
  Search,
  ImagePlus,
  MoreHorizontal,
  Trash2,
  LibraryBig,
  List,
  LayoutGrid,
  X,
  Loader2,
  Info,
  Heart,
} from "lucide-react";
import { call, native } from "../../../desktop/src/api";
import { useApplication, useSettings, useText } from "../../../desktop/src/state";
import { defaultWorkbenchTab } from "../../../desktop/src/features/workbench/view";
import { useWorkFavorite } from "../../../desktop/src/libraryFavorites";
import { useShortcutHandlers, useShortcutTitle } from "../../../desktop/src/shortcuts";
import type { LibraryGame, LibraryAddResult, LibraryScan } from "../../../desktop/src/domain";
import LibraryScanDialog from "../../../desktop/src/components/LibraryScanDialog";
import DeleteGameDialog from "../../../desktop/src/components/DeleteGameDialog";
import { useGameCleanup } from "../../../desktop/src/features/game-cleanup";
import GameDetailsPage from "../../../desktop/src/pages/GameDetails";
import type { LibraryWork, MediaImage } from "../../../packages/protocol";
import {
  PageHeader,
  Button,
  Input,
  Select,
  Menu,
  Dialog,
  ImagePreview,
  Field,
  Empty,
  Loading,
  ErrorState,
} from "../../../desktop/src/ui";

export type LibraryDropHandler = (paths: string[]) => Promise<void>;

const PAGE_SIZE = 50;

const ENGINE_NAMES: Record<string, string> = {
  renpy: "Ren’Py",
  rpgmaker_mv: "RPG Maker MV",
  rpgmaker_mz: "RPG Maker MZ",
  yofu: "YOFU",
  flash_avm1: "Flash AS1/AS2",
  retouch: "ExHIBIT (Retouch)",
  artemis: "Artemis",
  catsystem2: "CatSystem2",
  unity_mono: "Unity (Mono)",
  kirikiri2: "KiriKiri 2",
  system4: "AliceSoft System 4.x",
  rpgmaker_vx_ace: "RPG Maker VX Ace (RGSS3)",
};

const ENGINE_FILTER_NAMES: Record<string, string> = {
  rpgmaker: "RPGM",
  retouch: "ExHIBIT",
  unity_mono: "Unity",
};

const engineGroup = (value: string) =>
  value.startsWith("rpgmaker_") ? "rpgmaker" : value;

export default function Library({
  navigate,
  registerDrop,
  notify,
  initialGameId,
}: {
  navigate: (page: string) => void;
  registerDrop?: (handler: LibraryDropHandler | null) => void;
  notify: (message: string) => void;
  initialGameId?: string;
}) {
  const { data, refetch } = useApplication(),
    t = useText(),
    { flush, drafts, patch } = useSettings();
  const layout =
    (drafts.library_layout ?? data?.settings.library_layout) === "list"
      ? "list"
      : "grid";
  const query = useQueryClient();
  const engineFilterId = useId();
  const sortId = useId();
  const renameFormId = useId();
  const nameInput = useRef<HTMLInputElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const shortcutTitle = useShortcutTitle();
  const games = useQuery({
    queryKey: ["library", "works"],
    queryFn: () => call("games.works"),
  });
  const listElement = useRef<HTMLDivElement>(null);
  const listScroll = useRef(0);
  const openDetails = (game: LibraryWork) => {
    listScroll.current = listElement.current?.scrollTop || 0;
    setDetailWork({ workId: game.work_id });
  };
  const [search, setSearch] = useState("");
  const [engine, setEngine] = useState("");
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [sort, setSort] = useState("recent");
  const [page, setPage] = useState(0);
  const [busy, setBusy] = useState(false);
  const cleanup = useGameCleanup();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const favorites = useWorkFavorite((message) => {
    setError(message);
    notify(message);
  });
  const [deleting, setDeleting] = useState<LibraryWork | null>(null);
  const [detailWork, setDetailWork] = useState<{ workId: string; gameId?: string } | null>(null);
  const openedGame = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!initialGameId || openedGame.current === initialGameId) return;
    const work = games.data?.find(
      (work) => work.game_id === initialGameId || work.game_ids?.includes(initialGameId),
    );
    if (work) {
      openedGame.current = initialGameId;
      setDetailWork({ workId: work.work_id, gameId: initialGameId });
    }
  }, [initialGameId, games.data]);
  const [deletingAll, setDeletingAll] = useState(false);
  const [renaming, setRenaming] = useState<LibraryWork | null>(null);
  const [gameName, setGameName] = useState("");
  const [dragging, setDragging] = useState(false);
  const [scan, setScan] = useState<LibraryScan | null>(null);
  const running = useRef(false);
  const run = async (operation: () => Promise<void>) => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await operation();
      void Promise.all([games.refetch(), refetch()]);
    } catch (err) {
      setNotice("");
      setError(String(err));
      notify(String(err));
    } finally {
      running.current = false;
      setBusy(false);
    }
  };
  const reportImport = (result: LibraryAddResult) => {
    if (result.added.length)
      setNotice(t("library.imported", { count: result.added.length }));
    else if (!result.errors.length) setNotice(t("library.already_added"));
    if (result.errors.length)
      setError(
        result.errors.map((item) => `${item.path}: ${item.message}`).join("\n"),
      );
  };
  const add = async (paths: string[]) =>
    reportImport(await call("games.add", { paths }));
  const scanFolders = async (paths: string[]) => {
    setScan(await call("games.scan_start", { paths }));
  };
  const drop = useRef<LibraryDropHandler>(async () => {});
  drop.current = (paths) =>
    scan ? Promise.resolve() : run(() => scanFolders(paths));
  useEffect(() => {
    registerDrop?.((paths) => drop.current(paths));
    return () => registerDrop?.(null);
  }, [registerDrop]);
  useEffect(() => {
    const hover = (event: Event) =>
      setDragging((event as CustomEvent<boolean>).detail);
    window.addEventListener("renpylens-game-drag", hover);
    return () => window.removeEventListener("renpylens-game-drag", hover);
  }, []);
  const choose = (directory: boolean, preview = false) =>
    run(async () => {
      const selected = await native.chooseFile({
        title: t(preview ? "library.add_folder" : "library.add_files"),
        directory,
        multiple: true,
      });
      if (selected)
        await (preview ? scanFolders : add)(
          Array.isArray(selected) ? selected.map(String) : [String(selected)],
        );
    });
  useShortcutHandlers({
    application_search: { run: () => searchInput.current?.focus() },
  });
  const openHome = (game: LibraryGame) =>
    run(async () => {
      if (!(await flush())) return;
      await call("games.activate", { game_id: game.game_id });
      navigate("home");
    });
  const openWorkbench = (game: LibraryGame) =>
    run(async () => {
      if (await flush())
        await native.window("open_game_workbench", {
          game_id: game.game_id,
          tab: defaultWorkbenchTab,
        });
    });
  const all = games.data || [];
  const engines = [
    ...new Set(all.map((game) => engineGroup(game.engine))),
  ].sort();
  const nameOfEngine = (value: string) =>
    ENGINE_NAMES[value] || value || t("library.engine_unknown");
  const term = search.trim().toLocaleLowerCase();
  const filtered = all
    .filter(
      (game) =>
        (!engine || engineGroup(game.engine) === engine) &&
        (!favoritesOnly || game.favorite) &&
        (!term ||
          `${game.title}\n${game.exe_path}`.toLocaleLowerCase().includes(term)),
    )
    .sort(
      (a, b) =>
        (sort === "name"
          ? 0
          : sort === "added"
            ? b.added_at - a.added_at
            : b.last_launched_at - a.last_launched_at ||
              b.added_at - a.added_at) ||
        Number(b.favorite) - Number(a.favorite) ||
        a.title.localeCompare(b.title, data?.locale.replace("_", "-")),
    );
  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount - 1);
  const visible = filtered.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE);
  useEffect(() => {
    if (page !== currentPage) setPage(currentPage);
  }, [page, currentPage]);
  const mediaOrder = JSON.stringify([...new Set(visible.flatMap((game) => [
    game.cover_game_id || game.game_id,
    game.game_id,
    ...(game.game_ids || []),
  ]))]);
  useEffect(() => {
    if (mediaOrder === "[]") return;
    void call("games.media.reorder", { game_ids: JSON.parse(mediaOrder) })
      .catch((err) => setError(String(err)));
  }, [mediaOrder]);
  const dateFormatter = useMemo(
    () =>
      new Intl.DateTimeFormat(data?.locale.replace("_", "-"), {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      }),
    [data?.locale],
  );
  const formatDate = (timestamp: number) =>
    timestamp
      ? dateFormatter.format(timestamp * 1000)
      : t("library.no_record");
  const itemsElement = useRef<HTMLDivElement>(null);
  const [itemsOffset, setItemsOffset] = useState(0);
  const [focusedWork, setFocusedWork] = useState("");
  useLayoutEffect(() => {
    if (listElement.current) listElement.current.scrollTop = 0;
    listScroll.current = 0;
    setFocusedWork("");
  }, [currentPage, search, engine, favoritesOnly, sort]);
  const virtualized = layout === "list" && visible.length > 40;
  const focusedIndex = Math.max(0, visible.findIndex(game => game.work_id === focusedWork));
  const virtual = useVirtualizer({
    count: virtualized ? visible.length : 0,
    enabled: virtualized && !detailWork,
    getScrollElement: () => listElement.current,
    estimateSize: () => 117,
    getItemKey: index => visible[index].work_id,
    overscan: 3,
    scrollMargin: itemsOffset,
    // Keep the next keyboard target mounted in both directions, including entry
    // from the toolbar or footer. Focusing it extends the range before Tab.
    rangeExtractor: range => [...new Set([
      ...defaultRangeExtractor(range), 0, visible.length - 1,
      focusedIndex, Math.max(0, focusedIndex - 1), Math.min(visible.length - 1, focusedIndex + 1),
    ])].sort((a, b) => a - b),
  });
  useLayoutEffect(() => {
    if (!virtualized || !itemsElement.current || !listElement.current || detailWork) return;
    const offset = itemsElement.current.getBoundingClientRect().top
      - listElement.current.getBoundingClientRect().top + listElement.current.scrollTop;
    setItemsOffset(previous => Math.abs(previous - offset) < 1 ? previous : offset);
  });
  // Filtering and sorting retain the same cards; reuse their element trees.
  const entries = useMemo(
    () => new Map(all.map((game) => {
        const targetSelected = data?.game?.cache_id === game.game_id;
        const selected =
          targetSelected ||
          Boolean(
            data?.game?.cache_id &&
            game.game_ids?.includes(data.game.cache_id),
          );
        const rowBusy = busy;
        const blocked =
          rowBusy || (!!data?.game_running && !targetSelected);
        const gameRunning = selected && data?.game_running;
        const targetRunning = targetSelected && data?.game_running;
        const engineLabel = `${nameOfEngine(game.engine)}${game.engine_version ? ` · ${game.engine_version}` : ""}`;
        return [game.work_id, (
          <article
            key={game.work_id}
            className="library-entry"
            aria-label={game.title}
            data-selected={selected}
          >
            <div className="library-art">
              <LibraryCover
                game={{
                  ...game,
                  game_id: game.cover_game_id || game.game_id,
                }}
                loading={false}
                disabled={rowBusy || !game.exe_path}
                onChooseCover={() => openDetails(game)}
              />
            </div>
            <div className="library-details">
              <div className="library-heading-row">
                <div className="library-heading">
                  <span className="library-title" title={game.title}>
                    {game.title}
                  </span>
                  <span className="library-engine" title={engineLabel}>
                    {engineLabel}
                  </span>
                  {(gameRunning || selected || !game.available) && (
                    <span
                      className="library-state"
                      data-running={gameRunning}
                    >
                      {t(
                        gameRunning
                          ? "library.running"
                          : !game.available
                            ? "library.unavailable"
                            : "library.selected",
                      )}
                    </span>
                  )}
                </div>
                <Button
                  className="library-favorite-action"
                  variant="ghost"
                  size="icon"
                  aria-label={t(
                    game.favorite
                      ? "details.unfavorite"
                      : "details.favorite",
                  )}
                  title={t(
                    game.favorite
                      ? "details.unfavorite"
                      : "details.favorite",
                  )}
                  aria-pressed={game.favorite}
                  disabled={
                    rowBusy || favorites.pending.has(game.work_id)
                  }
                  onClick={() => {
                    setError("");
                    void favorites.setFavorite(
                      game.work_id,
                      !game.favorite,
                    );
                  }}
                >
                  <Heart
                    size={16}
                    fill={game.favorite ? "currentColor" : "none"}
                  />
                </Button>
              </div>
              <dl className="library-dates">
                <div>
                  <dt title={t("library.added")}>{t("library.added")}</dt>
                  <dd title={formatDate(game.added_at)}>
                    {formatDate(game.added_at)}
                  </dd>
                </div>
                <div>
                  <dt title={t("library.last_launched")}>{t("library.last_launched")}</dt>
                  <dd title={formatDate(game.last_launched_at)}>
                    {formatDate(game.last_launched_at)}
                  </dd>
                </div>
              </dl>
            </div>
            <div className="library-entry-actions">
              <div className="library-action-pair">
                <PluginActions placement="library.game" context={{game_id:game.game_id}} />
                <Button
                  variant="primary"
                  disabled={blocked || !game.available}
                  title={
                    targetRunning ? t("main.attach_game_tip") : undefined
                  }
                  onClick={() =>
                    void run(async () => {
                      if (await flush())
                        await call("games.launch", {
                          game_id: game.game_id,
                        });
                    })
                  }
                >
                  <Play size={14} />
                  <span className="control-value">
                    {t(
                      targetRunning
                        ? "main.attach_game"
                        : "library.start",
                    )}
                  </span>
                </Button>
              </div>
              <div className="library-action-pair">
                <Button
                  className="library-detail-action"
                  onClick={() => openDetails(game)}
                >
                  <Info size={14} />
                  {t("details.title")}
                </Button>
                <Menu
                  compact
                  label={t("library.more")}
                  icon={<MoreHorizontal size={16} />}
                  disabled={rowBusy}
                  items={[
                    {
                      id: "home",
                      label: t("library.open_home"),
                      disabled: blocked || !game.available,
                      onSelect: () => void openHome(game),
                    },
                    {
                      id: "workbench",
                      label: t("library.open_workbench"),
                      onSelect: () => void openWorkbench(game),
                    },
                    {
                      id: "rename",
                      label: t("library.rename"),
                      onSelect: () => {
                        setError("");
                        setGameName(game.title);
                        setTimeout(() => setRenaming(game), 0);
                      },
                    },
                    {
                      id: "directory",
                      label: t("library.open_directory"),
                      disabled: !game.available,
                      onSelect: () =>
                        void run(async () => {
                          await native.window(
                            "open_game_directory",
                            game.game_id,
                          );
                        }),
                    },
                  ]}
                />
                <Button
                  size="icon"
                  aria-label={t("workbench.delete_game")}
                  title={t("workbench.delete_game")}
                  disabled={rowBusy}
                  onClick={() => {
                    setError("");
                    setDeleting(game);
                  }}
                >
                  <Trash2 size={16} />
                </Button>
              </div>
            </div>
            <PluginSections placement="library.game" context={{game_id:game.game_id}} />
          </article>
        )] as const;
    })),
    [all, data, busy, favorites.pending, dateFormatter, t, flush, navigate, games.refetch, refetch, notify, query],
  );
  return (
    <>
      <div
        ref={listElement}
        hidden={Boolean(detailWork)}
        className="page-scroll library-page"
        data-dragging={dragging}
      >
        <PageHeader
          title={
            <>
              {t("desktop.nav.library")}
              {games.data && (
                <span className="library-count">
                  {t("library.game_count", { count: all.length })}
                </span>
              )}
            </>
          }
          actions={
            <>
              <Button
                title={t("library.add_folder")}
                disabled={busy || Boolean(scan)}
                onClick={() => void choose(true, true)}
              >
                <FolderSearch size={14} />
                {t("library.add_folder")}
              </Button>
              <Button
                variant="primary"
                title={t("library.add_games")}
                disabled={busy || Boolean(scan)}
                onClick={() =>
                  void choose(data?.capabilities.platform === "macos")
                }
              >
                <Plus size={14} />
                {t("library.add_games")}
              </Button>
            </>
          }
        />
        <div className="library-toolbar">
          <div className="search">
            <Search size={14} />
            <Input
              ref={searchInput}
              title={shortcutTitle("application_search", t("library.search"))}
              aria-label={t("library.search")}
              placeholder={t("library.search")}
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(0);
              }}
            />
          </div>
          <div className="library-select-field">
            <label htmlFor={engineFilterId}>{t("library.filter")}</label>
            <Select
              id={engineFilterId}
              label={t("library.filter")}
              value={engine}
              onChange={(value) => {
                setEngine(value);
                setPage(0);
              }}
              options={[
                { value: "", label: t("library.all_engines") },
                ...engines.filter(Boolean).map((value) => ({
                  value,
                  label: ENGINE_FILTER_NAMES[value] || nameOfEngine(value),
                })),
              ]}
            />
          </div>
          <div className="library-select-field">
            <label htmlFor={sortId}>{t("library.sort")}</label>
            <Select
              id={sortId}
              label={t("library.sort")}
              value={sort}
              onChange={(value) => {
                setSort(value);
                setPage(0);
              }}
              options={[
                { value: "recent", label: t("library.sort_recent") },
                { value: "added", label: t("library.sort_added") },
                { value: "name", label: t("library.sort_name") },
              ]}
            />
          </div>
          <Button
            className="library-favorites-filter"
            title={t("library.favorites_only")}
            aria-pressed={favoritesOnly}
            onClick={() => {
              setFavoritesOnly((value) => !value);
              setPage(0);
            }}
          >
            <Heart size={14} fill={favoritesOnly ? "currentColor" : "none"} />
            <span>{t("library.favorites_only")}</span>
          </Button>
          <div
            className="library-layout-toggle"
            role="group"
            aria-label={t("library.layout")}
          >
            {(["list", "grid"] as const).map((value) => (
              <Button
                key={value}
                variant="ghost"
                size="icon"
                aria-label={t(`library.layout_${value}`)}
                title={t(`library.layout_${value}`)}
                aria-pressed={layout === value}
                onClick={() => patch("library_layout", value, true)}
              >
                {value === "list" ? (
                  <List size={16} />
                ) : (
                  <LayoutGrid size={16} />
                )}
              </Button>
            ))}
          </div>
        </div>
        {error && !deleting && !renaming && <ErrorState message={error} />}
        {notice && (
          <p className="library-notice" role="status">
            <span className="feedback-message">{notice}</span>
            <Button
              variant="ghost"
              size="icon"
              aria-label={t("common.close")}
              title={t("common.close")}
              onClick={() => setNotice("")}
            >
              <X size={16} aria-hidden="true" />
            </Button>
          </p>
        )}
        {games.isPending ? (
          <Loading />
        ) : games.error ? (
          <ErrorState
            message={String(games.error)}
            retry={() => void games.refetch()}
          />
        ) : !visible.length ? (
          <Empty title={t(all.length ? "library.no_results" : "library.empty")}>
            <LibraryBig size={36} strokeWidth={1.2} />
          </Empty>
        ) : (
          <div ref={itemsElement} className="library-items" data-layout={layout}
            data-virtualized={virtualized || undefined} data-result-count={visible.length}
            style={virtualized ? { height: virtual.getTotalSize(), position: "relative" } : undefined}>
            {virtualized ? virtual.getVirtualItems().map(item => {
              const game = visible[item.index];
              return <div key={item.key} data-index={item.index} ref={virtual.measureElement}
                onFocusCapture={() => setFocusedWork(game.work_id)}
                style={{ position: "absolute", top: 0, left: 0, width: "100%", transform: `translateY(${item.start - itemsOffset}px)` }}>
                {entries.get(game.work_id)}
              </div>;
            }) : visible.map((game) => entries.get(game.work_id))}
          </div>
        )}
        {all.length > 0 && (
          <div className="pagination library-footer">
            <PageNavigation
              canGoBack={currentPage > 0}
              canGoForward={currentPage + 1 < pageCount}
              onMove={(direction) => setPage(currentPage + direction)}
            >
              {filtered.length} · {currentPage + 1}/{pageCount}
            </PageNavigation>
            <Button
              variant="danger"
              disabled={busy}
              onClick={() => {
                setError("");
                setDeletingAll(true);
              }}
            >
              <Trash2 size={14} />
              {t("library.delete_all")}
            </Button>
          </div>
        )}
        {scan && (
          <LibraryScanDialog
            key={scan.id}
            initial={scan}
            onClose={() => setScan(null)}
            onImported={(result) =>
              void run(async () => {
                reportImport(result);
                setScan(null);
              })
            }
          />
        )}
        <Dialog
          open={!!renaming}
          title={t("library.rename")}
          description={t("library.rename_hint")}
          initialFocus={nameInput}
          onOpenChange={(open) => {
            if (!open && !busy) setRenaming(null);
          }}
          footer={
            <>
              <Button disabled={busy} onClick={() => setRenaming(null)}>
                {t("common.cancel")}
              </Button>
              <Button
                type="submit"
                form={renameFormId}
                variant="primary"
                disabled={busy || !gameName.trim()}
                aria-busy={busy}
              >
                {t("common.save")}
              </Button>
            </>
          }
        >
          <form
            id={renameFormId}
            onSubmit={(event) => {
              event.preventDefault();
              if (!renaming || !gameName.trim()) return;
              void run(async () => {
                await call("games.details.update", {
                  work_id: renaming.work_id,
                  fields: { title: gameName.trim() },
                });
                setRenaming(null);
              });
            }}
          >
            <Field wide label={t("library.game_name")}>
              <Input
                ref={nameInput}
                value={gameName}
                disabled={busy}
                onFocus={(event) => event.target.select()}
                onChange={(event) => setGameName(event.target.value)}
              />
            </Field>
            {error && <ErrorState message={error} />}
          </form>
        </Dialog>
        {(deleting || deletingAll) && (
          <DeleteGameDialog
            playerRecords
            name={deleting?.title}
            count={deletingAll ? all.length : undefined}
            busy={busy || cleanup.feedback.busy}
            error={error}
            feedback={cleanup.feedback}
            onStop={cleanup.stopAfterCurrent}
            onClose={() => {
              cleanup.reset();
              setDeleting(null);
              setDeletingAll(false);
            }}
            onConfirm={(options) =>
              void run(async () => {
                if (deletingAll) {
                  const done = await cleanup.execute(all.map((work) => ({
                    method: "games.works.delete", params: { work_id: work.work_id },
                  })), options);
                  query.removeQueries({ queryKey: ["game-cover"] });
                  if (!done) return;
                } else {
                  if (!(await cleanup.execute([{ method: "games.works.delete",
                    params: { work_id: deleting!.work_id } }], options))) return;
                  query.removeQueries({
                    queryKey: ["game-cover", deleting!.game_id],
                  });
                }
                setDeleting(null);
                setDeletingAll(false);
              })
            }
          />
        )}
      </div>
      {detailWork && (
        <GameDetailsPage
          key={`${detailWork.workId}:${detailWork.gameId || ""}`}
          workId={detailWork.workId}
          initialGameId={detailWork.gameId}
          navigate={navigate}
          notify={notify}
          onClose={() => {
            setDetailWork(null);
            requestAnimationFrame(() => {
              if (listElement.current)
                listElement.current.scrollTop = listScroll.current;
            });
          }}
        />
      )}
    </>
  );
}
