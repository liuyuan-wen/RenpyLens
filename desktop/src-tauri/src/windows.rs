use crate::runtime::Host;
use serde_json::{json, Value};
use std::{collections::{HashMap, HashSet}, path::PathBuf, sync::Mutex, time::{Duration, Instant}};
use tauri::{
    http::{header, Response},
    Emitter, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder,
};

pub fn webview_directory(app: &tauri::AppHandle) -> std::path::PathBuf {
    app.state::<crate::ConfigDirectory>().0.join("webview")
}
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut};

#[derive(Clone)]
struct PluginWindow {
    plugin_id: String,
    panel_id: String,
    root: PathBuf,
    capabilities: Vec<String>,
    guard_close: bool,
    instance: String,
    events: HashSet<String>,
    context: Option<Value>,
}
fn plugin_label(plugin_id: &str, panel_id: &str) -> String {
    // Manifest IDs may contain dots, which Tauri window labels reject. Encode
    // each component without collapsing distinct plugin and panel IDs.
    let encode = |value: &str| value.bytes().map(|byte| format!("{byte:02x}")).collect::<String>();
    format!("plugin-{}-{}", encode(plugin_id), encode(panel_id))
}

#[cfg(test)]
mod plugin_window_tests {
    use super::plugin_label;
    use serde_json::Value;
    use std::collections::HashSet;
    use tauri_runtime::window::is_label_valid;

    #[test]
    fn bundled_tool_windows_have_valid_native_labels() {
        for source in [
            include_str!("../../../plugins/renpylens-tools.renpy/plugin.json"),
            include_str!("../../../plugins/renpylens-tools.rpgmaker/plugin.json"),
        ] {
            let manifest: Value = serde_json::from_str(source).unwrap();
            let plugin_id = manifest["id"].as_str().unwrap();
            for window in manifest["ui"]["windows"].as_array().unwrap() {
                let label = plugin_label(plugin_id, window["id"].as_str().unwrap());
                assert!(is_label_valid(&label), "Tauri rejected {label}");
                assert!(label.starts_with("plugin-"), "Plugin capability scope lost");
            }
        }
    }

    #[test]
    fn dotted_panel_ids_have_valid_native_labels() {
        assert!(is_label_valid(&plugin_label("author.tool", "settings.advanced")));
    }

    #[test]
    fn labels_preserve_distinct_plugins_and_panels() {
        let mut labels = HashSet::new();
        for plugin_id in ["author.tool", "author_tool", "author-tool", "author-tool-settings"] {
            for panel_id in ["settings", "settings.advanced", "settings_advanced", "settings-advanced"] {
                assert!(labels.insert(plugin_label(plugin_id, panel_id)), "Duplicate label for {plugin_id}/{panel_id}");
            }
        }
        assert_ne!(plugin_label("author-tool", "settings-advanced"), plugin_label("author-tool-settings", "advanced"));
    }
}
#[derive(Default)]
pub struct Windows {
    workbench: Mutex<Value>,
    transfer: tokio::sync::Notify,
    expected: Mutex<Option<String>>,
    plugins: Mutex<HashMap<String, PluginWindow>>,
    embedded: Mutex<HashMap<String, (String, PluginWindow)>>,
    embedded_windows: Mutex<HashSet<String>>,
    plugin_event_updates: tokio::sync::Mutex<()>,
    plugin_event_sync: tokio::sync::Mutex<(u64, Option<HashSet<String>>)>,
    replacement: Mutex<Option<Vec<String>>>,
    location: Mutex<Value>,
    shortcuts: Mutex<HashMap<u32, String>>,
    shortcut_issues: Mutex<HashMap<String, Value>>,
    shortcut_config: Mutex<ShortcutConfig>,
    native_shortcuts: tokio::sync::Mutex<NativeShortcuts>,
    shortcut_capture: Mutex<Option<String>>,
    pressed_shortcuts: Mutex<HashSet<u32>>,
    active_game: Mutex<Option<String>>,
    plugin_context_sync: tokio::sync::Mutex<()>,
    transition: tokio::sync::Mutex<()>,
    saves: Mutex<HashMap<String, (String, tokio::sync::oneshot::Sender<bool>)>>,
}

async fn sync_plugin_events(app: &tauri::AppHandle) -> Result<(), String> {
    let state = app.state::<Windows>();
    let mut sent = state.plugin_event_sync.lock().await;
    let topics: HashSet<String> = {
        let plugins = state.plugins.lock().unwrap();
        let embedded = state.embedded.lock().unwrap();
        plugins.values().chain(embedded.values().map(|(_, binding)| binding))
            .flat_map(|binding| binding.events.iter().cloned()).collect()
    };
    if sent.1.as_ref() == Some(&topics) || (sent.0 == 0 && topics.is_empty()) {
        return Ok(());
    }
    sent.0 += 1;
    sent.1 = None;
    let mut names: Vec<_> = topics.iter().map(String::as_str).collect();
    names.sort_unstable();
    app.state::<Host>().sync_plugin_events(sent.0, names).await?;
    sent.1 = Some(topics);
    Ok(())
}

fn release_plugin_pages(app: &tauri::AppHandle, instances: Vec<String>) {
    if instances.is_empty() { return; }
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let _ = sync_plugin_events(&app).await;
        for instance in instances {
            let _ = app.state::<Host>().call("plugins.page_close", json!({"instance": instance})).await;
        }
    });
}

fn track_embedded_window(app: &tauri::AppHandle, window: &WebviewWindow) {
    let label = window.label().to_owned();
    if !app.state::<Windows>().embedded_windows.lock().unwrap().insert(label.clone()) {
        return;
    }
    let app = app.clone();
    window.on_window_event(move |event| {
        if matches!(event, tauri::WindowEvent::Destroyed) {
            let state = app.state::<Windows>();
            state.embedded_windows.lock().unwrap().remove(&label);
            let mut instances = Vec::new();
            state.embedded.lock().unwrap().retain(|instance, (owner, _)| {
                if owner != &label { return true; }
                instances.push(instance.clone());
                false
            });
            release_plugin_pages(&app, instances);
        }
    });
}

async fn embedded_event_interest(
    app: &tauri::AppHandle, label: &str, value: &Value,
) -> Result<Value, String> {
    let instance = value["instance"].as_str().ok_or("Page instance missing")?;
    let action = value["action"].as_str().ok_or("Event action missing")?;
    let name = value["name"].as_str().unwrap_or("");
    let state = app.state::<Windows>();
    let _update = state.plugin_event_updates.lock().await;
    let mut result = Value::Null;
    if action == "subscribe" {
        let binding = state.embedded.lock().unwrap().get(instance)
            .filter(|(owner, _)| owner == label).map(|(_, binding)| binding.clone())
            .ok_or("Plugin page instance expired")?;
        result = app.state::<Host>().call("plugins.web_call", json!({
            "plugin_id": binding.plugin_id, "panel_id": binding.panel_id, "instance": instance,
            "method": "events.subscribe", "params": {"name": name}
        })).await?;
    }
    {
        let mut pages = state.embedded.lock().unwrap();
        let (_, binding) = pages.get_mut(instance).filter(|(owner, _)| owner == label)
            .ok_or("Plugin page instance expired")?;
        match action {
            "subscribe" => { binding.events.insert(name.into()); }
            "unsubscribe" => { binding.events.remove(name); }
            "clear" => binding.events.clear(),
            _ => return Err("Unknown event action".into()),
        }
    }
    sync_plugin_events(app).await?;
    Ok(result)
}

