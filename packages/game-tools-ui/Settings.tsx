import React, { useEffect, useState } from "react";
import { host } from "@renpylens/web-sdk";
import { Button, ErrorState, Field, Group, Loading, PageHeader, Switch } from "@renpylens/ui";
import { CheckCheck, Gamepad2, RefreshCw } from "lucide-react";
import "@renpylens/ui/styles.css";
import "./settings.css";

type Options = { enabled: boolean; features: Record<string, boolean> };
type State = {
  game: { cache_id: string; title: string } | null;
  supported: boolean;
  connection: string;
  options: Options;
};
type Definition = {
  title: string;
  kind: string;
  features: { id: string; label: string; hint?: string }[];
};
type Service = {
  call(method: "status", params: Record<string, never>): Promise<unknown>;
  call(method: "configure", params: { game_id: string; options: Partial<Options> }): Promise<unknown>;
};

export function GameToolsSettings({ definition, service }: { definition: Definition; service: Service }) {
  const [state, setState] = useState<State | null>(null);
  const [messages, setMessages] = useState<Record<string, string> | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const game = state?.game;
  const canConfigure = Boolean(game && state?.supported) && !busy;

  async function refresh() {
    try {
      setState(await service.call("status", {}) as State);
      setError("");
    } catch (reason) {
      setError(String(reason));
    }
  }

  useEffect(() => {
    let disposed = false;
    const releases: (() => void)[] = [];
    function retain(release: () => void) {
      if (disposed) release();
      else releases.push(release);
    }

    async function start() {
      retain(await host.followTheme(async ({ locale }) => {
        try {
          let response = await fetch(`../locales/${locale}.json`);
          if (!response.ok) response = await fetch("../locales/en_US.json");
          const texts = await response.json();
          if (!disposed) setMessages(texts);
        } catch (reason) {
          if (!disposed) setError(String(reason));
        }
      }));
      if (disposed) return;
      await refresh();
      for (const event of ["settings.changed", "session.selected", "game.extensions.changed", "game.extensions.event"] as const) {
        if (disposed) return;
        retain(await host.events.subscribe(event, refresh));
      }
    }

    void start().catch(reason => { if (!disposed) setError(String(reason)); });
    return () => {
      disposed = true;
      releases.forEach(release => release());
    };
  }, [service]);

  async function update(options: Partial<Options>) {
    if (!game || !canConfigure) return;
    setBusy(true);
    setError("");
    try {
      setState(await service.call("configure", { game_id: game.cache_id, options }) as State);
    } catch (reason) {
      setError(String(reason));
    } finally {
      setBusy(false);
    }
  }

  function enableAll() {
    const features = Object.fromEntries(definition.features.map(feature => [feature.id, true]));
    void update({ enabled: true, features });
  }

  const rpgmaker = definition.kind === "rpgmaker";
  const titleKey = rpgmaker ? "main.rpgmaker_qol_help_title" : "renpy_tools.title";
  const selectedFeatures = state?.options.features;
  const status = game && (!state.supported ? messages?.["tools.unsupported"]
    : state.connection === "legacy" ? messages?.["tools.legacy"]
    : state.connection !== "ready" ? messages?.["tools.pending"] : "");

  return (
    <main className="game-tools-settings">
      <PageHeader
        title={messages?.[titleKey] ?? definition.title}
        actions={messages && (
          <Button size="small" disabled={busy} onClick={() => void refresh()}>
            <RefreshCw aria-hidden="true" />
            {messages["tools.refresh"]}
          </Button>
        )}
      />
      {error && <ErrorState message={error} />}
      {(!messages || !state) && !error && <Loading />}
      {messages && state && (
        <section className="game-tools-scope">
          <Gamepad2 className="game-tools-icon" size={18} aria-hidden="true" />
          <div className="game-tools-game">
            {game ? <h2>{game.title}</h2> : <p>{messages["tools.select_game"]}</p>}
            {status && <p role="status">{status}</p>}
          </div>
          <Field label={messages["tools.enable"]}>
            <Switch label={messages["tools.enable"]} checked={state.supported && state.options.enabled}
              disabled={!canConfigure} onChange={enabled => void update({ enabled })} />
          </Field>
        </section>
      )}
      {messages && (
        <Group
          title={messages["tools.features"]}
          description={messages["tools.toolbar"]}
          actions={(
            <Button size="small" className="game-tools-enable-all" disabled={!canConfigure} onClick={enableAll}>
              <CheckCheck size={14} aria-hidden="true" />
              {messages["tools.enable_all"]}
            </Button>
          )}
        >
          {definition.features.map(feature => {
            const label = messages[feature.label];
            return (
              <Field key={feature.id} label={label} hint={messages[feature.hint ?? feature.label + "_tip"]}>
                <Switch label={label} checked={Boolean(selectedFeatures?.[feature.id])} disabled={!canConfigure}
                  onChange={value => void update({ features: { ...selectedFeatures, [feature.id]: value } })} />
              </Field>
            );
          })}
        </Group>
      )}
      {messages && rpgmaker && (
        <footer className="game-tools-footer"><p>{messages["tools.shortcuts"]}</p></footer>
      )}
    </main>
  );
}
