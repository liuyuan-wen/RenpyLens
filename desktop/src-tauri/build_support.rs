//! Windows image mappings may outlive the desktop that loaded them. Keep the
//! mapped file intact under a retired name instead of overwriting its contents.
use std::{
    fs::{self, OpenOptions},
    io,
    path::Path,
    time::{SystemTime, UNIX_EPOCH},
};

const OUTPUTS: [&str; 2] = ["renpylens-desktop.exe", "WebView2Loader.dll"];
const RETIRED_MARKER: &str = ".renpylens-stale-";

pub fn prepare_outputs(directory: &Path) -> io::Result<()> {
    for entry in fs::read_dir(directory)? {
        let entry = entry?;
        let name = entry.file_name();
        let name = name.to_string_lossy();
        if OUTPUTS
            .iter()
            .any(|output| name.starts_with(&format!("{output}{RETIRED_MARKER}")))
        {
            // Still-loaded images cannot be deleted. Try again next build.
            let _ = fs::remove_file(entry.path());
        }
    }
    for name in OUTPUTS {
        let path = directory.join(name);
        match OpenOptions::new().read(true).write(true).open(&path) {
            Ok(_) => {}
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error)
                if error.kind() == io::ErrorKind::PermissionDenied
                    || matches!(error.raw_os_error(), Some(32 | 33)) =>
            {
                let stamp = SystemTime::now()
                    .duration_since(UNIX_EPOCH)
                    .expect("system clock before Unix epoch")
                    .as_nanos();
                let retired = directory.join(format!(
                    "{name}{RETIRED_MARKER}{}-{stamp}",
                    std::process::id()
                ));
                fs::rename(&path, retired).map_err(|error| {
                    io::Error::new(
                        error.kind(),
                        format!("Cannot retire {}: {error}", path.display()),
                    )
                })?;
                println!("cargo:warning=Retired locked build output: {name}");
            }
            Err(error) => return Err(error),
        }
    }
    Ok(())
}
