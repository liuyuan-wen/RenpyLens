#[cfg(windows)]
mod build_support;

fn main() {
    // OUT_DIR always ends in <profile>/build/<package-hash>/out, including
    // custom target directories, target triples and release profiles.
    #[cfg(windows)]
    {
        let out = std::path::PathBuf::from(std::env::var_os("OUT_DIR").expect("Cargo OUT_DIR"));
        let directory = out.ancestors().nth(3).expect("Cargo profile directory");
        if let Err(error) = build_support::prepare_outputs(directory) {
            eprintln!("Unable to prepare desktop build outputs: {error}");
            std::process::exit(1);
        }
    }
    let result = tauri_build::try_build(tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&[
            "core_call",
            "window_action",
            "open_external",
            "plugin_window",
            "plugin_call",
        ]),
    ));
    if let Err(error) = result {
        let output_in_use = cfg!(windows)
            && error
                .chain()
                .filter_map(|cause| cause.downcast_ref::<std::io::Error>())
                .any(|cause| matches!(cause.raw_os_error(), Some(32 | 33)));
        if output_in_use {
            eprintln!(
                "Windows denied replacement of a desktop build file.\n\
                 Close any background renpylens-desktop.exe and retry. If none remains,\n\
                 restart Windows to release the file."
            );
        }
        eprintln!("desktop build configuration: {error:#}");
        std::process::exit(1);
    }
}
