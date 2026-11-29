// @vitest-environment jsdom
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import * as Tooltip from "@radix-ui/react-tooltip";
import { FeedbackButton } from "./FeedbackButton";
import { native } from "../api";
import messages from "../../../assets/locales/zh_CN.json";

vi.mock("../api", () => ({ native: { open: vi.fn() } }));
vi.mock("../state", () => ({
  useText: () => (key: string) =>
    (messages as Record<string, string>)[key] || key,
}));
const clipboard = vi.fn();
const previousClipboard = Object.getOwnPropertyDescriptor(
  navigator,
  "clipboard",
);
beforeEach(() => {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText: clipboard },
  });
  clipboard.mockResolvedValue(undefined);
  vi.mocked(native.open).mockResolvedValue(undefined);
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  if (previousClipboard)
    Object.defineProperty(navigator, "clipboard", previousClipboard);
  else Reflect.deleteProperty(navigator, "clipboard");
});
function setup(content = "请保留 & 和 # 符号\n第二行") {
  render(
    <Tooltip.Provider>
      <FeedbackButton version="v2.0.0" platform="windows" locale="zh_CN" />
    </Tooltip.Provider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "反馈" }));
  fireEvent.change(screen.getByRole("textbox", { name: "标题" }), {
    target: { value: " 问题 & 建议 #1 " },
  });
  fireEvent.change(screen.getByRole("textbox", { name: "反馈内容" }), {
    target: { value: content },
  });
}

test("opens a correctly encoded public issue draft and retains it after returning", async () => {
  setup();
  expect(screen.getByText(/反馈内容公开可见/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "前往 GitHub 提交" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  const url = new URL(vi.mocked(native.open).mock.calls[0][0]);
  expect(url.origin + url.pathname).toBe(
    "https://github.com/liuyuan-wen/RenpyLens/issues/new",
  );
  expect(url.searchParams.get("title")).toBe("问题 & 建议 #1");
  expect(url.searchParams.get("body")).toBe(
    "请保留 & 和 # 符号\n第二行\n\n---\nRenpyLens v2.0.0 · Windows\nUI language: zh_CN",
  );
  expect(clipboard).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "反馈" }));
  expect(screen.getByRole("textbox", { name: "反馈内容" })).toHaveProperty(
    "value",
    "请保留 & 和 # 符号\n第二行",
  );
});

test("blank feedback cannot be submitted, and opening failures keep the editable draft", async () => {
  setup();
  const submit = screen.getByRole("button", { name: "前往 GitHub 提交" });
  fireEvent.change(screen.getByRole("textbox", { name: "标题" }), {
    target: { value: " " },
  });
  expect(submit).toHaveProperty("disabled", true);
  fireEvent.change(screen.getByRole("textbox", { name: "标题" }), {
    target: { value: "Title" },
  });
  vi.mocked(native.open).mockRejectedValueOnce(
    new Error("Could not open browser"),
  );
  fireEvent.click(submit);
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Could not open browser",
  );
  expect(screen.getByRole("textbox", { name: "标题" })).toHaveProperty(
    "value",
    "Title",
  );
  expect(submit).toHaveProperty("disabled", false);
});

test("long feedback copies the complete content and uses a short link with an explicit paste instruction", async () => {
  setup("很长的反馈\n".repeat(100));
  expect(screen.getByText(/请在 GitHub 的正文框中粘贴/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "复制并前往 GitHub" }));
  await waitFor(() => expect(native.open).toHaveBeenCalledOnce());
  expect(clipboard.mock.calls[0][0]).toContain("很长的反馈\n".repeat(99));
  expect(clipboard.mock.calls[0][0]).toContain("RenpyLens v2.0.0 · Windows");
  const url = new URL(vi.mocked(native.open).mock.calls[0][0]);
  expect(url.href.length).toBeLessThan(1800);
  expect(url.searchParams.get("title")).toBe("问题 & 建议 #1");
  expect(url.searchParams.has("body")).toBe(false);
});

test("failed clipboard writes leave long feedback available instead of opening an empty issue", async () => {
  setup("反馈".repeat(500));
  clipboard.mockRejectedValueOnce(new Error("Clipboard unavailable"));
  fireEvent.click(screen.getByRole("button", { name: "复制并前往 GitHub" }));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Clipboard unavailable",
  );
  expect(native.open).not.toHaveBeenCalled();
  expect(screen.getByRole("textbox", { name: "反馈内容" })).toHaveProperty(
    "value",
    "反馈".repeat(500),
  );
});