pub async fn prepare_plugin(app: &tauri::AppHandle, plugin_id: &str) -> Result<Value, String> {
    let mut labels = vec!["main".to_owned(), "workbench".to_owned()];
    labels.extend(app.state::<Windows>().plugins.lock().unwrap().iter()
        .filter(|(_, binding)| binding.plugin_id == plugin_id && binding.guard_close)
        .map(|(label, _)| label.clone()));
    for label in labels {
        let Some(window) = app.get_webview_window(&label) else { continue };
        let id = format!("{:016x}", rand::random::<u64>());
        let (send, receive) = tokio::sync::oneshot::channel();
        app.state::<Windows>().saves.lock().unwrap().insert(id.clone(), (label, send));
        let emitted = window.emit("plugin-save-requested", json!({"request_id":id,"plugin_id":plugin_id}));
        let saved = if emitted.is_ok() {
            tokio::time::timeout(Duration::from_secs(30), receive).await.ok().and_then(Result::ok).unwrap_or(false)
        } else { false };
        app.state::<Windows>().saves.lock().unwrap().remove(&id);
        if !saved { return Err("Plugin settings could not be saved; keep the current plugin and retry".into()); }
    }
    Ok(Value::Null)
}

fn save_result(app: &tauri::AppHandle, window: &WebviewWindow, value: &Value) -> Result<Value, String> {
    let id = value["request_id"].as_str().ok_or("Save request ID missing")?;
    let state = app.state::<Windows>();
    let mut pending = state.saves.lock().unwrap();
    if pending.get(id).is_none_or(|(label, _)| label != window.label()) {
        return Err("Save request expired or belongs to another window".into());
    }
    let (_, reply) = pending.remove(id).unwrap();
    let _ = reply.send(value["saved"].as_bool().unwrap_or(false));
    Ok(Value::Null)
}

pub fn show_window(window: &WebviewWindow) -> Result<(), String> {
    if window.is_minimized().map_err(|e| e.to_string())? {
        window.unminimize().map_err(|e| e.to_string())?;
    }
    window.show().map_err(|e| e.to_string())?;
    // Showing the native window does not restore the WebView2 controller.
    // Synchronize its bounds and visibility after minimizing or hiding to the tray.
    window.as_ref().set_size(window.inner_size().map_err(|e| e.to_string())?)
        .map_err(|e| e.to_string())?;
    window.as_ref().show().map_err(|e| e.to_string())?;
    window.set_focus().map_err(|e| e.to_string())
}

pub fn hide_window(window: &WebviewWindow) -> Result<(), String> {
    window.as_ref().hide().map_err(|e| e.to_string())?;
    window.hide().map_err(|e| e.to_string())
}

pub fn show_main(app: &tauri::AppHandle) -> Result<(), String> {
    let window = app
        .get_webview_window("main")
        .ok_or("Main window unavailable")?;
    let hidden = !window.is_visible().map_err(|e| e.to_string())?;
    show_window(&window)?;
    if hidden {
        app.state::<crate::logging::LogStore>().event(
            "INFO",
            "desktop",
            "window.restored",
            "Main window restored",
        );
    }
    Ok(())
}

pub fn navigate_main(app: &tauri::AppHandle, page: &str) -> Result<(), String> {
    show_main(app)?;
    app.emit_to("main", "navigate", page)
        .map_err(|e| e.to_string())
}

pub fn show_workbench(app: &tauri::AppHandle) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("workbench") {
        show_window(&window)
    } else {
        navigate_main(app, "workbench")
    }
}

