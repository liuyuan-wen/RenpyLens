import { PluginActions, PluginSections } from "../features/plugin-contributions";
import PlaytimePanel, {
  usePlaytimeFormat,
} from "../features/library/PlaytimePanel";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Check,
  Clock3,
  FolderOpen,
  Heart,
  Home,
  Link2,
  PanelsTopLeft,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Trash2,
  Unlink,
  X,
} from "lucide-react";
import type {
  GameDetails as Details,
  LibraryAddResult,
  LibraryVersion,
  LibraryWork,
  Playtime,
} from "../../../packages/protocol";
import { call, native } from "../api";
import { useApplication, useSettings, useText } from "../state";
import { useWorkFavorite } from "../libraryFavorites";
import { useVersionLabels } from "../features/library/versionLabels";
import { useModuleSave } from "../features/saves";
import { defaultWorkbenchTab } from "../features/workbench/view";
import {
  Button,
  Dialog,
  Empty,
  ErrorState,
  ImagePreview,
  Input,
  Loading,
  PageHeader,
  Progress,
  Select,
  Tabs,
} from "../ui";
import MediaGallery from "../components/MediaGallery";
import DeleteGameDialog from "../components/DeleteGameDialog";
import { useGameCleanup } from "../features/game-cleanup";

export default function GameDetails({
  workId,
  onClose,
  navigate,
  notify,
  initialGameId,
}: {
  workId: string;
  onClose: () => void;
  navigate: (page: string) => void;
  notify: (message: string) => void;
  initialGameId?: string;
}) {
  const t = useText(),
    query = useQueryClient(),
    { data: application } = useApplication(),
    { flush } = useSettings();
  const [version, setVersion] = useState(initialGameId || "");
  const [section, setSection] = useState("overview");
  const [previewOpen, setPreviewOpen] = useState(false);
  const versionSelectId = useId();
  const [nameDraft, setNameDraft] = useState<string | null>(null);
  const [nameSaving, setNameSaving] = useState(false);
  const nameSavePending = useRef(false);
  const nameEditButton = useRef<HTMLButtonElement>(null);
  const cleanup = useGameCleanup();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const favorites = useWorkFavorite((message) => {
    setError(message);
    notify(message);
  });
  const versionLabels = useVersionLabels((message) => {
    setError(message);
    notify(message);
  });
  const [notes, setNotes] = useState<string | null>(null);
  const [notesSaving, setNotesSaving] = useState(false);
  const [linking, setLinking] = useState(false),
    [linkWork, setLinkWork] = useState("");
  const [removing, setRemoving] = useState<LibraryVersion | null>(null);
  const saving = useRef<Promise<boolean> | null>(null);
  const registerSave = useModuleSave("library-details");
  const inspected = useRef(new Set<string>());
  const detail = useQuery({
    queryKey: ["game-details", workId, version],
    queryFn: async ({ signal }) => {
      const key = `${workId}:${version}`;
      const result = await call("games.details", { work_id: workId, game_id: version,
        refresh_content: !inspected.current.has(key) }, { signal });
      inspected.current.add(key);
      return result;
    },
  });
  const game = detail.data?.selected;
  const statistics = useQuery({
    queryKey: ["game-statistics", workId, game?.game_id],
    queryFn: ({ signal }) => call("games.statistics", { work_id: workId, game_id: game!.game_id }, { signal }),
    enabled: Boolean(game),
    initialData: () => detail.data && ({ playtime: detail.data.playtime, reading: detail.data.reading }),
    staleTime: 10000,
  });
  useEffect(() => {
    if (detail.data) query.setQueryData(
      ["game-statistics", workId, detail.data.selected.game_id],
      { playtime: detail.data.playtime, reading: detail.data.reading },
    );
  }, [detail.data, query, workId]);
  const data = detail.data && { ...detail.data, ...statistics.data };
  const works = useQuery({
    queryKey: ["library", "works"],
    queryFn: ({ signal }) => call("games.works", {}, { signal }),
    enabled: linking,
  });
  const coverOwner = data?.cover_game_id || game?.game_id || "";
  const coverVersion = data?.versions.find(
    (v) => v.game_id === coverOwner,
  )?.cover_version;
  const cover = useQuery({
    queryKey: ["game-cover", coverOwner, coverVersion, "detail"],
    queryFn: ({ signal }) =>
      call("games.cover", {
        game_id: coverOwner,
        width: 960,
        height: 540,
      }, { signal }),
    enabled: Boolean(coverOwner),
  });
  const preview = useQuery({
    queryKey: ["game-cover", coverOwner, coverVersion, "original"],
    queryFn: ({ signal }) => call("games.media.image", { game_id: coverOwner }, { signal }),
    enabled: previewOpen && Boolean(coverOwner),
    staleTime: Infinity,
    gcTime: 60000,
    retry: false,
  });
  const closeNameEditor = () => {
    setNameDraft(null);
    requestAnimationFrame(() => nameEditButton.current?.focus());
  };
  const saveName = async () => {
    const title = nameDraft?.trim();
    if (!title || !data || nameSavePending.current) return;
    if (title === data.title) {
      closeNameEditor();
      return;
    }
    nameSavePending.current = true;
    setNameSaving(true);
    setError("");
    try {
      await call("games.details.update", {
        work_id: workId,
        fields: { title },
      });
      await Promise.all([
        query.cancelQueries({ queryKey: ["game-details", workId] }),
        query.cancelQueries({ queryKey: ["library", "works"] }),
      ]);
      const renamedVersion = (item: LibraryVersion) =>
        item.removed ? item : { ...item, title };
      query.setQueriesData<Details>(
        { queryKey: ["game-details", workId] },
        (old) =>
          old && {
            ...old,
            title,
            selected: renamedVersion(old.selected),
            versions: old.versions.map(renamedVersion),
          },
      );
      query.setQueriesData<LibraryWork[]>(
        { queryKey: ["library", "works"] },
        (old) =>
          old?.map((work) =>
            work.work_id === workId ? { ...work, title } : work,
          ),
      );
      void query.invalidateQueries({ queryKey: ["application"] });
      closeNameEditor();
    } catch (err) {
      setError(String(err));
      notify(String(err));
    } finally {
      nameSavePending.current = false;
      setNameSaving(false);
    }
  };
  const saveNotes = useCallback(async () => {
    if (saving.current) return saving.current;
    if (notes === null || notes === data?.notes) return true;
    const value = notes;
    setNotesSaving(true);
    saving.current = (async () => {
      try {
        await call("games.details.update", {
          work_id: workId,
          fields: { notes: value },
        });
        query.setQueriesData<Details>({ queryKey: ["game-details", workId] },
          (old) => old && { ...old, notes: value });
        setNotes((current) => (current === value ? null : current));
        return true;
      } catch (err) {
        setError(String(err));
        return false;
      } finally {
        saving.current = null;
        setNotesSaving(false);
      }
    })();
    return saving.current;
  }, [notes, data?.notes, workId, query]);
  useEffect(() => {
    registerSave(saveNotes);
    return () => registerSave(null);
  }, [registerSave, saveNotes]);
  const run = async (
    operation: () => Promise<unknown>,
    resetVersion = false,
  ) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if ((await operation()) === false) return;
      if (resetVersion) {
        setVersion("");
      }
      void Promise.all([
        resetVersion && version
          ? query.invalidateQueries({
              queryKey: ["game-details", workId],
              refetchType: "none",
            })
          : detail.refetch(),
        query.invalidateQueries({ queryKey: ["library"] }),
        query.invalidateQueries({ predicate: (q) => q.queryKey[0] === "game-media" && q.queryKey[2] === workId }),
      ]);
    } catch (err) {
      setError(String(err));
      notify(String(err));
    } finally {
      setBusy(false);
    }
  };
  const back = async () => {
    if (await saveNotes()) onClose();
  };
  const { duration, date } = usePlaytimeFormat();
  const versionName = (value: LibraryVersion) =>
    value.version_label || value.game_version || value.title;
  const installations = (data?.versions || []).filter((v) => !v.removed);
  const versionOptions = installations.map((v) => {
    const name = versionName(v);
    const duplicate =
      installations.filter((other) => versionName(other) === name).length > 1;
    return {
      value: v.game_id,
      label: `${name}${duplicate ? ` · ${v.directory || v.exe_path || v.game_id}` : ""}`,
    };
  });
  const automaticVersion = versionOptions.find(
    (option) => option.value === data?.automatic_game_id,
  );
  const start = () =>
    run(async () => {
      if (game && (await saveNotes()) && (await flush()))
        await call("games.launch", { game_id: game.game_id });
    });
  const workbench = () =>
    run(async () => {
      if (game && (await saveNotes()) && (await flush()))
        await native.window("open_game_workbench", {
          game_id: game.game_id,
          tab: defaultWorkbenchTab,
        });
    });
  const activeOther =
    application?.game_running && application.game?.cache_id !== game?.game_id;
  const addVersion = () =>
    run(async () => {
      const path = await native.chooseFile({
        multiple: true,
        title: t("details.add_version"),
      });
      if (!path) return;
      const result = await call("games.add", {
        paths: Array.isArray(path) ? path : [path],
      });
      if (result.added.length)
        await call("games.versions.link", {
          work_id: workId,
          game_ids: result.added,
        });
      if (result.errors.length)
        throw new Error(result.errors.map((e) => e.message).join("\n"));
    });
  return (
    <div className="page-scroll game-detail-page">
      <div className="game-detail-back">
        <Button onClick={() => void back()}>
          <ArrowLeft size={16} />
          {t("details.back")}
        </Button>
      </div>
      {detail.isPending ? (
        <Loading />
      ) : detail.error ? (
        <ErrorState
          message={String(detail.error)}
          retry={() => void detail.refetch()}
        />
      ) : data && game ? (
        <>
          <section className="game-detail-hero">
            <div className="game-detail-art">
              {cover.data?.data_url ? (
                <ImagePreview
                  src={
                    preview.data?.path ? native.imageUrl(preview.data.path) : ""
                  }
                  loading={preview.isPending}
                  error={preview.error ? String(preview.error) : undefined}
                  onRetry={() => void preview.refetch()}
                  alt={data.title}
                  closeLabel={t("common.close")}
                  onOpenChange={setPreviewOpen}
                >
                  <Button
                    variant="item"
                    className="game-detail-cover-preview"
                    aria-label={t("library.preview_cover")}
                  >
                    <img
                      src={cover.data.data_url}
                      alt={data.title}
                      decoding="async"
                    />
                  </Button>
                </ImagePreview>
              ) : (
                <Clock3 size={48} />
              )}
            </div>
            <div className="game-detail-summary">
              <div className="actions"><PluginActions placement="library.details" context={{game_id:game?.game_id}} /></div>
              <PluginSections placement="library.details" context={{game_id:game?.game_id}} />
              <div
                className="game-detail-heading"
                data-editing={nameDraft !== null}
              >
                <PageHeader
                  title={
                    nameDraft === null ? (
                      data.title
                    ) : (
                      <Input
                        className="game-detail-name-input"
                        aria-label={t("library.game_name")}
                        value={nameDraft}
                        disabled={nameSaving}
                        autoFocus
                        onFocus={(event) => event.target.select()}
                        onChange={(event) => setNameDraft(event.target.value)}
                        onKeyDown={(event) => {
                          if (event.nativeEvent.isComposing) return;
                          if (event.key === "Enter") {
                            event.preventDefault();
                            void saveName();
                          } else if (
                            event.key === "Escape" &&
                            !nameSavePending.current
                          ) {
                            event.preventDefault();
                            closeNameEditor();
                          }
                        }}
                      />
                    )
                  }
                  actions={
                    <>
                      {nameDraft === null ? (
                        <Button
                          ref={nameEditButton}
                          variant="ghost"
                          size="icon"
                          className="game-detail-edit-name"
                          aria-label={t("library.rename")}
                          title={t("library.rename")}
                          disabled={busy}
                          onClick={() => {
                            setError("");
                            setNameDraft(data.title);
                          }}
                        >
                          <Pencil size={16} />
                        </Button>
                      ) : (
                        <>
                          <Button
                            variant="primary"
                            size="icon"
                            aria-label={t("common.save")}
                            title={t("common.save")}
                            aria-busy={nameSaving}
                            disabled={nameSaving || !nameDraft.trim()}
                            onClick={() => void saveName()}
                          >
                            <Check size={16} />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={t("common.cancel")}
                            title={t("common.cancel")}
                            disabled={nameSaving}
                            onClick={closeNameEditor}
                          >
                            <X size={16} />
                          </Button>
                        </>
                      )}
                      <Button
                        size="icon"
                        className="game-detail-favorite"
                        aria-label={t(
                          data.favorite
                            ? "details.unfavorite"
                            : "details.favorite",
                        )}
                        aria-pressed={data.favorite}
                        disabled={busy || favorites.pending.has(workId)}
                        onClick={() => {
                          setError("");
                          void favorites.setFavorite(workId, !data.favorite);
                        }}
                      >
                        <Heart
                          size={18}
                          fill={data.favorite ? "currentColor" : "none"}
                        />
                      </Button>
                    </>
                  }
                />
              </div>
              <div className="game-detail-version-select">
                <label htmlFor={versionSelectId}>
                  {t("details.installation")}
                </label>
                <Select
                  id={versionSelectId}
                  label={t("details.installation")}
                  value={version || (installations.some((v) => v.game_id === data.default_game_id) ? data.default_game_id : "")}
                  disabled={busy}
                  options={[
                    {
                      value: "",
                      label: t("details.auto_default"),
                      description: automaticVersion?.label,
                    },
                    ...versionOptions,
                  ]}
                  onChange={(value) => {
                    if (!value && data.default_game_id) {
                      void run(
                        () =>
                          call("games.details.update", {
                            work_id: workId,
                            fields: { default_game_id: "" },
                          }),
                        true,
                      );
                    } else {
                      setVersion(value);
                    }
                  }}
                />
              </div>
              <div className="game-detail-actions">
                <Button
                  variant="primary"
                  disabled={busy || !game.available || Boolean(activeOther)}
                  onClick={() => void start()}
                >
                  <Play size={16} />
                  {t(
                    application?.game_running && !activeOther
                      ? "main.attach_game"
                      : "library.start",
                  )}
                </Button>
                <Button
                  disabled={busy || !game.available || Boolean(activeOther)}
                  onClick={() =>
                    void run(async () => {
                      if ((await saveNotes()) && (await flush())) {
                        await call("games.activate", { game_id: game.game_id });
                        navigate("home");
                      }
                    })
                  }
                >
                  <Home size={16} />
                  {t("library.open_home")}
                </Button>
                <Button
                  disabled={busy || game.removed}
                  onClick={() => void workbench()}
                >
                  <PanelsTopLeft size={16} />
                  {t("desktop.nav.workbench")}
                </Button>
              </div>
              {!game.available && (
                <p className="game-detail-muted">
                  {t("details.version_unavailable")}
                </p>
              )}
            </div>
          </section>
          {error && <ErrorState message={error} />}
          <Tabs
            label={t("details.title")}
            variant="underline"
            value={section}
            onValueChange={setSection}
            tabs={[
              {
                id: "overview",
                label: t("details.overview"),
                content: (
                  <div className="game-detail-columns">
                    <section className="game-detail-panel">
                      <h2>{t("details.about")}</h2>
                      <p className="game-detail-description">
                        {data.metadata.description ||
                          t("details.no_description")}
                      </p>
                      <dl className="game-detail-facts">
                        {(
                          [
                            "developers",
                            "publishers",
                            "release_date",
                            "genres",
                            "languages",
                          ] as const
                        ).map((field) => {
                          const value = data.metadata[field];
                          return value?.length ? (
                            <div key={field}>
                              <dt>{t(`details.${field}`)}</dt>
                              <dd>
                                {Array.isArray(value)
                                  ? value.join(" · ")
                                  : value}{" "}
                                <small className="game-detail-origin">
                                  {String(
                                    data.metadata_sources[field] || "",
                                  ).toUpperCase()}
                                </small>
                              </dd>
                            </div>
                          ) : null;
                        })}
                        <div>
                          <dt>{t("details.imported_at")}</dt>
                          <dd>{date(game.added_at)}</dd>
                        </div>
                        <div>
                          <dt>{t("details.path")}</dt>
                          <dd className="game-detail-path">
                            {game.exe_path || game.directory || "—"}
                          </dd>
                        </div>
                      </dl>
                      <div className="game-detail-actions">
                        {data.links.map((link) => (
                          <Button
                            key={link.url}
                            size="small"
                            onClick={() =>
                              void native
                                .open(link.url)
                                .catch((err) => setError(String(err)))
                            }
                          >
                            <Link2 size={13} />
                            {link.provider.toUpperCase()}
                          </Button>
                        ))}
                        <Button
                          size="small"
                          disabled={busy || game.removed}
                          onClick={() =>
                            void run(() =>
                              call("games.media.refresh", {
                                game_id: game.game_id,
                              }),
                            )
                          }
                        >
                          <RefreshCw size={13} />
                          {t("media.refresh")}
                        </Button>
                      </div>
                    </section>
                    <div className="game-detail-side">
                      <section
                        className="game-detail-panel"
                        aria-label={t("details.playtime")}
                      >
                        <dl className="game-detail-metrics">
                          <div>
                            <dt>{t("details.total_time")}</dt>
                            <dd>{duration(data.playtime.total_seconds)}</dd>
                          </div>
                          <div>
                            <dt>{t("details.version_time")}</dt>
                            <dd>{duration(data.playtime.version_seconds)}</dd>
                          </div>
                          <div className="game-detail-last-played">
                            <dt>{t("details.last_played")}</dt>
                            <dd>{date(data.playtime.last_at)}</dd>
                          </div>
                        </dl>
                      </section>
                      <section className="game-detail-panel">
                        <h2>{t("details.reading")}</h2>
                        {data.reading.status === "ready" ? (
                          <>
                            <Progress
                              value={data.reading.read}
                              total={data.reading.total}
                              label={`${data.reading.percent.toFixed(1)}% · ${data.reading.read} / ${data.reading.total}`}
                            />
                            <p className="game-detail-muted">
                              {t("details.reading_hint")}
                            </p>
                            {data.reading.inherited > 0 && (
                              <p className="game-detail-muted">
                                {t("details.inherited", {
                                  count: data.reading.inherited,
                                })}
                              </p>
                            )}
                          </>
                        ) : (
                          <p className="game-detail-muted">
                            {t(`details.reading_${data.reading.status}`)}
                          </p>
                        )}
                      </section>
                      <section className="game-detail-panel">
                        <h2>{t("details.notes")}</h2>
                        <textarea
                          className="game-detail-notes"
                          aria-label={t("details.notes")}
                          maxLength={20000}
                          disabled={notesSaving}
                          value={notes ?? data.notes}
                          onChange={(event) => setNotes(event.target.value)}
                          onBlur={() => void saveNotes()}
                        />
                        <Button
                          size="small"
                          disabled={notes === null || notesSaving}
                          onClick={() => void saveNotes()}
                        >
                          {t("common.save")}
                        </Button>
                      </section>
                    </div>
                  </div>
                ),
              },
              {
                id: "playtime",
                label: t("details.playtime"),
                content: (
                  <PlaytimePanel
                    key={workId + version}
                    workId={workId}
                    version={version}
                    data={data}
                  />
                ),
              },
              {
                id: "versions",
                label: t("details.versions"),
                content: (
                  <div className="game-detail-versions">
                    <div className="game-detail-actions">
                      <Button disabled={busy} onClick={() => void addVersion()}>
                        <Plus size={15} />
                        {t("details.add_version")}
                      </Button>
                      <Button disabled={busy} onClick={() => setLinking(true)}>
                        <Link2 size={15} />
                        {t("details.link_version")}
                      </Button>
                    </div>
                    {installations.map((v) => (
                      <section
                        className="game-detail-panel game-detail-version"
                        key={v.game_id}
                      >
                        <div className="game-detail-version-head">
                          <Input
                            aria-label={t("details.version_label")}
                            defaultValue={versionName(v)}
                            placeholder={v.game_version || v.title}
                            maxLength={120}
                            disabled={
                              busy ||
                              v.removed ||
                              versionLabels.pending.has(v.game_id)
                            }
                            onBlur={(event) => {
                              const label = event.currentTarget.value.trim();
                              event.currentTarget.value = label;
                              if (
                                label !== versionName(v) &&
                                label !== v.version_label
                              ) {
                                setError("");
                                void versionLabels.save(
                                  workId,
                                  v.game_id,
                                  label,
                                );
                              }
                            }}
                          />
                          {data.default_game_id === v.game_id && (
                            <small>{t("details.default")}</small>
                          )}
                        </div>
                        <dl className="game-detail-facts">
                          <div>
                            <dt>{t("details.engine")}</dt>
                            <dd>
                              {v.engine} {v.engine_version}
                            </dd>
                          </div>
                          <div>
                            <dt>{t("details.detected_version")}</dt>
                            <dd>{v.game_version || "—"}</dd>
                          </div>
                          <div>
                            <dt>{t("details.path")}</dt>
                            <dd className="game-detail-path">
                              {v.exe_path || "—"}
                            </dd>
                          </div>
                        </dl>
                        <div className="game-detail-actions">
                          <Button
                            size="small"
                            disabled={
                              busy ||
                              v.removed ||
                              data.default_game_id === v.game_id
                            }
                            onClick={() =>
                              void run(() =>
                                call("games.details.update", {
                                  work_id: workId,
                                  fields: {
                                    default_game_id: v.game_id,
                                  },
                                }),
                              )
                            }
                          >
                            {t("details.set_default")}
                          </Button>
                          <Button
                            size="small"
                            disabled={busy || !v.available}
                            onClick={() =>
                              void native
                                .window("open_game_directory", v.game_id)
                                .catch((err) => setError(String(err)))
                            }
                          >
                            <FolderOpen size={13} />
                            {t("library.open_directory")}
                          </Button>
                          <Button
                            size="small"
                            disabled={
                              busy || installations.length < 2
                            }
                            onClick={() =>
                              void run(async () => {
                                if (await saveNotes()) {
                                  await call("games.versions.unlink", {
                                    game_id: v.game_id,
                                  });
                                }
                              }, true)
                            }
                          >
                            <Unlink size={13} />
                            {t("details.unlink")}
                          </Button>
                          <Button
                            size="small"
                            variant="danger"
                            disabled={busy || v.removed}
                            onClick={() => setRemoving(v)}
                          >
                            <Trash2 size={13} />
                            {t("details.remove_version")}
                          </Button>
                        </div>
                      </section>
                    ))}
                  </div>
                ),
              },
              {
                id: "gallery",
                label: t("details.gallery"),
                content: (
                  <MediaGallery
                    key={game.game_id}
                    embedded
                    workId={workId}
                    game={game}
                    onClose={() => {}}
                  />
                ),
              },
            ]}
          />
          <Dialog
            open={linking}
            title={t("details.link_version")}
            onOpenChange={setLinking}
            footer={
              <Button
                disabled={busy || !linkWork}
                onClick={() =>
                  void run(async () => {
                    const other = await call("games.details", {
                      work_id: linkWork,
                    });
                    await call("games.versions.link", {
                      work_id: workId,
                      game_ids: other.versions
                        .filter((v) => !v.removed)
                        .map((v) => v.game_id),
                    });
                    setLinking(false);
                  })
                }
              >
                {t("details.link")}
              </Button>
            }
          >
            <Select
              label={t("details.choose_work")}
              value={linkWork}
              onChange={setLinkWork}
              options={[
                { value: "", label: t("details.choose_work") },
                ...(works.data || [])
                  .filter((w) => w.work_id !== workId && w.version_count > 0)
                  .map((w) => ({ value: w.work_id, label: w.title })),
              ]}
            />
            {data.suggestions.map((suggestion) => (
              <Button
                key={suggestion.work_id}
                variant="item"
                onClick={() => setLinkWork(suggestion.work_id)}
              >
                {suggestion.title}
              </Button>
            ))}
          </Dialog>
          {removing && (
            <DeleteGameDialog
              name={versionName(removing)}
              busy={busy || cleanup.feedback.busy}
              error={error}
              feedback={cleanup.feedback}
              onClose={() => { cleanup.reset(); setRemoving(null); }}
              onConfirm={(options) =>
                void run(async () => {
                  if (!(await cleanup.execute([{ method: "games.delete",
                    params: { game_id: removing.game_id } }], options))) return false;
                  setRemoving(null);
                }, options.remove_from_library)
              }
            />
          )}
        </>
      ) : null}
    </div>
  );
}
