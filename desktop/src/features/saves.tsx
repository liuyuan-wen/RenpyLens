import {
  createContext,
  useContext,
  useRef,
  useCallback,
  useEffect,
} from "react";
export class SaveRegistry {
  private handlers = new Map<string, () => Promise<boolean>>();
  register(id: string, handler: (() => Promise<boolean>) | null) {
    if (handler) this.handlers.set(id, handler);
    else this.handlers.delete(id);
  }
  async flush() {
    for (const handler of [...this.handlers.values()])
      if (!(await handler())) return false;
    return true;
  }
}
type Register = (id: string, save: (() => Promise<boolean>) | null) => void;
export const ModuleSaveContext = createContext<Register>(() => {});
export function useModuleSave(id: string) {
  const register = useContext(ModuleSaveContext),
    latest = useRef(register);
  latest.current = register;
  return useCallback(
    (save: (() => Promise<boolean>) | null) => latest.current(id, save),
    [id],
  );
}

/** Save a group of child forms both on navigation and before local actions. */
export function useSaveScope(id: string) {
  const saves = useRef(new SaveRegistry());
  const parent = useModuleSave(id);
  const flush = useCallback(() => saves.current.flush(), []);
  const register = useCallback<Register>(
    (key, save) => saves.current.register(key, save),
    [],
  );
  useEffect(() => {
    parent(flush);
    return () => parent(null);
  }, [parent, flush]);
  return { register, flush };
}