pub async fn action(
    window: &WebviewWindow,
    app: &tauri::AppHandle,
    action: &str,
    value: Value,
) -> Result<Value, String> {
    match action {
        "update_save" => {
            if window.label() != "main" { return Err("Main desktop window required".into()); }
            return prepare_plugin(app, "").await;
        }
        "update_boot_ready" => {
            return crate::updates::boot_ready(app,window.label());
        }
        "plugin_save_result" => return save_result(app, window, &value),
        "plugin_page" => {
            let plugin_id = value["plugin_id"].as_str().ok_or("Plugin ID missing")?;
            let panel_id = value["page_id"].as_str().ok_or("Page ID missing")?;
            let grant = app.state::<Host>().call("plugins.page_open", value.clone()).await?;
            let instance = grant["instance"].as_str().ok_or("Page instance missing")?;
            let root = match PathBuf::from(grant["path"].as_str().ok_or("Plugin root missing")?).canonicalize() {
                Ok(root) => root,
                Err(error) => {
                    let _ = app.state::<Host>().call("plugins.page_close",json!({"instance":instance})).await;
                    return Err(error.to_string());
                }
            };
            let entry = grant["entry"].as_str().ok_or("Plugin entry missing")?;
            let binding = PluginWindow { plugin_id:plugin_id.into(), panel_id:panel_id.into(),
                root, capabilities:vec![], guard_close:false, instance:instance.into(),events:HashSet::new(),
                context: None };
            app.state::<Windows>().embedded.lock().unwrap().insert(instance.into(),(window.label().into(),binding));
            track_embedded_window(app, window);
            let base = if cfg!(windows) { "http://rl-plugin.localhost" } else { "rl-plugin://localhost" };
            return Ok(json!({"instance":instance,"url":format!("{base}/{instance}/{plugin_id}/{panel_id}/{entry}")}));
        }
        "plugin_page_close" => {
            let instance = value.as_str().ok_or("Page instance missing")?;
            let owned = {
                let state = app.state::<Windows>();
                let mut pages = state.embedded.lock().unwrap();
                if pages.get(instance).is_some_and(|(owner,_)| owner == window.label()) {
                    pages.remove(instance);
                    true
                } else {
                    false
                }
            };
            if owned {
                let _ = sync_plugin_events(app).await;
                app.state::<Host>().call("plugins.page_close",json!({"instance":instance})).await?;
            }
        }
        "plugin_page_event" => return embedded_event_interest(app, window.label(), &value).await,
        "shortcut_status" => return Ok(json!(app.state::<Windows>().shortcut_issues.lock().unwrap().clone())),
        "shortcut_retry" => sync_shortcuts(app, true).await,
        "shortcut_capture" => {
            if value == true {
                let state = app.state::<Windows>();
                let mut native = state.native_shortcuts.lock().await;
                if !window.is_focused().map_err(|e| e.to_string())? { return Ok(Value::Null); }
                app.global_shortcut().unregister_all().map_err(|e| e.to_string())?;
                state.shortcuts.lock().unwrap().clear();
                state.pressed_shortcuts.lock().unwrap().clear();
                *state.shortcut_capture.lock().unwrap() = Some(window.label().into());
                *native = NativeShortcuts::default();
            } else {
                release_shortcut_capture(app, window.label()).await;
            }
        }
        "navigate_main" => {
            let page = value.as_str().ok_or("Page missing")?;
            let runtime = app.state::<Host>().call("plugins.runtime",json!({})).await?;
            if !runtime["contributions"]["pages"].as_array().is_some_and(|pages| pages.iter().any(|item| item["id"] == page)) {
                return Err("Unknown application page".into());
            }
            if page == "workbench" { show_workbench(app)?; }
            else { navigate_main(app, page)?; }
        }
        "minimize" => window.minimize().map_err(|e| e.to_string())?,
        "maximize" => {
            if window.is_maximized().map_err(|e| e.to_string())? {
                window.unmaximize()
            } else {
                window.maximize()
            }
            .map_err(|e| e.to_string())?;
        }
        "close" => window.close().map_err(|e| e.to_string())?,
        "show_main" => show_main(app)?,
        "tray_status" => return Ok(crate::tray::status(app)),
        "take_quit_request" => {
            return Ok(json!(app
                .state::<crate::tray::Tray>()
                .quit_requested
                .swap(false, std::sync::atomic::Ordering::SeqCst)))
        }
        "hide_main" => {
            if crate::tray::status(app)["available"] != true {
                return Err("System tray is unavailable".into());
            }
            let main = app
                .get_webview_window("main")
                .ok_or("Main window unavailable")?;
            if main.is_visible().map_err(|e| e.to_string())? {
                hide_window(&main)?;
                app.state::<crate::logging::LogStore>().event(
                    "INFO",
                    "desktop",
                    "window.hidden",
                    "Main window hidden to tray",
                );
            }
        }
        "pin" => window
            .set_always_on_top(value.as_bool().unwrap_or(false))
            .map_err(|e| e.to_string())?,
        "quit" => {
            app.state::<crate::logging::LogStore>().event(
                "INFO",
                "desktop",
                "host.quitting",
                "Exiting RenpyLens",
            );
            app.state::<Host>().terminate();
            app.exit(0);
        }
        "replace" => {
            let arguments = app
                .state::<Windows>()
                .replacement
                .lock()
                .unwrap()
                .take()
                .ok_or("No replacement requested")?;
            let executable = arguments.first().ok_or("Replacement executable missing")?;
            if !PathBuf::from(executable).is_file() {
                return Err("Replacement executable missing".into());
            }
            app.state::<Host>().terminate();
            tauri_plugin_single_instance::destroy(app);
            std::process::Command::new(executable)
                .args(&arguments[1..])
                .spawn()
                .map_err(|e| e.to_string())?;
            app.state::<crate::logging::LogStore>().event(
                "INFO",
                "system",
                "instance.replaced",
                "Instance handoff completed",
            );
            app.state::<crate::logging::LogStore>().close();
            std::process::exit(0);
        }
        "store_workbench" => {
            let target = app.state::<Windows>().expected.lock().unwrap().clone();
            if target
                .as_deref()
                .map(|label| label != window.label())
                .unwrap_or(false)
            {
                return Ok(Value::Null);
            }
            if window.label() == "main"
                && app.get_webview_window("workbench").is_some()
                && target.as_deref() != Some("main")
            {
                return Ok(Value::Null);
            }
            *app.state::<Windows>().workbench.lock().unwrap() = value;
        }
        "workbench_status" => return Ok(json!(app.get_webview_window("workbench").is_some())),
        "pending_replacement" => {
            return Ok(json!(app
                .state::<Windows>()
                .replacement
                .lock()
                .unwrap()
                .is_some()))
        }
        "workbench_ready" => {
            let value = app.state::<Windows>().workbench.lock().unwrap().clone();
            return Ok(value);
        }
        "take_workbench_location" => {
            if window.label() == "main" && app.get_webview_window("workbench").is_some() {
                return Ok(Value::Null);
            }
            return Ok(app.state::<Windows>().location.lock().unwrap().take());
        }
        "workbench_received" => {
            let state = app.state::<Windows>();
            let mut expected = state.expected.lock().unwrap();
            if expected.as_deref() == Some(window.label()) {
                expected.take();
                state.transfer.notify_one();
            }
        }
        "focus_workbench" => {
            show_workbench(app)?;
        }
        "detach_workbench" => {
            let state = app.state::<Windows>();
            let _transition = state
                .transition
                .try_lock()
                .map_err(|_| "Workbench is already moving")?;
            if let Some(existing) = app.get_webview_window("workbench") {
                show_window(&existing)?;
                return Ok(Value::Null);
            }
            *state.workbench.lock().unwrap() = value;
            let settings = app.state::<Host>().call("settings.get", json!({})).await?;
            let ready = state.transfer.notified();
            *state.expected.lock().unwrap() = Some("workbench".into());
            let created = WebviewWindowBuilder::new(
                app,
                "workbench",
                WebviewUrl::App("index.html?window=workbench".into()),
            )
            .data_directory(webview_directory(app))
            .title("RenpyLens 路 Workbench")
            .inner_size(
                settings["values"]["workbench_width"]
                    .as_f64()
                    .unwrap_or(960.0)
                    .max(860.0),
                settings["values"]["workbench_height"]
                    .as_f64()
                    .unwrap_or(680.0)
                    .max(580.0),
            )
            .min_inner_size(860.0, 580.0)
            .decorations(false)
            .build();
            match created {
                Ok(window) => watch_shortcut_focus(&window),
                Err(error) => {
                    state.expected.lock().unwrap().take();
                    return Err(error.to_string());
                }
            }
            if tokio::time::timeout(Duration::from_secs(15), ready)
                .await
                .is_err()
            {
                state.expected.lock().unwrap().take();
                if let Some(detached) = app.get_webview_window("workbench") {
                    let _ = detached.destroy();
                }
                return Err("Workbench did not receive its state".into());
            }
            let _ = app.emit_to("main", "workbench-detached", ());
        }
        "dock_workbench" => {
            if window.label() == "main" {
                if let Some(detached) = app.get_webview_window("workbench") {
                    // Let the owning view save its text and character drafts before docking.
                    detached.close().map_err(|e| e.to_string())?;
                    return Ok(Value::Null);
                }
            }
            let state = app.state::<Windows>();
            let _transition = state
                .transition
                .try_lock()
                .map_err(|_| "Workbench is already moving")?;
            if value != Value::Null {
                *app.state::<Windows>().workbench.lock().unwrap() = value;
            }
            let ready = state.transfer.notified();
            *state.expected.lock().unwrap() = Some("main".into());
            show_main(app)?;
            app.emit_to("main", "workbench-docked", ())
                .map_err(|e| e.to_string())?;
            if tokio::time::timeout(Duration::from_secs(15), ready)
                .await
                .is_err()
            {
                state.expected.lock().unwrap().take();
                let _ = app.emit_to("main", "workbench-dock-failed", ());
                return Err("Main window did not receive workbench state".into());
            }
            if let Some(detached) = app.get_webview_window("workbench") {
                detached.destroy().map_err(|e| e.to_string())?;
            }
        }
        "open_config_directory" => {
            let directory = app.state::<crate::ConfigDirectory>();
            tauri_plugin_opener::OpenerExt::opener(app)
                .open_path(directory.inner().0.to_string_lossy(), None::<&str>)
                .map_err(|e| e.to_string())?;
        }
        "open_game_directory" => {
            let game_id = value.as_str().ok_or("Game ID missing")?;
            let directory = app
                .state::<Host>()
                .call("games.directory", json!({"game_id": game_id}))
                .await?;
            let path = directory.as_str().ok_or("Game directory missing")?;
            tauri_plugin_opener::OpenerExt::opener(app)
                .open_path(path, None::<&str>)
                .map_err(|e| e.to_string())?;
        }
        "open_game_workbench" => {
            let game_id = value["game_id"].as_str().ok_or("Game ID missing")?;
            let games = app.state::<Host>().call("games.list", json!({})).await?;
            if !games
                .as_array()
                .is_some_and(|rows| rows.iter().any(|row| row["game_id"] == game_id))
            {
                return Err("Game record missing".into());
            }
            let tab = match value["tab"].as_str() {
                Some("characters") => "characters",
                Some("fonts") => "fonts",
                _ => "translation",
            };
            return locate(app, json!({"game_id": game_id, "tab": tab}));
        }
        "open_plugin_documentation" => {
            let document = app
                .state::<Host>()
                .call("plugins.documentation", json!({"locale": value}))
                .await?;
            let path = document["path"].as_str().ok_or("Plugin documentation missing")?;
            tauri_plugin_opener::OpenerExt::opener(app)
                .open_path(path, None::<&str>)
                .map_err(|e| e.to_string())?;
        }
        "open_plugin_directory" => {
            let path = if value.is_null() {
                let directory = app.state::<Host>().call("plugins.directory", json!({})).await?;
                directory["path"].as_str().ok_or("Plugin directory missing")?.to_owned()
            } else {
                let plugins = app.state::<Host>().call("plugins.list", json!({})).await?;
                let plugin = plugins
                    .as_array()
                    .and_then(|rows| rows.iter().find(|row| row["id"] == value && row["builtin"] == false))
                    .ok_or("Plugin missing")?;
                plugin["path"].as_str().ok_or("Plugin path missing")?.to_owned()
            };
            tauri_plugin_opener::OpenerExt::opener(app)
                .open_path(path, None::<&str>)
                .map_err(|e| e.to_string())?;
        }
        _ => return Err("Unknown window operation".into()),
    }
    Ok(Value::Null)
}

