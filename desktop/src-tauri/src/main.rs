#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
mod logging;
mod media;
mod runtime;
mod tray;
mod windows;
mod updates;
mod startup;

use serde_json::{json, Value};
use tauri::{Emitter, Manager, WebviewWindow};
use tauri_plugin_global_shortcut::ShortcutState;

struct ConfigDirectory(std::path::PathBuf);

fn trusted(window: &WebviewWindow) -> Result<(), String> {
    match window.label() {
        "main" | "workbench" => Ok(()),
        _ => Err("Desktop capability required".into()),
    }
}

#[tauri::command]
async fn core_call(
    window: WebviewWindow,
    app: tauri::AppHandle,
    method: String,
    params: Value,
    request_id: Option<String>,
) -> Result<Value, String> {
    trusted(&window)?;
    updates::authorize(window.label(), &method)?;
    app.state::<updates::Updates>().guard(&method)?;
    if method == "updates.apply" {
        return updates::apply(&app, params["job_id"].as_str().ok_or("Update job missing")?).await;
    }
    if method.starts_with("logs.") {
        let store = app.state::<logging::LogStore>();
        let result = store.call(&app, &method, params).await;
        if result.is_err() {
            store.record(json!({"level":"ERROR","module":"storage","source":"host","event":"logs.operation_failed","details":{"operation":method}}));
        } else if (method == "logs.export" || method == "logs.export_diagnostics")
            && result.as_ref().is_ok_and(|value| value["exported"] == true)
        {
            store.event("INFO", "system", "logs.exported", "");
        } else if method == "logs.cleanup" {
            store.event("INFO", "system", "logs.cleaned", "");
        }
        return result;
    }
    if method == "shutdown" {
        return app.state::<runtime::Host>().call(&method, params).await;
    }
    let host = app.state::<runtime::Host>();
    let result = match request_id {
        Some(id) => host.call_cancellable(&method, params.clone(), id).await?,
        None => host.call(&method, params.clone()).await?,
    };
    if method == "plugins.configure" || method == "plugins.reload" || method == "plugins.uninstall" {
        windows::close_plugin_windows(&app, params["plugin_id"].as_str());
    }
    Ok(if method == "updates.status" {app.state::<updates::Updates>().merge_status(result)} else {result})
}

#[tauri::command]
fn core_cancel(window: WebviewWindow, app: tauri::AppHandle, request_id: String) -> Result<(), String> {
    trusted(&window)?;
    app.state::<runtime::Host>().cancel(&request_id);
    Ok(())
}

#[tauri::command]
async fn window_action(
    window: WebviewWindow,
    app: tauri::AppHandle,
    action: String,
    value: Option<Value>,
) -> Result<Value, String> {
    trusted(&window)?;
    let result = windows::action(&window, &app, &action, value.unwrap_or(Value::Null)).await;
    if result.is_err() {
        app.state::<logging::LogStore>()
            .event("ERROR", "desktop", "window.failed", &action);
    } else if ["detach_workbench", "dock_workbench", "replace"].contains(&action.as_str()) {
        app.state::<logging::LogStore>()
            .event("INFO", "desktop", "window.changed", &action);
    }
    result
}

#[tauri::command]
fn open_external(window: WebviewWindow, app: tauri::AppHandle, url: String) -> Result<(), String> {
    trusted(&window)?;
    if !url.starts_with("https://") {
        return Err("Only HTTPS links are allowed".into());
    }
    let result = tauri_plugin_opener::OpenerExt::opener(&app)
        .open_url(&url, None::<&str>)
        .map_err(|e| e.to_string());
    if result.is_err() {
        app.state::<logging::LogStore>().event(
            "ERROR",
            "network",
            "external.failed",
            "Unable to open external link",
        );
    } else if url.contains("/issues/new") {
        app.state::<logging::LogStore>().event(
            "INFO",
            "network",
            "feedback.opened",
            "GitHub feedback page opened",
        );
    }
    result
}

