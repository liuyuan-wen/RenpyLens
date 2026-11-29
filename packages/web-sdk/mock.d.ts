import type { Definition, Entry, Host } from "./index.js";
export function createMockHost(options: {
  definition: Definition;
  entries?: Entry[];
  locale?: string;
  theme?: "light" | "dark" | "system";
  commands?: Record<
    string,
    (
      inputs: Record<string, unknown>,
      entries: Entry[],
    ) => unknown | Promise<unknown>
  >;
}): Host;