pub async fn open_plugin(
    app: &tauri::AppHandle,
    plugin_id: String,
    panel_id: String,
    context: Option<Value>,
) -> Result<(), String> {
    let plugins = app.state::<Host>().call("plugins.list", json!({})).await?;
    let plugin = plugins
        .as_array()
        .and_then(|rows| {
            rows.iter()
                .find(|row| row["id"] == plugin_id && row["enabled"] == true)
        })
        .ok_or("Plugin unavailable")?;
    let panel = plugin["ui"]["windows"]
        .as_array()
        .and_then(|rows| rows.iter().find(|row| row["id"] == panel_id))
        .ok_or("Plugin window not declared")?;
    let root = PathBuf::from(plugin["path"].as_str().ok_or("Plugin path missing")?)
        .canonicalize()
        .map_err(|e| e.to_string())?;
    let entry = panel["entry"].as_str().ok_or("Plugin entry missing")?;
    let path = root.join(entry).canonicalize().map_err(|e| e.to_string())?;
    if !path.starts_with(&root) {
        return Err("Plugin resource escapes its directory".into());
    }
    let mut label = plugin_label(&plugin_id, &panel_id);
    if let Some(scope) = &context {
        use std::hash::{Hash, Hasher};
        let mut hash = std::collections::hash_map::DefaultHasher::new();
        scope.to_string().hash(&mut hash);
        label.push_str(&format!("-{:x}", hash.finish()));
    }
    if let Some(existing) = app.get_webview_window(&label) {
        existing.set_focus().map_err(|e| e.to_string())?;
        return Ok(());
    }
    let mut request=json!({"plugin_id":plugin_id,"page_id":panel_id});
    if let Some(scope)=&context { request["context"]=scope.clone(); }
    let grant = app.state::<Host>().call("plugins.page_open",request).await?;
    let binding = PluginWindow {
        guard_close: false,
        plugin_id: plugin_id.clone(),
        panel_id: panel_id.clone(),
        root,
        instance: grant["instance"].as_str().ok_or("Page instance missing")?.into(),
        events: HashSet::new(),
        context,
        capabilities: panel["capabilities"]
            .as_array()
            .map(|rows| {
                rows.iter()
                    .filter_map(|row| row.as_str().map(str::to_owned))
                    .collect()
            })
            .unwrap_or_default(),
    };
    app.state::<Windows>()
        .plugins
        .lock()
        .unwrap()
        .insert(label.clone(), binding.clone());
    let url = format!("rl-plugin://localhost/{}/{}/{}", plugin_id, panel_id, entry);
    let title = panel["name"].as_str().unwrap_or("RenpyLens Plugin");
    let navigation_instance = binding.instance.clone();
    let created = WebviewWindowBuilder::new(
        app,
        &label,
        WebviewUrl::CustomProtocol(url.parse().map_err(|_| "Invalid plugin URL")?),
    )
    .data_directory(webview_directory(app))
    .title(title)
    .inner_size(760.0, 580.0)
    .min_inner_size(480.0, 360.0)
    .on_page_load(move |window, payload| {
        if payload.event() != tauri::webview::PageLoadEvent::Started { return; }
        let app = window.app_handle().clone();
        let state = app.state::<Windows>();
        let mut bindings = state.plugins.lock().unwrap();
        if let Some(current) = bindings.get_mut(window.label()) {
            if current.instance == navigation_instance && !current.events.is_empty() {
                current.events.clear();
                drop(bindings);
                tauri::async_runtime::spawn(async move { let _ = sync_plugin_events(&app).await; });
            }
        }
    })
    .build();
    let window = match created {
        Ok(window) => window,
        Err(error) => {
            app.state::<Windows>().plugins.lock().unwrap().remove(&label);
            let _ = app.state::<Host>().call("plugins.page_close",json!({"instance":binding.instance})).await;
            return Err(error.to_string());
        }
    };
    watch_shortcut_focus(&window);
    let handle = app.clone();
    let closing_label = label.clone();
    let closing_instance = binding.instance;
    window.on_window_event(move |event| {
        if let tauri::WindowEvent::Destroyed = event {
            let state = handle.state::<Windows>();
            let mut bindings = state.plugins.lock().unwrap();
            let binding = if bindings.get(&closing_label).is_some_and(|binding| binding.instance == closing_instance) {
                bindings.remove(&closing_label)
            } else {
                None
            };
            drop(bindings);
            if let Some(binding) = binding {
                release_plugin_pages(&handle, vec![binding.instance]);
            }
        }
        if let tauri::WindowEvent::CloseRequested { api, .. } = event {
            let guarded = handle
                .state::<Windows>()
                .plugins
                .lock()
                .unwrap()
                .get(&closing_label)
                .map(|binding| binding.guard_close)
                .unwrap_or(false);
            if guarded {
                api.prevent_close();
                let _ = handle.emit_to(&closing_label, "plugin-close-requested", ());
            }
        }
    });
    Ok(())
}

