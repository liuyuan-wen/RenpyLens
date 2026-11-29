export function frameTransport(): {
  dispose(reason?: string): void;
  invoke(method: string, params?: Record<string, unknown>): Promise<unknown>;
  listen(name: string, callback: (event: { payload: unknown }) => unknown): Promise<() => void>;
};
export function attachFrame(frame: HTMLIFrameElement, options: {
  invoke(method: string, params: Record<string, unknown>): Promise<unknown>;
  subscribe(callback: (name: string, payload: unknown) => void): () => void;
  registerSave(handler: (() => Promise<boolean>) | null): void;
  close(): void;
}): () => void;
