//! Trusted desktop update integration. This module is not an SDK service.
use serde_json::{json, Value};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Mutex,
};
use tauri::{Emitter, Manager};

pub struct Updates {
    active: AtomicBool,
    applying: AtomicBool,
    core_ready: AtomicBool,
    webview_ready: AtomicBool,
    target_version: Mutex<Option<String>>,
    last_result: Mutex<Option<Value>>,
    #[cfg(windows)]
    health: Mutex<Option<native::Health>>,
}

impl Default for Updates {
    fn default() -> Self {
        Self {
            active: AtomicBool::new(false),
            applying: AtomicBool::new(false),
            core_ready: AtomicBool::new(false),
            webview_ready: AtomicBool::new(false),
            target_version: Mutex::new(None),
            last_result: Mutex::new(None),
            #[cfg(windows)]
            health: Mutex::new(None),
        }
    }
}

pub fn authorize(label: &str, method: &str) -> Result<(), String> {
    if method.starts_with("__desktop.") {
        return Err("Desktop internal command".into());
    }
    if method.starts_with("updates.")
        && method != "updates.check"
        && label != "main"
        && !(label == "workbench" && method == "updates.status")
    {
        return Err("Main desktop window required".into());
    }
    Ok(())
}

pub fn private_event(method: &str) -> bool {
    matches!(method, "updates.progress" | "updates.result")
}
fn application_error(error: String) -> String {
    if serde_json::from_str::<Value>(&error).is_ok()
        || [
            "source_mode",
            "update_busy",
            "updater_invalid",
            "recovery_required",
            "permission_denied",
            "disk_full",
            "file_in_use",
        ]
        .contains(&error.as_str())
    {
        return error;
    }
    if error.contains("os error 5") {
        "permission_denied".into()
    } else if error.contains("os error 32") || error.contains("os error 33") {
        "file_in_use".into()
    } else if error.contains("os error 112") {
        "disk_full".into()
    } else {
        "shutdown_failed".into()
    }
}

impl Updates {
    pub fn profile_cancelled(&self, elapsed: std::time::Duration) -> bool {
        #[cfg(windows)]
        { native::profile_cancelled(self, elapsed) }
        #[cfg(not(windows))]
        { let _ = elapsed; false }
    }
    pub fn blocked(&self) -> bool {
        self.active.load(Ordering::Acquire)
    }
    pub fn merge_status(&self, mut status: Value) -> Value {
        if let Some(result) = self.last_result.lock().unwrap().as_ref() {
            status["last_result"] = result.clone();
        }
        status
    }
    pub fn guard(&self, method: &str) -> Result<(), String> {
        if self.blocked()
            && (method.starts_with("games.")
                && !matches!(method, "games.list" | "games.library" | "games.disconnect")
                || method.starts_with("translation.")
                || matches!(
                    method,
                    "tasks.start" | "texts.retranslate" | "instance.prepare"
                ))
        {
            return Err("update_in_progress".into());
        }
        Ok(())
    }
    fn observe_core_ready(&self, state: &Value) {
        let target = self.target_version.lock().unwrap();
        self.core_ready.store(
            target.as_deref() == state["version"].as_str()
                && target.is_some()
                && state["runtime"]["recovery"].as_str() == Some(""),
            Ordering::Release,
        );
    }
    fn accept_boot_ready(&self, label: &str) -> Result<Value, String> {
        if label != "main" {
            return Err("Main desktop window required".into());
        }
        if !self.blocked() || self.target_version.lock().unwrap().is_none() {
            return Ok(json!({"active": false}));
        }
        self.webview_ready.store(true, Ordering::Release);
        Ok(json!({"active": true}))
    }
}

pub fn bootstrap(root: &std::path::Path) -> Result<Option<Updates>, String> {
    #[cfg(windows)]
    {
        native::bootstrap(root)
    }
    #[cfg(not(windows))]
    {
        let _ = root;
        Ok(Some(Updates::default()))
    }
}

pub async fn apply(app: &tauri::AppHandle, job_id: &str) -> Result<Value, String> {
    #[cfg(windows)]
    {
        native::apply(app, job_id).await
    }
    #[cfg(not(windows))]
    {
        let _ = (app, job_id);
        Err("unsupported_platform".into())
    }
}

pub fn start_health(app: &tauri::AppHandle) {
    #[cfg(windows)]
    native::finish_health(app);
    #[cfg(not(windows))]
    let _ = app;
}

