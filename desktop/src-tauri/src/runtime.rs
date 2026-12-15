use serde_json::{json, Value};
use std::{
    collections::{HashMap, VecDeque},
    sync::{
        atomic::{AtomicBool, AtomicU64, Ordering},
        Arc, Mutex, OnceLock,
    },
    time::Duration,
};
use tauri::{Emitter, Manager};
use tauri_plugin_dialog::DialogExt;
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{
        tcp::{OwnedReadHalf, OwnedWriteHalf},
        TcpListener,
    },
    sync::{oneshot, watch, Mutex as AsyncMutex, Notify},
};

const MAX_FRAME: usize = 32 * 1024 * 1024;

#[cfg(debug_assertions)]
fn source_runtime_path(
    source_root: Option<std::ffi::OsString>,
    manifest_dir: &std::path::Path,
) -> std::path::PathBuf {
    source_root
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|| manifest_dir.join("../.."))
        .join("src/runtime.py")
}

#[cfg(all(test, debug_assertions))]
mod source_runtime_tests {
    use super::source_runtime_path;
    use std::path::{Path, PathBuf};

    #[test]
    fn moved_checkout_overrides_the_compiled_location() {
        let old_manifest = Path::new("previous checkout/desktop/src-tauri");
        for root in ["computer one/项目 with spaces", "computer two/同一份 files"] {
            let current = PathBuf::from(root);
            assert_eq!(
                source_runtime_path(Some(current.clone().into_os_string()), old_manifest),
                current.join("src/runtime.py")
            );
        }
    }

    #[test]
    fn direct_cargo_launch_retains_the_compiled_location() {
        let manifest = Path::new("checkout/desktop/src-tauri");
        assert_eq!(
            source_runtime_path(None, manifest),
            manifest.join("../../src/runtime.py")
        );
    }
}

#[derive(Default)]
pub struct Host {
    client: Mutex<Option<Arc<Client>>>,
    failure: Mutex<Option<String>>,
    ready: Notify,
    initial_state: Mutex<InitialState>,
    initialized: Notify,
    closing: Arc<AtomicBool>,
    app: OnceLock<tauri::AppHandle>,
    locale_sync: AsyncMutex<()>,
    requests: Mutex<HashMap<String, watch::Sender<bool>>>,
    early_cancellations: Mutex<VecDeque<String>>,
    child: Mutex<Option<tokio::process::Child>>,
    ocr_capture_visible: Mutex<Option<bool>>,
}
#[derive(Default)]
enum InitialState {
    #[default]
    Pending,
    Ready(Value),
    Changed,
}

pub struct Client {
    writer: AsyncMutex<OwnedWriteHalf>,
    pending: AsyncMutex<HashMap<u64, oneshot::Sender<Result<Value, String>>>>,
    next: AtomicU64,
    closing: Arc<AtomicBool>,
}

fn closes_core(method: &str) -> bool {
    matches!(method, "shutdown" | "instance.prepare")
}

impl Host {
    pub fn is_closing(&self) -> bool {
        self.closing.load(Ordering::Acquire)
    }

    pub fn core_pid(&self) -> Option<u32> {
        self.child.lock().unwrap().as_ref().and_then(|child|child.id())
    }

    pub async fn shutdown_and_wait(&self) -> Result<(),String> {
        let deadline=tokio::time::Instant::now()+Duration::from_secs(25);
        let reply=tokio::time::timeout_at(deadline,self.call("shutdown",json!({}))).await.map_err(|_|"Core shutdown timed out")??;
        if reply["closed"]!=true {self.set_closing(false);return Err("Core rejected shutdown".into());}
        let client=self.client.lock().unwrap().clone().ok_or("Core unavailable")?;
        tokio::time::timeout_at(deadline,client.writer.lock()).await.map_err(|_|"Core writer busy")?
            .shutdown().await.map_err(|e|e.to_string())?;
        loop {
            let exited={
                let mut child=self.child.lock().unwrap();
                match child.as_mut(){Some(child)=>child.try_wait().map_err(|e|e.to_string())?.is_some(),None=>true}
            };
            if exited{return Ok(());}
            if tokio::time::Instant::now()>=deadline {return Err("Core process did not exit".into());}
            tokio::time::sleep(Duration::from_millis(25)).await;
        }
    }

