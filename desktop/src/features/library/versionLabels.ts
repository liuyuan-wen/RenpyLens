import { useRef, useState } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { GameDetails, LibraryWork } from "../../../../packages/protocol";
import { call } from "../../api";

export function updateVersionLabel(
  query: QueryClient,
  workId: string,
  gameId: string,
  label: string,
) {
  query.setQueriesData<GameDetails>(
    { queryKey: ["game-details", workId] },
    (old) =>
      old
        ? {
            ...old,
            selected:
              old.selected.game_id === gameId
                ? { ...old.selected, version_label: label }
                : old.selected,
            versions: old.versions.map((version) =>
              version.game_id === gameId
                ? { ...version, version_label: label }
                : version,
            ),
          }
        : old,
  );
  query.setQueriesData<LibraryWork[]>(
    { queryKey: ["library", "works"] },
    (old) =>
      old?.map((work) =>
        work.work_id === workId && work.game_id === gameId
          ? { ...work, version_label: label }
          : work,
      ),
  );
  void query.invalidateQueries({
    queryKey: ["game-media"],
    predicate: (entry) => entry.queryKey[2] === workId,
  });
}

export function useVersionLabels(onError: (message: string) => void) {
  const query = useQueryClient();
  const saving = useRef(new Set<string>());
  const [pending, setPending] = useState(new Set<string>());
  const save = async (workId: string, gameId: string, label: string) => {
    if (saving.current.has(gameId)) return;
    saving.current.add(gameId);
    setPending(new Set(saving.current));
    try {
      await Promise.all([
        query.cancelQueries({ queryKey: ["game-details", workId] }),
        query.cancelQueries({ queryKey: ["library", "works"] }),
      ]);
      await call("games.versions.update", { game_id: gameId, label });
      updateVersionLabel(query, workId, gameId, label);
    } catch (error) {
      onError(String(error));
    } finally {
      saving.current.delete(gameId);
      setPending(new Set(saving.current));
    }
  };
  return { pending, save };
}
