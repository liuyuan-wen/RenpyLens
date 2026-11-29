import { UiProvider } from "@renpylens/ui";
// @vitest-environment jsdom
import { afterEach, expect, test, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  ErrorState,
  Field,
  Input,
  NumberInput,
  Switch,
  ImagePreview,
  Tabs,
} from "./ui";

afterEach(cleanup);

test("number drafts allow clearing and reject bounds and step mismatches before committing", () => {
  const change = vi.fn(),
    validity = vi.fn();
  render(
    <NumberInput
      value={1}
      min={0.5}
      max={5}
      step={0.5}
      aria-label="Number"
      onValueChange={change}
      onValidityChange={validity}
      invalidMessage="Invalid number"
    />,
  );
  const input = screen.getByRole("spinbutton");
  for (const value of ["", "0", "6", "1.2"]) {
    fireEvent.change(input, { target: { value } });
    expect(input).toHaveProperty("value", value);
    expect(screen.getByRole("alert").textContent).toBe("Invalid number");
  }
  expect(change).not.toHaveBeenCalled();
  fireEvent.change(input, { target: { value: "1.5" } });
  expect(change).toHaveBeenLastCalledWith(1.5);
  expect(validity).toHaveBeenLastCalledWith(true);
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.click(screen.getByRole("button", {name: "Number +"}));
  expect(change).toHaveBeenLastCalledWith(2);
});

test("controlled tabs preserve the selected section across remounts", () => {
  const change = vi.fn();
  const tabs = [
    { id: "overview", label: "Overview", content: "About" },
    { id: "gallery", label: "Gallery", content: "Artwork" },
  ];
  const { rerender } = render(
    <Tabs
      label="Game"
      value="gallery"
      onValueChange={change}
      tabs={tabs}
      variant="underline"
    />,
  );
  expect(
    screen.getByRole("tab", { name: "Gallery" }).getAttribute("aria-selected"),
  ).toBe("true");
  fireEvent.click(screen.getByRole("tab", { name: "Overview" }));
  expect(change).toHaveBeenCalledWith("overview");
  expect(
    screen.getByRole("tab", { name: "Gallery" }).getAttribute("aria-selected"),
  ).toBe("true");
  rerender(
    <Tabs
      label="Game"
      value="overview"
      onValueChange={change}
      tabs={tabs}
      variant="underline"
    />,
  );
  expect(
    screen.getByRole("tab", { name: "Overview" }).getAttribute("aria-selected"),
  ).toBe("true");
});

test("image preview keeps loading and failures visible and supports navigation and retry", () => {
  vi.stubGlobal("matchMedia", () => ({
    addEventListener() {},
    removeEventListener() {},
  }));
  const next = vi.fn(),
    retry = vi.fn();
  const { rerender } = render(
    <ImagePreview
      open
      src=""
      alt="Artwork"
      closeLabel="Close"
      loading
      onNext={next}
    />,
  );
  expect(
    screen.getByRole("dialog", { name: "Artwork" }).style.visibility,
  ).not.toBe("hidden");
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "ArrowRight" });
  expect(next).toHaveBeenCalledOnce();
  rerender(
    <ImagePreview
      open
      src="broken.png"
      alt="Artwork"
      closeLabel="Close"
      onRetry={retry}
    />,
  );
  fireEvent.error(screen.getByRole("img"));
  expect(screen.getByRole("alert").textContent).toContain(
    "Image could not be loaded",
  );
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(retry).toHaveBeenCalledOnce();
  expect(screen.queryByRole("alert")).toBeNull();
  vi.unstubAllGlobals();
});

test("feedback can be dismissed without retrying and a changed message appears again", () => {
  const retry = vi.fn(),
    dismiss = vi.fn();
  const client = new QueryClient();
  client.setQueryData(["application"], {
    messages: { "common.close": "关闭" },
  });
  const { rerender } = render(
    <ErrorState message="Request failed" retry={retry} onDismiss={dismiss} />,
    {
      wrapper: ({ children }) => (
        <QueryClientProvider client={client}>
          <UiProvider
            text={(key) =>
              key === "common.close"
                ? "关闭"
                : key === "common.retry"
                  ? "Retry"
                  : key
            }
          >
            {children}
          </UiProvider>
        </QueryClientProvider>
      ),
    },
  );
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(retry).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "关闭" }));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(dismiss).toHaveBeenCalledTimes(1);
  expect(retry).toHaveBeenCalledTimes(1);
  rerender(<ErrorState message="Request failed" />);
  expect(screen.queryByRole("alert")).toBeNull();
  rerender(<ErrorState message="Another failure" />);
  expect(screen.getByRole("alert").textContent).toContain("Another failure");
});

test("setting labels and row whitespace do not activate a switch", () => {
  const changed = vi.fn();
  const { container } = render(
    <Field label="Keep names">
      <Switch label="Keep names" checked={false} onChange={changed} />
    </Field>,
  );
  fireEvent.click(container.querySelector(".field")!);
  fireEvent.click(screen.getByText("Keep names"));
  expect(changed).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("switch", { name: "Keep names" }));
  expect(changed).toHaveBeenCalledExactlyOnceWith(true);
});

test("fields retain accessible names and errors without click-to-focus labels", () => {
  render(
    <Field label="API URL" error="Enter a valid URL">
      <Input />
    </Field>,
  );
  const input = screen.getByRole("textbox", { name: "API URL" });
  expect(screen.getByLabelText("API URL")).toBe(input);
  expect(input.getAttribute("aria-invalid")).toBe("true");
  expect(
    document.getElementById(input.getAttribute("aria-describedby")!)
      ?.textContent,
  ).toBe("Enter a valid URL");
  fireEvent.click(screen.getByText("API URL"));
  expect(document.activeElement).not.toBe(input);
  input.focus();
  expect(document.activeElement).toBe(input);
});
