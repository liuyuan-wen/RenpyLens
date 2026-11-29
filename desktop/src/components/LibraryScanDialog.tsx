import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, FolderSearch, Loader2 } from "lucide-react";
import { call } from "../api";
import type { LibraryAddResult, LibraryScan } from "../domain";
import { useText } from "../state";
import { Button, Checkbox, Dialog, Empty, ErrorState } from "../ui";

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

export default function LibraryScanDialog({
  initial,
  onClose,
  onImported,
}: {
  initial: LibraryScan;
  onClose: () => void;
  onImported: (result: LibraryAddResult) => void;
}) {
  const t = useText();
  const scan = useQuery({
    queryKey: ["library-scan", initial.id],
    queryFn: () =>
      call("games.scan_status", { scan_id: initial.id }),
    initialData: initial,
    refetchInterval: ({ state }) =>
      ["running", "cancelling"].includes(state.data?.state || "") ? 250 : false,
    refetchIntervalInBackground: true,
    retry: false,
  });
  const state = scan.data;
  const active = ["running", "cancelling"].includes(state.state);
  const completed = state.state === "completed";
  const activeRef = useRef(active);
  activeRef.current = active;
  const [selected, setSelected] = useState(
    () =>
      new Set(
        initial.games
          .filter((game) => !game.already_added)
          .map((game) => game.game_id),
      ),
  );
  const seen = useRef(new Set(initial.games.map((game) => game.game_id)));
  const attached = useRef(false);
  const [importing, setImporting] = useState(false);
  const [closing, setClosing] = useState(false);
  const [error, setError] = useState("");
  const importable = state.games.filter((game) => !game.already_added);
  const inLibraryCount = state.games.length - importable.length;
  const selectedGames = importable.filter((game) => selected.has(game.game_id));
  useEffect(() => {
    const added = state.games.filter(
      (game) => !game.already_added && !seen.current.has(game.game_id),
    );
    if (added.length) {
      added.forEach((game) => seen.current.add(game.game_id));
      setSelected(
        (old) => new Set([...old, ...added.map((game) => game.game_id)]),
      );
    }
  }, [state.games]);
  useEffect(() => {
    attached.current = true;
    return () => {
      attached.current = false;
      queueMicrotask(() => {
        if (!attached.current && activeRef.current)
          void call("games.scan_cancel", { scan_id: initial.id }).catch(
            () => {},
          );
      });
    };
  }, [initial.id]);
  const close = async () => {
    if (importing || closing) return;
    setClosing(true);
    try {
      if (active) await call("games.scan_cancel", { scan_id: initial.id });
      activeRef.current = false;
      onClose();
    } catch (err) {
      setError(String(err));
      setClosing(false);
    }
  };
  const confirm = async () => {
    if (!completed || importing || !selectedGames.length) return;
    setImporting(true);
    setError("");
    try {
      const paths = selectedGames.map((game) => game.path);
      const result: LibraryAddResult = { added: [], errors: [] };
      // Keep the existing per-request bound, even for large game collections.
      for (let index = 0; index < paths.length; index += 128) {
        const batch = await call("games.add", {
          paths: paths.slice(index, index + 128),
        });
        result.added.push(...batch.added);
        result.errors.push(...batch.errors);
      }
      onImported(result);
    } catch (err) {
      setError(String(err));
      setImporting(false);
    }
  };
  const allSelected =
    !!importable.length && selectedGames.length === importable.length;
  return (
    <Dialog
      open
      title={t("library.add_folder")}
      className="library-scan-dialog"
      onOpenChange={(open) => {
        if (!open) void close();
      }}
      footer={
        <>
          <Button disabled={importing || closing} onClick={() => void close()}>
            {t("common.cancel")}
          </Button>
          <Button
            variant="primary"
            disabled={
              !completed || !selectedGames.length || importing || closing
            }
            aria-busy={importing}
            onClick={() => void confirm()}
          >
            {importing && <Loader2 size={14} className="spin" />}
            {t(importing ? "library.importing" : "library.confirm_import")}
          </Button>
        </>
      }
    >
      <div className="library-scan-body">
        <div className="library-scan-progress">
          <div className="library-scan-summary" role="status">
            {active ? (
              <Loader2 size={16} className="spin" />
            ) : completed ? (
              <CheckCircle2 size={16} />
            ) : (
              <FolderSearch size={16} />
            )}
            <span>
              {t(
                active
                  ? "library.scanning"
                  : completed
                    ? "library.scan_completed"
                    : "library.scan_stopped",
              )}
            </span>
            <small>
              {t("library.scanned_folders", { count: state.progress })}
            </small>
          </div>
          <div
            className="progress-track library-scan-track"
            role="progressbar"
            aria-label={t("library.scanning")}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={completed ? 100 : undefined}
            data-active={active}
          >
            <div />
          </div>
          <div className="library-scan-path" title={state.message}>
            {state.message || "\u00a0"}
          </div>
        </div>
        <div className="library-scan-selection">
          <Button
            size="small"
            disabled={!completed || !importable.length || importing}
            onClick={() =>
              setSelected(
                new Set(
                  state.games
                    .filter((game) => !game.already_added && !allSelected)
                    .map((game) => game.game_id),
                ),
              )
            }
          >
            {t(allSelected ? "library.select_none" : "library.select_all")}
          </Button>
          <span className="library-scan-counts">
            <span>
              {t("library.scan_in_library", { count: inLibraryCount })}
            </span>
            <span>
              {t("library.scan_selected", {
                selected: selectedGames.length,
                count: importable.length,
              })}
            </span>
          </span>
        </div>
        <div
          className="library-scan-list"
          aria-label={t("library.scan_results")}
        >
          {state.games.map((game) => (
            <label
              key={game.game_id}
              className="library-scan-row"
              data-selected={game.already_added || selected.has(game.game_id)}
              data-in-library={game.already_added}
            >
              <Checkbox
                aria-label={game.title}
                disabled={game.already_added || !completed || importing}
                checked={game.already_added || selected.has(game.game_id)}
                onChange={(event) => {
                  const checked = event.target.checked;
                  setSelected((old) => {
                    const next = new Set(old);
                    if (checked) next.add(game.game_id);
                    else next.delete(game.game_id);
                    return next;
                  });
                }}
              />
              <span className="library-scan-game">
                <span className="library-scan-game-title">{game.title}</span>
                <small title={game.path}>{game.path}</small>
              </span>
              <span className="library-scan-game-meta">
                <small>{ENGINE_NAMES[game.engine] || game.engine}</small>
                {game.already_added && <small>{t("library.in_library")}</small>}
              </span>
            </label>
          ))}
          {!state.games.length && (
            <Empty
              title={t(active ? "library.scanning" : "library.no_games_found")}
            />
          )}
        </div>
        {!!state.errors.length && (
          <details className="library-scan-errors">
            <summary>
              {t("library.scan_issues", { count: state.errors.length })}
            </summary>
            {state.errors.map((item, index) => (
              <p key={index}>
                {item.path}: {item.message}
              </p>
            ))}
          </details>
        )}
        {(error || state.error || scan.error) && (
          <ErrorState message={error || state.error || String(scan.error)} />
        )}
      </div>
    </Dialog>
  );
}