#[tauri::command]
async fn plugin_window(
    window: WebviewWindow,
    app: tauri::AppHandle,
    plugin_id: String,
    window_id: String,
    context: Option<Value>,
) -> Result<(), String> {
    trusted(&window)?;
    windows::open_plugin(&app, plugin_id, window_id, context).await
}

#[tauri::command]
async fn plugin_call(
    window: WebviewWindow,
    app: tauri::AppHandle,
    method: String,
    params: Value,
) -> Result<Value, String> {
    windows::plugin_call(&window, &app, method, params).await
}

fn main() {
    use std::hash::{Hash, Hasher};
    let started = std::time::Instant::now();
    let root = if cfg!(debug_assertions) {
        std::env::var_os("RENPYLENS_SOURCE_ROOT").map(std::path::PathBuf::from)
            .unwrap_or_else(|| std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../.."))
    } else {
        let executable = match std::env::current_exe() {
            Ok(value) => value,
            Err(error) => { startup::failure(std::path::Path::new("."), "profile.startup_failed", &error.to_string()); return; }
        };
        let Some(directory) = executable.parent() else { return; };
        if cfg!(target_os = "macos") { directory.join("../../..") } else { directory.to_path_buf() }
    };
    let update_state = match updates::bootstrap(&root) {
        Ok(Some(state)) => state,
        Ok(None) => return,
        Err(error) => {startup::failure(&root, "profile.startup_failed", &error);return;}
    };
    if let Err(key) = startup::check_layout(&root, !cfg!(debug_assertions), std::env::var_os("RENPYLENS_CONFIG_DIR").is_some_and(|value| !value.is_empty())) {
        startup::failure(&root, &key, ""); return;
    }
    std::env::set_var("RENPYLENS_APP_DIR", &root);
    let preparing = std::time::Instant::now();
    let profile = match runtime::prepare_profile(&update_state) {
        Ok(Some(profile)) => profile,
        Ok(None) => return,
        Err(error) => {
            startup::failure(&root, "profile.startup_failed", &error);
            return;
        }
    };
    let profile_ms = preparing.elapsed().as_millis();
    std::env::set_var("RENPYLENS_CONFIG_DIR", &profile);
    let profile = match profile.canonicalize() {
        Ok(value) => value,
        Err(error) => { startup::failure(&root, "profile.startup_failed", &error.to_string()); return; }
    };
    let config_directory = ConfigDirectory(profile.clone());
    let log_store = logging::LogStore::new(&profile);
    log_store.install_panic_hook();
    let mut hash = std::collections::hash_map::DefaultHasher::new();
    let identity = profile.to_string_lossy();
    if cfg!(windows) {
        identity.to_lowercase().hash(&mut hash)
    } else {
        identity.hash(&mut hash)
    }
    let mut context = tauri::generate_context!();
    // Use the full-resolution artwork for every desktop window. The native
    // default can be a 32px system icon that the taskbar enlarges at higher DPI.
    context.set_default_window_icon(Some(tauri::include_image!("../../assets/app-icon.png")));
    context.config_mut().identifier =
        format!("{}.p{:x}", context.config().identifier, hash.finish());
    let webview_directory = profile.join("webview");
    context.config_mut().app.app_directories_override = Some(tauri::utils::config::AppDirectoriesOverride::Directories(
        tauri::utils::config::AppDirectoryOverrides { local_data: Some(webview_directory.clone()), ..Default::default() }
    ));
    #[cfg(windows)]
    std::env::set_var("WEBVIEW2_USER_DATA_FOLDER", &webview_directory);
    let app = tauri::Builder::default()
        .manage(config_directory)
        .manage(log_store)
        .manage(runtime::Host::default())
        .manage(update_state)
        .manage(windows::Windows::default())
        .manage(tray::Tray::default())
        .plugin(tauri_plugin_single_instance::init(|app, argv, _cwd| {
            if app.state::<updates::Updates>().blocked() {return;}
            app.state::<logging::LogStore>().event(
                "INFO",
                "system",
                "instance.requested",
                "Instance handoff requested",
            );
            windows::request_replacement(app, argv);
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, shortcut, event| {
                    if windows::shortcut_pressed(app, shortcut.id(), event.state == ShortcutState::Pressed) {
                        let Some(action) = windows::shortcut_action(app, shortcut.id()) else {
                            return;
                        };
                        let handle = app.clone();
                        tauri::async_runtime::spawn(async move {
                            if let Err(error) = handle
                                .state::<runtime::Host>()
                                .call("shortcuts.invoke", json!({"action":action}))
                                .await {
                                let _ = handle.emit("core-event", json!({"method":"error","params":{"code":"SHORTCUT_FAILED","message":error}}));
                            }
                        });
                    }
                })
                .build(),
        )
        .register_uri_scheme_protocol("rl-plugin", |context, request| {
            windows::resource(
                &context.app_handle().state::<windows::Windows>(),
                context.webview_label(),
                request.uri().path(),
            )
        })
        .register_uri_scheme_protocol("rl-media", |context, request| {
            media::resource(context.app_handle(), context.webview_label(), request.uri().path())
        })
        .invoke_handler(tauri::generate_handler![
            core_call,
            core_cancel,
            window_action,
            open_external,
            plugin_window,
            plugin_call
        ])
        .on_window_event(|window, event| {
            if matches!(event, tauri::WindowEvent::Focused(false) | tauri::WindowEvent::Destroyed) {
                let handle = window.app_handle().clone();
                let label = window.label().to_owned();
                tauri::async_runtime::spawn(async move {
                    windows::release_shortcut_capture(&handle, &label).await;
                });
            }
        })
        .setup(move |app| {
            let config = app.config().app.windows.iter().find(|window| window.label == "main")
                .ok_or("Main window configuration missing")?.clone();
            tauri::WebviewWindowBuilder::from_config(app.handle(), &config)?
                .data_directory(windows::webview_directory(app.handle())).build()?;
            app.state::<logging::LogStore>().start(app.handle().clone());
            let launch_ms = |key| std::env::var(key).ok().and_then(|s| s.parse::<u64>().ok());
            app.state::<logging::LogStore>().record(json!({
                "level":"INFO", "module":"system", "source":"host", "event":"host.startup_timing",
                "details":{"profile_ms":profile_ms, "host_setup_ms":started.elapsed().as_millis(),
                    "interpreter_check_ms":launch_ms("RENPYLENS_LAUNCH_ABI_MS"),
                    "launcher_setup_ms":launch_ms("RENPYLENS_LAUNCH_SETUP_MS"),
                    "dependency_probe_ms":launch_ms("RENPYLENS_LAUNCH_PROBE_MS")}
            }));
            tray::initialize(app.handle());
            app.state::<logging::LogStore>().event(
                "INFO",
                "system",
                "host.started",
                &format!(
                    "RenpyLens {} / {} {}",
                    app.package_info().version,
                    std::env::consts::OS,
                    std::env::consts::ARCH
                ),
            );
            let handle = app.handle().clone();
            updates::start_health(&handle);
            tauri::async_runtime::spawn(async move {
                if let Err(error) = runtime::start(&handle).await {
                    handle.state::<logging::LogStore>().event(
                        "ERROR",
                        "system",
                        "core.start_failed",
                        &error,
                    );
                    handle.state::<runtime::Host>().fail(error.clone());
                    handle.state::<runtime::Host>().terminate();
                    tray::core_event(&handle, "disconnected", &Value::Null);
                    let _ = handle.emit(
                        "core-event",
                        json!({"method":"disconnected","params":{"message":error}}),
                    );
                }
            });
            Ok(())
        })
        .build(context);
    let app = match app {
        Ok(value) => value,
        Err(error) => { startup::failure(&root, "profile.startup_failed", &error.to_string()); return; }
    };
    app.run(|app, event| {
        if let tauri::RunEvent::ExitRequested {
            code: None, api, ..
        } = &event
        {
            api.prevent_exit();
            let _ = tray::request_quit(app);
        }
        if let tauri::RunEvent::Exit = event {
            app.state::<logging::LogStore>().event(
                "INFO",
                "system",
                "host.stopped",
                "Desktop host stopped",
            );
            app.state::<runtime::Host>().terminate();
            app.state::<logging::LogStore>().close();
        }
    });
}