pub fn core_ready(app: &tauri::AppHandle, state: &Value) {
    if let Some(result) = app.state::<Updates>().last_result.lock().unwrap().as_ref() {
        let _ = app.emit_to(
            "main",
            "core-event",
            json!({"method":"updates.result","params":result}),
        );
    }
    #[cfg(windows)]
    {
        let updates = app.state::<Updates>();
        updates.observe_core_ready(state);
        native::finish_health(app);
    }
    #[cfg(not(windows))]
    let _ = state;
}

pub fn boot_ready(app: &tauri::AppHandle, label: &str) -> Result<Value, String> {
    if label != "main" {
        return Err("Main desktop window required".into());
    }
    #[cfg(windows)]
    {
        let updates = app.state::<Updates>();
        let result = updates.accept_boot_ready(label)?;
        native::finish_health(app);
        Ok(result)
    }
    #[cfg(not(windows))]
    {
        let _ = app;
        Ok(json!({"active": false}))
    }
}

#[cfg(windows)]
mod native {
    use super::*;
    use renpylens_updater::{
        self as helper, hash_file,
        ipc::{self, Frame, Server},
        platform::{self, FileIdentity, Process},
        read_bounded,
        transaction::Plan,
        valid_transaction_id, write_new, Manifest, TrustStore, MANIFEST,
    };
    use serde::{Deserialize, Serialize};
    use std::{
        env, fs,
        os::windows::process::CommandExt,
        path::{Path, PathBuf},
        process::{Command, Stdio},
        time::Duration,
    };
    use windows_sys::Win32::{Foundation::*, System::Diagnostics::ToolHelp::*};

    pub struct Health {
        pub pipe: fs::File,
        pub transaction: String,
        pub nonce: String,
        pub version: String,
    }