    fn set_closing(&self, active: bool) -> bool {
        if self.closing.swap(active, Ordering::AcqRel) == active {
            return false;
        }
        if active {
            self.initialized.notify_waiters();
        }
        if let Some(app) = self.app.get() {
            let event = json!({"method":"closing","params":{"active":active}});
            for label in ["main", "workbench"] {
                let _ = app.emit_to(label, "core-event", &event);
            }
        }
        true
    }

    fn observe_event(&self, method: &str, params: &Value) {
        match method {
            "closing" => { self.set_closing(params["active"].as_bool().unwrap_or(true)); }
            "ready" => {
                *self.initial_state.lock().unwrap() = InitialState::Ready(params.clone());
                self.initialized.notify_waiters();
            }
            "settings" | "game" | "games" | "game_status" | "game_connection"
            | "texts" | "task" | "status" | "overlay" | "plugins.lifecycle" => {
                let mut state = self.initial_state.lock().unwrap();
                if matches!(*state, InitialState::Ready(_)) {
                    *state = InitialState::Changed;
                }
            }
            _ => {}
        }
    }

    async fn initial_snapshot(&self) -> Result<Option<Value>, String> {
        let notified = self.initialized.notified();
        if self.is_closing() {
            return Err("Core is closing".into());
        }
        if matches!(*self.initial_state.lock().unwrap(), InitialState::Pending) {
            tokio::time::timeout(Duration::from_secs(30), notified)
                .await.map_err(|_| "Core startup timed out")?;
        }
        if self.is_closing() {
            return Err("Core is closing".into());
        }
        if let Some(error) = self.failure.lock().unwrap().clone() {
            return Err(error);
        }
        match &*self.initial_state.lock().unwrap() {
            InitialState::Ready(state) => Ok(Some(state.clone())),
            _ => Ok(None),
        }
    }

    async fn request(&self, client: Arc<Client>, method: &str, params: Value, cancel: Option<watch::Receiver<bool>>) -> Result<Value, String> {
        if method == "state.get" {
            if let Some(snapshot) = self.initial_snapshot().await? {
                return Ok(snapshot);
            }
        }
        let close = closes_core(method) && self.set_closing(true);
        let result = client.call(method, params, cancel).await;
        if close && result.is_err() && self.failure.lock().unwrap().is_none() {
            self.set_closing(false);
        }
        result
    }

    pub async fn sync_capture(&self, status: Value) {
        let client = self.client.lock().unwrap().clone();
        if let Some(client) = client {
            let _ = tokio::time::timeout(Duration::from_secs(1), client.send(json!({
                "kind":"event","method":"diagnostics.capture","params":status}))).await;
        }
    }
    pub async fn diagnostic_snapshot(&self) -> Result<Value, String> {
        let client = self.client.lock().unwrap().clone().ok_or("Core unavailable")?;
        client.call("diagnostics.snapshot", json!({}), None).await
    }
    async fn client(&self) -> Result<Arc<Client>, String> {
        let notified = self.ready.notified();
        if let Some(error) = self.failure.lock().unwrap().clone() {
            return Err(error);
        }
        let ready = { self.client.lock().unwrap().is_some() };
        if !ready {
            tokio::time::timeout(Duration::from_secs(30), notified)
                .await
                .map_err(|_| "Core startup timed out")?;
        }
        if let Some(error) = self.failure.lock().unwrap().clone() {
            return Err(error);
        }
        self
            .client
            .lock()
            .unwrap()
            .clone()
            .ok_or_else(|| "Core unavailable".to_owned())
    }
    pub async fn call(&self, method: &str, params: Value) -> Result<Value, String> {
        self.request(self.client().await?, method, params, None).await
    }
    pub async fn sync_plugin_events(&self, revision: u64, names: Vec<&str>) -> Result<(), String> {
        self.call("__desktop.plugin_events", json!({"revision": revision, "names": names})).await?;
        Ok(())
    }
    pub async fn call_cancellable(&self, method: &str, params: Value, request_id: String) -> Result<Value, String> {
        let (tx, mut cancel) = watch::channel(false);
        {
            let mut requests = self.requests.lock().unwrap();
            let mut early = self.early_cancellations.lock().unwrap();
            if let Some(position) = early.iter().position(|id| id == &request_id) {
                early.remove(position);
                tx.send_replace(true);
            }
            requests.insert(request_id.clone(), tx);
        }
        let result = async {
            if *cancel.borrow() { return Err("Request cancelled".to_owned()); }
            let client = tokio::select! {
                result = self.client() => result?,
                _ = cancel.changed() => return Err("Request cancelled".to_owned()),
            };
            self.request(client, method, params, Some(cancel)).await
        }.await;
        self.requests.lock().unwrap().remove(&request_id);
        result
    }
    pub fn cancel(&self, request_id: &str) {
        if let Some(sender) = self.requests.lock().unwrap().get(request_id) {
            sender.send_replace(true);
        } else {
            let mut early = self.early_cancellations.lock().unwrap();
            if early.len() >= 128 { early.pop_front(); }
            early.push_back(request_id.to_owned());
        }
    }
    pub fn fail(&self, error: String) {
        *self.failure.lock().unwrap() = Some(error);
        self.client.lock().unwrap().take();
        self.ready.notify_waiters();
        *self.initial_state.lock().unwrap() = InitialState::Changed;
        self.initialized.notify_waiters();
    }
    pub fn terminate(&self) {
        if let Some(mut child) = self.child.lock().unwrap().take() {
            let _ = child.start_kill();
        }
    }
}