pub async fn plugin_call(
    window: &WebviewWindow,
    app: &tauri::AppHandle,
    method: String,
    params: Value,
) -> Result<Value, String> {
    let binding = app
        .state::<Windows>()
        .plugins
        .lock()
        .unwrap()
        .get(window.label())
        .cloned()
        .ok_or("Unknown plugin window")?;
    if method == "ui.save_result" { return save_result(app, window, &params); }
    if method == "ui.guard_close" {
        if let Some(binding) = app
            .state::<Windows>()
            .plugins
            .lock()
            .unwrap()
            .get_mut(window.label())
        {
            binding.guard_close = params["enabled"].as_bool().unwrap_or(false);
        }
        return Ok(Value::Null);
    }
    if method == "ui.close" {
        window.destroy().map_err(|error| error.to_string())?;
        return Ok(Value::Null);
    }
    if method == "ui.describe" || method == "context.get" {
        return app.state::<Host>().call("plugins.web_call",json!({"plugin_id":binding.plugin_id,"panel_id":binding.panel_id,"instance":binding.instance,"method":method,"params":params})).await;
    }
    let capability = match method.as_str() {
        "texts.query" | "texts.locate" => "texts.read",
        "tasks.start" | "tasks.get" | "tasks.cancel" | "tasks.results" => "commands.run",
        "settings.get" => "settings.read",
        "settings.patch" => "settings.write",
        "changes.preview" => "changes.preview",
        "changes.commit" => "changes.write",
        "services.call" | "services.open" | "services.cancel" => "services.call",
        "events.subscribe" | "events.unsubscribe" => "events.subscribe",
        _ => return Err("Unknown plugin operation".into()),
    };
    if !binding.capabilities.iter().any(|value| value == capability) {
        app.state::<crate::logging::LogStore>().record(json!({"level":"DEBUG","module":"plugins","source":"host","event":"plugin.capability_denied","details":{"plugin_id":binding.plugin_id,"panel_id":binding.panel_id,"capability":capability,"method":method}}));
        return Err("Plugin did not declare this capability".into());
    }
    if matches!(method.as_str(), "events.subscribe" | "events.unsubscribe") {
        let state = app.state::<Windows>();
        let _update = state.plugin_event_updates.lock().await;
        let name = params["name"].as_str().ok_or("Event name missing")?;
        let result = if method == "events.unsubscribe" { Value::Null } else {
            app.state::<Host>().call("plugins.web_call",json!({"plugin_id":binding.plugin_id,"panel_id":binding.panel_id,"instance":binding.instance,"method":method,"params":params})).await?
        };
        {
            let mut windows = state.plugins.lock().unwrap();
            let current = windows.get_mut(window.label()).ok_or("Plugin page instance expired")?;
            if current.instance != binding.instance { return Err("Plugin page instance expired".into()); }
            if method == "events.subscribe" { current.events.insert(name.into()); }
            else { current.events.remove(name); }
        }
        sync_plugin_events(app).await?;
        return Ok(result);
    }
    app.state::<Host>().call("plugins.web_call",json!({"plugin_id":binding.plugin_id,"panel_id":binding.panel_id,"instance":binding.instance,"method":method,"params":params})).await
}

pub fn close_plugin_windows(app: &tauri::AppHandle, plugin_id: Option<&str>) {
    let state = app.state::<Windows>();
    let mut instances = Vec::new();
    state.embedded.lock().unwrap().retain(|instance, (_, binding)| {
        if plugin_id.is_some_and(|id| id != binding.plugin_id) { return true; }
        instances.push(instance.clone());
        false
    });
    let mut labels = Vec::new();
    state.plugins.lock().unwrap().retain(|label, binding| {
        if plugin_id.is_some_and(|id| id != binding.plugin_id) { return true; }
        labels.push(label.clone());
        instances.push(binding.instance.clone());
        false
    });
    for label in labels {
        if let Some(window) = app.get_webview_window(&label) {
            let _ = window.destroy();
        }
    }
    release_plugin_pages(app, instances);
}

#[derive(Default)]
struct ShortcutConfig {
    actions: Vec<String>,
    bindings: Value,
    revision: u64,
}

impl ShortcutConfig {
    fn from_ready(state: &Value) -> Self {
        let actions = state["shortcut_actions"].as_array().into_iter().flatten()
            .filter(|row| row["scope"] == "native" && state["capabilities"]["wayland"] != true)
            .filter_map(|row| row["id"].as_str().map(str::to_owned))
            .collect();
        Self { actions, bindings: state["settings"]["shortcuts"].clone(), revision: 0 }
    }

    fn desired(&self) -> HashMap<String, String> {
        self.actions.iter().filter_map(|action| {
            self.bindings[action].as_str().filter(|binding| !binding.is_empty())
                .map(|binding| (action.clone(), binding.to_owned()))
        }).collect()
    }
}

#[derive(Default)]
struct NativeShortcuts {
    registered: HashMap<String, (String, Shortcut)>,
    failed: HashMap<String, (Value, Instant)>,
}

impl NativeShortcuts {
    fn reconcile(
        &mut self,
        desired: &HashMap<String, String>,
        retry: bool,
        now: Instant,
        mut register: impl FnMut(&str, &str) -> Result<Shortcut, String>,
        mut unregister: impl FnMut(&str, Shortcut) -> bool,
    ) {
        self.failed.retain(|action, (issue, _)| {
            desired.get(action).is_some_and(|binding| issue["binding"] == binding.as_str())
        });
        // A focus event retries missing bindings. Settings changes first release
        // only chords whose desired binding has changed.
        if !retry {
            self.registered.retain(|action, (binding, key)| {
                desired.get(action) == Some(binding) || !unregister(action, *key)
            });
        }
        for (action, binding) in desired {
            if self.registered.contains_key(action) {
                continue;
            }
            match self.failed.get(action) {
                Some((_, last)) if !retry || now.duration_since(*last) < Duration::from_secs(2) => continue,
                None if retry => continue,
                _ => {}
            }
            match register(action, binding) {
                Ok(key) => {
                    self.registered.insert(action.clone(), (binding.clone(), key));
                    self.failed.remove(action);
                }
                Err(error) => {
                    self.failed.insert(action.clone(), (shortcut_issue(binding, &error), now));
                }
            }
        }
    }
}

fn watch_shortcut_focus(window: &WebviewWindow) {
    let app = window.app_handle().clone();
    window.on_window_event(move |event| {
        if matches!(event, tauri::WindowEvent::Focused(true)) {
            let app = app.clone();
            tauri::async_runtime::spawn(async move { sync_shortcuts(&app, true).await; });
        }
    });
}

