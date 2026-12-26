import React, {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as Tooltip from "@radix-ui/react-tooltip";
import {
  Home,
  LibraryBig,
  PanelsTopLeft,
  Network,
  Languages,
  Blocks,
  SlidersHorizontal,
  ScrollText,
  Info,
  Sun,
  Moon,
  Monitor,
  Pin,
  Minus,
  Square,
  Copy,
  X,
} from "lucide-react";
import { isTauri } from "@tauri-apps/api/core";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { call, native, listenNative } from "./api";
import { frontendFailure } from "./logs";
import {
  SettingsProvider,
  useApplication,
  useCoreEvents,
  useDailyQuota,
  useSettings,
  useText,
} from "./state";
import { Button, IconButton, Loading, ErrorState, Empty } from "./ui";
import logo from "../../assets/icon.png";
import { FeedbackButton } from "./components/FeedbackButton";
import { CommunityLinks } from "./components/CommunityLinks";
import { UiProvider } from "@renpylens/ui";
import { useModules, ModulePage, SaveRegistry } from "./features";
import { orderNavigation, usePluginModules } from "./features/plugin-navigation";
import { RuntimeSettings } from "./features/runtime-settings";

import { useDesktopClose, UpdateApplyContext } from "./useDesktopClose";
import {
  ShortcutProvider,
  useShortcutHandlers,
  useShortcutTitle,
} from "./shortcuts";
import "./styles.css";
import { DailyQuotaNotice } from "./components/DailyQuotaNotice";
import { BuiltinExpiryDialog, useBuiltinExpiry } from "./components/BuiltinExpiryDialog";
import { StartupUpdateDialog, useStartupUpdate } from "./components/StartupUpdateDialog";

const query = new QueryClient({
  defaultOptions: {
    queries: { retry: false, refetchOnWindowFocus: false, staleTime: 1000 },
  },
});
function App() {
  const dailyQuota=useDailyQuota();
  usePluginModules();
  const modules = orderNavigation(useModules());
  const navigation = modules.filter((module) => module.nav !== "hidden" && module.nav !== "bottom").map((module) => [module.id, module.icon, module.label] as const);
  const secondaryNavigation = modules.filter((module) => module.nav === "bottom").map((module) => [module.id, module.icon, module.label] as const);
  const shortcutTitle = useShortcutTitle();
  const application = useApplication(),
    data = application.data,
    t = useText(),
    { patch, flush, saving, error, drafts } = useSettings();
  const [page, setPage] = useState(
      import.meta.env.DEV &&
        new URLSearchParams(location.search).has("components")
        ? "components"
        : sessionStorage.getItem("page") || "home",
    ),
    [disconnected, setDisconnected] = useState(false),
    [notification, setNotification] = useState(""),
    [maximized, setMaximized] = useState(false),
    [detached, setDetached] = useState(false);
  const [pageTab, setPageTab] = useState<string>();
  const [pageSection,setPageSection]=useState<string>();
  const [pageProvider,setPageProvider]=useState<string>();
  const [pageGameId, setPageGameId] = useState<string>();
  const separate =
    new URLSearchParams(location.search).get("window") === "workbench";
  const notificationTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const saves = useRef(new SaveRegistry());
  const saveForDevelopment = useRef(async () => (await saves.current.flush()) && (await flush()));
  saveForDevelopment.current = async () => (await saves.current.flush()) && (await flush());
  useEffect(() => {
    if (!isTauri()) return;
    let disposed=false,off:(()=>void)|undefined;
    void listenNative('plugin-save-requested', async ({payload}) => {
      let saved=false;
      try { saved=await saveForDevelopment.current(); }
      catch (error) { console.error(error); }
      finally { await native.window('plugin_save_result',{request_id:payload.request_id,saved}); }
    }).then(release=>{if(disposed)release();else off=release;});
    return ()=>{disposed=true;off?.();};
  }, []);
  const pageFlush = useRef<(() => Promise<boolean>) | null>(() =>
    saves.current.flush(),
  );
  const pageDrop = useRef<
    import("./pages/Library").LibraryDropHandler | null
  >(null);
  const registerPageDrop = useCallback(
    (handler: import("./pages/Library").LibraryDropHandler | null) => {
      pageDrop.current = handler;
    },
    [],
  );
  const registerWorkbenchFlush = useCallback(
    (flush: (() => Promise<boolean>) | null) => {
      saves.current.register("workbench", flush);
    },
    [],
  );
  const disconnect = useCallback(() => setDisconnected(true), []);
  const notify = useCallback((message: string) => {
    if (notificationTimer.current) clearTimeout(notificationTimer.current);
    setNotification(message);
    notificationTimer.current = setTimeout(() => {
      setNotification("");
      notificationTimer.current = null;
    }, 10_000);
  }, []);
  const dismissNotification = useCallback(() => {
    if (notificationTimer.current) {
      clearTimeout(notificationTimer.current);
      notificationTimer.current = null;
    }
    setNotification("");
  }, []);
  const [settingsRecoveryDismissed, setSettingsRecoveryDismissed] = useState(false);
  useEffect(
    () => () => {
      if (notificationTimer.current) clearTimeout(notificationTimer.current);
    },
    [],
  );
  const expiry = useBuiltinExpiry(data, separate);
  const startupUpdate = useStartupUpdate(data, separate);
  useCoreEvents(disconnect, notify, expiry.onExpired);
  const trayChecked = useRef(false);
  useEffect(() => {
    if (separate || !isTauri() || trayChecked.current) return;
    trayChecked.current = true;
    void native
      .window("tray_status")
      .then((value) => {
        if (!(value as { available: boolean }).available)
          notify(t("desktop.tray.unavailable"));
      })
      .catch((error) => notify(String(error)));
  }, [separate, notify, t]);
  useEffect(() => {
    const report = (value: unknown, fallback = "") => {
      void call("logs.append", frontendFailure(value, fallback)).catch(() => {});
    };
    const error = (event: ErrorEvent) =>
      report(event.error, event.message);
    const rejection = (event: PromiseRejectionEvent) =>
      report(event.reason, String(event.reason));
    window.addEventListener("error", error);
    window.addEventListener("unhandledrejection", rejection);
    return () => {
      window.removeEventListener("error", error);
      window.removeEventListener("unhandledrejection", rejection);
    };
  }, []);
  useEffect(() => {
    if (!data) return;
    const media = matchMedia("(prefers-color-scheme: dark)");
    const update = () =>
      (document.documentElement.dataset.theme =
        data.settings.ui_theme === "system"
          ? media.matches
            ? "dark"
            : "light"
          : data.settings.ui_theme);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [data?.settings.ui_theme]);
  useEffect(() => {
    document.documentElement.lang = data?.locale.replace("_", "-") || "en";
  }, [data?.locale]);
  useEffect(() => {
    if (data && !data.capabilities.wayland)
      void native
        .window("pin", Boolean(data.settings.window_pinned))
        .catch(() => {});
  }, [data?.settings.window_pinned]);
  const resizeSettings = useRef(patch);
  resizeSettings.current = patch;
  useEffect(() => {
    if (!isTauri()) return;
    let disposed = false;
    let off: (() => void) | undefined;
    const current = getCurrentWindow();
    void current
      .isMaximized()
      .then((value) => {
        if (!disposed) setMaximized(value);
      })
      .catch((error) => notify(String(error)));
    current
      .onResized(async (event) => {
        const isMaximized = await current.isMaximized();
        if (disposed) return;
        setMaximized(isMaximized);
        if (isMaximized || (await current.isMinimized())) return;
        const size = event.payload.toLogical(await current.scaleFactor());
        if (size.width < 860 || size.height < 580) return;
        if (separate) {
          resizeSettings.current("workbench_width", Math.round(size.width));
          resizeSettings.current("workbench_height", Math.round(size.height));
        } else
          resizeSettings.current("main_window_size", [
            Math.round(size.width),
            Math.round(size.height),
          ]);
      })
      .then((value) => {
        if (disposed) value();
        else off = value;
      });
    return () => {
      disposed = true;
      off?.();
    };
  }, [notify]);
  const { requestClose, applyUpdate, dialogs: closeDialogs } = useDesktopClose({
    separate,
    disconnected,
    workbenchFlush: pageFlush,
    notify,
  });
  const bootReady = useRef(false);
  useEffect(() => {
    if (!data || separate || !isTauri() || bootReady.current) return;
    bootReady.current = true;
    void native.window("update_boot_ready", {}).catch((error) => notify(String(error)));
  }, [data, separate, notify]);
  const navigationHandler = useRef<(next: string) => Promise<void>>(
    async () => {},
  );
  const closeHandler = useRef(requestClose);
  closeHandler.current = requestClose;
  useEffect(() => {
    if (import.meta.env.DEV && window.__RENPYLENS_TEST_RPC__) return;
    let disposed = false;
    let off: (() => void) | undefined;
    getCurrentWindow()
      .onCloseRequested((event) => {
        event.preventDefault();
        void closeHandler.current().catch((error) => notify(String(error)));
      })
      .then((value) => {
        if (disposed) value();
        else off = value;
      });
    return () => {
      disposed = true;
      off?.();
    };
  }, [notify]);
  useEffect(() => {
    if (!data || separate) return;
    void native
      .window("workbench_status")
      .then((value) => setDetached(Boolean(value)))
      .catch(() => {});
    void native
      .window("pending_replacement")
      .then((value) => {
        if (value) void closeHandler.current("replace");
      })
      .catch(() => {});
  }, [Boolean(data)]);
  useEffect(() => {
    if (import.meta.env.DEV && window.__RENPYLENS_TEST_RPC__) return;
    let disposed = false;
    let off: (() => void) | undefined;
    getCurrentWindow()
      .onDragDropEvent((event) => {
        window.dispatchEvent(
          new CustomEvent("renpylens-game-drag", {
            detail:
              event.payload.type === "enter" || event.payload.type === "over",
          }),
        );
        if (event.payload.type === "drop" && event.payload.paths[0]) {
          if (pageDrop.current)
            void pageDrop.current(event.payload.paths);
          else
            void call("games.select", { path: event.payload.paths[0] }).catch(
              (error) => notify(String(error)),
            );
        }
      })
      .then((value) => {
        if (disposed) value();
        else off = value;
      });
    return () => {
      disposed = true;
      off?.();
    };
  }, [notify]);
  useEffect(() => {
    let disposed = false;
    let off: (() => void) | undefined;
    import("./api")
      .then(async ({ listenNative: listen }) => {
        const listeners = await Promise.all([
          listen("workbench-docked", () => {
            setDetached(false);
            setPage("workbench");
          }),
          listen("workbench-detached", () => setDetached(true)),
          listen("workbench-dock-failed", () => setDetached(true)),
          listen("navigate", (event) => {
            void navigationHandler
              .current(event.payload)
              .catch((error) => notify(String(error)));
          }),
          listen("quit-requested", () => {
            if (separate) return;
            void native
              .window("take_quit_request")
              .then((pending) => {
                if (pending) return closeHandler.current("quit");
              })
              .catch((error) => notify(String(error)));
          }),
          listen("replace-requested", () => {
            void closeHandler
              .current("replace")
              .catch((error) => notify(String(error)));
          }),
        ]);
        if (!separate && (await native.window("take_quit_request")))
          void closeHandler
            .current("quit")
            .catch((error) => notify(String(error)));
        return () => listeners.forEach((off) => off());
      })
      .then((value) => {
        if (disposed) value();
        else off = value;
      })
      .catch(() => {});
    return () => {
      disposed = true;
      off?.();
    };
  }, []);
  const navigate = async (next: string, options?: import("./features").NavigationOptions) => {
    if (!(disconnected && next === "log")) {
      if (!(await saves.current.flush())) return;
      if (!(await flush())) return;
    }
    setPageTab(options?.tab);
    setPageSection(options?.section);
    setPageProvider(options?.provider);
    setPageGameId(options?.gameId);
    setPage(next);
    sessionStorage.setItem("page", next);
  };
  const openTranslationServices=useRef(()=>{});
  openTranslationServices.current=()=>{
    if (separate) void native.window("navigate_main","services");
    else void navigate("services",{provider:"builtin"});
  };
  useEffect(()=>{
    const open=()=>openTranslationServices.current();
    window.addEventListener("open-translation-services",open);
    return ()=>window.removeEventListener("open-translation-services",open);
  },[]);
  useShortcutHandlers({
    goto_application: {
      enabled: Boolean(data) && !disconnected,
      run: async () => {
        if (separate) {
          if (!(await saves.current.flush()) || !(await flush())) return;
          await native.window("navigate_main", "application");
        } else await navigate("application");
      },
    },
    application_save: {
      enabled: Boolean(data) && !disconnected,
      run: async () => {
        if (await saves.current.flush()) await flush();
      },
    },
  });
  useEffect(() => {
    const failed = (event: Event) =>
      notify((event as CustomEvent<string>).detail);
    window.addEventListener("shortcut-error", failed);
    return () => window.removeEventListener("shortcut-error", failed);
  }, [notify]);
  navigationHandler.current = navigate;
  const action = (operation: () => Promise<unknown>) =>
    void operation().catch((err) => notify(String(err)));
  const moduleServices = {
    core: call,
    navigate,
    pageTab,
    pageGameId,
    pageSection,
    pageProvider,
    notify,
    registerSave: (id: string, handler: (() => Promise<boolean>) | null) =>
      saves.current.register(id, handler),
    flush: () => saves.current.flush(),
    registerWorkbenchFlush,
    registerPageDrop,
    detached,
    window: native.window,
    text: t,
  };
  if (!data)
    return (
      <>
        <div className="startup-page">
          <div className="titlebar" data-tauri-drag-region>
            <span className="titlebar-spacer" data-tauri-drag-region />
            <Button
              variant="ghost"
              size="icon"
              className="window-button"
              aria-label="Close"
              onClick={() => action(() => native.window("close"))}
            >
              <X size={16} />
            </Button>
          </div>
          {page === "log" ? (
            <Suspense fallback={<Loading />}>
              <ModulePage id="log" services={moduleServices} />
            </Suspense>
          ) : (
            <div className="startup-content">
              <img src={logo} alt="RenpyLens" width="40" />
              {application.error ? (
                <ErrorState
                  message={String(application.error)}
                  retry={() => void application.refetch()}
                />
              ) : (
                <Loading />
              )}
              <Button onClick={() => setPage("log")}>
                {t("desktop.nav.log")}
              </Button>
            </div>
          )}
          {notification && <ErrorState message={notification} />}
        </div>
        {closeDialogs}
      </>
    );
  const theme = data.settings.ui_theme,
    ThemeIcon = theme === "system" ? Monitor : theme === "dark" ? Moon : Sun;
  const toggleTheme = () =>
    patch(
      "ui_theme",
      theme === "system" ? "light" : theme === "light" ? "dark" : "system",
      true,
    );
  const windowControls = (
    <div className="titlebar">
      <div
        className="titlebar-spacer"
        data-tauri-drag-region
        onDoubleClick={() => action(() => native.window("maximize"))}
      />
      <FeedbackButton
        version={data.version}
        platform={data.capabilities.platform}
        locale={data.locale}
      />
      <IconButton
        className="window-button"
        label={t("desktop.theme") + " · " + t("desktop." + theme)}
        onClick={toggleTheme}
      >
        <ThemeIcon size={15} strokeWidth={1.5} />
      </IconButton>
      <IconButton
        className={
          "window-button " + (data.settings.window_pinned ? "active" : "")
        }
        label={t("desktop.pin")}
        disabled={data.capabilities.wayland}
        onClick={() =>
          action(async () => {
            const value = !data.settings.window_pinned;
            await native.window("pin", value);
            patch("window_pinned", value, true);
          })
        }
      >
        <Pin size={14} strokeWidth={1.5} />
      </IconButton>
      <span className="window-divider" />
      <IconButton
        className="window-button"
        label={t("window.minimize")}
        onClick={() => action(() => native.window("minimize"))}
      >
        <Minus size={15} />
      </IconButton>
      <IconButton
        className="window-button"
        label={t(maximized ? "window.restore" : "window.maximize")}
        onClick={() => action(() => native.window("maximize"))}
      >
        {maximized ? <Copy size={12} /> : <Square size={12} />}
      </IconButton>
      <IconButton
        className="window-button"
        label={t("window.close")}
        onClick={() => action(() => native.window("close"))}
      >
        <X size={16} />
      </IconButton>
    </div>
  );
  const content = data?.runtime?.recovery
    ? <div className="page-scroll"><RuntimeSettings recovery /></div>
    : <ModulePage id={page} services={moduleServices} />;
  return (
    <UpdateApplyContext.Provider value={applyUpdate}>
    <Tooltip.Provider delayDuration={400}>
      <div
        className="shell"
        style={separate ? { gridTemplateColumns: "1fr" } : {}}
      >
        {!separate && (
          <aside className="sidebar">
            <div className="brand" data-tauri-drag-region>
              <img src={logo} alt="RenpyLens" />
              <div className="brand-name">
                RenpyLens<small>{t("desktop.sidebar_tagline")}</small>
              </div>
            </div>
            <nav className="nav" aria-label="Navigation">
              {navigation.map(([id, Icon, label]) => (
                <Button
                  variant="item"
                  key={id}
                  aria-current={page === id ? "page" : undefined}
                  title={shortcutTitle(`goto_${id}`, label ?? t(`desktop.nav.${id}`))}
                  onClick={() => void navigate(id)}
                >
                  <Icon size={17} strokeWidth={1.5} />
                  {label ?? t(`desktop.nav.${id}`)}
                </Button>
              ))}
            </nav>
            <div className="sidebar-bottom">
              <CommunityLinks onError={notify} />
              <div className="sidebar-line" />
              <nav className="nav">
                {secondaryNavigation.map(([id, Icon, label]) => (
                  <Button
                    variant="item"
                    key={id}
                    aria-current={page === id ? "page" : undefined}
                    title={shortcutTitle(`goto_${id}`, label ?? t(`desktop.nav.${id}`))}
                    onClick={() => void navigate(id)}
                  >
                    <Icon size={16} strokeWidth={1.5} />
                    {label ?? t(`desktop.nav.${id}`)}
                  </Button>
                ))}
              </nav>
            </div>
          </aside>
        )}
        {windowControls}
        <main className="main">
          {disconnected && (
            <div className="connection-banner" role="alert">
              {t("desktop.core_disconnected")}
            </div>
          )}
          <div
            className="content-boundary"
            inert={disconnected && page !== "log"}
          >
            <Suspense fallback={<Loading />}>
              {separate ? (
                <ModulePage id="workbench" services={moduleServices} />
              ) : (
                content
              )}
            </Suspense>
          </div>
        </main>
        <footer className="statusbar">
          <DailyQuotaNotice state={dailyQuota.data} compact>
            <Button size="small" onClick={()=>openTranslationServices.current()}>{t("rate.daily_quota_upgrade")}</Button>
          </DailyQuotaNotice>
          <div className="status-left">
            <span
              className={"status-dot " + (error || disconnected ? "error" : "")}
            />
            <span>
              {error ||
                (disconnected && t("desktop.core_disconnected")) ||
                (saving && t("desktop.saving")) ||
                data.status}
            </span>
          </div>
          <span>{data.version}</span>
          <span
            className="resize-grip"
            onMouseDown={() =>
              void getCurrentWindow().startResizeDragging("SouthEast")
            }
            aria-hidden="true"
          />
        </footer>
      </div>
      <BuiltinExpiryDialog open={expiry.open} onClose={expiry.close}
        onServices={() => openTranslationServices.current()} />
      <StartupUpdateDialog open={startupUpdate.open && !expiry.open} onClose={startupUpdate.close} />
      {(notification || (!separate && !settingsRecoveryDismissed && data.settings_recovery)) && (
        <div className="notification" role="status">
          <span className="feedback-message">
            {notification || (data.settings_recovery && t(
              data.settings_recovery.from_backup ? "settings.recovered_backup" : "settings.recovered_defaults",
              { path: data.settings_recovery.path },
            ))}
          </span>
          <Button
            variant="ghost"
            size="icon"
            aria-label={t("common.close")}
            title={t("common.close")}
            onClick={notification ? dismissNotification : () => setSettingsRecoveryDismissed(true)}
          >
            <X size={16} aria-hidden="true" />
          </Button>
        </div>
      )}
      {closeDialogs}
    </Tooltip.Provider>
    </UpdateApplyContext.Provider>
  );
}
function ApplicationUi() {
  const t = useText();
  return (
    <UiProvider text={t}>
      <ShortcutProvider
        onError={(message) =>
          window.dispatchEvent(
            new CustomEvent("shortcut-error", { detail: message }),
          )
        }
      >
        <App />
      </ShortcutProvider>
    </UiProvider>
  );
}
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={query}>
      <SettingsProvider>
        <ApplicationUi />
      </SettingsProvider>
    </QueryClientProvider>
  </React.StrictMode>,
);
