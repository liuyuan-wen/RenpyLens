import * as React from "react";
import * as Tooltip from "@radix-ui/react-tooltip";

export type UiText = (key: string) => string;
const defaults: Record<string, string> = {
  "common.close": "Close",
  "common.retry": "Retry",
  "common.cancel": "Cancel",
  "common.save": "Save",
  "common.previous": "Previous",
  "common.next": "Next",
  "common.loading": "Loading",
  "common.image_failed": "Image could not be loaded",
  "common.show_hide_key": "Show/hide password",
  "ui.field_help": "About {field}",
};
const Text = React.createContext<UiText>((key) => defaults[key] ?? key);
export function useUiText() {
  return React.useContext(Text);
}
export function UiProvider({
  children,
  text,
  theme,
  locale,
}: {
  children: React.ReactNode;
  text?: UiText;
  theme?: "system" | "light" | "dark";
  locale?: string;
}) {
  React.useEffect(() => {
    if (!theme) return;
    const media = matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      document.documentElement.dataset.theme =
        theme === "system" ? (media.matches ? "dark" : "light") : theme;
    };
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [theme]);
  React.useEffect(() => {
    if (locale) document.documentElement.lang = locale.replace("_", "-");
  }, [locale]);
  return (
    <Text.Provider value={text ?? ((key) => defaults[key] ?? key)}>
      <Tooltip.Provider delayDuration={400}>{children}</Tooltip.Provider>
    </Text.Provider>
  );
}