async fn sync_shortcuts(app: &tauri::AppHandle, retry: bool) {
    let windows = app.state::<Windows>();
    let mut native = windows.native_shortcuts.lock().await;
    if app.state::<Host>().is_closing() || windows.shortcut_capture.lock().unwrap().is_some() {
        return;
    }
    let desired = windows.shortcut_config.lock().unwrap().desired();
    native.reconcile(&desired, retry, Instant::now(), |action, binding| {
        #[cfg(target_os = "macos")]
        let portable = binding.split('+').map(|part| match part {
            "Ctrl" => "Super",
            "Meta" => "Ctrl",
            other => other,
        }).collect::<Vec<_>>().join("+");
        #[cfg(not(target_os = "macos"))]
        let portable = binding;
        let result = native_chord(&portable).parse::<Shortcut>().map_err(|error| error.to_string())
            .and_then(|key| {
                app.global_shortcut().register(key).map_err(|error| error.to_string())?;
                windows.shortcuts.lock().unwrap().insert(key.id(), action.into());
                Ok(key)
            });
        if let Err(error) = &result {
            app.state::<crate::logging::LogStore>().record(json!({
                "level":"WARNING", "module":"desktop", "source":"host",
                "event":"shortcut.failed", "message":error,
                "details":{"action":action,"binding":binding}
            }));
        }
        result
    }, |action, key| {
        if let Err(error) = app.global_shortcut().unregister(key) {
            app.state::<crate::logging::LogStore>().record(json!({
                "level":"WARNING", "module":"desktop", "source":"host",
                "event":"shortcut.failed", "message":error.to_string(), "details":{"action":action}
            }));
            return false;
        }
        windows.shortcuts.lock().unwrap().remove(&key.id());
        windows.pressed_shortcuts.lock().unwrap().remove(&key.id());
        true
    });
    let issues: HashMap<_, _> = native.failed.iter().map(|(action, (issue, _))|
        (action.clone(), issue.clone())).collect();
    let mut previous = windows.shortcut_issues.lock().unwrap();
    if *previous != issues {
        *previous = issues.clone();
        drop(previous);
        for label in ["main", "workbench"] {
            let _ = app.emit_to(label, "core-event", json!({"method":"shortcut_status","params":issues}));
        }
    }
}

pub fn observe_application_event(app: &tauri::AppHandle, method: &str, params: &Value) -> bool {
    if app.state::<Host>().is_closing() {
        return false;
    }
    let windows = app.state::<Windows>();
    let mut context_changed = false;
    let shortcuts_changed = match method {
        "ready" => {
            *windows.shortcut_config.lock().unwrap() = ShortcutConfig::from_ready(params);
            *windows.active_game.lock().unwrap() = params["game"]["cache_id"].as_str().map(str::to_owned);
            if let Some(window) = app.get_webview_window("main") {
                watch_shortcut_focus(&window);
            }
            let bindings = windows.plugins.lock().unwrap().clone();
            for (label, binding) in bindings {
                let mut scope = params["scope"].clone();
                if let (Some(scope), Some(captured)) = (scope.as_object_mut(), binding.context.as_ref().and_then(Value::as_object)) {
                    scope.extend(captured.clone());
                }
                let _ = app.emit_to(&label, "plugin-context", json!({
                    "plugin_id": binding.plugin_id, "theme": params["settings"]["ui_theme"],
                    "locale": params["locale"], "scope": scope
                }));
            }
            true
        }
        "settings" => {
            let fields = &params["fields"];
            context_changed = ["ui_theme", "ui_language", "target_lang"].iter()
                .any(|field| fields.get(*field).is_some());
            let mut shortcuts = windows.shortcut_config.lock().unwrap();
            if let Some(bindings) = fields.get("shortcuts") {
                let revision = params["revision"].as_u64().unwrap_or(0);
                if revision >= shortcuts.revision {
                    shortcuts.revision = revision;
                    shortcuts.bindings = bindings.clone();
                    true
                } else { false }
            } else { false }
        }
        "game" => {
            let mut previous = windows.active_game.lock().unwrap();
            let game = params["cache_id"].as_str();
            context_changed = previous.as_deref() != game;
            if context_changed {
                *previous = game.map(str::to_owned);
            }
            false
        }
        _ => false,
    };
    if shortcuts_changed {
        let app = app.clone();
        tauri::async_runtime::spawn(async move { sync_shortcuts(&app, false).await; });
    }
    context_changed
}

pub async fn sync_plugin_context(app: &tauri::AppHandle) {
    let windows = app.state::<Windows>();
    let _sync = windows.plugin_context_sync.lock().await;
    let bindings = windows.plugins.lock().unwrap().clone();
    for (label, binding) in bindings {
        let host = app.state::<Host>();
        if host.is_closing() { return; }
        if let Some(window) = app.get_webview_window(&label) {
            if let Ok(context) = host.call("plugins.web_call", json!({
                "plugin_id":binding.plugin_id, "panel_id":binding.panel_id, "instance":binding.instance,
                "method":"context.get", "params":{}
            })).await {
                if !host.is_closing() && windows.plugins.lock().unwrap().get(&label)
                    .is_some_and(|current| current.instance == binding.instance)
                {
                    let _ = window.emit("plugin-context", context);
                }
            }
        }
    }
}

fn shortcut_issue(binding: &str, error: &str) -> Value {
    // The plugin erases global-hotkey's typed errors into strings.
    let kind = if error.starts_with("HotKey already registered:") { "conflict" } else { "unavailable" };
    json!({"binding":binding,"kind":kind})
}

fn native_chord(value: &str) -> String {
    let (modifiers, key) = if let Some((prefix, key)) = value.rsplit_once('+') {
        (prefix.to_owned() + "+", key)
    } else { (String::new(), value) };
    let key = match key {
        "Del" => "Delete", "Ins" => "Insert", "PgUp" => "PageUp", "PgDown" => "PageDown",
        "Esc" => "Escape", "Left" => "ArrowLeft", "Right" => "ArrowRight",
        "Up" => "ArrowUp", "Down" => "ArrowDown", "," => "Comma", "+" => "Equal",
        "-" => "Minus", "." => "Period", "/" => "Slash", ";" => "Semicolon",
        "=" => "Equal", "[" => "BracketLeft", "]" => "BracketRight", "\\" => "Backslash",
        "'" => "Quote", "`" => "Backquote", other => other,
    };
    modifiers.replace("Meta+", "Super+") + key
}

#[cfg(test)]
mod shortcut_tests {
    use super::{native_chord, shortcut_issue, NativeShortcuts, ShortcutConfig};
    use serde_json::json;
    use std::time::{Duration, Instant};
    use tauri_plugin_global_shortcut::Shortcut;

