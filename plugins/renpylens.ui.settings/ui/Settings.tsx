import { PluginActions, PluginSections } from "../../../desktop/src/features/plugin-contributions";
import { ModuleSettings, SettingsSections } from "../../../desktop/src/features";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, useSyncExternalStore } from "react";
import { ArrowRight, Layers } from "lucide-react";
import { call } from "../../../desktop/src/api";
import { useApplication, useSettings, useText } from "../../../desktop/src/state";
import {
  Group,
  PageHeader,
  Field,
  Button,
  ErrorState,
  Loading,
  Switch,
  Tabs,
} from "../../../desktop/src/ui";
import { LanguageInput, Setting } from "../../../desktop/src/forms";
import ShortcutSettings from "../../../desktop/src/components/ShortcutSettings";
import { uiSettings, type SettingsSection } from "../../../desktop/src/features/registry";
import { capabilityProvider } from "../../../desktop/src/features/availability";
import { settingsSectionId } from "../../../desktop/src/features/plugin-settings";
import { useShortcutTitle } from "../../../desktop/src/shortcuts";
const languages = [
  "English",
  "简体中文",
  "繁體中文",
  "日本語",
  "한국어",
  "Русский",
];
const pluginTabId = (section: SettingsSection) => `plugin:${section.owner ?? section.id}`;

function groupPluginSettings(sections: SettingsSection[]) {
  const groups = new Map<string, SettingsSection[]>();
  for (const section of sections) {
    const id = pluginTabId(section);
    const group = groups.get(id);
    if (group) group.push(section);
    else groups.set(id, [section]);
  }
  return [...groups].map(([id, group]) => ({
    id,
    label: group[0].label ?? group[0].owner ?? group[0].id,
    content: <SettingsSections sections={group} />,
  }));
}

function GameEngineSettings({ active }: { active: boolean }) {
  const t = useText();
  const settings = useSettings();
  const query = useQueryClient();
  const plugins = useQuery({
    queryKey: ["plugins"],
    queryFn: () => call("plugins.list"),
    enabled: active,
  });
  const configure = useMutation({
    mutationFn: async ({ owner, engine, enabled }: { owner: string; engine: string; enabled: boolean }) => {
      if (await settings.flush()) {
        await call("plugins.configure", {
          plugin_id: owner,
          values: { engine, engine_enabled: enabled },
        });
      }
    },
    onSettled: () => query.invalidateQueries({ queryKey: ["plugins"] }),
  });
  const adapter = plugins.data?.find(plugin => plugin.engines?.length);
  if (!active || (!plugins.isPending && !plugins.error && !adapter)) return null;

  return (
    <Group title={t("settings.game_engines")} description={t("plugins.engine_detection")}>
      {plugins.isPending && <Loading />}
      {plugins.error && <ErrorState message={String(plugins.error)} retry={() => void plugins.refetch()} />}
      {configure.error && <ErrorState message={String(configure.error)} />}
      {adapter?.engines?.map(engine => (
        <Field key={engine.id} label={engine.label}>
          <Switch label={engine.label} checked={engine.enabled} disabled={configure.isPending}
            onChange={enabled => configure.mutate({ owner: adapter.id, engine: engine.id, enabled })} />
        </Field>
      ))}
    </Group>
  );
}

function ExternalAISettings() {
  const t = useText();
  const { data } = useApplication();
  const { drafts, patch, error } = useSettings();
  const value = (field: string) => field in drafts ? drafts[field] : data?.settings[field];
  const access = value("agent_access_enabled") === true;
  return <Group title={t("settings.group.external_ai")}>
    <Setting field="agent_access_enabled" label={t("settings.agent_access_enabled")}
      hint={t("settings.agent_access_enabled_hint")} type="switch" />
    <Field label={t("settings.agent_control_enabled")} hint={t("settings.agent_control_enabled_hint")}
      error={"agent_control_enabled" in drafts ? error : undefined}>
      <Switch label={t("settings.agent_control_enabled")} checked={access && value("agent_control_enabled") === true}
        disabled={!access} onChange={next => patch("agent_control_enabled", next, true)} />
    </Field>
  </Group>;
}

function LocalDevelopmentSettings() {
  const t = useText();
  const { data } = useApplication();
  const { drafts, patch, error } = useSettings();
  const service = "plugin_development_enabled";
  const install = "allow_local_plugin_install";
  const enabled = (field: string) => (field in drafts ? drafts[field] : data?.settings[field]) === true;
  const active = enabled(service);
  const toggleService = (next: boolean) => {
    // Queue revocation before the immediate save so both fields share one patch.
    if (!next) patch(install, false);
    patch(service, next, true);
  };
  return <Group title={t("settings.group.local_development")}>
    <Field label={t("settings.plugin_development_enabled")} hint={t("settings.plugin_development_enabled_hint")}
      error={service in drafts ? error : undefined}>
      <Switch label={t("settings.plugin_development_enabled")} checked={active} onChange={toggleService} />
    </Field>
    <Field label={t("settings.allow_local_plugin_install")} hint={t("settings.allow_local_plugin_install_hint")}
      error={install in drafts && !(service in drafts) ? error : undefined}>
      <Switch label={t("settings.allow_local_plugin_install")} checked={active && enabled(install)}
        disabled={!active} onChange={next => patch(install, next, true)} />
    </Field>
  </Group>;
}

