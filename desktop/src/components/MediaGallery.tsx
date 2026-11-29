import { useEffect, useRef, useState } from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ImagePlus, RefreshCw, Search, Trash2 } from "lucide-react";
import type {
  LibraryGame,
  LibraryVersion,
  LibraryMedia,
  MediaImage,
  MediaItem,
} from "../../../packages/protocol";
import { call, native } from "../api";
import { useText } from "../state";
import {
  Button,
  Dialog,
  Empty,
  ErrorState,
  ImagePreview,
  Loading,
  Tip,
} from "../ui";
import MediaMatcher from "../features/library/MediaMatcher";

const imageKey = (game: string, id: string, thumbnail = false) => [
  "media-image",
  game,
  id,
  thumbnail,
];
const image = (game: string, id: string, thumbnail = false, signal?: AbortSignal) =>
  call("games.media.image", {
    game_id: game,
    candidate_id: id,
    thumbnail,
  }, { signal });

export default function MediaGallery({
  game,
  onClose,
  embedded = false,
  workId,
}: {
  game: LibraryGame;
  onClose: () => void;
  embedded?: boolean;
  workId?: string;
}) {
  const t = useText(),
    query = useQueryClient();
  const removed = Boolean((game as Partial<LibraryVersion>).removed);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const pendingItems = useRef(new Set<string>());
  const [pending, setPending] = useState(new Set<string>());
  const [refreshPending, setRefreshPending] = useState(false);
  const [matching, setMatching] = useState(false);
  const [active, setActive] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now());
  const media = useQuery({
    queryKey: ["game-media", game.game_id, workId],
    queryFn: ({ signal }) =>
      workId
        ? call("games.works.media", {
            work_id: workId,
            game_id: game.game_id,
          }, { signal })
        : call("games.media.list", { game_id: game.game_id }, { signal }),
    refetchInterval: (state) => (state.state.data?.running ? 1000 : false),
  });
  const refreshing = refreshPending || Boolean(media.data?.running);
  const refresh = async (provider?: string) => {
    setRefreshPending(true);
    setError("");
    try {
      await call("games.media.refresh", {
        game_id: game.game_id,
        ...(provider ? { provider } : {}),
      });
      await media.refetch();
    } catch (err) {
      setError(String(err));
    } finally {
      setRefreshPending(false);
    }
  };
  useEffect(() => {
    const current = Date.now();
    setNow(current);
    const timers = (media.data?.sources ?? [])
      .map((source) => (source.retry_at ?? 0) * 1000)
      .filter((time) => time > current)
      .map((time) => setTimeout(() => setNow(Date.now()), time - current + 10));
    return () => timers.forEach(clearTimeout);
  }, [media.data?.sources]);
  const reload = async () => {
    await Promise.all([
      media.refetch(),
      query.invalidateQueries({ queryKey: ["library"] }),
      query.invalidateQueries({ queryKey: ["game-cover", game.game_id] }),
    ]);
  };
  const run = async (operation: () => Promise<unknown>, itemId?: string) => {
    if (busy || (itemId && pendingItems.current.has(itemId))) return;
    if (itemId) {
      pendingItems.current.add(itemId);
      setPending(new Set(pendingItems.current));
    } else setBusy(true);
    setError("");
    try {
      await operation();
      void reload();
    } catch (err) {
      setError(String(err));
    } finally {
      if (itemId) {
        pendingItems.current.delete(itemId);
        setPending(new Set(pendingItems.current));
      } else setBusy(false);
    }
  };
  useEffect(() => {
    if (!game.available) return;
    void call("games.media.refresh", {
      game_id: game.game_id,
      force: false,
      automatic: true,
    })
      .then(() => media.refetch())
      .catch((err) => setError(String(err)));
  }, [game.game_id]);
  const items = media.data?.items ?? [];
  const index = items.findIndex((item) => item.id === active);
  const nearby =
    index < 0 ? [] : items.slice(Math.max(0, index - 1), index + 2);
  const originals = useQueries({
    queries: nearby.map((item) => ({
      queryKey: imageKey(
        item.game_id || game.game_id,
        item.candidate_id || item.id,
      ),
      queryFn: ({ signal }) =>
        image(item.game_id || game.game_id, item.candidate_id || item.id, false, signal),
      staleTime: Infinity,
      gcTime: 60000,
      retry: false,
    })),
  });
  const current = originals[nearby.findIndex((item) => item.id === active)];
  // Fetch and decode only the current original and its immediate neighbours.
  useEffect(() => {
    const images = originals.flatMap((result) =>
      result.data?.path ? [new window.Image()] : [],
    );
    let n = 0;
    for (const result of originals)
      if (result.data?.path)
        images[n++].src = native.imageUrl(result.data.path);
    return () =>
      images.forEach((image) => {
        image.src = "";
      });
  }, [originals.map((result) => result.data?.path ?? "").join("|")]);
  const source = (name: string) =>
    name === "local"
      ? t("media.local")
      : name.startsWith("plugin:")
        ? name.slice(7)
        : name === "steam"
          ? "Steam"
          : name.toUpperCase();
  const mediaLabel = (item: MediaItem) =>
    `${item.sources.map(source).join(" / ")} · ${item.kinds.map((kind) => t(`media.kind.${kind}`)).join(" / ")}`;
  const selected = items.find((item) => item.selected);
  const updateItems = (transform: (items: MediaItem[]) => MediaItem[]) =>
    query.setQueryData<LibraryMedia>(["game-media", game.game_id, workId], (old) =>
      old ? { ...old, items: transform(old.items) } : old);
  const selectImage = (item: MediaItem) =>
    run(async () => {
      await call("games.media.select", {
        game_id: item.game_id || game.game_id,
        candidate_id: item.candidate_id || item.id,
      });
      updateItems((rows) => rows.map((row) => ({ ...row, selected: row.id === item.id })));
    }, item.id);
  const deleteImage = (item: MediaItem) =>
    run(async () => {
      const deletedIndex = items.findIndex((candidate) => candidate.id === item.id);
      const next = items[deletedIndex + 1] || items[deletedIndex - 1];
      await call("games.media.delete", {
        game_id: item.game_id || game.game_id,
        candidate_id: item.candidate_id || item.id,
      });
      updateItems((rows) => rows.filter((row) => row.id !== item.id));
      setActive((current) => current === item.id ? (next?.id ?? null) : current);
      if (workId) void query.invalidateQueries({ queryKey: ["game-details", workId] });
    }, item.id);
  return (
    <GalleryContainer
      embedded={embedded}
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={t("media.title")}
      description={game.title}
      className="media-gallery-dialog"
    >
      <div className="media-gallery-toolbar">
        <Button
          disabled={busy || removed}
          onClick={() =>
            void run(async () => {
              const path = await native.chooseFile({
                filters: [
                  {
                    name: t("library.cover_files"),
                    extensions: ["png", "jpg", "jpeg", "webp", "bmp", "gif"],
                  },
                ],
              });
              if (typeof path === "string")
                await call("games.set_cover", { game_id: game.game_id, path });
            })
          }
        >
          <ImagePlus size={14} />
          {t("media.import")}
        </Button>
        <Button
          disabled={busy || removed}
          aria-expanded={matching}
          onClick={() => setMatching((value) => !value)}
        >
          <Search size={14} />
          {t("media.online_search")}
        </Button>
        <Button
          disabled={busy || removed || refreshing}
          aria-busy={refreshing}
          title={t("media.refresh_tip")}
          onClick={() => void refresh()}
        >
          <RefreshCw size={14} className={refreshing ? "spin" : undefined} />
          {t("media.refresh")}
        </Button>
        <Button
          disabled={busy || removed || !media.data?.manual}
          onClick={() =>
            void run(() =>
              call("games.set_cover", { game_id: game.game_id, path: "" }),
            )
          }
        >
          {t("media.restore")}
        </Button>
      </div>
      <p className="media-current">
        {t("media.current")}:{" "}
        {selected
          ? `${source(selected.source)} · ${t(`media.kind.${selected.kind}`)}`
          : "—"}
        {media.data?.manual ? ` · ${t("media.pinned")}` : ""}
      </p>
      {matching && (
        <MediaMatcher
          key={game.game_id}
          gameId={game.game_id}
          title={game.title}
          bindings={media.data?.bindings ?? []}
          disabled={busy || removed}
          onBind={(match) =>
            run(() =>
              call("games.media.bind", {
                game_id: game.game_id,
                provider: match.provider,
                external_id: match.external_id,
              }),
            )
          }
        />
      )}
      {matching && (
        <div className="media-sources">
          {media.data?.sources.map((status) => {
            const binding = media.data.bindings.find(
              (binding) => binding.provider === status.provider,
            );
            return (
              <div key={status.provider} title={status.error}>
                <span>
                  {source(status.provider)} ·{" "}
                  {binding ? `${binding.title} · ` : ""}
                  {t(`media.status.${status.status}`)}
                </span>
                {status.status === "error" && (
                  <Button
                    size="small"
                    disabled={
                      busy ||
                      removed ||
                      refreshing ||
                      (status.retry_at ?? 0) > now / 1000
                    }
                    onClick={() => void refresh(status.provider)}
                  >
                    {t("common.retry")}
                  </Button>
                )}
              </div>
            );
          })}
        </div>
      )}
      {error && <ErrorState key={error} message={error} />}
      {media.error && (
        <ErrorState
          message={String(media.error)}
          retry={() => void media.refetch()}
        />
      )}
      {media.isPending && <Loading />}
      {!media.isPending && !media.data?.running && !items.length && (
        <Empty title={t("media.empty")} />
      )}
      <div className="media-grid">
        {items.map((item) => (
          <MediaTile
            key={item.id}
            item={item}
            gameId={item.game_id || game.game_id}
            mediaLabel={mediaLabel(item)}
            busy={busy || pending.has(item.id)}
            onPreview={() => setActive(item.id)}
            onSelect={() => void selectImage(item)}
            onDelete={() => void deleteImage(item)}
          />
        ))}
      </div>
      <ImagePreview
        open={index >= 0}
        onOpenChange={(open) => {
          if (!open) setActive(null);
        }}
        src={current?.data ? native.imageUrl(current.data.path) : ""}
        alt={items[index]?.label || game.title}
        closeLabel={t("common.close")}
        loading={current?.isPending}
        error={current?.error ? String(current.error) : undefined}
        onRetry={() => void current?.refetch()}
        onPrevious={
          index > 0 ? () => setActive(items[index - 1].id) : undefined
        }
        onNext={
          index >= 0 && index < items.length - 1
            ? () => setActive(items[index + 1].id)
            : undefined
        }
        caption={
          index >= 0
            ? [
                `${index + 1} / ${items.length}`,
                items[index].label,
                mediaLabel(items[index]),
                `${current?.data?.width ?? items[index].width} × ${current?.data?.height ?? items[index].height}`,
                items[index].original_available ? "" : t("media.legacy"),
              ]
                .filter(Boolean)
                .join(" · ")
            : undefined
        }
        actions={
          index >= 0 && (
            <>
              {error && <ErrorState key={error} message={error} />}
              <MediaActions
                item={items[index]}
                busy={busy || pending.has(items[index].id)}
                size="default"
                onSelect={() => void selectImage(items[index])}
                onDelete={() => void deleteImage(items[index])}
              />
            </>
          )
        }
      />
    </GalleryContainer>
  );
}