impl Client {
    async fn send(&self, value: Value) -> Result<(), String> {
        let data = serde_json::to_vec(&value).map_err(|e| e.to_string())?;
        if data.len() > MAX_FRAME {
            return Err("Message exceeds batch limit".into());
        }
        let mut writer = self.writer.lock().await;
        if value["kind"] == "request" && self.closing.load(Ordering::Acquire)
            && (matches!(value["method"].as_str(), Some("state.get" | "plugins.list"
                | "locale.get" | "plugins.runtime" | "translation.providers"))
                || value["method"] == "plugins.web_call" && value["params"]["method"] == "context.get")
        {
            return Err("Core is closing".into());
        }
        writer
            .write_u32(data.len() as u32)
            .await
            .map_err(|e| e.to_string())?;
        writer.write_all(&data).await.map_err(|e| e.to_string())
    }
    async fn call(&self, method: &str, params: Value, mut cancel: Option<watch::Receiver<bool>>) -> Result<Value, String> {
        let diagnostic_deadline = (method == "diagnostics.snapshot").then(||tokio::time::Instant::now()+Duration::from_secs(1));
        if cancel.as_ref().is_some_and(|receiver| *receiver.borrow()) {
            return Err("Request cancelled".to_owned());
        }
        let id = self.next.fetch_add(1, Ordering::Relaxed);
        let (tx, rx) = oneshot::channel();
        {
            let mut pending = self.pending.lock().await;
            if pending.len() >= 64 { return Err("Core request queue is full".into()); }
            pending.insert(id, tx);
        }
        let send = self.send(json!({"kind":"request","id":id,"method":method,"params":params}));
        let sent = if let Some(deadline) = diagnostic_deadline {
            tokio::time::timeout_at(deadline, send).await.map_err(|_|"Core request timed out".to_owned()).and_then(|result|result)
        } else {send.await};
        if let Err(error) = sent {
            self.pending.lock().await.remove(&id);
            return Err(error);
        }
        // Writes are never replayed: timeout does not prove they did not commit.
        let seconds = match method {
            "diagnostics.snapshot" => 1,
            "__desktop.plugin_events" | "__desktop.locale" => 5,
            "state.get" | "tasks.get" | "tasks.failures" | "games.statistics" |
            "games.works" | "games.list" | "texts.query" | "characters.list" => 30,
            "games.media.image" | "games.cover" => 75,
            "games.pick_window" => 3700,
            value if value.starts_with("translation.") => 3700,
            _ => 300,
        };
        let cancelled = async {
            match cancel.as_mut() {
                Some(receiver) => {
                    if !*receiver.borrow() { let _ = receiver.changed().await; }
                }
                None => std::future::pending::<()>().await,
            }
        };
        let result = tokio::select! {
            result = tokio::time::timeout_at(diagnostic_deadline.unwrap_or_else(||tokio::time::Instant::now()+Duration::from_secs(seconds)), rx) =>
                result.map_err(|_| "Core request timed out".to_owned())
                    .and_then(|reply| reply.map_err(|_| "Core disconnected".to_owned()))
                    .and_then(|value| value),
            _ = cancelled => Err("Request cancelled".to_owned()),
        };
        self.pending.lock().await.remove(&id);
        if result.is_err() && method != "diagnostics.snapshot" {
            let _ = self.send(json!({"kind":"cancel","id":id})).await;
        }
        result
    }
}