export default function SettingsPage({
  page,
  tab,
  section,
}: {
  page: string;
  tab?: string;
  section?: string;
}) {
  const translation = page === "translation";
  const [selectedTab, setSelectedTab] = useState<string>();
  useEffect(() => setSelectedTab(undefined), [page, tab, section]);
  const shortcutTitle = useShortcutTitle();
  const t = useText(),
    { data, refetch } = useApplication();
  const overlay = useMutation({
    mutationFn: () => call("overlay.toggle"),
    onSuccess: () => refetch(),
  });
  const resetOverlay = useMutation({
    mutationFn: () => call("overlay.reset"),
  });
  const resetOverlaySettings = useMutation({
    mutationFn: () => call("overlay.reset", { settings: true }),
    onSuccess: () => refetch(),
  });
  const sections = useSyncExternalStore(uiSettings.subscribe, uiSettings.values);
  const legacyFontOwner = capabilityProvider(data, "fonts.adaptation")?.plugin_id;
  const destination = section ?? (tab === "fonts" && legacyFontOwner
    ? settingsSectionId(legacyFontOwner, "translation")
    : undefined);
  const destinationSection = sections.find((row) => row.id === destination && row.page === page);
  const defaultTab = translation
    ? (destinationSection ? pluginTabId(destinationSection) : "general")
    : (tab ?? "general");
  const activeTab = selectedTab ?? defaultTab;
  const destinationId = destinationSection?.id;
  useEffect(() => {
    if (selectedTab !== undefined || (!section && tab !== "fonts")) return;
    const timer = requestAnimationFrame(() => {
      const target = (destinationId && document.getElementById(destinationId))
        || document.getElementById(`settings-${page}`);
      target?.focus();
      target?.scrollIntoView?.({ block: "start" });
    });
    return () => cancelAnimationFrame(timer);
  }, [destinationId, page, section, selectedTab, tab]);
  if (!data) return null;
  return (
    <div id={`settings-${page}`} tabIndex={-1}
      className={
        translation ? "page-scroll translation-settings" : "page-scroll application-settings"
      }
    >
      <PageHeader title={t(`desktop.nav.${page}`)} />
      {!translation && <><div className="actions"><PluginActions placement="settings" /></div><PluginSections placement="settings" /></>}
      {translation ? (
        <div className="settings-tabs">
          <Tabs
            label={t("desktop.nav.translation")}
            value={activeTab}
            onValueChange={setSelectedTab}
            tabs={[
              {
                id: "general",
                label: t("settings.tab.general"),
                content: (
                  <>
                    <Group title={t("settings.group.language_style")}>
                      <Field
                        label={`${t("settings.source_language")} → ${t("settings.target_language")}`}
                      >
                        <div className="language-pair">
                          <LanguageInput field="source_lang" />
                          <ArrowRight size={13} aria-hidden="true" />
                          <LanguageInput field="target_lang" />
                        </div>
                      </Field>
                      <Setting
                        field="batch_prompt"
                        label={t("settings.batch_prompt")}
                        hint={t("settings.prompt_tip")}
                        type="textarea"
                      />
                      <Setting
                        field="temperature"
                        label={t("settings.temperature")}
                        type="number"
                        step={0.1}
                      />
                      <Setting
                        field="keep_original_names"
                        label={t("settings.keep_names")}
                        type="switch"
                      />
                    </Group>
                    <Group title={t("settings.group.api_request")}>
                      <Setting
                        field="api_timeout_seconds"
                        label={t("settings.timeout")}
                        hint={t("settings.timeout_tip")}
                        unit={t("settings.seconds").trim()}
                        type="number"
                      />
                    </Group>
                    <Group title={t("settings.group.realtime")}>
                      <Setting
                        field="prefetch_count"
                        label={t("settings.prefetch")}
                        hint={t("settings.prefetch_tip")}
                        type="number"
                      />
                      <Setting
                        field="history_count"
                        label={t("settings.history_count")}
                        hint={t("settings.history_tip")}
                        type="number"
                      />
                      <Setting
                        field="provide_history_translations"
                        label={t("settings.provide_history_translations")}
                        hint={t("settings.provide_history_translations_tip")}
                        type="switch"
                      />
                      <Setting
                        field="debounce_ms"
                        label={t("settings.debounce")}
                        hint={t("settings.debounce_tip")}
                        unit="ms"
                        type="number"
                        min={0}
                        max={5000}
                      />
                    </Group>
                    <Group title={t("settings.group.bulk")}>
                      <Setting
                        field="bulk_translate_concurrency"
                        label={t("settings.bulk_concurrency")}
                        hint={t("settings.bulk_concurrency_tip")}
                        type="number"
                      />
                      <Setting
                        field="bulk_translate_batch_size"
                        label={t("settings.batch_size")}
                        hint={t("settings.batch_size_tip")}
                        unit={t("settings.items_per_request").trim()}
                        type="number"
                      />
                      <Setting
                        field="bulk_translate_rpm"
                        label={t("settings.rpm")}
                        hint={t("settings.rpm_tip")}
                        unit={t("settings.requests_per_minute").trim()}
                        type="number"
                      />
                      <Setting
                        field="bulk_translate_auto_recover"
                        label={t("settings.bulk_auto_recover")}
                        hint={t("settings.bulk_auto_recover_tip")}
                        type="switch"
                      />
                    </Group>
                    <Group
                      title={t("desktop.overlay")}
                      actions={
                        <Button
                          title={shortcutTitle("toggle_overlay")}
                          disabled={!data.capabilities.overlay || overlay.isPending}
                          onClick={() => overlay.mutate()}
                        >
                          <Layers size={14} />
                          {t(
                            data.overlay_visible
                              ? "desktop.hide_overlay"
                              : "desktop.show_overlay",
                          )}
                        </Button>
                      }
                    >
                      {overlay.error && <ErrorState message={String(overlay.error)} />}
                      <Field
                        label={t("main.reset_overlay_position")}
                        error={
                          resetOverlay.error ? String(resetOverlay.error) : undefined
                        }
                      >
                        <Button
                          className="compact-control"
                          title={t("main.reset_overlay_position")}
                          disabled={!data.capabilities.overlay || resetOverlay.isPending}
                          onClick={() => resetOverlay.mutate()}
                        >
                          {t("main.reset_overlay_position")}
                        </Button>
                      </Field>
                      <Field
                        label={t("main.reset_overlay_settings")}
                        error={
                          resetOverlaySettings.error
                            ? String(resetOverlaySettings.error)
                            : undefined
                        }
                      >
                        <Button
                          className="compact-control"
                          title={t("main.reset_overlay_settings")}
                          disabled={resetOverlaySettings.isPending}
                          onClick={() => resetOverlaySettings.mutate()}
                        >
                          {t("main.reset_overlay_settings")}
                        </Button>
                      </Field>
                    </Group>
                  </>
                ),
              },
              ...groupPluginSettings(sections.filter((row) => row.page === page)),
            ]}
          />
        </div>
      ) : (
        <div className="settings-tabs">
          <Tabs
            label={t("desktop.nav.application")}
            value={activeTab}
            onValueChange={setSelectedTab}
            tabs={[
              {
                id: "general",
                label: t("settings.tab.general"),
                content: (
                  <>
                    <Group title={t("desktop.appearance")}>
                      <Setting
                        field="ui_theme"
                        label={t("desktop.theme")}
                        type="select"
                        options={["system", "light", "dark"].map((value) => ({
                          value,
                          label: t(`desktop.${value}`),
                        }))}
                      />
                      <Setting
                        field="ui_language"
                        label={t("settings.ui_language")}
                        type="select"
                        options={[
                          { value: "auto", label: t("language.auto") },
                          ...[
                            "zh_CN",
                            "zh_TW",
                            "en_US",
                            "ja_JP",
                            "ko_KR",
                            "ru_RU",
                          ].map((value, index) => ({
                            value,
                            label: languages[[1, 2, 0, 3, 4, 5][index]],
                          })),
                        ]}
                      />
                    </Group>
                    <Group title={t("desktop.close.group")}>
                      <Setting
                        field="close_action"
                        label={t("desktop.close.action")}
                        type="select"
                        options={["ask", "tray", "quit"].map((value) => ({
                          value,
                          label: t(`desktop.close.${value}`),
                        }))}
                      />
                    </Group>
                    <Group title={t("desktop.nav.library")}>
                      <Setting
                        field="library_online_media"
                        label={t("media.auto_fetch")}
                        type="switch"
                      />
                    </Group>
                    <ModuleSettings page={page} />
                  </>
                ),
              },
              {
                id: "shortcuts",
                label: t("settings.group.shortcuts"),
                content: <ShortcutSettings />,
              },
              {
                id: "advanced",
                label: t("settings.game_connection"),
                content: (
                  <>
                    <Group title={t("desktop.connection")}>
                      <Setting
                        field="socket_port"
                        label={t("settings.port")}
                        hint={t("settings.port_tip")}
                        type="number"
                      />
                    </Group>
                    <GameEngineSettings active={activeTab === "advanced"} />
                    <ExternalAISettings />
                    <LocalDevelopmentSettings />
                  </>
                ),
              },
            ]}
          />
        </div>
      )}
    </div>
  );
}