function GalleryContainer({
  embedded,
  children,
  ...props
}: React.ComponentProps<typeof Dialog> & { embedded: boolean }) {
  return embedded ? (
    <section className="media-gallery-embedded">{children}</section>
  ) : (
    <Dialog {...props}>{children}</Dialog>
  );
}

function MediaTile({
  item,
  gameId,
  mediaLabel,
  busy,
  onPreview,
  onSelect,
  onDelete,
}: {
  item: MediaItem;
  gameId: string;
  mediaLabel: string;
  busy: boolean;
  onPreview: () => void;
  onSelect: () => void;
  onDelete: () => void;
}) {
  const t = useText(),
    element = useRef<HTMLDivElement>(null),
    [visible, setVisible] = useState(false);
  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { rootMargin: "100px" },
    );
    observer.observe(element.current!);
    return () => observer.disconnect();
  }, []);
  const thumbnail = useQuery({
    queryKey: imageKey(gameId, item.candidate_id || item.id, true),
    queryFn: ({ signal }) => image(gameId, item.candidate_id || item.id, true, signal),
    enabled: visible,
    staleTime: Infinity,
    retry: false,
  });
  return (
    <div ref={element} className="media-tile" data-selected={item.selected}>
      <Button
        variant="item"
        className="media-thumbnail"
        onClick={onPreview}
        aria-label={item.label || t("library.preview_cover")}
      >
        {thumbnail.data?.path ? (
          <img
            src={native.imageUrl(thumbnail.data.path)}
            alt={item.label}
            loading="lazy"
            decoding="async"
          />
        ) : (
          <span>{t("library.preview_cover")}</span>
        )}
      </Button>
      {thumbnail.error && (
        <Button size="small" onClick={() => void thumbnail.refetch()}>
          {t("common.retry")}
        </Button>
      )}
      <Tip label={mediaLabel}>
        <small>{mediaLabel}</small>
      </Tip>
      {item.releases.map((release) => {
        const label = `${release.title} · ${release.languages.join(", ")} · ${t(`media.release.${release.type}`)}`;
        return (
          <Tip key={release.id} label={label}>
            <small>{label}</small>
          </Tip>
        );
      })}
      <div className="media-tile-actions">
        <MediaActions
          item={item}
          busy={busy}
          onSelect={onSelect}
          onDelete={onDelete}
        />
      </div>
    </div>
  );
}

function MediaActions({
  item,
  busy,
  size = "small",
  onSelect,
  onDelete,
}: {
  item: MediaItem;
  busy: boolean;
  size?: "small" | "default";
  onSelect: () => void;
  onDelete: () => void;
}) {
  const t = useText();
  return (
    <>
      <Button size={size} disabled={busy || item.selected} onClick={onSelect}>
        {t(item.selected ? "media.current" : "media.select")}
      </Button>
      <Button
        variant="ghost"
        size={size === "small" ? "small" : "icon"}
        disabled={busy}
        aria-label={t("media.delete")}
        title={t("media.delete")}
        onClick={onDelete}
      >
        <Trash2 size={size === "small" ? 14 : 16} />
      </Button>
    </>
  );
}
