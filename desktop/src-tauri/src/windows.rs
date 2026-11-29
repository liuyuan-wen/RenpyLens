use crate::runtime::Host;
use serde_json::{json, Value};
use std::{collections::{HashMap, HashSet}, path::PathBuf, sync::Mutex, time::Duration};
use tauri::{
    http::{header, Response},
    Emitter, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder,
};
use tauri_plugin_global_shortcut::GlobalShortcutExt;

#[derive(Clone)]
struct PluginWindow {
    plugin_id: String,
    panel_id: String,
    root: PathBuf,
    capabilities: Vec<String>,
    guard_close: bool,
    instance: String,
    events: HashSet<String>,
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
    replacement: Mutex<Option<Vec<String>>>,
    location: Mutex<Value>,
    shortcuts: Mutex<HashMap<u32, String>>,
    shortcut_issues: Mutex<HashMap<String, Value>>,
    shortcut_config: tokio::sync::Mutex<Option<Value>>,
    shortcut_capture: Mutex<Option<String>>,
    pressed_shortcuts: Mutex<HashSet<u32>>,
    transition: tokio::sync::Mutex<()>,
    saves: Mutex<HashMap<String, (String, tokio::sync::oneshot::Sender<bool>)>>,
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
                root, capabilities:vec![], guard_close:false, instance:instance.into(),events:HashSet::new() };
            app.state::<Windows>().embedded.lock().unwrap().insert(instance.into(),(window.label().into(),binding));
            let base = if cfg!(windows) { "http://rl-plugin.localhost" } else { "rl-plugin://localhost" };
            return Ok(json!({"instance":instance,"url":format!("{base}/{instance}/{plugin_id}/{panel_id}/{entry}")}));
        }
        "plugin_page_close" => {
            let instance = value.as_str().ok_or("Page instance missing")?;
            let owned = app.state::<Windows>().embedded.lock().unwrap().get(instance)
                .is_some_and(|(owner,_)| owner == window.label());
            if owned {
                app.state::<Windows>().embedded.lock().unwrap().remove(instance);
                app.state::<Host>().call("plugins.page_close",json!({"instance":instance})).await?;
            }
        }
        "shortcut_status" => return Ok(json!(app.state::<Windows>().shortcut_issues.lock().unwrap().clone())),
        "shortcut_capture" => {
            if value == true {
                let state = app.state::<Windows>();
                let mut previous = state.shortcut_config.lock().await;
                if !window.is_focused().map_err(|e| e.to_string())? { return Ok(Value::Null); }
                app.global_shortcut().unregister_all().map_err(|e| e.to_string())?;
                state.shortcuts.lock().unwrap().clear();
                state.pressed_shortcuts.lock().unwrap().clear();
                *state.shortcut_capture.lock().unwrap() = Some(window.label().into());
                *previous = None;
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
            .data_directory(app.state::<crate::ConfigDirectory>().0.join("webview"))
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
            if let Err(error) = created {
                state.expected.lock().unwrap().take();
                return Err(error.to_string());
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
    if let Some(scope)=context { request["context"]=scope; }
    let grant = app.state::<Host>().call("plugins.page_open",request).await?;
    let binding = PluginWindow {
        guard_close: false,
        plugin_id: plugin_id.clone(),
        panel_id: panel_id.clone(),
        root,
        instance: grant["instance"].as_str().ok_or("Page instance missing")?.into(),
        events: HashSet::new(),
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
    let created = WebviewWindowBuilder::new(
        app,
        &label,
        WebviewUrl::CustomProtocol(url.parse().map_err(|_| "Invalid plugin URL")?),
    )
    .data_directory(app.state::<crate::ConfigDirectory>().0.join("webview"))
    .title(title)
    .inner_size(760.0, 580.0)
    .min_inner_size(480.0, 360.0)
    .build();
    let window = match created {
        Ok(window) => window,
        Err(error) => {
            app.state::<Windows>().plugins.lock().unwrap().remove(&label);
            let _ = app.state::<Host>().call("plugins.page_close",json!({"instance":binding.instance})).await;
            return Err(error.to_string());
        }
    };
    let handle = app.clone();
    let closing_label = label.clone();
    window.on_window_event(move |event| {
        if let tauri::WindowEvent::Destroyed = event {
            let binding = handle.state::<Windows>().plugins.lock().unwrap().remove(&closing_label);
            if let Some(binding) = binding {
                let app = handle.clone();
                tauri::async_runtime::spawn(async move {
                    let _ = app.state::<Host>().call("plugins.page_close",json!({"instance":binding.instance})).await;
                });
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
        "events.subscribe" => "events.subscribe",
        _ => return Err("Unknown plugin operation".into()),
    };
    if !binding.capabilities.iter().any(|value| value == capability) {
        app.state::<crate::logging::LogStore>().record(json!({"level":"DEBUG","module":"plugins","source":"host","event":"plugin.capability_denied","details":{"plugin_id":binding.plugin_id,"panel_id":binding.panel_id,"capability":capability,"method":method}}));
        return Err("Plugin did not declare this capability".into());
    }
    let result = app.state::<Host>().call("plugins.web_call",json!({"plugin_id":binding.plugin_id,"panel_id":binding.panel_id,"instance":binding.instance,"method":method,"params":params})).await?;
    if method == "events.subscribe" {
        let state = app.state::<Windows>();
        let mut windows = state.plugins.lock().unwrap();
        let current = windows.get_mut(window.label()).ok_or("Plugin page instance expired")?;
        if current.instance != binding.instance { return Err("Plugin page instance expired".into()); }
        current.events.insert(params["name"].as_str().ok_or("Event name missing")?.into());
    }
    Ok(result)
}

pub fn close_plugin_windows(app: &tauri::AppHandle, plugin_id: Option<&str>) {
    app.state::<Windows>().embedded.lock().unwrap()
        .retain(|_, (_, binding)| plugin_id.is_some_and(|id| id != binding.plugin_id));
    let labels: Vec<_> = app
        .state::<Windows>()
        .plugins
        .lock()
        .unwrap()
        .iter()
        .filter(|(_, binding)| plugin_id.is_none() || Some(binding.plugin_id.as_str()) == plugin_id)
        .map(|(label, _)| label.clone())
        .collect();
    for label in labels {
        if let Some(window) = app.get_webview_window(&label) {
            let _ = window.destroy();
        }
        app.state::<Windows>()
            .plugins
            .lock()
            .unwrap()
            .remove(&label);
    }
}

pub async fn sync_plugins(app: &tauri::AppHandle) {
    // Settings broadcasts can overlap. Serialize the read and registration so
    // an older snapshot cannot replace newer shortcuts or register them twice.
    let windows = app.state::<Windows>();
    let mut previous = windows.shortcut_config.lock().await;
    let Ok(state) = app.state::<Host>().call("state.get", json!({})).await else {
        return;
    };
    let config = json!([
        state["settings"]["shortcuts"],
        state["shortcut_actions"],
        state["capabilities"]["wayland"],
        windows.shortcut_capture.lock().unwrap().is_some()
    ]);
    if previous.as_ref() != Some(&config) {
        *previous = Some(config);
        let mut issues = HashMap::new();
        let actions = state["shortcut_actions"].as_array().cloned().unwrap_or_default();
        let cleared = app.global_shortcut().unregister_all();
        if let Err(error) = &cleared {
            app.state::<crate::logging::LogStore>().event(
                "WARNING",
                "desktop",
                "shortcut.failed",
                &error.to_string(),
            );
            for definition in actions.iter().filter(|item| item["scope"] == "native") {
                let Some(action) = definition["id"].as_str() else { continue; };
                if let Some(binding) = state["settings"]["shortcuts"][action].as_str().filter(|value| !value.is_empty()) {
                    issues.insert(action.to_owned(), json!({"binding":binding,"kind":"unavailable"}));
                }
            }
        } else {
            windows.shortcuts.lock().unwrap().clear();
            windows.pressed_shortcuts.lock().unwrap().clear();
            for definition in actions.iter().filter(|item| item["scope"] == "native") {
                if windows.shortcut_capture.lock().unwrap().is_some() { break; }
                let Some(action) = definition["id"].as_str() else { continue; };
                let shortcut = state["settings"]["shortcuts"][action]
                    .as_str()
                    .unwrap_or("")
                    .to_owned();
                let binding = shortcut.clone();
                #[cfg(target_os = "macos")]
                let shortcut = shortcut
                    .split('+')
                    .map(|part| match part {
                        "Ctrl" => "Super",
                        "Meta" => "Ctrl",
                        other => other,
                    })
                    .collect::<Vec<_>>()
                    .join("+");
                if shortcut.is_empty() || state["capabilities"]["wayland"] == true {
                    continue;
                }
                let shortcut = native_chord(&shortcut);
                let result = shortcut
                    .parse::<tauri_plugin_global_shortcut::Shortcut>()
                    .map_err(|e| e.to_string())
                    .and_then(|key| {
                        app.global_shortcut()
                            .register(key)
                            .map_err(|e| e.to_string())?;
                        app.state::<Windows>()
                            .shortcuts
                            .lock()
                            .unwrap()
                            .insert(key.id(), action.into());
                        Ok(())
                    });
                if let Err(error) = result {
                    app.state::<crate::logging::LogStore>().record(json!({
                        "level":"WARNING", "module":"desktop", "source":"host",
                        "event":"shortcut.failed", "message":error,
                        "details":{"action":action,"binding":binding}
                    }));
                    issues.insert(action.to_owned(), shortcut_issue(&binding, &error));
                }
            }
        }
        *windows.shortcut_issues.lock().unwrap() = issues.clone();
        for label in ["main", "workbench"] {
            let _ = app.emit_to(label, "core-event", json!({"method":"shortcut_status","params":issues}));
        }
    }
    drop(previous);
    let bindings=app.state::<Windows>().plugins.lock().unwrap().clone();
    for (label,binding) in bindings {
        if let Some(window) = app.get_webview_window(&label) {
            if let Ok(context)=app.state::<Host>().call("plugins.web_call",json!({"plugin_id":binding.plugin_id,
                "panel_id":binding.panel_id,"instance":binding.instance,"method":"context.get","params":{}})).await {
                let _=window.emit("plugin-context",context);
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
    use super::{native_chord, shortcut_issue};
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
}

pub async fn release_shortcut_capture(app: &tauri::AppHandle, label: &str) {
    let state = app.state::<Windows>();
    let mut previous = state.shortcut_config.lock().await;
    let released = {
        let mut owner = state.shortcut_capture.lock().unwrap();
        if owner.as_deref() == Some(label) { owner.take(); true } else { false }
    };
    if released { *previous = None; }
    drop(previous);
    if released { sync_plugins(app).await; }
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
            instance: format!("test-{folder}"), events: HashSet::new(),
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
        let renpy = tool("renpy-tools");
        let rpgmaker = tool("rpgmaker-tools");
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
        let binding = tool("renpy-tools");
        let label = format!("{}-deadbeef", plugin_label(&binding.plugin_id, &binding.panel_id));
        windows.plugins.lock().unwrap().insert(label.clone(), binding.clone());
        for entry in ["../rpgmaker-tools/ui/index.html", "%2e%2e/rpgmaker-tools/ui/index.html"] {
            assert_eq!(resource(&windows, &label, &url(&binding, entry)).status(), 403);
        }
    }

    #[test]
    fn embedded_resources_keep_owner_and_instance_checks() {
        let windows = Windows::default();
        let binding = tool("renpy-tools");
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

pub fn forward_event(app: &tauri::AppHandle, message: &Value) {
    let bindings = app.state::<Windows>().plugins.lock().unwrap().clone();
    for (label, binding) in bindings {
        let method = message["method"].as_str().unwrap_or("");
        if method == "plugins.progress" && message["params"]["instance"] == binding.instance {
            let _ = app.emit_to(&label,"plugin-service-progress",message["params"].clone());
        }
        if method == "plugins.event" && message["params"]["name"].as_str().is_some_and(|name| binding.events.contains(name)) {
            let _ = app.emit_to(&label,"plugin-service-event",message["params"].clone());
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
