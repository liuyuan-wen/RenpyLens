import { useState, type ReactNode } from "react";
import { ServiceError } from "@renpylens/web-sdk";
import { Button, Dialog } from "../ui";
import { call, native } from "../api";
import { useText } from "../state";
import type { Plugin } from "../domain";

type Versions = { id: string; installed: string; incoming: string };
type Replacement = Versions & { path: string; name: string };

export function usePluginInstall(onInstalled?: (plugins: Plugin[], replacedId?: string) => void) {
  const [replacement, setReplacement] = useState<Replacement | null>(null);
  const install = async (path: string, approved?: Versions) => {
    try {
      const plugins = await call("plugins.install", {path, replacement: approved ?? {}});
      setReplacement(null);
      onInstalled?.(plugins, approved?.id);
      return true;
    } catch (reason) {
      if (!(reason instanceof ServiceError) || reason.code !== "PLUGIN_REPLACE_CONFIRM") throw reason;
      setReplacement({path, ...reason.details as Versions & {name:string}});
      return false;
    }
  };
  return {
    replacement,
    install,
    cancel: () => setReplacement(null),
    choose: async () => {
      const path = await native.chooseFile({filters:[{name:"Plugin ZIP",extensions:["zip"]}]});
      return path ? install(String(path)) : false;
    },
    confirm: async () => {
      if (!replacement) return false;
      const {path,id,installed,incoming} = replacement;
      return install(path,{id,installed,incoming});
    },
  };
}

export function PluginReplaceDialog({installer, busy, confirm, children}: {
  installer: ReturnType<typeof usePluginInstall>; busy: boolean; confirm: () => void; children?: ReactNode;
}) {
  const t = useText(), change = installer.replacement;
  return <Dialog open={!!change} onOpenChange={open => { if (!open && !busy) installer.cancel(); }}
    title={t("plugins.replace_title", {name:change?.name ?? ""})}
    description={t("plugins.replace_versions", {old:change?.installed ?? "", next:change?.incoming ?? ""})}
    footer={<><Button disabled={busy} onClick={installer.cancel}>{t("common.cancel")}</Button>
      <Button variant="primary" disabled={busy} onClick={confirm}>{t("plugins.replace_files")}</Button></>}>
    {children}
  </Dialog>;
}