    #[test]
    fn native_shortcut_names() {
        for (portable, expected) in [
            ("Ctrl+,", "Ctrl+Comma"), ("Alt+Up", "Alt+ArrowUp"),
            ("Meta+PgDown", "Super+PageDown"), ("Ctrl+Shift+=", "Ctrl+Shift+Equal"),
            ("Ctrl+Del", "Ctrl+Delete"), ("Ctrl+Ins", "Ctrl+Insert"),
            ("Esc", "Escape"), ("Ctrl+Alt+R", "Ctrl+Alt+R"),
        ] {
            assert_eq!(native_chord(portable), expected);
            assert!(native_chord(portable).parse::<Shortcut>().is_ok(), "{portable}");
        }
    }

    #[test]
    fn registration_issues_keep_the_binding_and_hide_native_error_text() {
        let issue = shortcut_issue("Ctrl+Alt+O", "HotKey already registered: HotKey { key: KeyO }");
        assert_eq!(issue, serde_json::json!({"binding":"Ctrl+Alt+O","kind":"conflict"}));
        assert_eq!(shortcut_issue("F8", "permission denied")["kind"], "unavailable");
    }

    #[test]
    fn focus_retries_only_the_failed_chord_after_its_cooldown() {
        let config = ShortcutConfig::from_ready(&json!({
            "settings":{"shortcuts":{"toggle_overlay":"Ctrl+Q","ocr":"Ctrl+Alt+R","local":"F8"}},
            "shortcut_actions":[{"id":"toggle_overlay","scope":"native"},{"id":"ocr","scope":"native"},
                                {"id":"local","scope":"application"}],
            "capabilities":{"wayland":false}
        }));
        let desired = config.desired();
        let mut bindings = NativeShortcuts::default();
        let now = Instant::now();
        let mut registered = Vec::new();
        let no_unregister = |_: &str, _: Shortcut| panic!("an unchanged chord was unregistered");
        bindings.reconcile(&desired, false, now, |action, chord| {
            registered.push(action.to_owned());
            if action == "toggle_overlay" { Err("HotKey already registered: Ctrl+Q".into()) }
            else { Ok(chord.parse().unwrap()) }
        }, no_unregister);
        registered.sort();
        assert_eq!(registered, ["ocr", "toggle_overlay"]);
        let ocr = bindings.registered["ocr"].1.id();
        assert_eq!(bindings.failed["toggle_overlay"].0, json!({"binding":"Ctrl+Q","kind":"conflict"}));

        bindings.reconcile(&desired, true, now + Duration::from_secs(1),
            |_, _| panic!("retried before cooldown"), no_unregister);
        registered.clear();
        bindings.reconcile(&desired, true, now + Duration::from_secs(2), |action, chord| {
            registered.push(action.to_owned());
            Ok(chord.parse().unwrap())
        }, no_unregister);
        assert_eq!(registered, ["toggle_overlay"]);
        assert!(bindings.failed.is_empty());
        assert_eq!(bindings.registered["ocr"].1.id(), ocr);
    }
}

pub async fn release_shortcut_capture(app: &tauri::AppHandle, label: &str) {
    let state = app.state::<Windows>();
    let native = state.native_shortcuts.lock().await;
    let released = {
        let mut owner = state.shortcut_capture.lock().unwrap();
        if owner.as_deref() == Some(label) { owner.take(); true } else { false }
    };
    drop(native);
    if released { sync_shortcuts(app, false).await; }
}

pub fn shortcut_pressed(app: &tauri::AppHandle, id: u32, pressed: bool) -> bool {
    let state = app.state::<Windows>();
    let mut held = state.pressed_shortcuts.lock().unwrap();
    if pressed { held.insert(id) } else { held.remove(&id); false }
}

pub fn resource(windows: &Windows, caller: &str, path: &str) -> Response<Vec<u8>> {
    let rejected = || Response::builder().status(403).body(Vec::new()).unwrap();
    let Ok(decoded) = percent_encoding::percent_decode_str(path).decode_utf8() else {
        return rejected();
    };
    let embedded_parts: Vec<_> = decoded.trim_start_matches('/').splitn(4, '/').collect();
    let embedded = windows.embedded.lock().unwrap()
        .get(embedded_parts[0]).cloned();
    if let Some((owner,binding)) = embedded {
        if caller != owner || embedded_parts.len()!=4 || embedded_parts[1]!=binding.plugin_id || embedded_parts[2]!=binding.panel_id {
            return rejected();
        }
        let Ok(file) = binding.root.join(embedded_parts[3]).canonicalize() else { return rejected(); };
        if !file.starts_with(&binding.root) { return rejected(); }
        return plugin_resource_response(&file);
    }
    let parts: Vec<_> = decoded.trim_start_matches('/').splitn(3, '/').collect();
    if parts.len() != 3 {
        return rejected();
    }
    // Context windows have an additional label suffix. Authorize the actual
    // registered caller, then verify the plugin and panel named by the URL.
    let binding = windows
        .plugins
        .lock()
        .unwrap()
        .get(caller)
        .cloned();
    let Some(binding) = binding else {
        return rejected();
    };
    if parts[0] != binding.plugin_id || parts[1] != binding.panel_id {
        return rejected();
    }
    let Ok(file) = binding.root.join(parts[2]).canonicalize() else {
        return rejected();
    };
    if !file.starts_with(&binding.root) {
        return rejected();
    }
    plugin_resource_response(&file)
}

#[cfg(test)]
mod plugin_resource_tests {
    use super::{plugin_label, resource, PluginWindow, Windows};
    use serde_json::Value;
    use std::{collections::HashSet, path::PathBuf};

    fn tool(folder: &str) -> PluginWindow {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../plugins").join(folder).canonicalize().unwrap();
        let manifest: Value = serde_json::from_slice(&std::fs::read(root.join("plugin.json")).unwrap()).unwrap();
        PluginWindow {
            plugin_id: manifest["id"].as_str().unwrap().into(),
            panel_id: manifest["ui"]["windows"][0]["id"].as_str().unwrap().into(),
            root, capabilities: vec![], guard_close: false,
            instance: format!("test-{folder}"), events: HashSet::new(), context: None,
        }
    }

    fn url(binding: &PluginWindow, entry: &str) -> String {
        format!("/{}/{}/{entry}", binding.plugin_id, binding.panel_id)
    }

    #[test]
    fn tool_resources_load_in_plain_and_context_windows() {
        let windows = Windows::default();
        for folder in ["renpylens-tools.renpy", "renpylens-tools.rpgmaker"] {
            let binding = tool(folder);
            let mut files = vec![binding.root.join("ui/index.html"), binding.root.join("locales/zh_CN.json")];
            files.extend(std::fs::read_dir(binding.root.join("ui/assets")).unwrap()
                .map(|entry| entry.unwrap().path()).filter(|path| path.is_file()));
            for suffix in ["", "-deadbeef"] {
                let label = format!("{}{suffix}", plugin_label(&binding.plugin_id, &binding.panel_id));
                windows.plugins.lock().unwrap().insert(label.clone(), binding.clone());
                for file in &files {
                    let entry = file.strip_prefix(&binding.root).unwrap().to_str().unwrap().replace('\\', "/");
                    let response = resource(&windows, &label, &url(&binding, &entry));
                    assert_eq!(response.status(), 200, "{folder}/{entry} in {label}");
                    assert_eq!(response.body(), &std::fs::read(file).unwrap());
                    if file.extension().is_some_and(|extension| extension == "json") {
                        assert_eq!(response.headers()["content-type"], "application/json");
                    }
                }
            }
        }
    }

