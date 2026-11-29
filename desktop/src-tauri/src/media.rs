//! Read-only image resources. The scope is the host-owned artwork cache only.
use std::path::{Path, PathBuf};
use tauri::Manager;

fn resolve(root: &Path, encoded: &str) -> Option<PathBuf> {
    let decoded = percent_encoding::percent_decode_str(encoded).decode_utf8().ok()?;
    let decoded: &str = decoded.as_ref();
    #[cfg(windows)]
    let decoded = decoded.strip_prefix('/').unwrap_or(&decoded);
    let path = Path::new(decoded).canonicalize().ok()?;
    let root = root.canonicalize().ok()?;
    (path.starts_with(root) && path.is_file()).then_some(path)
}

pub fn resource(app: &tauri::AppHandle, label: &str, encoded: &str) -> tauri::http::Response<Vec<u8>> {
    let response = tauri::http::Response::builder()
        .header("Access-Control-Allow-Origin", "*")
        .header("X-Content-Type-Options", "nosniff");
    if matches!(label, "main" | "workbench") {
        let root = app.state::<crate::ConfigDirectory>().0.join("game_media");
        if let Some(path) = resolve(&root, encoded) {
            let mime = match path.extension().and_then(|v| v.to_str()) {
                Some("jpg" | "jpeg") => Some("image/jpeg"),
                Some("png") => Some("image/png"),
                Some("webp") => Some("image/webp"),
                Some("gif") => Some("image/gif"),
                Some("bmp") => Some("image/bmp"),
                _ => None,
            };
            if let Some(mime) = mime {
                if let Ok(bytes) = std::fs::read(path) {
                    return response.header("Content-Type", mime)
                        .header("Cache-Control", "private, max-age=604800").body(bytes).unwrap();
                }
            }
        }
    }
    response.status(404).header("Cache-Control", "no-store").body(Vec::new()).unwrap()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn cache_scope_rejects_siblings_and_traversal() {
        let root = std::env::temp_dir().join(format!("rl-media-{}", rand::random::<u64>()));
        let cache = root.join("game_media");
        std::fs::create_dir_all(&cache).unwrap();
        let image = cache.join("image.png");
        let secret = root.join("config.json");
        std::fs::write(&image, []).unwrap();
        std::fs::write(&secret, []).unwrap();
        assert!(resolve(&cache, &image.to_string_lossy()).is_some());
        assert!(resolve(&cache, &secret.to_string_lossy()).is_none());
        assert!(resolve(&cache, &cache.join("../config.json").to_string_lossy()).is_none());
        std::fs::remove_dir_all(root).unwrap();
    }
}
