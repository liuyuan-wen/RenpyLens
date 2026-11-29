import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  PackagePlus,
  Blocks,
  ArrowUpRight,
  ChevronDown,
} from "lucide-react";
import { call, native } from "../../../desktop/src/api";
import { ServiceError } from "@renpylens/web-sdk";
import { useText, useApplication, useSettings } from "../../../desktop/src/state";
import type { Plugin } from "../../../desktop/src/domain";
import { pluginSettingDestinations } from "../../../desktop/src/features/plugin-settings";
import { pluginAccessDenied } from "../../../desktop/src/features/availability";
import { MembershipLinks } from "../../../desktop/src/components/MembershipLinks";
import { membershipTierName } from "../../../desktop/src/features/membership";
import { PluginReplaceDialog, usePluginInstall } from "../../../desktop/src/features/plugin-install";
import { PluginSettings } from "../../../desktop/src/features/plugins";
import { ModuleSaveContext, useSaveScope } from "../../../desktop/src/features/saves";
import { RuntimeSettings } from "../../../desktop/src/features/runtime-settings";
import {
  Button,
  PageHeader,
  Input,
  Switch,
  Select,
  Empty,
  ErrorState,
  Dialog,
  Loading,
  Tabs,
} from "../../../desktop/src/ui";

const groups = ["membership", "game_tools", "custom", "cover_sources"] as const;
type View = "manage" | "builtins";
function groupOf(plugin: Plugin) {
  const group = plugin.management_group ?? (plugin.builtin ? "system" : "custom");
  if (group !== "basic" && group !== "system") return group;
  return plugin.id === "renpylens.media.vndb" || plugin.id === "renpylens.media.steam"
    ? "cover_sources" : "builtins";
}
const groupKey = "renpylens.plugin-groups.v1";

function initialGroups(): string[] {
  const defaults = ["membership", "game_tools"];
  try {
    const saved = JSON.parse(localStorage.getItem(groupKey) ?? "null");
    if (Array.isArray(saved)) return saved.filter(value => groups.includes(value));
    const old = JSON.parse(localStorage.getItem("renpylens.plugin-categories.v2") ?? "null");
    return Array.isArray(old) && !old.length ? [] : defaults;
  } catch { return defaults; }
}

const placementPage = {
  home: "home", "library.game": "library", "library.details": "library", workbench: "workbench",
  texts: "workbench", "translation.services": "services", settings: "application",
};

function PluginEntries({ plugin, related, openPage, pages }: {
  plugin: Plugin; related: Plugin[]; openPage?: (page: string) => void; pages: Set<string>;
}) {
  const t = useText();
  const entries = new Map<string, Set<string>>();
  function add(page: string, label = "") {
    if (page === "components") return;
    if (!entries.has(page)) entries.set(page, new Set());
    if (label) entries.get(page)!.add(label);
  }
  for (const item of [plugin, ...related]) for (const page of item.entry_pages ?? []) add(page);
  for (const page of plugin.ui.pages ?? []) add(`plugin:${encodeURIComponent(plugin.id)}:${encodeURIComponent(page.id)}`, page.name);
  for (const action of plugin.ui.home_actions ?? []) {
    if (!plugin.ui.windows?.some(window => window.id === action.window)) add("home", action.name);
  }
  for (const action of plugin.ui.toolbar ?? []) add("workbench", action.name);
  for (const action of plugin.ui.actions ?? []) add(placementPage[action.placement], action.name);
  for (const section of plugin.ui.sections ?? plugin.ui.panels?.map(panel => ({placement:"workbench" as const, panel:panel.id})) ?? []) add(placementPage[section.placement],
    plugin.ui.panels?.find(panel => panel.id === section.panel)?.name);
  for (const translator of plugin.translators) add("services", translator.name);
  if (!entries.size) return null;
  return <div className="plugin-entries">
    <strong>{t("plugins.entries")}</strong>
    {[...entries].map(([page, names]) => {
      const label = page.startsWith("plugin:") ? [...names].join(", ")
        : [t(`desktop.nav.${page}`), ...names].join(" · ");
      return pages.has(page) && openPage && page !== "plugins"
        ? <button type="button" key={page} className="plugin-entry-link" onClick={() => openPage(page)}>{label}<ArrowUpRight size={14} /></button>
        : <span key={page}>{label}</span>;
    })}
  </div>;
}

