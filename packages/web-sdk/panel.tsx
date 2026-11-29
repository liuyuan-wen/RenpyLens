import React from "react";
import { createRoot } from "react-dom/client";
import { DeclarativePanel, PluginProvider } from "./react";
import type { Host, Definition } from "./index.js";
import "@renpylens/ui/styles.css";

/** Optional prebuilt HTML entry: shares the React renderer, no second widget implementation. */
export function mountPanel(
  element: HTMLElement,
  options: { host?: Host; definition?: Definition } = {},
) {
  const root = createRoot(element);
  root.render(
    <PluginProvider {...options}>
      <DeclarativePanel />
    </PluginProvider>,
  );
  return () => root.unmount();
}