async fn receive(reader: &mut OwnedReadHalf) -> Result<Value, String> {
    let size = reader.read_u32().await.map_err(|e| e.to_string())? as usize;
    if size > MAX_FRAME {
        return Err("Message exceeds batch limit".into());
    }
    let mut data = vec![0; size];
    reader
        .read_exact(&mut data)
        .await
        .map_err(|e| e.to_string())?;
    serde_json::from_slice(&data).map_err(|e| e.to_string())
}

#[cfg(test)]
mod state_rpc_tests {
    use super::*;

    #[test]
    fn core_eof_worker() {
        use std::io::{Read,Write};
        let Ok(address)=std::env::var("RENPYLENS_TEST_CORE_EOF") else{return;};
        let mut stream=std::net::TcpStream::connect(address).unwrap();
        let mut length=[0;4];stream.read_exact(&mut length).unwrap();
        let mut data=vec![0;u32::from_be_bytes(length) as usize];stream.read_exact(&mut data).unwrap();
        let request:Value=serde_json::from_slice(&data).unwrap();assert_eq!(request["method"],"shutdown");
        let reply=serde_json::to_vec(&json!({"kind":"response","id":request["id"],"result":{"closed":true}})).unwrap();
        stream.write_all(&(reply.len() as u32).to_be_bytes()).unwrap();stream.write_all(&reply).unwrap();
        let mut byte=[0];assert_eq!(stream.read(&mut byte).unwrap(),0);
    }

    #[tokio::test]
    async fn shutdown_closes_write_half_and_waits_for_real_core_child() {
        let listener=TcpListener::bind(("127.0.0.1",0)).await.unwrap();
        let mut command=tokio::process::Command::new(std::env::current_exe().unwrap());
        command.args(["--exact","runtime::state_rpc_tests::core_eof_worker"])
            .env("RENPYLENS_TEST_CORE_EOF",listener.local_addr().unwrap().to_string());
        #[cfg(windows)] command.creation_flags(0x08000000);
        let child=command.spawn().unwrap();
        let (socket,_)=listener.accept().await.unwrap();let(mut reader,writer)=socket.into_split();
        let host=Host::default();
        let client=Arc::new(Client{writer:AsyncMutex::new(writer),pending:AsyncMutex::new(HashMap::new()),next:AtomicU64::new(1),closing:host.closing.clone()});
        *host.client.lock().unwrap()=Some(client.clone());*host.child.lock().unwrap()=Some(child);
        let replies=tokio::spawn(async move {
            let reply=receive(&mut reader).await.unwrap();
            let pending=client.pending.lock().await.remove(&reply["id"].as_u64().unwrap()).unwrap();
            pending.send(Ok(reply["result"].clone())).unwrap();
        });
        host.shutdown_and_wait().await.unwrap();replies.await.unwrap();
        assert!(host.child.lock().unwrap().as_mut().unwrap().try_wait().unwrap().unwrap().success());
    }

    #[tokio::test]
    async fn ready_supplies_state_and_closing_cancels_queued_reads_before_they_reach_core() {
        let listener = TcpListener::bind(("127.0.0.1", 0)).await.unwrap();
        let address = listener.local_addr().unwrap();
        let (socket, peer) = tokio::join!(tokio::net::TcpStream::connect(address), listener.accept());
        let mut peer = peer.unwrap().0;
        let (_, writer) = socket.unwrap().into_split();
        let host = Arc::new(Host::default());
        let client = Arc::new(Client {
            writer: AsyncMutex::new(writer),
            pending: AsyncMutex::new(HashMap::new()),
            next: AtomicU64::new(1),
            closing: host.closing.clone(),
        });
        *host.client.lock().unwrap() = Some(client.clone());

        let snapshot = json!({"settings":{"target_lang":"English"}});
        host.observe_event("ready", &snapshot);
        assert_eq!(host.call("state.get", json!({})).await.unwrap(), snapshot);

        // Queue a read that will reach the writer only after the close intent.
        host.observe_event("game", &Value::Null);
        let writer = client.writer.lock().await;
        let queued = tokio::spawn({
            let host = host.clone();
            async move { host.call("state.get", json!({})).await }
        });
        tokio::time::timeout(Duration::from_secs(2), async {
            while client.pending.lock().await.is_empty() {
                tokio::task::yield_now().await;
            }
        }).await.unwrap();
        host.observe_event("closing", &Value::Null);
        drop(writer);
        assert_eq!(queued.await.unwrap().unwrap_err(), "Core is closing");
        assert_eq!(host.call("state.get", json!({})).await.unwrap_err(), "Core is closing");
        assert_eq!(host.call("plugins.list", json!({})).await.unwrap_err(), "Core is closing");
        assert!(tokio::time::timeout(Duration::from_millis(50), peer.read_u32()).await.is_err());
    }
}

