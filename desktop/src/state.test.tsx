// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import {
  render,
  screen,
  fireEvent,
  act,
  cleanup,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SettingsProvider, useSettings } from "./state";
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  delete window.__RENPYLENS_TEST_RPC__;
});
function Harness() {
  const { patch, flush, drafts, error } = useSettings();
  return (
    <>
      <input
        aria-label="draft"
        value={String(drafts.batch_prompt || "")}
        onChange={(e) => patch("batch_prompt", e.target.value)}
      />
      <button onClick={() => void flush()}>Flush</button>
      <button
        aria-label="partial"
        onClick={() => {
          patch("ocr", { interval_ms: 2000 });
          void flush(["ocr"]);
        }}
      >
        Partial
      </button>
      <span role="alert">{error}</span>
    </>
  );
}
function setup() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <SettingsProvider>
        <Harness />
      </SettingsProvider>
    </QueryClientProvider>,
  );
}
test("debounces text edits into one persisted field patch", async () => {
  vi.useFakeTimers();
  const rpc = vi.fn(async () => ({ values: { batch_prompt: "final" } }));
  window.__RENPYLENS_TEST_RPC__ = rpc;
  setup();
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "draft" } });
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "final" } });
  expect(rpc).not.toHaveBeenCalled();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(600);
  });
  expect(rpc).toHaveBeenCalledTimes(1);
  expect(rpc).toHaveBeenCalledWith("settings.patch", {
    fields: { batch_prompt: "final" },
  });
});
test("failed validation keeps the draft and allows correcting it", async () => {
  const rpc = vi
    .fn()
    .mockRejectedValueOnce(new Error("Invalid prompt"))
    .mockResolvedValue({ values: { batch_prompt: "valid" } });
  window.__RENPYLENS_TEST_RPC__ = rpc;
  setup();
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "invalid" },
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Flush" }));
  });
  expect(screen.getByRole("textbox")).toHaveProperty("value", "invalid");
  expect(screen.getByRole("alert").textContent).toContain("Invalid prompt");
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "valid" } });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Flush" }));
  });
  expect(screen.getByRole("alert").textContent).toBe("");
});

test("a failed in-flight save never requeues an older draft over a newer save", async () => {
  let rejectFirst: (error: Error) => void = () => {};
  const first = new Promise((_, reject) => {
    rejectFirst = reject;
  });
  const rpc = vi
    .fn()
    .mockReturnValueOnce(first)
    .mockResolvedValue({ values: { batch_prompt: "new" } });
  window.__RENPYLENS_TEST_RPC__ = rpc;
  setup();
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "old" } });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Flush" }));
  });
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "new" } });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Flush" }));
  });
  await act(async () => {
    rejectFirst(new Error("network failure"));
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Flush" }));
  });
  expect(
    rpc.mock.calls.map(([, params]) => params.fields.batch_prompt),
  ).toEqual(["old", "new"]);
  expect(screen.getByRole("alert").textContent).toBe("");
});

test("flushing OCR preserves the autosave timer of other pending fields", async () => {
  vi.useFakeTimers();
  const rpc = vi.fn(async () => ({ values: {} }));
  window.__RENPYLENS_TEST_RPC__ = rpc;
  setup();
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "pending prompt" },
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "partial" }));
  });
  expect(rpc).toHaveBeenCalledWith("settings.patch", {
    fields: { ocr: { interval_ms: 2000 } },
  });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(600);
  });
  expect(rpc).toHaveBeenCalledWith("settings.patch", {
    fields: { batch_prompt: "pending prompt" },
  });
});
