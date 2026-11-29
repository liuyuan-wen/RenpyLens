// @vitest-environment jsdom
import React from "react";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { Blocks } from "lucide-react";
import { ModulePage, type ModuleServices } from "./index";
import { uiModules } from "./registry";

afterEach(cleanup);

test("pages wait for activation and discard component state on plugin replacement", () => {
  const services = {registerSave: () => {}} as unknown as ModuleServices;
  render(<ModulePage id="test" services={services} />);
  expect(screen.queryByRole("textbox")).toBeNull();
  const page = () => <input aria-label="Draft" defaultValue="new" />;
  let release: () => void = () => {};
  try {
    act(() => { release = uiModules.register("test", [{id:"test", icon:Blocks, generation:1, page}]); });
    (screen.getByRole("textbox") as HTMLInputElement).value = "previous generation";
    act(() => { release(); });
    expect(screen.queryByRole("textbox")).toBeNull();
    act(() => { release = uiModules.register("test", [{id:"test", icon:Blocks, generation:2, page}]); });
    expect((screen.getByRole("textbox") as HTMLInputElement).value).toBe("new");
  } finally {
    act(() => { release(); });
  }
});
