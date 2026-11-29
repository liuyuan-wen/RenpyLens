// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import DeleteGameDialog from "./DeleteGameDialog";
import { call } from "../api";
import { SettingsProvider } from "../state";
import messages from "../../../assets/locales/zh_CN.json";
import type { GameCleanupOptions } from "../../../packages/protocol";

vi.mock("../api", () => ({ call: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function setup(saved: { game_cleanup_options?: GameCleanupOptions } = {}) {
  vi.mocked(call).mockImplementation(async (method, params) => {
    if (method === "settings.patch") {
      Object.assign(saved, (params as { fields: object }).fields);
      return { values: { ...saved } } as never;
    }
    return { settings: { ...saved }, messages } as never;
  });
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  client.setQueryData(["application"], { settings: { ...saved }, messages });
  const confirm = vi.fn(),
    close = vi.fn();
  const view = render(
    <QueryClientProvider client={client}>
      <SettingsProvider>
        <DeleteGameDialog
          name="Story"
          busy={false}
          error=""
          onClose={close}
          onConfirm={confirm}
        />
      </SettingsProvider>
    </QueryClientProvider>,
  );
  return { ...view, confirm, close, saved };
}

const option = (
  key:
    | "delete_translations"
    | "delete_characters"
    | "delete_manual"
    | "remove_from_library"
    | "delete_hook",
) => screen.getByRole("switch", { name: messages[`workbench.${key}`] });

test("translation cleanup defaults to enabled with nested names enabled and manual edits protected", () => {
  const { confirm } = setup();
  expect(option("delete_translations").getAttribute("aria-checked")).toBe(
    "true",
  );
  const children = screen.getByRole("group", {
    name: messages["workbench.delete_translations"],
  });
  expect(
    within(children)
      .getAllByRole("switch")
      .map((item) => [
        item.getAttribute("aria-label"),
        item.getAttribute("aria-checked"),
      ]),
  ).toEqual([
    [messages["workbench.delete_characters"], "true"],
    [messages["workbench.delete_manual"], "false"],
  ]);
  expect(children.textContent).toContain(
    messages["workbench.delete_manual_tip"],
  );
  fireEvent.click(
    screen.getByRole("button", { name: messages["workbench.delete_confirm"] }),
  );
  expect(confirm).toHaveBeenCalledWith({
    delete_translations: true,
    delete_characters: true,
    delete_manual: false,
    uninstall_hook: true,
    remove_from_library: false,
  });
});

test("disabling translation cleanup masks both children while keeping Hook and library cleanup independent", async () => {
  const { confirm, saved } = setup();
  fireEvent.click(option("delete_manual"));
  fireEvent.click(option("delete_translations"));
  expect(screen.queryByRole("group")).toBeNull();
  expect(
    screen.queryByRole("switch", {
      name: messages["workbench.delete_characters"],
    }),
  ).toBeNull();
  expect(
    screen.queryByRole("switch", { name: messages["workbench.delete_manual"] }),
  ).toBeNull();
  fireEvent.click(option("remove_from_library"));
  fireEvent.click(
    screen.getByRole("button", { name: messages["workbench.delete_confirm"] }),
  );
  expect(confirm).toHaveBeenCalledWith({
    delete_translations: false,
    delete_characters: false,
    delete_manual: false,
    uninstall_hook: true,
    remove_from_library: true,
  });
  await waitFor(() =>
    expect(saved.game_cleanup_options).toEqual({
      delete_translations: false,
      delete_characters: true,
      delete_manual: true,
    }),
  );
  fireEvent.click(option("delete_translations"));
  expect(option("delete_characters").getAttribute("aria-checked")).toBe("true");
  expect(option("delete_manual").getAttribute("aria-checked")).toBe("true");
  await waitFor(() =>
    expect(saved.game_cleanup_options?.delete_translations).toBe(true),
  );
});

test("changed translation preferences survive cancel and another application lifecycle", async () => {
  const first = setup();
  fireEvent.click(option("delete_characters"));
  fireEvent.click(option("delete_manual"));
  fireEvent.click(option("delete_translations"));
  await waitFor(() =>
    expect(first.saved.game_cleanup_options).toEqual({
      delete_translations: false,
      delete_characters: false,
      delete_manual: true,
    }),
  );
  fireEvent.click(
    screen.getByRole("button", { name: messages["common.cancel"] }),
  );
  expect(first.close).toHaveBeenCalledTimes(1);
  expect(first.confirm).not.toHaveBeenCalled();
  first.unmount();

  const second = setup(first.saved);
  expect(option("delete_translations").getAttribute("aria-checked")).toBe(
    "false",
  );
  expect(screen.queryByRole("group")).toBeNull();
  fireEvent.click(option("delete_translations"));
  expect(option("delete_characters").getAttribute("aria-checked")).toBe(
    "false",
  );
  expect(option("delete_manual").getAttribute("aria-checked")).toBe("true");
  fireEvent.click(
    screen.getByRole("button", { name: messages["workbench.delete_confirm"] }),
  );
  expect(second.confirm).toHaveBeenCalledWith({
    delete_translations: true,
    delete_characters: false,
    delete_manual: true,
    uninstall_hook: true,
    remove_from_library: false,
  });
  await waitFor(() =>
    expect(second.saved.game_cleanup_options?.delete_translations).toBe(true),
  );
});