pub fn runtime_command() -> Result<std::process::Command, String> {
    #[cfg(debug_assertions)]
    let command = {
        let mut c = std::process::Command::new(
            std::env::var_os("RENPYLENS_PYTHON").unwrap_or("python".into()),
        );
        c.arg(source_runtime_path(
            std::env::var_os("RENPYLENS_SOURCE_ROOT"),
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")),
        ));
        c
    };
    #[cfg(not(debug_assertions))]
    let command = {
        let root = if cfg!(target_os = "macos") {
            std::env::current_exe().map_err(|e| e.to_string())?
                .parent().ok_or("Executable directory missing")?.join("../Resources")
        } else {
            std::env::current_exe()
                .map_err(|e| e.to_string())?
                .parent()
                .ok_or("Executable directory missing")?
                .to_path_buf()
        };
        let executable = if cfg!(windows) {
            "RenpyLensRuntime.exe"
        } else {
            "RenpyLensRuntime"
        };
        std::process::Command::new(
            root.join("runtime")
                .join(executable),
        )
    };
    Ok(command)
}

pub fn prepare_profile(updates: &crate::updates::Updates) -> Result<Option<std::path::PathBuf>, String> {
    let mut command = runtime_command()?;
    // The packaged GUI runtime has no Python stdout on Windows.
    let reply = std::env::temp_dir().join(format!("renpylens-profile-{:032x}", rand::random::<u128>()));
    std::fs::OpenOptions::new().write(true).create_new(true).open(&reply)
        .map_err(|error| error.to_string())?;
    command.arg("--prepare-profile-interactive").arg(&reply).stdin(std::process::Stdio::null());
    let cancel = reply.with_extension("cancel");
    command.env("RENPYLENS_PROFILE_CANCEL_FILE", &cancel)
        .stdout(std::process::Stdio::piped()).stderr(std::process::Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let result = (|| {
    let started = std::time::Instant::now();
    let mut child = command.spawn().map_err(|error| error.to_string())?;
    let mut cancellation = None;
    loop {
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) => {},
            Err(error) => {
                let _ = child.kill(); let _ = child.wait();
                return Err(error.to_string());
            }
        }
        if cancellation.is_none() && updates.profile_cancelled(started.elapsed()) {
            cancellation = Some(std::time::Instant::now());
            if std::fs::write(&cancel, b"cancel").is_err() {
                let _ = child.kill();
                break;
            }
        }
        if cancellation.is_some_and(|when| when.elapsed() >= std::time::Duration::from_secs(4)) {
            let _ = child.kill();
            break;
        }
        std::thread::sleep(std::time::Duration::from_millis(50));
    }
    let output = child.wait_with_output();
    let profile = std::fs::read_to_string(&reply);
    if cancellation.is_some() { return Ok(None); }
    let output = output.map_err(|error| error.to_string())?;
    if output.status.code() == Some(2) {
        return Ok(None);
    }
    if !output.status.success() {
        let diagnostic = std::fs::read_to_string(reply.with_extension("error")).unwrap_or_default();
        let stderr = String::from_utf8_lossy(&output.stderr);
        let detail = if diagnostic.trim().is_empty() { stderr.trim() } else { diagnostic.trim() };
        return Err(format!("Profile migration failed ({:?}): {}", output.status.code(),
            if detail.is_empty() { "The profile runtime exited without a diagnostic. Check Windows Application events for RenpyLensRuntime.exe." } else { detail }));
    }
    let value = profile.map_err(|error| error.to_string())?;
    if value.is_empty() {
        return Err("The profile runtime did not return a data directory".into());
    }
    Ok(Some(std::path::PathBuf::from(value)))
    })();
    let _ = std::fs::remove_file(&reply);
    let _ = std::fs::remove_file(reply.with_extension("error"));
    let _ = std::fs::remove_file(&cancel);
    result
}

