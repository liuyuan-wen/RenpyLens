use serde_json::{json, Value};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Mutex,
};
use tauri::{
    menu::{Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIcon, TrayIconBuilder, TrayIconEvent},
    Emitter, Manager,
};

#[derive(Clone)]
struct Items {
    _icon: TrayIcon<tauri::Wry>,
    show: MenuItem<tauri::Wry>,
    overlay: MenuItem<tauri::Wry>,
    overlay_reset: MenuItem<tauri::Wry>,
    quit: MenuItem<tauri::Wry>,
}

#[derive(Default)]
pub struct Tray {
    items: Mutex<Option<Items>>,
    error: Mutex<Option<String>>,
    state: Mutex<MenuState>,
    pub quit_requested: AtomicBool,
}

#[derive(Default)]
struct MenuState {
    messages: Value,
    ready: bool,
    overlay_supported: bool,
    visible: bool,
}

struct MenuSnapshot {
    show: String,
    overlay: String,
    overlay_reset: String,
    quit: String,
    overlay_enabled: bool,
}

impl MenuState {
    fn update(&mut self, method: &str, params: &Value) -> bool {
        match method {
            "ready" => {
                self.ready = true;
                self.messages = params["messages"].clone();
                self.overlay_supported = params["capabilities"]["overlay"] == true;
                self.visible = params["overlay_visible"] == true;
            }
            "overlay" => self.visible = params["visible"] == true,
            "disconnected" => self.ready = false,
            "locale" => self.messages = params["messages"].clone(),
            _ => return false,
        }
        true
    }

    fn snapshot(&self) -> MenuSnapshot {
        MenuSnapshot {
            show: text(&self.messages, "desktop.tray.show"),
            overlay: text(
                &self.messages,
                if self.visible {
                    "desktop.tray.overlay_hide"
                } else {
                    "desktop.tray.overlay_show"
                },
            ),
            overlay_reset: text(&self.messages, "main.reset_overlay_position"),
            quit: text(&self.messages, "desktop.tray.quit"),
            overlay_enabled: self.ready && self.overlay_supported,
        }
    }
}

fn text(messages: &Value, key: &str) -> String {
    messages[key]
        .as_str()
        .or_else(|| messages["messages"][key].as_str())
        .unwrap_or(key)
        .to_owned()
}

fn initial_messages(app: &tauri::AppHandle) -> Value {
    let config = std::fs::read(app.state::<crate::ConfigDirectory>().0.join("config.json"))
        .ok()
        .and_then(|bytes| serde_json::from_slice::<Value>(&bytes).ok());
    let catalog = match config.as_ref().and_then(|c| c["ui_language"].as_str()) {
        Some("zh_CN") => include_str!("../../../assets/locales/zh_CN.json"),
        Some("zh_TW") => include_str!("../../../assets/locales/zh_TW.json"),
        Some("ja_JP") => include_str!("../../../assets/locales/ja_JP.json"),
        Some("ko_KR") => include_str!("../../../assets/locales/ko_KR.json"),
        Some("ru_RU") => include_str!("../../../assets/locales/ru_RU.json"),
        _ => include_str!("../../../assets/locales/en_US.json"),
    };
    serde_json::from_str(catalog).expect("Bundled locale catalog")
}

pub fn initialize(app: &tauri::AppHandle) {
    let state = MenuState {
        messages: initial_messages(app),
        ..MenuState::default()
    };
    let snapshot = state.snapshot();
    *app.state::<Tray>().state.lock().unwrap() = state;
    if let Err(error) = create(app, &snapshot) {
        *app.state::<Tray>().error.lock().unwrap() = Some(error.to_string());
        app.state::<crate::logging::LogStore>().event(
            "ERROR",
            "desktop",
            "tray.failed",
            &error.to_string(),
        );
        let _ = crate::windows::show_main(app);
    }
}