    #[test]
    fn resource_access_is_bound_to_the_registered_plugin_and_panel() {
        let windows = Windows::default();
        let renpy = tool("renpylens-tools.renpy");
        let rpgmaker = tool("renpylens-tools.rpgmaker");
        let label = format!("{}-deadbeef", plugin_label(&renpy.plugin_id, &renpy.panel_id));
        windows.plugins.lock().unwrap().insert(label.clone(), renpy.clone());
        windows.plugins.lock().unwrap().insert(plugin_label(&rpgmaker.plugin_id, &rpgmaker.panel_id), rpgmaker.clone());
        assert_eq!(resource(&windows, &label, &url(&rpgmaker, "ui/index.html")).status(), 403);
        assert_eq!(resource(&windows, &label, &format!("/{}/other/ui/index.html", renpy.plugin_id)).status(), 403);
        assert_eq!(resource(&windows, "main", &url(&renpy, "ui/index.html")).status(), 403);
        windows.plugins.lock().unwrap().remove(&label);
        assert_eq!(resource(&windows, &label, &url(&renpy, "ui/index.html")).status(), 403);
    }

    #[test]
    fn resource_paths_cannot_escape_the_plugin_directory() {
        let windows = Windows::default();
        let binding = tool("renpylens-tools.renpy");
        let label = format!("{}-deadbeef", plugin_label(&binding.plugin_id, &binding.panel_id));
        windows.plugins.lock().unwrap().insert(label.clone(), binding.clone());
        for entry in ["../rpgmaker-tools/ui/index.html", "%2e%2e/rpgmaker-tools/ui/index.html"] {
            assert_eq!(resource(&windows, &label, &url(&binding, entry)).status(), 403);
        }
    }

    #[test]
    fn embedded_resources_keep_owner_and_instance_checks() {
        let windows = Windows::default();
        let binding = tool("renpylens-tools.renpy");
        windows.embedded.lock().unwrap().insert(binding.instance.clone(), ("main".into(), binding.clone()));
        let path = format!("/{}{}", binding.instance, url(&binding, "ui/index.html"));
        assert_eq!(resource(&windows, "main", &path).status(), 200);
        assert_eq!(resource(&windows, "workbench", &path).status(), 403);
        windows.embedded.lock().unwrap().remove(&binding.instance);
        assert_eq!(resource(&windows, "main", &path).status(), 403);
    }
}

fn plugin_resource_response(file: &std::path::Path) -> Response<Vec<u8>> {
    let Ok(body) = std::fs::read(file) else {
        return Response::builder().status(404).body(Vec::new()).unwrap();
    };
    let mime = match file.extension().and_then(|s| s.to_str()).unwrap_or("") {
        "html" => "text/html; charset=utf-8",
        "js" | "mjs" => "text/javascript",
        "css" => "text/css",
        "svg" => "image/svg+xml",
        "png" => "image/png",
        "json" => "application/json",
        _ => "application/octet-stream",
    };
    Response::builder().header(header::CONTENT_TYPE,mime).header("Access-Control-Allow-Origin","*")
        .header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' ipc: http://ipc.localhost; img-src 'self' data:; object-src 'none'; frame-src 'none'; base-uri 'none'").body(body).unwrap()
}

pub fn forward_plugin_event(app: &tauri::AppHandle, message: &Value) {
    let params = &message["params"];
    let Some(name) = params["name"].as_str() else { return; };
    let state = app.state::<Windows>();
    let windows: Vec<_> = state.plugins.lock().unwrap().iter()
        .filter(|(_, binding)| binding.events.contains(name)).map(|(label, _)| label.clone()).collect();
    let embedded: HashSet<_> = state.embedded.lock().unwrap().values()
        .filter(|(_, binding)| binding.events.contains(name)).map(|(label, _)| label.clone()).collect();
    for label in windows {
        let _ = app.emit_to(&label, "plugin-service-event", params);
    }
    if !embedded.is_empty() {
        #[derive(serde::Serialize, Clone, Copy)]
        struct CoreEvent<'a> { method: &'static str, params: &'a Value }
        let event = CoreEvent { method: "plugins.event", params };
        for label in embedded {
            let _ = app.emit_to(&label, "core-event", event);
        }
    }
}

pub fn forward_event(app: &tauri::AppHandle, message: &Value) {
    let bindings = app.state::<Windows>().plugins.lock().unwrap().clone();
    for (label, binding) in bindings {
        let method = message["method"].as_str().unwrap_or("");
        if method == "plugins.progress" && message["params"]["instance"] == binding.instance {
            let _ = app.emit_to(&label,"plugin-service-progress",message["params"].clone());
        }
        if method == "settings" {
            let _ = app.emit_to(
                &label,
                "plugin-event",
                json!({"method":"settings", "params":{}}),
            );
        }
        if method == "texts" {
            let _ = app.emit_to(
                &label,
                "plugin-event",
                json!({"method":"texts", "params":message["params"]}),
            );
        }
        let task=if method=="plugin.task" {&message["params"]["task"]} else {&message["params"]};
        if (method == "task" || method == "plugin.task")
            && task["plugin_id"] == binding.plugin_id
            && (task["panel_id"].is_null() || task["panel_id"] == ""
                || task["panel_id"] == binding.panel_id)
        {
            let _ = app.emit_to(
                &label,
                "plugin-event",
                json!({"method":"task","params":task}),
            );
        }
    }
}

pub fn locate(app: &tauri::AppHandle, entry: Value) -> Result<Value, String> {
    *app.state::<Windows>().location.lock().unwrap() = entry.clone();
    let label = if app.get_webview_window("workbench").is_some() {
        "workbench"
    } else {
        "main"
    };
    // The active view decides how to preserve a dirty draft before selecting it.
    let _ = app.emit_to(label, "workbench-located", entry.clone());
    if let Some(window) = app.get_webview_window(label) {
        show_window(&window)?;
        let _ = app.emit_to(label, "navigate", "workbench");
    }
    Ok(entry)
}

pub fn request_replacement(app: &tauri::AppHandle, arguments: Vec<String>) {
    if app.state::<crate::updates::Updates>().blocked() {return;}
    *app.state::<Windows>().replacement.lock().unwrap() = Some(arguments);
    if app.get_webview_window("main").is_some() {
        let _ = show_main(app);
        let _ = app.emit_to("main", "replace-requested", ());
    }
}
pub fn restore_view(app: &tauri::AppHandle, value: Value) {
    if value.is_object() {
        *app.state::<Windows>().workbench.lock().unwrap() = value;
    }
}

/// Return only actions successfully registered by this host.
pub fn shortcut_action(app: &tauri::AppHandle, id: u32) -> Option<String> {
    app.state::<Windows>()
        .shortcuts
        .lock()
        .unwrap()
        .get(&id)
        .cloned()
}
