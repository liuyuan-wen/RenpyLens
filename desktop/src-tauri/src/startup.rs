use std::path::{Path, PathBuf};

pub fn check_layout(root: &Path, frozen: bool, explicit_profile: bool) -> Result<(), String> {
    if !frozen { return Ok(()); }
    let runtime = if cfg!(target_os = "macos") {
        root.join("RenpyLens.app/Contents/Resources/runtime/RenpyLensRuntime")
    } else {
        root.join("runtime").join(if cfg!(windows) { "RenpyLensRuntime.exe" } else { "RenpyLensRuntime" })
    };
    if !runtime.is_file() { return Err("profile.extract_first".into()); }
    let temporary = std::env::temp_dir().canonicalize().unwrap_or_else(|_| std::env::temp_dir());
    let resolved = root.canonicalize().unwrap_or_else(|_| root.to_path_buf());
    if cfg!(windows) && !explicit_profile && resolved.starts_with(temporary) {
        return Err("profile.extract_first".into());
    }
    Ok(())
}

fn locale(root: &Path) -> String {
    let mut profiles = Vec::new();
    if let Some(profile) = std::env::var_os("RENPYLENS_CONFIG_DIR") { profiles.push(PathBuf::from(profile)); }
    profiles.push(root.join("data"));
    if let Some(local) = std::env::var_os("LOCALAPPDATA") { profiles.push(PathBuf::from(local).join("RenpyLens/data")); }
    for profile in profiles {
        if let Ok(bytes) = std::fs::read(profile.join("config.json")) {
            if let Ok(value) = serde_json::from_slice::<serde_json::Value>(&bytes) {
                if let Some(language) = value["ui_language"].as_str() {
                    if ["zh_CN", "zh_TW", "en_US", "ja_JP", "ko_KR", "ru_RU"].contains(&language) { return language.into(); }
                }
            }
        }
    }
    #[cfg(windows)]
    {
        let language = unsafe { windows_sys::Win32::Globalization::GetUserDefaultUILanguage() };
        return match language & 0x3ff {
            4 => if [0x404, 0xc04, 0x1404].contains(&language) { "zh_TW" } else { "zh_CN" },
            0x11 => "ja_JP", 0x12 => "ko_KR", 0x19 => "ru_RU", _ => "en_US",
        }.into();
    }
    #[cfg(not(windows))]
    "en_US".into()
}

fn message(language: &str, key: &str) -> String {
    let raw = match language {
        "zh_CN" => include_str!("../../../assets/locales/zh_CN.json"),
        "zh_TW" => include_str!("../../../assets/locales/zh_TW.json"),
        "ja_JP" => include_str!("../../../assets/locales/ja_JP.json"),
        "ko_KR" => include_str!("../../../assets/locales/ko_KR.json"),
        "ru_RU" => include_str!("../../../assets/locales/ru_RU.json"),
        _ => include_str!("../../../assets/locales/en_US.json"),
    };
    let value: serde_json::Value = serde_json::from_str(raw).unwrap_or_default();
    value[key].as_str().or_else(|| value["messages"][key].as_str()).unwrap_or(key).into()
}

pub fn failure(root: &Path, key: &str, detail: &str) {
    let text = message(&locale(root), key).replace("{path}", &root.display().to_string()).replace("{detail}", detail);
    #[cfg(windows)]
    {
        let body: Vec<u16> = text.encode_utf16().chain(Some(0)).collect();
        let title: Vec<u16> = "RenpyLens".encode_utf16().chain(Some(0)).collect();
        unsafe { windows_sys::Win32::UI::WindowsAndMessaging::MessageBoxW(std::ptr::null_mut(), body.as_ptr(), title.as_ptr(), 0x10); }
    }
    #[cfg(not(windows))]
    eprintln!("{text}");
}

#[cfg(test)]
mod tests {
    #[cfg(windows)]
    #[test]
    fn native_failure_worker() {
        if let Some(root) = std::env::var_os("RENPYLENS_TEST_NATIVE_ERROR_ROOT") {
            let key = std::env::var("RENPYLENS_TEST_NATIVE_ERROR_KEY").unwrap();
            super::failure(std::path::Path::new(&root), &key, "Python runtime unavailable (test fixture)");
        }
    }
    #[test]
    fn early_failure_messages_exist_in_every_language() {
        for language in ["zh_CN", "zh_TW", "en_US", "ja_JP", "ko_KR", "ru_RU"] {
            for key in ["profile.extract_first", "profile.startup_failed"] {
                assert_ne!(super::message(language, key), key);
            }
        }
    }
    #[test]
    fn source_layout_does_not_require_a_frozen_runtime() {
        assert!(super::check_layout(std::path::Path::new("missing"), false, false).is_ok());
        assert!(super::check_layout(std::path::Path::new("missing"), true, false).is_err());
    }
    #[cfg(windows)]
    #[test]
    fn extracted_temporary_layout_requires_a_persistent_profile_override() {
        let root = std::env::temp_dir().join(format!("rl-layout-{}", std::process::id()));
        std::fs::create_dir_all(root.join("runtime")).unwrap();
        let runtime = root.join("runtime/RenpyLensRuntime.exe");
        std::fs::write(&runtime, b"layout fixture").unwrap();
        assert_eq!(super::check_layout(&root, true, false), Err("profile.extract_first".into()));
        assert!(super::check_layout(&root, true, true).is_ok());
        std::fs::remove_file(runtime).unwrap();
        std::fs::remove_dir(root.join("runtime")).unwrap();
        std::fs::remove_dir(root).unwrap();
    }
}