fn tray_image() -> tauri::image::Image<'static> {
    #[cfg(windows)]
    let size = {
        #[link(name = "user32")]
        extern "system" {
            fn GetDpiForSystem() -> u32;
            fn GetSystemMetricsForDpi(index: i32, dpi: u32) -> i32;
        }
        // The notification area uses the system small-icon metric, rather than
        // the 256px window artwork. Account for 100/125/150/175/200% scaling.
        unsafe {
            GetSystemMetricsForDpi(49 /* SM_CXSMICON */, GetDpiForSystem())
        }
    };
    #[cfg(target_os = "macos")]
    let size = 36; // 18pt menu-bar icon with a 2x backing image.
    #[cfg(not(any(windows, target_os = "macos")))]
    let size = 32;

    let image = match size {
        ..=16 => tauri::include_image!("../../assets/tray/16.png"),
        17..=20 => tauri::include_image!("../../assets/tray/20.png"),
        21..=24 => tauri::include_image!("../../assets/tray/24.png"),
        25..=28 => tauri::include_image!("../../assets/tray/28.png"),
        29..=32 => tauri::include_image!("../../assets/tray/32.png"),
        33..=36 => tauri::include_image!("../../assets/tray/36.png"),
        37..=40 => tauri::include_image!("../../assets/tray/40.png"),
        41..=48 => tauri::include_image!("../../assets/tray/48.png"),
        _ => tauri::include_image!("../../assets/tray/64.png"),
    };
    #[cfg(windows)]
    {
        // CreateIcon/DrawIconEx expect premultiplied BGRA. The tray library
        // swaps R/B but doesn't premultiply; straight RGBA makes pale fringes.
        let mut rgba = image.rgba().to_vec();
        for pixel in rgba.chunks_exact_mut(4) {
            for channel in 0..3 {
                pixel[channel] = ((pixel[channel] as u16 * pixel[3] as u16 + 127) / 255) as u8;
            }
        }
        return tauri::image::Image::new_owned(rgba, image.width(), image.height());
    }
    #[cfg(not(windows))]
    image
}

fn create(app: &tauri::AppHandle, snapshot: &MenuSnapshot) -> tauri::Result<()> {
    let show = MenuItem::with_id(
        app,
        "tray-show",
        &snapshot.show,
        true,
        None::<&str>,
    )?;
    let overlay = MenuItem::with_id(
        app,
        "tray-overlay",
        &snapshot.overlay,
        false,
        None::<&str>,
    )?;
    let overlay_reset = MenuItem::with_id(
        app,
        "tray-overlay-reset",
        &snapshot.overlay_reset,
        false,
        None::<&str>,
    )?;
    let quit = MenuItem::with_id(
        app,
        "tray-quit",
        &snapshot.quit,
        true,
        None::<&str>,
    )?;
    let after_show = PredefinedMenuItem::separator(app)?;
    let before_quit = PredefinedMenuItem::separator(app)?;
    let menu = Menu::with_items(
        app,
        &[
            &show,
            &after_show,
            &overlay,
            &overlay_reset,
            &before_quit,
            &quit,
        ],
    )?;
    let icon = TrayIconBuilder::with_id("renpylens")
        .icon(tray_image())
        .tooltip("RenpyLens")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| {
            let result = match event.id.as_ref() {
                "tray-show" => crate::windows::show_main(app),
                "tray-quit" => request_quit(app),
                "tray-overlay" | "tray-overlay-reset" => {
                    let method = if event.id.as_ref() == "tray-overlay" {
                        "overlay.toggle"
                    } else {
                        "overlay.reset"
                    };
                    let handle = app.clone();
                    tauri::async_runtime::spawn(async move {
                        if let Err(error) = handle
                            .state::<crate::runtime::Host>()
                            .call(method, json!({}))
                            .await
                        {
                            report(&handle, &error);
                        }
                    });
                    Ok(())
                }
                _ => Ok(()),
            };
            if let Err(error) = result {
                report(app, &error);
            }
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                if let Err(error) = crate::windows::show_main(tray.app_handle()) {
                    report(tray.app_handle(), &error);
                }
            }
        })
        .build(app)?;
    *app.state::<Tray>().items.lock().unwrap() = Some(Items {
        _icon: icon,
        show,
        overlay,
        overlay_reset,
        quit,
    });
    Ok(())
}

