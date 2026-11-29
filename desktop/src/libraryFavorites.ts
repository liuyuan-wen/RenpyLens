import { useRef, useState } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { GameDetails, LibraryWork } from "../../packages/protocol";
import { call } from "./api";

export function updateWorkFavorite(
  query: QueryClient,
  workId: string,
  favorite: boolean,
) {
  query.setQueriesData<LibraryWork[]>(
    { queryKey: ["library", "works"] },
    (old) =>
      old?.map((work) =>
        work.work_id === workId ? { ...work, favorite } : work,
      ),
  );
  query.setQueriesData<GameDetails>(
    { queryKey: ["game-details", workId] },
    (old) => (old ? { ...old, favorite } : old),
  );
}

export function useWorkFavorite(onError: (message: string) => void) {
  const query = useQueryClient();
  const saving = useRef(new Set<string>());
  const [pending, setPending] = useState(new Set<string>());
  const setFavorite = async (workId: string, favorite: boolean) => {
    if (saving.current.has(workId)) return;
    saving.current.add(workId);
    setPending(new Set(saving.current));
    const cancelled = Promise.all([
      query.cancelQueries({ queryKey: ["library", "works"] }),
      query.cancelQueries({ queryKey: ["game-details", workId] }),
    ]);
    updateWorkFavorite(query, workId, favorite);
    try {
      await cancelled;
      await call("games.details.update", {
        work_id: workId,
        fields: { favorite },
      });
      updateWorkFavorite(query, workId, favorite);
    } catch (error) {
      updateWorkFavorite(query, workId, !favorite);
      onError(String(error));
    } finally {
      saving.current.delete(workId);
      setPending(new Set(saving.current));
    }
  };
  return { pending, setFavorite };
}
