//! Profile overlap checks enforced by the transaction before any replacement.
use crate::{ensure, platform, FileRecord, Result};
use std::path::{Path, PathBuf};

fn key(path: &Path) -> Result<PathBuf> {
    let mut existing = path;
    let mut tail = Vec::new();
    while !existing.exists() {
        tail.push(existing.file_name().ok_or("profile_conflict")?.to_os_string());
        existing = existing.parent().ok_or("profile_conflict")?;
    }
    let mut resolved = std::fs::canonicalize(existing).map_err(|e| e.to_string())?;
    for part in tail.iter().rev() { resolved.push(part); }
    let mut normalized = PathBuf::new();
    for component in resolved.components() {
        match component {
            std::path::Component::ParentDir => { normalized.pop(); },
            std::path::Component::CurDir => {},
            other => normalized.push(other.as_os_str()),
        }
    }
    let value = normalized.to_string_lossy();
    let value = if let Some(unc) = value.strip_prefix("\\\\?\\UNC\\") { format!("\\\\{unc}") }
                else { value.strip_prefix("\\\\?\\").unwrap_or(&value).to_owned() };
    Ok(PathBuf::from(platform::case_key(&value)?))
}

pub fn validate(install: &Path, profile: &Path, updates: &Path, files: &[FileRecord]) -> Result<()> {
    let profile = key(profile)?;
    let mut protected = vec![key(&install.join(".update-stage"))?, key(&install.join(".update-backup"))?, key(updates)?];
    for file in files { protected.push(key(&install.join(&file.path))?); }
    ensure(!protected.iter().any(|path| profile.starts_with(path) || path.starts_with(&profile)), "profile_conflict")
}

pub fn validate_current(install: &Path, files: &[FileRecord]) -> Result<()> {
    let profile = std::env::var_os("RENPYLENS_CONFIG_DIR").map(PathBuf::from)
        .unwrap_or_else(|| install.join("data"));
    let local = std::env::var_os("LOCALAPPDATA").map(PathBuf::from)
        .or_else(|| std::env::var_os("USERPROFILE").map(|p| PathBuf::from(p).join("AppData/Local")))
        .ok_or("Local cache unavailable")?;
    validate(install, &profile, &local.join("RenpyLens/updates"), files)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[cfg(windows)]
    #[test]
    fn junction_and_extended_path_aliases_cannot_bypass_overlap_checks() {
        use std::os::windows::process::CommandExt;
        let root = std::env::temp_dir().join(format!("rl-profile-{}", platform::nonce().unwrap()));
        let managed = root.join("runtime");
        std::fs::create_dir_all(&managed).unwrap();
        let alias = root.join("alias");
        let result = std::process::Command::new("cmd.exe").args(["/c", "mklink", "/J"])
            .arg(&alias).arg(&managed).creation_flags(0x08000000).output().unwrap();
        assert!(result.status.success(), "{}", String::from_utf8_lossy(&result.stderr));
        let files = vec![FileRecord { path: "runtime/host.dll".into(), size: 1, sha256: "a".repeat(64) }];
        assert!(validate(&root, &alias, &root.join("cache"), &files).is_err());
        let extended = PathBuf::from(format!("\\\\?\\{}", managed.display()));
        assert!(validate(&root, &extended, &root.join("cache"), &files).is_err());
        std::fs::remove_dir(alias).unwrap();
        std::fs::remove_dir(managed).unwrap();
        std::fs::remove_dir(root).unwrap();
    }
    #[test]
    fn portable_data_is_allowed_but_transaction_and_managed_paths_are_rejected() {
        let root = std::env::temp_dir().join(format!("rl-profile-{}", platform::nonce().unwrap()));
        std::fs::create_dir(&root).unwrap();
        let cache = root.join("cache");
        let files = vec![FileRecord { path: "runtime/host.dll".into(), size: 1, sha256: "a".repeat(64) }];
        assert!(validate(&root, &root.join("data"), &cache, &files).is_ok());
        assert!(validate(&root, &root.join("data-copy"), &cache, &files).is_ok());
        for path in [root.clone(), root.join(".UPDATE-STAGE/x"), root.join(".update-backup"), root.join("runtime"), root.join("missing/../runtime"), cache] {
            assert!(validate(&root, &path, &root.join("cache"), &files).is_err(), "{}", path.display());
        }
        std::fs::remove_dir(&root).unwrap();
    }
}