    fn trust() -> Result<TrustStore, String> {
        serde_json::from_slice(helper::EMBEDDED_TRUST).map_err(|e| e.to_string())
    }
    fn manifest(path: &Path) -> Result<Manifest, String> {
        manifest_with_trust(path, &trust()?)
    }
    fn manifest_with_trust(path: &Path, keys: &TrustStore) -> Result<Manifest, String> {
        let _guards =
            platform::Directories::new(path.parent().ok_or("Metadata directory missing")?)?;
        let raw = read_bounded(path)?;
        let sig = read_bounded(&path.with_file_name(format!(
            "{}.sig",
            path.file_name().unwrap().to_string_lossy()
        )))?;
        helper::verify("manifest", &raw, &sig, keys)?;
        let parsed: Manifest = serde_json::from_slice(&raw).map_err(|e| e.to_string())?;
        parsed.validate()?;
        Ok(parsed)
    }
    fn record_matches(path: &Path, record: &helper::FileRecord) -> Result<(), String> {
        platform::check_existing(path, false)?;
        helper::ensure(
            hash_file(path)? == (record.size, record.sha256.clone()),
            "updater_invalid",
        )
    }
    fn helper_record(manifest: &Manifest) -> Result<&helper::FileRecord, String> {
        manifest
            .files
            .iter()
            .find(|file| file.path == "renpylens-updater.exe")
            .ok_or_else(|| "updater_invalid".into())
    }
    fn recovery_helper(
        root: &Path,
        transaction: &Path,
        keys: &TrustStore,
    ) -> Result<(PathBuf, helper::FileRecord), String> {
        let recovery = transaction.join("recovery/renpylens-updater.exe");
        if recovery.exists() {
            let old = manifest_with_trust(&transaction.join("old-manifest.json"), keys)?;
            Ok((recovery, helper_record(&old)?.clone()))
        } else {
            // Committed cleanup removes the recovery copy before its signed snapshots.
            // The current signed helper can restore proofs from cleanup-receipt.json.
            let current = manifest_with_trust(&root.join(MANIFEST), keys)?;
            Ok((
                root.join("renpylens-updater.exe"),
                helper_record(&current)?.clone(),
            ))
        }
    }
    fn parent_pid() -> Result<u32, String> {
        let raw = unsafe { CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0) };
        helper::ensure(raw != INVALID_HANDLE_VALUE, "Process snapshot unavailable")?;
        let handle = platform::Handle(raw);
        let mut entry: PROCESSENTRY32W = unsafe { std::mem::zeroed() };
        entry.dwSize = std::mem::size_of::<PROCESSENTRY32W>() as u32;
        let mut next = unsafe { Process32FirstW(handle.0, &mut entry) };
        while next != 0 {
            if entry.th32ProcessID == std::process::id() {
                return Ok(entry.th32ParentProcessID);
            }
            next = unsafe { Process32NextW(handle.0, &mut entry) };
        }
        Err("Updater parent process unavailable".into())
    }
    fn private_temp() -> Result<PathBuf, String> {
        use windows_sys::Win32::{
            Security::{
                Authorization::ConvertStringSecurityDescriptorToSecurityDescriptorW,
                SECURITY_ATTRIBUTES,
            },
            Storage::FileSystem::CreateDirectoryW,
        };
        let parent = env::temp_dir();
        let _guards = platform::Directories::new(&parent)?;
        let directory = parent.join(format!("RenpyLens-update-{}", platform::nonce()?));
        let sddl = platform::wide(Path::new("D:P(A;OICI;GA;;;OW)(A;OICI;GA;;;SY)"));
        let mut descriptor = std::ptr::null_mut();
        helper::ensure(
            unsafe {
                ConvertStringSecurityDescriptorToSecurityDescriptorW(
                    sddl.as_ptr(),
                    1,
                    &mut descriptor,
                    std::ptr::null_mut(),
                )
            } != 0,
            "Unable to secure updater directory",
        )?;
        let attrs = SECURITY_ATTRIBUTES {
            nLength: std::mem::size_of::<SECURITY_ATTRIBUTES>() as u32,
            lpSecurityDescriptor: descriptor,
            bInheritHandle: 0,
        };
        let ok = unsafe { CreateDirectoryW(platform::wide(&directory).as_ptr(), &attrs) };
        unsafe {
            LocalFree(descriptor);
        }
        helper::ensure(ok != 0, "Unable to create updater directory")?;
        Ok(directory)
    }
    fn copy_helper(source: &Path, record: &helper::FileRecord) -> Result<PathBuf, String> {
        record_matches(source, record)?;
        let directory = private_temp()?;
        let target = directory.join("renpylens-updater.exe");
        write_new(&target, &fs::read(source).map_err(|e| e.to_string())?)?;
        record_matches(&target, record)?;
        Ok(target)
    }

    #[derive(Serialize, Deserialize)]
    #[serde(deny_unknown_fields)]
    struct ResultFile {
        schema_version: u32,
        install_identity: FileIdentity,
        transaction_id: String,
        result: String,
        version: String,
    }
    fn consume_result(root: &Path) -> Result<Option<Value>, String> {
        let path = root.join(".update-backup/last-result.json");
        if !path.exists() {
            return Ok(None);
        }
        let result: ResultFile =
            serde_json::from_slice(&read_bounded(&path)?).map_err(|_| "recovery_required")?;
        helper::ensure(
            result.schema_version == 1
                && result.install_identity == platform::identity(root)?
                && ["committed", "rolled_back"].contains(&result.result.as_str()),
            "Invalid update result",
        )?;
        valid_transaction_id(&result.transaction_id)?;
        helper::version(&result.version)?;
        Ok(Some(
            json!({"seq":1,"transaction_id":result.transaction_id,"result":result.result,"version":result.version}),
        ))
    }
    pub fn bootstrap(root: &Path) -> Result<Option<Updates>, String> {
        let state = Updates::default();
        let names = [
            "RENPYLENS_UPDATE_PIPE",
            "RENPYLENS_UPDATE_NONCE",
            "RENPYLENS_UPDATE_TRANSACTION",
            "RENPYLENS_UPDATE_VERSION",
        ];
        let values: Vec<_> = names.iter().map(env::var).collect();
        if values.iter().any(Result::is_ok) {
            helper::ensure(!cfg!(debug_assertions), "source_mode")?;
            let values: Vec<String> = values
                .into_iter()
                .collect::<Result<_, _>>()
                .map_err(|_| "Invalid health environment")?;
            valid_transaction_id(&values[2])?;
            helper::valid_hash(&values[1])?;
            let transaction = root.join(".update-backup").join(&values[2]);
            let old = manifest(&transaction.join("old-manifest.json"))?;
            let current = manifest(&root.join(MANIFEST))?;
            helper::ensure(current.version == values[3], "Health version mismatch")?;
            let parent = parent_pid()?;
            let identity = Process::inspect(parent)?;
            let process = Process::open(&identity, None)?;
            record_matches(&process.image()?, helper_record(&old)?)?;
            let pipe = platform::pipe_client(&values[0], parent, Duration::from_secs(8))?;
            state.active.store(true, Ordering::Release);
            *state.target_version.lock().unwrap() = Some(values[3].clone());
            *state.health.lock().unwrap() = Some(Health {
                pipe,
                transaction: values[2].clone(),
                nonce: values[1].clone(),
                version: values[3].clone(),
            });
            return Ok(Some(state));
        }
        if cfg!(debug_assertions) {
            return Ok(Some(state));
        }
        let _directories = platform::Directories::new(root)?;
        let lock = platform::InstallLock::acquire(root).map_err(|_| "update_in_progress")?;
        let backup = root.join(".update-backup");
        if backup.exists() {
            platform::check_existing(&backup, true)?;
            for entry in fs::read_dir(&backup).map_err(|e| e.to_string())? {
                let path = entry.map_err(|e| e.to_string())?.path();
                if !path
                    .file_name()
                    .and_then(|n| n.to_str())
                    .is_some_and(|name| valid_transaction_id(name).is_ok())
                {
                    continue;
                }
                platform::check_existing(&path, true)?;
                let (source, record) = recovery_helper(root, &path, &trust()?)?;
                let helper = copy_helper(&source, &record)?;
                drop(lock);
                Command::new(helper)
                    .arg("--recover")
                    .arg(path)
                    .creation_flags(0x08000000)
                    .spawn()
                    .map_err(|e| e.to_string())?;
                return Ok(None);
            }
        }
        *state.last_result.lock().unwrap() = consume_result(root)?;
        Ok(Some(state))
    }

    pub fn profile_cancelled(state: &Updates, elapsed: Duration) -> bool {
        let mut guard = state.health.lock().unwrap();
        let Some(health) = guard.as_mut() else { return false; };
        if elapsed >= Duration::from_secs(85) { return true; }
        let mut available = 0;
        let connected = unsafe {
            windows_sys::Win32::System::Pipes::PeekNamedPipe(
                platform::raw_handle(&health.pipe), std::ptr::null_mut(), 0,
                std::ptr::null_mut(), &mut available, std::ptr::null_mut(),
            )
        };
        if connected == 0 { return true; }
        if available == 0 { return false; }
        // Any early frame ends preparation. HEALTHY has not been sent yet.
        let _ = ipc::receive(&mut health.pipe, Duration::from_secs(1));
        true
    }

    fn watch_health(
        mut health: Health,
        ready: impl Fn() -> bool,
        timeout: Duration,
    ) -> Result<bool, String> {
        let deadline = std::time::Instant::now() + timeout;
        loop {
            if ready() {
                let mut frame = Frame::new(&health.transaction, "HEALTHY");
                frame.nonce = Some(health.nonce);
                frame.version = Some(health.version);
                ipc::send(&mut health.pipe, &frame)?;
                let reply = ipc::receive(
                    &mut health.pipe,
                    deadline.saturating_duration_since(std::time::Instant::now()),
                )?;
                if reply.message == "SHUTDOWN" {
                    reply.expect(&health.transaction, "SHUTDOWN")?;
                    return Ok(false);
                }
                reply.expect(&health.transaction, "COMMITTED")?;
                return Ok(true);
            }
            let mut available = 0;
            helper::ensure(
                unsafe {
                    windows_sys::Win32::System::Pipes::PeekNamedPipe(
                        platform::raw_handle(&health.pipe),
                        std::ptr::null_mut(),
                        0,
                        std::ptr::null_mut(),
                        &mut available,
                        std::ptr::null_mut(),
                    )
                } != 0,
                "Health pipe disconnected",
            )?;
            if available > 0 {
                let reply = ipc::receive(&mut health.pipe, Duration::from_secs(2))?;
                reply.expect(&health.transaction, "SHUTDOWN")?;
                return Ok(false);
            }
            helper::ensure(
                std::time::Instant::now() < deadline,
                "Health readiness timed out",
            )?;
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    pub fn finish_health(app: &tauri::AppHandle) {
        let state = app.state::<Updates>();
        let Some(health) = state.health.lock().unwrap().take() else {
            return;
        };
        let transaction = health.transaction.clone();
        let version = health.version.clone();
        let handle = app.clone();
        let observer = handle.clone();
        tauri::async_runtime::spawn(async move {
            let result = tauri::async_runtime::spawn_blocking(move || {
                watch_health(
                    health,
                    || {
                        let flags = observer.state::<Updates>();
                        flags.core_ready.load(Ordering::Acquire)
                            && flags.webview_ready.load(Ordering::Acquire)
                    },
                    Duration::from_secs(90),
                )
            })
            .await;
            if matches!(result, Ok(Ok(true))) {
                let result = json!({"seq":1,"transaction_id":transaction,"result":"committed","version":version});
                *handle.state::<Updates>().last_result.lock().unwrap() = Some(result.clone());
                for label in ["main", "workbench"] {
                    let _ = handle.emit_to(
                        label,
                        "core-event",
                        json!({"method":"updates.result","params":result}),
                    );
                }
                let released = handle
                    .state::<crate::runtime::Host>()
                    .call("__desktop.update_release", json!({}))
                    .await;
                if let Ok(view) = released {
                    crate::windows::restore_view(&handle, view);
                    handle
                        .state::<Updates>()
                        .active
                        .store(false, Ordering::Release);
                }
                for name in [
                    "RENPYLENS_UPDATE_PIPE",
                    "RENPYLENS_UPDATE_NONCE",
                    "RENPYLENS_UPDATE_TRANSACTION",
                    "RENPYLENS_UPDATE_VERSION",
                ] {
                    env::remove_var(name);
                }
            } else {
                let _ = handle
                    .state::<crate::runtime::Host>()
                    .shutdown_and_wait()
                    .await;
                handle.exit(0);
            }
        });
    }

    fn prepare_handoff(
        value: Value,
        core_pid: u32,
    ) -> Result<(fs::File, std::process::Child), String> {
        helper::ensure(!cfg!(debug_assertions), "source_mode")?;
        let executable = env::current_exe().map_err(|e| e.to_string())?;
        helper::ensure(
            executable.file_name().is_some_and(|n| n == "RenpyLens.exe"),
            "source_mode",
        )?;
        let root = executable.parent().ok_or("Installation root missing")?;
        let _guards = platform::Directories::new(root)?;
        helper::ensure(
            value["install_dir"].as_str() == root.to_str(),
            "Installation root mismatch",
        )?;
        let old = manifest(&root.join(MANIFEST))?;
        let transaction = value["transaction_id"]
            .as_str()
            .ok_or("Transaction missing")?;
        valid_transaction_id(transaction)?;
        let stage = root.join(".update-stage").join(transaction);
        helper::ensure(
            value["stage_dir"].as_str() == stage.to_str(),
            "Stage mismatch",
        )?;
        let plan = Plan {
            plan_version: 1,
            transaction_id: transaction.into(),
            platform: "windows-x64".into(),
            mode: value["mode"].as_str().ok_or("Mode missing")?.into(),
            old_version: value["old_version"]
                .as_str()
                .ok_or("Version missing")?
                .into(),
            new_version: value["new_version"]
                .as_str()
                .ok_or("Version missing")?
                .into(),
            install_dir: root.to_path_buf(),
            stage_dir: stage.clone(),
            old_manifest_path: root.join(MANIFEST),
            new_manifest_path: stage.join("payload").join(MANIFEST),
            latest_path: stage.join("latest.json"),
            package_sha256: value["package_sha256"]
                .as_str()
                .ok_or("Digest missing")?
                .into(),
            parent: Process::current_identity()?,
            core: Process::inspect(core_pid)?,
        };
        plan.validate()?;
        let helper = copy_helper(&root.join("renpylens-updater.exe"), helper_record(&old)?)?;
        let plan_file = helper.with_file_name("plan.json");
        write_new(
            &plan_file,
            &serde_json::to_vec(&plan).map_err(|e| e.to_string())?,
        )?;
        let server = Server::new()?;
        let mut child = Command::new(&helper)
            .args(["--apply"])
            .arg(plan_file)
            .arg("--ipc-pipe")
            .arg(&server.name)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(0x08000000)
            .spawn()
            .map_err(|e| e.to_string())?;
        let mut pipe = server.accept(child.id(), Duration::from_secs(30))?;
        let ready = ipc::receive(&mut pipe, Duration::from_secs(30))?;
        ready.expect(transaction, "READY")?;
        helper::ensure(
            ready.helper_pid == Some(child.id())
                && child.try_wait().map_err(|e| e.to_string())?.is_none(),
            "Helper identity mismatch",
        )?;
        Ok((pipe, child))
    }

    pub async fn apply(app: &tauri::AppHandle, job_id: &str) -> Result<Value, String> {
        let state = app.state::<Updates>();
        helper::ensure(
            !state.blocked()
                && state
                    .applying
                    .compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
                    .is_ok(),
            "update_busy",
        )?;
        state.active.store(true, Ordering::Release);
        let result = async {
            helper::ensure(!cfg!(debug_assertions), "source_mode")?;
            let host = app.state::<crate::runtime::Host>();
            let value = host
                .call("__desktop.update_prepare", json!({"job_id":job_id}))
                .await?;
            let pid = host.core_pid().ok_or("Core unavailable")?;
            let (mut pipe, _child) =
                tauri::async_runtime::spawn_blocking(move || prepare_handoff(value, pid))
                    .await
                    .map_err(|e| e.to_string())??;
            host.shutdown_and_wait().await?;
            let id = job_id.to_owned();
            tauri::async_runtime::spawn_blocking(move || {
                ipc::send(&mut pipe, &Frame::new(&id, "ARM"))
            })
            .await
            .map_err(|e| e.to_string())??;
            app.exit(0);
            Ok::<_, String>(json!({"accepted":true}))
        }
        .await;
        if result.is_err() {
            let _ = app
                .state::<crate::runtime::Host>()
                .call("__desktop.update_release", json!({}))
                .await;
            state.active.store(false, Ordering::Release);
            state.applying.store(false, Ordering::Release);
        }
        result.map_err(application_error)
    }

    #[cfg(test)]
    mod health_tests {
        use super::*;
        #[test]
        fn shutdown_is_observed_before_profile_preparation_or_webview_readiness() {
            let (name_sender, name_receiver) = std::sync::mpsc::channel();
            let (trigger, wait) = std::sync::mpsc::channel();
            let transaction = "10203040-1234-4567-89ab-0123456789abc";
            let worker = std::thread::spawn(move || {
                let server = Server::new().unwrap();
                name_sender.send(server.name.clone()).unwrap();
                let mut pipe = server.accept(std::process::id(), Duration::from_secs(5)).unwrap();
                wait.recv_timeout(Duration::from_secs(5)).unwrap();
                ipc::send(&mut pipe, &Frame::new(transaction, "SHUTDOWN")).unwrap();
            });
            let name = name_receiver.recv_timeout(Duration::from_secs(5)).unwrap();
            let pipe = platform::pipe_client(&name, std::process::id(), Duration::from_secs(5)).unwrap();
            let state = Updates::default();
            *state.health.lock().unwrap() = Some(Health { pipe, transaction: transaction.into(), nonce: "nonce".into(), version: "v2.0.0".into() });
            assert!(!state.profile_cancelled(Duration::ZERO));
            trigger.send(()).unwrap();
            let deadline = std::time::Instant::now() + Duration::from_secs(3);
            while !state.profile_cancelled(Duration::ZERO) {
                assert!(std::time::Instant::now() < deadline);
                std::thread::sleep(Duration::from_millis(10));
            }
            assert!(state.profile_cancelled(Duration::from_secs(85)));
            worker.join().unwrap();
        }
        #[test]
        fn interrupted_committed_cleanup_can_use_current_signed_helper() {
            let root = env::temp_dir().join(format!(
                "RenpyLens recovery Unicode 空格 {}",
                platform::nonce().unwrap()
            ));
            fs::create_dir(&root).unwrap();
            let fixture: Value = serde_json::from_slice(include_bytes!(
                "../../updater/tests/fixtures/canonical.json"
            ))
            .unwrap();
            let keys: TrustStore = serde_json::from_value(fixture["trust"].clone()).unwrap();
            write_new(
                &root.join(MANIFEST),
                fixture["patch"]["raw"].as_str().unwrap().as_bytes(),
            )
            .unwrap();
            write_new(
                &root.join(format!("{MANIFEST}.sig")),
                &serde_json::to_vec(&fixture["patch"]["signature"]).unwrap(),
            )
            .unwrap();
            let transaction = root.join(".update-backup/10203040-1234-4567-89ab-0123456789abc");
            fs::create_dir_all(&transaction).unwrap();
            let (source, record) = recovery_helper(&root, &transaction, &keys).unwrap();
            assert_eq!(source, root.join("renpylens-updater.exe"));
            assert_eq!(record.path, "renpylens-updater.exe");
            assert!(!transaction.join("old-manifest.json").exists());
            fs::create_dir(transaction.join("recovery")).unwrap();
            write_new(
                &transaction.join("recovery/renpylens-updater.exe"),
                b"untrusted",
            )
            .unwrap();
            assert!(recovery_helper(&root, &transaction, &keys).is_err());
            fs::remove_dir_all(root).unwrap();
        }
        #[test]
        fn health_pipe_waits_for_commit_and_handles_shutdown_before_ready() {
            for shutdown in [false, true] {
                let (sender, receiver) = std::sync::mpsc::channel();
                let transaction = "10203040-1234-4567-89ab-0123456789abc";
                let worker = std::thread::spawn(move || {
                    let server = Server::new().unwrap();
                    sender.send(server.name.clone()).unwrap();
                    let mut pipe = server
                        .accept(std::process::id(), Duration::from_secs(5))
                        .unwrap();
                    if shutdown {
                        ipc::send(&mut pipe, &Frame::new(transaction, "SHUTDOWN")).unwrap();
                    } else {
                        let frame = ipc::receive(&mut pipe, Duration::from_secs(5)).unwrap();
                        frame.expect(transaction, "HEALTHY").unwrap();
                        assert_eq!(frame.version.as_deref(), Some("v2.0.0"));
                        assert_eq!(frame.nonce.as_deref(), Some("nonce"));
                        ipc::send(&mut pipe, &Frame::new(transaction, "COMMITTED")).unwrap();
                    }
                });
                let name = receiver.recv_timeout(Duration::from_secs(5)).unwrap();
                let pipe = platform::pipe_client(&name, std::process::id(), Duration::from_secs(5))
                    .unwrap();
                let health = Health {
                    pipe,
                    transaction: transaction.into(),
                    nonce: "nonce".into(),
                    version: "v2.0.0".into(),
                };
                assert_eq!(
                    watch_health(health, || !shutdown, Duration::from_secs(5)).unwrap(),
                    !shutdown
                );
                worker.join().unwrap();
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn update_permissions_and_event_isolation() {
        assert!(authorize("plugin-example", "updates.apply").is_err());
        assert!(authorize("workbench", "updates.apply").is_err());
        assert!(authorize("main", "__desktop.update_prepare").is_err());
        assert!(authorize("main", "updates.apply").is_ok());
        assert!(private_event("updates.progress"));
        assert!(private_event("updates.result"));
        assert!(!private_event("task"));
        assert_eq!(
            application_error("denied (os error 5)".into()),
            "permission_denied"
        );
        assert_eq!(
            application_error("busy (os error 32)".into()),
            "file_in_use"
        );
        assert_eq!(application_error("full (os error 112)".into()), "disk_full");
    }
    #[test]
    fn health_and_apply_gate_blocks_new_work() {
        let state = Updates::default();
        state.active.store(true, Ordering::Release);
        for method in [
            "games.attach",
            "games.launch",
            "translation.retranslate",
            "tasks.start",
            "instance.prepare",
        ] {
            assert!(state.guard(method).is_err());
        }
        assert!(state.guard("updates.status").is_ok());
        assert!(state.guard("games.disconnect").is_ok());
    }
    #[test]
    fn health_requires_matching_core_version_clean_recovery_and_main_window() {
        let state = Updates::default();
        assert_eq!(
            state.accept_boot_ready("main").unwrap(),
            json!({"active":false})
        );
        state.active.store(true, Ordering::Release);
        *state.target_version.lock().unwrap() = Some("v2.0.0".into());
        for input in [
            json!({"version":"v1.0.0","runtime":{"recovery":""}}),
            json!({"version":"v2.0.0","runtime":{"recovery":"failure"}}),
            json!({"version":"v2.0.0"}),
        ] {
            state.observe_core_ready(&input);
            assert!(!state.core_ready.load(Ordering::Acquire));
        }
        state.observe_core_ready(&json!({"version":"v2.0.0","runtime":{"recovery":""}}));
        assert!(state.core_ready.load(Ordering::Acquire));
        assert!(state.accept_boot_ready("workbench").is_err());
        assert!(!state.webview_ready.load(Ordering::Acquire));
        state.accept_boot_ready("main").unwrap();
        assert!(state.webview_ready.load(Ordering::Acquire));
    }
}
