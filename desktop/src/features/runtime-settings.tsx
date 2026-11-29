import React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Field, Select, Switch, ErrorState, Group } from "@renpylens/ui";
import { PluginReplaceDialog, usePluginInstall } from "./plugin-install";
import { call } from "../api";
import { useApplication, useText } from "../state";
import { pluginAccessDenied } from "./availability";

export function RuntimeSettings({ recovery = false }: { recovery?: boolean }) {
  const t = useText(), query = useQueryClient();
  const runtime = useQuery({ queryKey: ["plugin-runtime"], queryFn: () => call("plugins.runtime") });
  const {data:application} = useApplication();
  const plugins = useQuery({queryKey:["plugins"],queryFn:()=>call("plugins.list")});
  const [choices, setChoices] = React.useState<Record<string, string>>({});
  const [error, setError] = React.useState(""), [saved, setSaved] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const running = React.useRef(false);
  const installer = usePluginInstall();
  const state = runtime.data;
  const options = Object.entries(state?.providers ?? {}).filter(([service, providers]) =>
    !service.startsWith("kernel.") && (recovery || providers.length > 1));
  const run = async (operation: () => Promise<unknown>, restart = true) => {
    if (running.current) return;
    running.current = true;
    setError("");
    setBusy(true);
    try {
      if (await operation() === false) return;
      setSaved(restart);
      await Promise.all([
        query.invalidateQueries({queryKey:["plugin-runtime"]}),
        query.invalidateQueries({queryKey:["plugins"]}),
        query.invalidateQueries({queryKey:["application"]}),
      ]);
    }
    catch (reason) { setError(String(reason)); }
    finally { running.current = false; setBusy(false); }
  };
  return <Group title={t(recovery ? "plugins.recovery" : "plugins.services")}>
    {state?.recovery && <ErrorState message={state.recovery} />}
    {error && !installer.replacement && <ErrorState message={error} />}
    {recovery && <>
      <Button disabled={busy} onClick={() => void run(installer.choose,false)}>{t("plugins.install")}</Button>
      <PluginReplaceDialog installer={installer} busy={busy} confirm={() => void run(installer.confirm,false)}>
        {error && <ErrorState message={error} />}
      </PluginReplaceDialog>
      {plugins.data?.map((plugin)=><Field key={plugin.id} label={plugin.name}>
        {plugin.disable_reason && plugin.enabled ? <span>{t(plugin.disable_reason === "required" ? "plugins.required" : "plugins.in_use_short")}</span> :
          <Switch disabled={busy || !state || (!plugin.enabled && pluginAccessDenied(state.feature_access?.[plugin.id]))}
            label={plugin.name} checked={plugin.enabled}
            onChange={(enabled)=>void run(()=>call("plugins.configure",{plugin_id:plugin.id,values:{enabled}}))}/>}
        {plugin.error && <ErrorState message={plugin.error}/>}
        {plugin.enabled && plugin.error && !plugin.restart_required && <Button disabled={busy}
          onClick={() => void run(() => call("plugins.reload", {plugin_id:plugin.id}), false)}>
          {t("plugins.reload")}
        </Button>}
      </Field>)}
    </>}
    {options.map(([service, providers]) => {
      const key = "plugins.service." + service;
      const label = t(key) === key ? service : t(key);
      return <Field key={service} label={label}><Select disabled={busy} label={label} value={choices[service] ?? state?.pending?.[service] ?? state?.bindings[service] ?? ""}
        options={providers.map((id) => ({value:id,label:plugins.data?.find(item => item.id === id)?.name ?? id}))}
        onChange={(value) => {setChoices((old) => ({...old,[service]:value}));setSaved(false);}} /></Field>; })}
    {(recovery || options.length > 0) && <div className="actions"><Button disabled={busy} aria-busy={busy} onClick={() => void run(() => call("plugins.bindings", {bindings:{...(state?.pending ?? application?.settings?.plugin_service_bindings ?? {}),...choices}}))}>
      {t("plugins.bindings.save")}</Button>
      <Button disabled={busy} onClick={() => void run(async () => {
        await call("plugins.discard_bindings");
        setChoices({});
      }, false)}>{t("plugins.bindings.discard")}</Button></div>}
    {(saved || state?.pending) && <p className="muted">{t("plugins.restart")}</p>}
  </Group>;
}