pub async fn start(app: &tauri::AppHandle) -> Result<(), String> {
    let _ = app.state::<Host>().app.set(app.clone());
    let starting = std::time::Instant::now();
    let listener = TcpListener::bind(("127.0.0.1", 0))
        .await
        .map_err(|e| e.to_string())?;
    let token = (0..32)
        .map(|_| format!("{:02x}", rand::random::<u8>()))
        .collect::<String>();
    app.state::<crate::logging::LogStore>()
        .configure(&json!({"control_token":token}));
    app.state::<crate::logging::LogStore>().event(
        "INFO",
        "system",
        "core.starting",
        "Starting Python core",
    );
    let port = listener
        .local_addr()
        .map_err(|e| e.to_string())?
        .port()
        .to_string();
    let mut command = tokio::process::Command::from(runtime_command()?);
    command
        .args(["--core", &port, &token])
        .kill_on_drop(true)
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::piped());
    #[cfg(windows)]
    command.creation_flags(0x08000000);
    let mut child = command.spawn().map_err(|e| e.to_string())?;
    let spawned = std::time::Instant::now();
    if let Some(mut stderr) = child.stderr.take() {
        let handle = app.clone();
        tauri::async_runtime::spawn(async move {
            let mut buffer = [0u8; 8192];
            let mut pending = Vec::new();
            while let Ok(count) = stderr.read(&mut buffer).await {
                if count == 0 {
                    break;
                }
                pending.extend_from_slice(&buffer[..count]);
                while let Some(end) = pending.iter().position(|byte| *byte == b'\n') {
                    let line = pending.drain(..=end).collect::<Vec<_>>();
                    let line = String::from_utf8_lossy(&line);
                    if let Some(raw) = line.strip_prefix("RENPYLENS_DIAGNOSTIC ") {
                        if let Ok(mut entry) = serde_json::from_str::<Value>(raw) {
                            entry["source"] = json!("core");
                            handle.state::<crate::logging::LogStore>().record(entry);
                        }
                    } else {
                        handle.state::<crate::logging::LogStore>().record(json!({"level":"DEBUG","module":"system","event":"core.output","source":"core","body":true,"message":line}));
                    }
                }
                if pending.len() > 65536 {pending.clear();}
            }
        });
    }
    *app.state::<Host>().child.lock().unwrap() = Some(child);
    let deadline = tokio::time::Instant::now() + Duration::from_secs(30);
    let (socket, _) = loop {
        if tokio::time::Instant::now() >= deadline {
            return Err("Core did not connect".into());
        }
        if let Ok(result) =
            tokio::time::timeout(Duration::from_millis(250), listener.accept()).await
        {
            break result.map_err(|e| e.to_string())?;
        }
        let exit = app
            .state::<Host>()
            .child
            .lock()
            .unwrap()
            .as_mut()
            .and_then(|child| child.try_wait().ok().flatten());
        if let Some(status) = exit {
            return Err(format!("Core exited during startup: {}", status));
        }
    };
    let (mut reader, writer) = socket.into_split();
    let authentication = tokio::time::timeout(Duration::from_secs(5), receive(&mut reader))
        .await
        .map_err(|_| "Authentication timed out")??;
    if authentication["token"] != token || authentication["protocol_version"] != 1 {
        app.state::<Host>().terminate();
        return Err("Core authentication or protocol mismatch".into());
    }
    let authenticated = std::time::Instant::now();
    let client = Arc::new(Client {
        writer: AsyncMutex::new(writer),
        pending: AsyncMutex::new(HashMap::new()),
        next: AtomicU64::new(1),
        closing: app.state::<Host>().closing.clone(),
    });
    *app.state::<Host>().client.lock().unwrap() = Some(client.clone());
    app.state::<Host>().ready.notify_waiters();
    loop {
        let message = match receive(&mut reader).await {
            Ok(message) => message,
            Err(_) => break,
        };
        match message["kind"].as_str() {
            Some("response") => {
                if let Some(id) = message["id"].as_u64() {
                    if let Some(pending) = client.pending.lock().await.remove(&id) {
                        let result = message
                            .get("error")
                            .map(|e| {
                                Err(e
                                    .as_str()
                                    .map(str::to_owned)
                                    .unwrap_or_else(|| e.to_string()))
                            })
                            .unwrap_or_else(|| Ok(message["result"].clone()));
                        let _ = pending.send(result);
                    }
                }
            }
            Some("event") => {
                let method = message["method"].as_str().unwrap_or("");
                let host = app.state::<Host>();
                host.observe_event(method, &message["params"]);
                if method == "closing" { continue; }
                if message["method"] == "plugins.event" {
                    crate::windows::forward_plugin_event(app, &message);
                    continue;
                }
                if message["method"] == "logs.ingest" {
                    if let Some(batch) = message["params"].as_array() {
                        for entry in batch {
                            app.state::<crate::logging::LogStore>()
                                .record(entry.clone());
                        }
                    }
                    continue;
                }
                if message["method"] == "log" {
                    app.state::<crate::logging::LogStore>()
                        .record(message["params"].clone());
                    continue;
                }
                if message["method"] == "ready" {
                    crate::updates::core_ready(app,&message["params"]);
                    app.state::<crate::logging::LogStore>()
                        .configure(&message["params"]["settings"]);
                    app.state::<crate::logging::LogStore>().record(json!({
                        "level":"INFO", "module":"system", "event":"core.ready", "source":"host",
                        "message":"Python core ready",
                        "details":{"spawn_ms":(spawned-starting).as_millis(),
                            "connect_ms":(authenticated-spawned).as_millis(),
                            "initialize_ms":authenticated.elapsed().as_millis(),
                            "duration_ms":starting.elapsed().as_millis()}
                    }));
                    let status = app.state::<crate::logging::LogStore>().status();
                    client.send(json!({"kind":"event","method":"diagnostics.capture","params":status})).await?;
                } else if message["method"] == "settings" {
                    app.state::<crate::logging::LogStore>()
                        .configure(&message["params"]["fields"]);
                }
                if message["method"] == "ready" {
                    crate::windows::restore_view(app, message["params"]["restored_view"].clone());
                    if let Some(window) = app.get_webview_window("main") {
                        let size = &message["params"]["settings"]["main_window_size"];
                        if let (Some(width), Some(height)) = (size[0].as_f64(), size[1].as_f64()) {
                            let _ = window.set_size(tauri::LogicalSize::new(
                                width.max(860.0),
                                height.max(580.0),
                            ));
                        }
                    }
                }
                crate::tray::core_event(
                    app,
                    method,
                    &message["params"],
                );
                let event = json!({"method":message["method"],"params":message["params"]});
                for label in ["main", "workbench"] {
                    if app.get_webview_window(label).is_some() {
                        let _ = app.emit_to(label, "core-event", &event);
                    }
                }
                if crate::updates::private_event(method) {continue;}
                if host.is_closing() { continue; }
                crate::windows::forward_event(app, &message);
                let context_changed = crate::windows::observe_application_event(app, method, &message["params"]);
                if context_changed || matches!(method, "plugins.lifecycle" | "settings") {
                    let handle = app.clone();
                    tauri::async_runtime::spawn(async move {
                        windows_events(&handle, &message, context_changed).await;
                    });
                }
            }
            Some("request") => {
                let handle = app.clone();
                let client = client.clone();
                tauri::async_runtime::spawn(async move {
                    let result = host_request(&handle, &message).await;
                    let mut reply = json!({"kind":"response","id":message["id"]});
                    match result {
                        Ok(value) => reply["result"] = value,
                        Err(error) => reply["error"] = json!(error),
                    };
                    let _ = client.send(reply).await;
                });
            }
            _ => {}
        }
    }
    app.state::<Host>()
        .fail("Core disconnected; the request was not replayed".into());
    for window in app.webview_windows().values() {
        let _ = window.set_content_protected(false);
    }
    if app.state::<Host>().ocr_capture_visible.lock().unwrap().take().unwrap_or(false) {
        let _ = crate::windows::show_main(app);
    }
    crate::tray::core_event(app, "disconnected", &Value::Null);
    let exit = app
        .state::<Host>()
        .child
        .lock()
        .unwrap()
        .as_mut()
        .and_then(|child| child.try_wait().ok().flatten());
    let normal = exit.as_ref().is_some_and(|status| status.success());
    app.state::<crate::logging::LogStore>().record(json!({
        "level":if normal {"INFO"} else {"ERROR"},"module":"system","event":"core.disconnected",
        "details":{"process":"core","exit_code":exit.and_then(|status|status.code()),"result":if normal {"completed"} else {"failed"}}}));
    for (_, pending) in client.pending.lock().await.drain() {
        let _ = pending.send(Err("Core disconnected; the request was not replayed".into()));
    }
    let _ = app.emit("core-event", json!({"method":"disconnected","params":{}}));
    Ok(())
}

