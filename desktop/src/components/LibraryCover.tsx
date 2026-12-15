import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Gamepad2, ImagePlus, Loader2 } from "lucide-react";
import { call, native } from "../api";
import { useText } from "../state";
import type { LibraryGame } from "../domain";
import { Button, ImagePreview } from "../ui";

export default function LibraryCover({
  game,
  loading,
  disabled,
  onChooseCover,
}: {
  game: LibraryGame;
  loading: boolean;
  disabled: boolean;
  onChooseCover: () => void;
}) {
  const t = useText();
  const element = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [pixelRatio, setPixelRatio] = useState(window.devicePixelRatio);
  useEffect(() => {
    if (!visible) return;
    const node = element.current!;
    const measure = () => {
      const rect = node.getBoundingClientRect();
      const scale = Math.min(
        window.devicePixelRatio,
        1280 / rect.width,
        720 / rect.height,
      );
      const width = Math.round(rect.width * scale);
      const height = Math.round(rect.height * scale);
      setSize((previous) =>
        previous.width === width && previous.height === height
          ? previous
          : { width, height },
      );
      setPixelRatio(window.devicePixelRatio);
    };
    let resizeTimer: ReturnType<typeof setTimeout>;
    const schedule = () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(measure, 120);
    };
    const observer = new ResizeObserver(schedule);
    observer.observe(node, {
      box:
        "devicePixelContentBoxSize" in ResizeObserverEntry.prototype
          ? "device-pixel-content-box"
          : "content-box",
    });
    const resolution = window.matchMedia(`(resolution: ${pixelRatio}dppx)`);
    resolution.addEventListener("change", schedule);
    window.addEventListener("resize", schedule);
    measure();
    return () => {
      observer.disconnect();
      clearTimeout(resizeTimer);
      resolution.removeEventListener("change", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, [visible, pixelRatio]);
  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { rootMargin: "200px" },
    );
    observer.observe(element.current!);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (visible && game.exe_path && (game.available || !game.cover_version))
      void call("games.media.refresh", {
        game_id: game.game_id,
        force: false,
        automatic: true,
      }).catch(() => {});
  }, [visible, game.game_id, game.exe_path, game.available, game.cover_version]);
  const image = useQuery({
    queryKey: [
      "game-cover",
      game.game_id,
      game.cover_version,
      size.width,
      size.height,
    ],
    queryFn: () =>
      call("games.cover", {
        game_id: game.game_id,
        ...size,
      }),
    enabled: visible && !!(game.exe_path || game.cover_version) && size.width > 0 && size.height > 0,
    placeholderData: (previous, query) => query?.queryKey[1] === game.game_id ? previous : undefined,
    staleTime: Infinity,
    gcTime: 60000,
    retry: false,
  });
  const preview = useQuery({
    queryKey: ["game-cover", game.game_id, game.cover_version, "original"],
    queryFn: () => call("games.media.image", { game_id: game.game_id }),
    enabled: previewOpen,
    staleTime: Infinity,
    gcTime: 60000,
    retry: false,
  });
  return (
    <div ref={element} className="library-cover">
      {image.data?.data_url ? (
        <ImagePreview
          src={preview.data?.path ? native.imageUrl(preview.data.path) : ""}
          loading={preview.isPending}
          error={preview.error ? String(preview.error) : undefined}
          onRetry={() => void preview.refetch()}
          alt={game.title}
          closeLabel={t("common.close")}
          onOpenChange={setPreviewOpen}
        >
          <Button
            variant="item"
            className="library-cover-preview"
            aria-label={t("library.preview_cover")}
          >
            <img src={image.data.data_url} alt={game.title} decoding="async" />
          </Button>
        </ImagePreview>
      ) : (
        <>
          <div className="library-cover-placeholder">
            {!game.cover_version && loading && !image.data?.data_url ? (
              <span
                role="status"
                aria-label={t("library.cover_searching", { name: game.title })}
              >
                <Loader2 size={18} className="spin" />
              </span>
            ) : (
              <Gamepad2 size={42} strokeWidth={1.1} />
            )}
            <span>{game.title}</span>
          </div>
          {!image.isPending && (
            <Button
              variant="ghost"
              size="icon"
              className="library-cover-edit"
              aria-label={t("library.choose_cover")}
              title={t("library.choose_cover")}
              disabled={disabled}
              onClick={onChooseCover}
            >
              <ImagePlus size={16} />
            </Button>
          )}
        </>
      )}
    </div>
  );
}
