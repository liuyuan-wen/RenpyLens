import { PluginSections } from "../../../desktop/src/features/plugin-contributions";
import { Fragment, useEffect, useRef, useState } from "react";
import {
  Gamepad2,
  Play,
  Unplug,
  ArrowUpRight,
  ArrowRight,
  Eye,
  EyeOff,
  RotateCcw,
  MousePointerClick,
  Info,
  Trash2,
} from "lucide-react";
import { useApplication, useSettings, useText } from "../../../desktop/src/state";
import { call, native } from "../../../desktop/src/api";
import { Button, PageHeader, Group, Field, Select, ErrorState } from "../../../desktop/src/ui";
import { LanguageInput, ModelSetting } from "../../../desktop/src/forms";
import { OpenConfigDirectoryButton } from "../../../desktop/src/components/OpenConfigDirectoryButton";
import { PluginHomeActions } from "../../../desktop/src/features/plugin-home-actions";
import { ModelConnectionTest } from "../../../desktop/src/components/ModelConnectionTest";
import { visibleServiceProviders } from "../../../desktop/src/providers";
import { translationProviderAvailable } from '../../../desktop/src/features/availability';

export default function Home({
  navigate,
}: {
  navigate: (page: string, options?: { gameId?: string }) => void;
}) {
  const { data, refetch } = useApplication(),
    { patch, flush, drafts } = useSettings(),
    t = useText(),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [picking, setPicking] = useState(false),
    [attachmentStatus, setAttachmentStatus] = useState(""),
    [dragging, setDragging] = useState(false);
  const pickingWindow = useRef(false);
  useEffect(() => {
    const hover = (event: Event) =>
      setDragging((event as CustomEvent<boolean>).detail);
    const reset = () => setDragging(false);
    window.addEventListener("renpylens-game-drag", hover);
    window.addEventListener("blur", reset);
    return () => {
      window.removeEventListener("renpylens-game-drag", hover);
      window.removeEventListener("blur", reset);
      if (pickingWindow.current) {
        pickingWindow.current = false;
        void call("games.cancel_window_pick").catch(() => {});
      }
    };
  }, []);
  if (!data) return null;
  const run = async (operation: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    setAttachmentStatus("");
    try {
      await operation();
      void refetch();
    } catch (err) {
      setAttachmentStatus("");
      setError(String(err));
    } finally {
      setBusy(false);
    }
  };
  const choose = () =>
    run(async () => {
      const path = await native.chooseFile({
        title: t("file.choose_game"),
        directory: data.capabilities.platform === "macos",
      });
      if (path) await call("games.select", { path: String(path) });
    });
  const chooseWindow = () =>
    run(async () => {
      pickingWindow.current = true;
      setPicking(true);
      try {
        if (!(await flush()) || !pickingWindow.current) return;
        const { pid } = await call("games.pick_window");
        if (pickingWindow.current && pid) {
          pickingWindow.current = false;
          setPicking(false);
          setAttachmentStatus("main.attaching_game");
          await call("games.attach", { pid });
          setAttachmentStatus("main.game_attached");
        }
      } finally {
        pickingWindow.current = false;
        setPicking(false);
      }
    });
  const cancelWindow = async () => {
    pickingWindow.current = false;
    try {
      await call("games.cancel_window_pick");
    } catch (err) {
      setError(String(err));
    }
  };
  const startGame = () =>
    run(async () => {
      if (data.game_connected) {
        await call("games.disconnect", { keep_selected: true });
        return;
      }
      if (await flush()) await call("games.start");
    });
  const engine = String(
    drafts.translation_engine ?? data.settings.translation_engine,
  );
  const provider = data.providers.find((item) => item.id === engine);
  const providers = visibleServiceProviders(data.providers, data.settings).filter(provider=>translationProviderAvailable(data,provider));
  const unavailable=!!provider && !translationProviderAvailable(data,provider);
  const hidden = provider && !providers.some((item) => item.id === provider.id);
  return (
    <div className="home-page">
      <div className="page-scroll">
        <PageHeader
          title={t("desktop.nav.home")}
          actions={<PluginHomeActions />}
        />
        <Button
          variant="item"
          className="game-card"
          data-dragging={dragging}
          aria-label={t("file.choose_game")}
          disabled={busy}
          onClick={() => void choose()}
        >
          <div className="game-icon" aria-hidden="true">
            <Gamepad2 size={28} strokeWidth={1.4} />
          </div>
          <div className="game-card-copy">
            <h2>{data.game?.title || t("desktop.choose_game")}</h2>
            <p>
              {data.game
                ? `${data.game.engine.replaceAll("_", " ").toUpperCase()} · ${data.game.exe_path.split(/[\\/]/).pop()}`
                : "Ren’Py · RPGM · Flash · ExHIBIT · Artemis · CatSystem2 · Unity · KiriKiri2 · System · Godot · Majiro · Clickteam · UE4 · NScripter · ONScripter · YU-RIS · YOFU"
                    .split(" · ")
                    .map((engine, index, engines) => (
                      <Fragment key={engine}>
                        <span className="game-engine">
                          {engine}{index < engines.length - 1 ? "\u00a0·" : ""}
                        </span>{" "}
                      </Fragment>
                    ))}
            </p>
          </div>
        </Button>
        <div className="home-start">
          <Button
            variant="primary"
            size="large"
            title={t(
              data.game_connected
                ? "main.detach_game_tip"
                : data.game_running
                  ? "main.attach_game_tip"
                  : "main.start_game_tip",
            )}
            disabled={!data.game || busy}
            onClick={() => void startGame()}
          >
            {data.game_connected ? <Unplug size={16} /> : <Play size={16} />}
            {t(
              data.game_connected
                ? "main.detach_game"
                : data.game_running
                  ? "main.attach_game"
                  : "main.start_game",
            )}
          </Button>
          <Button
            size="large"
            title={t("main.select_game_window_tip")}
            disabled={(busy && !picking) || data.capabilities.wayland}
            onClick={() => void (picking ? cancelWindow() : chooseWindow())}
          >
            <MousePointerClick size={16} />
            {t(
              picking
                ? "main.cancel_window_pick"
                : attachmentStatus === "main.attaching_game"
                  ? "main.attaching_game"
                  : "main.select_game_window",
            )}
          </Button>
          <div className="home-game-actions">
            <Button
              size="large"
              disabled={!data.game || busy}
              onClick={() =>
                navigate("library", { gameId: data.game!.cache_id })
              }
            >
              <Info size={16} />
              {t("main.game_details")}
            </Button>
            <Button
              variant="danger"
              size="large"
              className="home-disconnect"
              title={t("main.disconnect_game")}
              aria-label={t("main.disconnect_game")}
              disabled={!data.game || busy}
              onClick={() => void run(() => call("games.disconnect"))}
            >
              <Trash2 size={16} />
            </Button>
          </div>
          {(picking || attachmentStatus) && (
            <p className="home-window-pick" role="status">
              {t(
                picking ? "main.select_game_window_pending" : attachmentStatus,
              )}
            </p>
          )}
        </div>
        {error && <ErrorState message={error} />}
        <Group
          title={t("desktop.translation")}
          actions={
            <div className="actions home-translation-actions">
              <ModelConnectionTest provider={provider} />
              <Button onClick={() => navigate("services")}>
                {t("desktop.configure_services")}
                <ArrowUpRight size={14} />
              </Button>
            </div>
          }
        >
          <Field label={t("main.engine")}>
            <Select
              label={t("main.engine")}
              value={engine}
              displayValue={
                unavailable ? t('plugins.unavailable',{name:provider.name}) : hidden
                  ? t("desktop.service_hidden", { name: provider.name })
                  : !provider
                    ? t("plugins.unavailable", {
                        name: engine,
                      })
                    : undefined
              }
              disabled={!providers.length}
              onChange={(value) => patch("translation_engine", value, true)}
              options={providers.map((item) => ({
                value: item.id,
                label: item.name,
              }))}
            />
          </Field>
          {unavailable && <p role="status">{t('plugins.unavailable',{name:provider.name})} <Button onClick={()=>navigate('plugins')}>{t('desktop.nav.plugins')}</Button></p>}
          {provider && !unavailable && provider.protocol !== "plugin" && (
            <ModelSetting key={provider.id} provider={provider} />
          )}
          <Field
            label={`${t("settings.source_language")} → ${t("settings.target_language")}`}
          >
            <div className="language-pair">
              <LanguageInput field="source_lang" />
              <ArrowRight size={13} aria-hidden="true" />
              <LanguageInput field="target_lang" />
            </div>
          </Field>
          <Field label={t("desktop.overlay")}>
            <div className="actions home-overlay-actions">
              <Button
                disabled={!data.capabilities.overlay || busy}
                onClick={() => void run(() => call("overlay.toggle"))}
              >
                {data.overlay_visible ? <EyeOff size={14} /> : <Eye size={14} />}
                {t(
                  data.overlay_visible ? "desktop.hide_overlay" : "desktop.show_overlay",
                )}
              </Button>
              <Button
                disabled={!data.capabilities.overlay || busy}
                onClick={() => void run(() => call("overlay.reset"))}
              >
                <RotateCcw size={14} />
                {t("main.reset_overlay_position")}
              </Button>
            </div>
          </Field>
        </Group>
      </div>
      <div className="home-footer">
        <OpenConfigDirectoryButton onError={setError} />
      </div>
      <PluginSections placement="home" />
    </div>
  );
}