export default function Plugins({
  notify,
  navigate,
  flushSaves,
  registerDrop,
}: {
  notify: (message: string) => void;
  navigate?: (page:string, options?: import("../../../desktop/src/features").NavigationOptions)=>Promise<void>;
  flushSaves?: ()=>Promise<boolean>;
  registerDrop?: (handler: ((paths:string[]) => Promise<void>) | null) => void;
}) {
  const t = useText(),
    { data } = useApplication(),
    query = useQueryClient();
  const saves = useSaveScope("plugins");
  const settings = useSettings();
  const plugins = useQuery({
    queryKey: ["plugins"],
    queryFn: () => call("plugins.list"),
  });
  const runtime = useQuery({
    queryKey: ["plugin-runtime"],
    queryFn: () => call("plugins.runtime"),
  });
  const [expandedRows, setExpandedRows] = useState(() => new Set<string>());
  const [showBindings, setShowBindings] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{
    message: string;
    detail: string;
  } | null>(null);
  const [removing, setRemoving] = useState<Plugin | null>(null);
  const installed = plugins.data ?? [];
  const [view, setView] = useState<View>("manage");
  const builtins = view === "builtins";
  const viewGroups = builtins ? (["builtins"] as const) : groups;
  const items = installed.filter(item => (groupOf(item) === "builtins") === builtins);
  const [filter, setFilter] = useState("");
  const [listFilter, setListFilter] = useState("all");
  const [expanded, setExpanded] = useState(initialGroups);
  const [searchFolded, setSearchFolded] = useState<string[]>([]);
  useEffect(() => {
    localStorage.setItem(groupKey, JSON.stringify(expanded));
  }, [expanded]);
  const term = filter.trim().toLocaleLowerCase();
  const filtering = !!term || listFilter !== "all";
  const access = (item: Plugin) => data?.runtime?.feature_access?.[item.id];
  const isBlocked = (item: Plugin) => pluginAccessDenied(access(item));
  const isEnabled = (item: Plugin) => item.enabled && !isBlocked(item);
  const needsAttention = (item: Plugin) => item.restart_pending || item.blocked_by || item.error ||
    state(item) === "failed" || (item.enabled && isBlocked(item));
  const matches = (item: Plugin) => {
    if (listFilter === "enabled" && !isEnabled(item) || listFilter === "disabled" && isEnabled(item)) return false;
    if (listFilter === "attention" && !needsAttention(item)) return false;
    if (listFilter === "external" && !item.source_kind?.startsWith("installed_") && !item.development) return false;
    return [item.name, item.description, item.id, item.usage, t(`plugins.group.${groupOf(item)}`)]
      .some(value => value.toLocaleLowerCase().includes(term));
  };
  const restartItems = installed.filter(item => item.restart_pending || item.cleanup_required);
  const pageIds = new Set((data?.runtime?.contributions.pages ?? []).map(page => String(page.id)));
  const state = (item: Plugin) => runtime.data?.states[item.id];
  const status = (item: Plugin) => {
    if (item.error || state(item) === "failed") return t("plugins.status_failed");
    if (isBlocked(item)) {
      const tier = access(item)?.required_tier;
      return tier
        ? t("membership.feature_required_short").replace("{tier}", membershipTierName(tier, t))
        : t("membership.feature_locked");
    }
    if (item.blocked_by) return t("plugins.dependency_off", { name: item.blocked_by });
    if (item.restart_pending) return t("plugins.status_restart");
    if (item.development) return t("plugins.development");
    if (item.enabled && state(item) === "ready") return t("plugins.status_running");
    return t(
      item.enabled ? "plugins.status_enabled" : "plugins.status_disabled",
    );
  };
  const resetFilters = () => {
    setFilter("");
    setListFilter("all");
    setSearchFolded([]);
  };
  const flush = async () => {
    if (await saves.flush() && await settings.flush() && (!flushSaves || await flushSaves())) return true;
    const groupsWithExpandedRows = installed.filter(item => expandedRows.has(item.id)).map(groupOf);
    if (groupsWithExpandedRows.length) {
      resetFilters();
      setExpanded(current => [...new Set([...current, ...groupsWithExpandedRows.filter(group => group !== "builtins")])]);
    }
    return false;
  };
  const refresh = (waitForRuntime = true) => {
    const list = query.invalidateQueries({ queryKey: ["plugins"] });
    const runtimeRefresh = Promise.all([
      query.invalidateQueries({ queryKey: ["plugin-runtime"] }),
      query.invalidateQueries({ queryKey: ["application"] }),
    ]);
    return waitForRuntime ? Promise.all([list, runtimeRefresh]) : list;
  };
  const run = async (
    operation: () => Promise<unknown>,
    message = "",
    reload: boolean | "list" = true,
  ) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (!await flush()) return;
      if ((await operation()) === false) return;
      if (reload) await refresh(reload !== "list");
      if (message) notify(message);
    } catch (reason) {
      const code = reason instanceof ServiceError ? reason.code : "";
      const key =
        code === "PLUGIN_CLEANUP"
          ? "plugins.cleanup_restart"
          : code === "RESTART_REQUIRED"
            ? removing
              ? "plugins.uninstall_restart"
              : "plugins.restart"
            : code === "PLUGIN_IN_USE"
              ? "plugins.in_use"
              : "plugins.operation_failed";
      const detail =
        reason instanceof ServiceError && reason.details
          ? `${String(reason)}\n${
              typeof reason.details === "object" &&
              "traceback" in reason.details
                ? reason.details.traceback
                : JSON.stringify(reason.details, null, 2)
            }`
          : String(reason);
      setError({ message: t(key), detail });
      await refresh(reload !== "list");
    } finally {
      setBusy(false);
    }
  };
  // Browsing can continue while an operation refreshes the inventory. Save before unmounting a form.
  const browse = async (change: () => void) => {
    try {
      if (await flush()) change();
    } catch (reason) { setError({message:t("plugins.operation_failed"), detail:String(reason)}); }
  };
  const reveal = (plugin: Plugin) => {
    const group = groupOf(plugin);
    setView(group === "builtins" ? "builtins" : "manage");
    if (group !== "builtins") setExpanded(current => [...new Set([...current, group])]);
    setExpandedRows(current => new Set([...current, plugin.id]));
  };
  const installer = usePluginInstall((after, replaced) => {
    const added = after.find(item => item.id === replaced || !installed.some(old => old.id === item.id));
    if (added) { resetFilters(); reveal(added); }
  });
  const drop = useRef<(paths:string[]) => Promise<void>>(async () => {});
  drop.current = paths => run(async () => {
    if (installer.replacement || removing) return false;
    if (paths.length !== 1 || !paths[0].toLowerCase().endsWith(".zip")) { notify(t("plugins.drop_zip")); return false; }
    return installer.install(paths[0]);
  }, t("plugins.installed"));
  useEffect(() => {
    registerDrop?.(paths => drop.current(paths));
    return () => registerDrop?.(null);
  }, [registerDrop]);
  const failure = error && (
    <>
      <ErrorState message={error.message} />
      <details className="plugin-error-details">
        <summary>{t("desktop.plugin_details")}</summary>
        <pre>{error.detail}</pre>
      </details>
    </>
  );
  const list = plugins.error ? (
        <>
          <ErrorState
            message={t("plugins.operation_failed")}
            retry={() => void plugins.refetch()}
          />
          <details className="plugin-error-details">
            <summary>{t("desktop.plugin_details")}</summary>
            <pre>{String(plugins.error)}</pre>
          </details>
        </>
      ) : plugins.isPending ? (
        <Loading />
      ) : !items.length ? (
        <Empty icon={<Blocks size={24} />} title={t("plugins.empty_title")} description={t("plugins.empty")} />
      ) : (
        <>
          <div className="plugin-toolbar"><Input type="search" className="plugin-search" aria-label={t("plugins.search")}
            placeholder={t("plugins.search")} value={filter} onChange={(event) => {
              setFilter(event.target.value);
              setSearchFolded([]);
            }} />
          <div className="plugin-filter"><Select label={t("library.filter")} value={listFilter}
            onChange={value => { setListFilter(value); setSearchFolded([]); }}
            options={[
              {value:"all", label:t("plugins.filter_all")},
              {value:"enabled", label:t("plugins.status_enabled")},
              {value:"disabled", label:t("plugins.status_disabled")},
              {value:"attention", label:t("plugins.filter_attention")},
              ...(!builtins ? [{value:"external", label:t("plugins.filter_external")}] : []),
            ]} /></div>
          {builtins && Object.values(runtime.data?.providers ?? {}).some(rows => rows.length > 1) &&
            <Button aria-expanded={showBindings} onClick={() => setShowBindings(!showBindings)}>{t("plugins.services")}</Button>}
          </div>
          {builtins && showBindings && <RuntimeSettings />}
          <div className="plugin-categories" aria-label={t("plugins.installed_list")}>
            {viewGroups.map((group) => {
              const members = items.filter((item) => groupOf(item) === group);
              const label = t(`plugins.group.${group}`);
              const visible = members.filter(matches);
              // Keep expanded forms mounted when a filter or group hides them.
              const rows = members.filter(item => matches(item) || expandedRows.has(item.id))
                .sort((a,b) => Number(Boolean(a.disable_reason)) - Number(Boolean(b.disable_reason)));
              if (!rows.length) return null;
              const open = builtins || (filtering ? !searchFolded.includes(group) : expanded.includes(group));
              return <section className={builtins ? "plugin-category plugin-inventory" : "plugin-category"} key={group} hidden={!visible.length}>
                {!builtins && <h2>
                  <button className="plugin-category-toggle" type="button" aria-expanded={open}
                    aria-controls={`plugin-category-${group}`} onClick={() => {
                      if (filtering) setSearchFolded(values => open ? [...values,group] : values.filter(key => key !== group));
                      else setExpanded(values => open ? values.filter(key => key !== group) : [...values,group]);
                    }}>
                    <ChevronDown size={16} aria-hidden="true" />
                    <span>{label}</span>
                    <small>{t("plugins.enabled_count", { enabled: visible.filter(isEnabled).length, total: visible.length })}</small>
                  </button>
                </h2>}
                <div id={`plugin-category-${group}`} hidden={!open}>
                  {rows.filter(plugin => open || expandedRows.has(plugin.id)).map((plugin) => {
                    const blocked = isBlocked(plugin);
                    const enabled = isEnabled(plugin);
                    const required = plugin.disable_reason === "required" || (!plugin.source_kind && plugin.builtin);
                    const inUse = plugin.disable_reason === "in_use" && enabled;
                    const binary = plugin.source_kind === "official_binary" || plugin.source_kind === "installed_binary";
                    const expanded = expandedRows.has(plugin.id);
                    const related = installed.filter(item => item.related_to === plugin.id);
                    const ready = enabled && !plugin.error && plugin.compatible !== false && state(plugin) === "ready";
                    const noticed = blocked || plugin.restart_pending || plugin.blocked_by || plugin.error || state(plugin) === "failed";
                    return <div className="plugin-row" id={"plugin-" + plugin.id} key={plugin.id} hidden={!matches(plugin)}>
                      <div className="plugin-row-summary">
                        <button type="button" className="plugin-row-title" aria-expanded={expanded}
                          onClick={() => void browse(() => {
                            if (expanded) setExpandedRows(current => new Set([...current].filter(id => id !== plugin.id)));
                            else reveal(plugin);
                          })}>
                          <span className="plugin-name">{plugin.name}<ChevronDown size={13} aria-hidden="true" /></span>
                          {noticed && <small className={`plugin-status ${plugin.error || state(plugin) === "failed" ? "plugin-status-error" : ""}`}>{status(plugin)}</small>}
                        </button>
                        {required ? <small className="muted">{t("plugins.required")}</small> :
                          inUse ? <small className="muted">{t("plugins.in_use_short")}</small> :
                          !plugin.development && <Switch label={`${plugin.name} · ${t("plugins.enabled")}`}
                            checked={enabled} disabled={busy || blocked || (!enabled && plugin.compatible === false)}
                            onChange={(enabled) => void run(
                              () => call("plugins.configure", { plugin_id: plugin.id, values: { enabled } }),
                              t(plugin.restart_required && !plugin.restart_pending ? "plugins.restart" : enabled ? "plugins.enabled_done" : "plugins.disabled_done"),
                              "list",
                            )} />}
                      </div>
                      {expanded && <div className="plugin-row-details">
                        {plugin.description && <p className="muted">{plugin.description}</p>}
                        {required && <p className="muted">{t("plugins.required_reason")}</p>}
                        {inUse && <p className="muted">{t("plugins.disable_in_use")}</p>}
                        {blocked && !access(plugin)?.required_tier && <p>{t("membership.feature_unavailable")}</p>}
                        {(plugin.error || state(plugin) === "failed") && <ErrorState message={t(
                          plugin.cleanup_required ? "plugins.cleanup_restart" : "plugins.load_failed")} />}
                        {plugin.error && !plugin.cleanup_required && <p className="plugin-status-error">{plugin.error.split("\n", 1)[0]}</p>}
                        <div className="actions plugin-detail-actions">
                          {blocked && <MembershipLinks onOpen={(url) => void native.open(url).catch((error) => notify(String(error)))} />}
                          {plugin.ui.windows?.map((panel) => <Button key={panel.id}
                            disabled={busy || !ready} onClick={() => void run(
                              () => native.pluginWindow(plugin.id,panel.id), "", false,
                            )}>{panel.name}<ArrowUpRight size={14} /></Button>)}
                          {pluginSettingDestinations(data,plugin,true).map((destination) => <Button key={destination.page}
                            disabled={busy || !navigate} onClick={() => void run(
                              () => navigate!(destination.page,destination), "", false,
                            )}>{t("plugins.settings")} · {t(`desktop.nav.${destination.page}`)}<ArrowUpRight size={14} /></Button>)}
                          {plugin.engines && navigate && <Button disabled={busy} onClick={() => void run(
                            () => navigate("application", { tab: "advanced" }), "", false,
                          )}>{t("settings.game_connection")}<ArrowUpRight size={14} /></Button>}
                          {plugin.development ? <Button disabled={busy} onClick={() => void run(
                            () => call("plugins.stop_development", { plugin_id: plugin.id }),
                          )}>{t("plugins.stop_development")}</Button> : <>
                            {!plugin.restart_required && <Button disabled={busy} onClick={() => void run(
                              () => call("plugins.reload", { plugin_id: plugin.id }), t("plugins.reloaded"),
                            )}>{t("plugins.reload")}</Button>}
                            {!plugin.builtin && !binary && <Button disabled={busy} onClick={() => void run(
                              () => native.window("open_plugin_directory", plugin.id), "", false,
                            )}>{t("plugins.open_folder")}</Button>}
                            {!plugin.builtin && plugin.source_kind !== "official_binary" && <Button disabled={busy} onClick={() => void run(
                              async () => setRemoving(plugin), "", false,
                            )}>{t("plugins.uninstall")}</Button>}
                          </>}
                        </div>
                        <PluginEntries plugin={plugin} related={related} pages={pageIds}
                          openPage={navigate && (page => void browse(() => { void navigate(page).catch(reason => notify(String(reason))); }))} />
                        {plugin.settings.length > 0 && <div className="plugin-inline-settings">
                          <strong>{t("plugins.settings")}</strong>
                          {ready ? <ModuleSaveContext.Provider value={saves.register}>
                            <PluginSettings plugin={plugin} />
                          </ModuleSaveContext.Provider> : <ul>{plugin.settings.map(field =>
                            <li key={field.id}>{field.label || field.name || field.id}</li>)}</ul>}
                        </div>}
                        {group === "custom" && plugin.usage && <details>
                          <summary className="plugin-details-header"><ChevronDown className="dropdown-arrow" size={14} />
                            {t("desktop.plugin_usage")}</summary>
                          <p className="plugin-usage">{plugin.usage}</p>
                        </details>}
                        <details className="plugin-technical">
                          <summary className="plugin-details-header"><ChevronDown className="dropdown-arrow" size={14} />
                            {t("plugins.source_details")}</summary>
                          <div className="plugin-details">
                            <span>{plugin.id} · v{plugin.version}</span>
                            <p>{plugin.path}</p>
                            {plugin.bundled_update_version && <p>{t("plugins.bundled_update_available", {
                              version: plugin.bundled_update_version,
                            })}</p>}
                            {related.length > 0 && <div className="plugin-entries"><strong>{t("plugins.related")}</strong>
                              {related.map(item => <button key={item.id} type="button" className="plugin-entry-link" onClick={() => void browse(() => {
                                resetFilters(); reveal(item);
                                requestAnimationFrame(() => document.getElementById("plugin-" + item.id)?.scrollIntoView({block:"nearest"}));
                              })}>{item.name}<ArrowUpRight size={14} /></button>)}
                            </div>}
                            {plugin.error && <pre>{plugin.error}</pre>}
                          </div>
                        </details>
                      </div>}
                    </div>;
                  })}
                </div>
              </section>;
            })}
          </div>
          {filtering && !items.some(matches) &&
            <Empty title={t("plugins.no_results")} />}
        </>
      );
  return (
    <div className="page-scroll plugins-page">
      <PageHeader
        title={t("desktop.nav.plugins")}
        actions={
          <>
            {!builtins && <>
              <Button variant="primary" disabled={busy}
                onClick={() => void run(installer.choose, t("plugins.installed"))}>
                <PackagePlus size={14} />
                {t("plugins.install")}
              </Button>
              <Button disabled={busy} onClick={() => void run(
                () => native.window("open_plugin_documentation", data?.locale ?? "en_US"), "", false,
              )}>{t("plugins.documentation")}</Button>
              <Button disabled={busy} onClick={() => void run(
                () => native.window("open_plugin_directory"), "", false,
              )}>{t("plugins.open_directory")}</Button>
            </>}
            <Button disabled={busy} onClick={() => void run(async () => {}, t("plugins.refreshed"))}>{t("plugins.refresh")}</Button>
          </>
        }
      />
      {(restartItems.length > 0 || runtime.data?.pending) && <div className="plugin-restart-summary" role="status">
        <strong>{t("plugins.restart")}</strong>
        <span>{[...restartItems.map(item => item.name), ...(runtime.data?.pending ? [t("plugins.services")] : [])].join(" · ")}</span>
      </div>}
      {!removing && !installer.replacement && failure}
      <Tabs label={t("desktop.nav.plugins")} variant="underline" value={view}
        onValueChange={value => {
          if (value === view) return;
          void browse(() => {
            resetFilters();
            setView(value === "builtins" ? "builtins" : "manage");
          });
        }}
        tabs={[
          { id: "manage", label: t("plugins.manage"), content: !builtins && list },
          { id: "builtins", label: t("plugins.group.builtins"), content: builtins && list },
        ]} />
      <PluginReplaceDialog installer={installer} busy={busy}
        confirm={() => void run(installer.confirm,t("plugins.installed"))}>{failure}</PluginReplaceDialog>
      <Dialog
        open={Boolean(removing)}
        onOpenChange={(open) => {
          if (!open && !busy) {
            setRemoving(null);
            setError(null);
          }
        }}
        title={t("plugins.uninstall_title", { name: removing?.name ?? "" })}
        description={t("plugins.uninstall_confirm")}
        footer={
          <>
            <Button
              disabled={busy}
              onClick={() => {
                setRemoving(null);
                setError(null);
              }}
            >
              {t("common.cancel")}
            </Button>
            <Button
              variant="danger"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  if (!removing) return false;
                  await call("plugins.uninstall", { plugin_id: removing.id });
                  setRemoving(null);
                }, t("plugins.uninstalled"))
              }
            >
              {t("plugins.uninstall")}
            </Button>
          </>
        }
      >
        {failure}
      </Dialog>
    </div>
  );
}