async fn windows_events(app: &tauri::AppHandle, message: &Value, context_changed: bool) {
    if app.state::<Host>().is_closing() { return; }
    if message["method"] == "plugins.lifecycle" && message["params"]["state"] != "ready" {
        crate::windows::close_plugin_windows(app, message["params"]["plugin_id"].as_str());
    }
    if message["method"] == "settings" {
        if message["params"]["fields"].get("ui_language").is_some() {
            let host = app.state::<Host>();
            let _sync = host.locale_sync.lock().await;
            if !host.is_closing() {
                if let Ok(locale) = host.call("__desktop.locale", json!({})).await {
                    if !host.is_closing() {
                        crate::tray::core_event(app, "locale", &locale);
                        let event = json!({"method":"locale","params":locale});
                        for label in ["main", "workbench"] {
                            let _ = app.emit_to(label, "core-event", &event);
                        }
                    }
                }
            }
        }
        if let Some(ids) = message["params"]["changed_plugins"].as_array() {
            for id in ids {
                crate::windows::close_plugin_windows(app, id.as_str());
            }
        }
    }
    if context_changed {
        crate::windows::sync_plugin_context(app).await;
    }
}

async fn host_request(app: &tauri::AppHandle, message: &Value) -> Result<Value, String> {
    match message["method"].as_str() {
        Some("plugins.prepare") => crate::windows::prepare_plugin(app,
            message["params"]["plugin_id"].as_str().ok_or("Plugin ID missing")?).await,
        Some("ocr.capture.begin") => {
            let main = app.get_webview_window("main");
            let visible = main.as_ref().is_some_and(|w|
                w.is_visible().unwrap_or(false) && !w.is_minimized().unwrap_or(false));
            let state = app.state::<Host>();
            *state.ocr_capture_visible.lock().unwrap() = Some(visible);
            for window in app.webview_windows().values() {
                window.set_content_protected(true).map_err(|e| e.to_string())?;
            }
            if let Some(window) = main {
                if visible { window.minimize().map_err(|e| e.to_string())?; }
            }
            Ok(json!([std::process::id()]))
        }
        Some("ocr.capture.finish") => {
            let end = message["params"]["end"].as_bool().unwrap_or(false);
            let restore = message["params"]["restore"].as_bool().unwrap_or(false);
            // Restoration belongs to this selection only. Accepting a region or
            // closing OCR must not retain a previous selection's visibility.
            let visible = app.state::<Host>()
                .ocr_capture_visible.lock().unwrap().take().unwrap_or(false);
            if end {
                for window in app.webview_windows().values() {
                    window.set_content_protected(false).map_err(|e| e.to_string())?;
                }
            }
            if visible && restore {
                crate::windows::show_main(app)?;
            }
            Ok(Value::Null)
        }
        Some("ui.choose_file") => {
            let handle = app.clone();
            let params = message["params"].clone();
            tokio::task::spawn_blocking(move || {
                let mut dialog = handle
                    .dialog()
                    .file()
                    .set_title(params["title"].as_str().unwrap_or("RenpyLens"));
                let filter=params["filter"].as_str().unwrap_or("");
                let extensions:Vec<_>=filter.split("*.").skip(1)
                    .filter_map(|part|part.split(|c:char|!c.is_ascii_alphanumeric()).next())
                    .filter(|part|!part.is_empty()).collect();
                if !extensions.is_empty() {dialog=dialog.add_filter(filter,&extensions);}
                let path = if params["save"].as_bool().unwrap_or(false) {
                    dialog.blocking_save_file()
                } else {
                    dialog.blocking_pick_file()
                };
                json!(path
                    .and_then(|p| p.into_path().ok())
                    .map(|p| p.to_string_lossy().into_owned())
                    .unwrap_or_default())
            })
            .await
            .map_err(|e| e.to_string())
        }
        Some("workbench.locate") => crate::windows::locate(app, message["params"].clone()),
        Some("main.show") => {
            crate::windows::show_main(app)?;
            Ok(Value::Null)
        }
        Some("home.show") => {
            crate::windows::navigate_main(app, "home")?;
            Ok(Value::Null)
        }
        Some("ocr.settings") => {
            crate::windows::navigate_main(app, "ocr")?;
            Ok(Value::Null)
        }
        Some("workbench.show") => {
            crate::windows::show_workbench(app)?;
            Ok(Value::Null)
        }
        _ => Err("Unknown host operation".into()),
    }
}