fn report(app: &tauri::AppHandle, error: &str) {
    app.state::<crate::logging::LogStore>().event(
        "ERROR",
        "desktop",
        "tray.operation_failed",
        error,
    );
    let _ = crate::windows::show_main(app);
    let _ = app.emit_to(
        "main",
        "core-event",
        json!({"method":"error","params":{"message":error}}),
    );
}

pub fn status(app: &tauri::AppHandle) -> Value {
    let tray = app.state::<Tray>();
    let available = tray.items.lock().unwrap().is_some();
    let error = tray.error.lock().unwrap().clone();
    json!({"available": available, "error": error})
}

pub fn request_quit(app: &tauri::AppHandle) -> Result<(), String> {
    if app
        .state::<Tray>()
        .quit_requested
        .swap(true, Ordering::SeqCst)
    {
        return Ok(());
    }
    crate::windows::show_main(app)?;
    app.state::<crate::logging::LogStore>().event(
        "INFO",
        "desktop",
        "host.quit_requested",
        "Explicit exit requested",
    );
    app.emit_to("main", "quit-requested", ())
        .map_err(|e| e.to_string())
}

// Called by the socket reader in event order, without polling or extra core requests.
pub fn core_event(app: &tauri::AppHandle, method: &str, params: &Value) {
    let tray = app.state::<Tray>();
    let snapshot = {
        let mut state = tray.state.lock().unwrap();
        if !state.update(method, params) {
            return;
        }
        state.snapshot()
    };
    // Menu setters marshal to the UI thread. Never hold a mutex during them.
    let items = tray.items.lock().unwrap().clone();
    if let Some(items) = items {
        if matches!(method, "ready" | "locale") {
            for (item, label) in [
                (&items.show, &snapshot.show),
                (&items.overlay, &snapshot.overlay),
                (&items.overlay_reset, &snapshot.overlay_reset),
                (&items.quit, &snapshot.quit),
            ]
            {
                let _ = item.set_text(label);
            }
        } else if method == "overlay" {
            let _ = items.overlay.set_text(&snapshot.overlay);
        }
        if matches!(method, "ready" | "disconnected") {
            let _ = items.overlay.set_enabled(snapshot.overlay_enabled);
            let _ = items.overlay_reset.set_enabled(snapshot.overlay_enabled);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ready(state: &mut MenuState, overlay: bool) {
        state.update("ready", &json!({
            "messages": serde_json::from_str::<Value>(include_str!("../../../assets/locales/en_US.json")).unwrap(),
            "capabilities": {"overlay": overlay}, "overlay_visible": false,
        }));
    }

    #[test]
    fn core_dependent_actions_follow_availability_and_capability() {
        let mut state = MenuState::default();
        assert!(!state.snapshot().overlay_enabled);
        ready(&mut state, false);
        assert!(!state.snapshot().overlay_enabled);
        ready(&mut state, true);
        assert!(state.snapshot().overlay_enabled);
        state.update("disconnected", &Value::Null);
        assert!(!state.snapshot().overlay_enabled);
        // A late locale response must never re-enable disconnected actions.
        state.update("locale", &json!({"messages": {}}));
        assert!(!state.snapshot().overlay_enabled);
    }

    #[test]
    fn overlay_label_tracks_confirmed_visibility_and_locale() {
        let mut state = MenuState::default();
        ready(&mut state, true);
        assert_eq!(state.snapshot().overlay, "Show translation overlay");
        state.update("overlay", &json!({"visible": true}));
        assert_eq!(state.snapshot().overlay, "Hide translation overlay");
        state.update("locale", &json!({"messages": serde_json::from_str::<Value>(include_str!("../../../assets/locales/zh_CN.json")).unwrap()}));
        let chinese = state.snapshot();
        assert_eq!(chinese.show, "显示主窗口");
        assert_eq!(
            chinese.overlay,
            text(&state.messages, "desktop.tray.overlay_hide")
        );
        assert!(chinese.overlay_enabled);
    }
}
