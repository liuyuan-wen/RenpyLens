import { useEffect, useRef, useState } from "react";
import type { CleanupProgress, CommandParams } from "../../../packages/protocol";
import { call, subscribe } from "../api";

export type CleanupOptions = Required<
  Omit<CommandParams["games.delete"], "game_id" | "cleanup_id">
>;
export type CleanupRequest =
  | { method: "games.delete"; params: { game_id: string } }
  | { method: "games.works.delete"; params: { work_id: string } }
  | { method: "games.delete_all"; params: Record<string, never> };

export type CleanupFeedback = {
  busy: boolean;
  progress?: CleanupProgress;
  elapsed: number;
  uncertain: boolean;
  unknown: boolean;
  stopped: boolean;
  batch: { completed: number; total: number };
  stopRequested: boolean;
};

export function mergeCleanupProgress(
  current: CleanupProgress | undefined,
  next: CleanupProgress,
  id: string,
): CleanupProgress | undefined {
  if (next.cleanup_id !== id || (current && next.seq <= current.seq)) return current;
  if (current?.state !== undefined && current.state !== "running" && next.state === "running")
    return current;
  return next;
}

const disconnectedError = (error: unknown) =>
  /disconnected|not connected|connection (?:closed|lost)|core (?:stopped|unavailable)/i.test(String(error));

export function useGameCleanup() {
  const [feedback, setFeedback] = useState<CleanupFeedback>({
    busy: false, elapsed: 0, uncertain: false, unknown: false, stopped: false,
    batch: { completed: 0, total: 0 }, stopRequested: false,
  });
  const mounted = useRef(true);
  const active = useRef("");
  const running = useRef(false);
  const disconnected = useRef(false);
  const stop = useRef(false);
  const began = useRef(0);
  const listening = useRef<Promise<void> | undefined>(undefined);
  const off = useRef<(() => void) | undefined>(undefined);
  const subscriptionEpoch = useRef(0);
  const endRecoveryWait = useRef<(() => void) | undefined>(undefined);
  const completed = useRef(new Set<number>());
  const attempt = useRef("");
  const update = (change: Partial<CleanupFeedback>) => {
    if (mounted.current) setFeedback((old) => ({ ...old, ...change }));
  };

  const listen = () => {
    if (!listening.current) {
      const epoch = subscriptionEpoch.current;
      listening.current = Promise.resolve(subscribe((...[method, payload]) => {
        if (!mounted.current || epoch !== subscriptionEpoch.current) return;
        if (method === "games.cleanup_progress") {
          if (mounted.current) setFeedback((old) => ({ ...old,
            progress: mergeCleanupProgress(old.progress, payload, active.current) }));
        } else if (method === "disconnected") {
          disconnected.current = true;
          if (running.current) update({ uncertain: true });
        } else if (method === "ready") {
          disconnected.current = false;
        }
      })).then((unsubscribe) => {
        if (mounted.current && epoch === subscriptionEpoch.current) off.current = unsubscribe;
        else unsubscribe?.();
      }).catch((error) => {
        if (epoch === subscriptionEpoch.current) listening.current = undefined;
        throw error;
      });
    }
    return listening.current;
  };

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      stop.current = true;
      subscriptionEpoch.current++;
      off.current?.();
      off.current = undefined;
      listening.current = undefined;
      endRecoveryWait.current?.();
    };
  }, []);
  useEffect(() => {
    if (!feedback.busy) return;
    const tick = window.setInterval(() => update({ elapsed: Math.floor((performance.now()-began.current)/1000) }), 1000);
    return () => window.clearInterval(tick);
  }, [feedback.busy]);

  const recover = async (id: string): Promise<CleanupProgress | null> => {
    update({ uncertain: true });
    while (mounted.current) {
      try {
        const state = await call("games.cleanup_status", { cleanup_id: id });
        if (!state || state.cleanup_id !== id) {
          update({ uncertain: false, unknown: true });
          return null;
        }
        if (mounted.current) setFeedback((old) => ({ ...old, uncertain: false,
          progress: mergeCleanupProgress(old.progress, state, id) }));
        if (state.state !== "running") return state;
      } catch {
        update({ uncertain: true });
      }
      if (!mounted.current) break;
      await new Promise<void>((resolve) => {
        const finish = () => {
          window.clearTimeout(timer);
          endRecoveryWait.current = undefined;
          resolve();
        };
        const timer = window.setTimeout(finish, 750);
        endRecoveryWait.current = finish;
      });
    }
    return null;
  };

  const execute = async (
    requests: CleanupRequest[], options: CleanupOptions, prepare?: () => Promise<boolean>,
  ): Promise<boolean> => {
    if (running.current) return false;
    running.current = true;
    stop.current = false;
    began.current = performance.now();
    const signature = JSON.stringify([requests, options]);
    if (attempt.current !== signature) completed.current.clear();
    attempt.current = signature;
    update({ busy: true, progress: undefined, elapsed: 0, uncertain: false, unknown: false,
      stopped: false, stopRequested: false, batch: { completed: completed.current.size, total: requests.length } });
    try {
      await listen();
      if (prepare && !(await prepare())) return false;
      for (let index = 0; index < requests.length; index++) {
        if (completed.current.has(index)) continue;
        if (stop.current) { update({ stopped: true }); return false; }
        const request = requests[index];
        const id = crypto.randomUUID();
        active.current = id;
        disconnected.current = false;
        update({ progress: { cleanup_id: id, seq: 0, state: "running", phase: "preparing",
          current: 0, total: 0, completed: 0, uninstalled: 0 } });
        try {
          await call(request.method, { ...request.params, ...options, cleanup_id: id });
        } catch (error) {
          if (!disconnected.current && !disconnectedError(error)) throw error;
          const result = await recover(id);
          if (!result) return false;
          if (result.state === "failed") throw error;
        }
        completed.current.add(index);
        update({ uncertain: false, batch: { completed: completed.current.size, total: requests.length } });
      }
      completed.current.clear();
      attempt.current = "";
      return true;
    } finally {
      running.current = false;
      active.current = "";
      update({ busy: false });
    }
  };

  return { feedback, execute, stopAfterCurrent: () => {
    stop.current = true;
    update({ stopRequested: true });
  }, reset: () => {
    if (running.current) return;
    completed.current.clear();
    attempt.current = "";
    update({ progress: undefined, unknown: false, uncertain: false, stopped: false });
  } };
}
