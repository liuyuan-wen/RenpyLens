//! Host-owned bounded journal. No core connection is required to read/export it.
use serde_json::{json, Value};
use std::{
    collections::{HashMap, VecDeque},
    fs::{self, OpenOptions},
    io::{BufRead, BufReader, Write},
    path::PathBuf,
    sync::{Arc, Condvar, Mutex},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
use tauri::{Emitter, Manager};
use tauri_plugin_dialog::DialogExt;

const MEMORY_BYTES: usize = 4 * 1024 * 1024;
const FILE_BYTES: u64 = 10 * 1024 * 1024;
const TOTAL_BYTES: u64 = 50 * 1024 * 1024;
const CAPTURE_BYTES: usize = 10 * 1024 * 1024;
const RETENTION_INTERVAL: Duration = Duration::from_secs(60);

fn priority(entry: &Value) -> u8 {
    match entry["level"].as_str().unwrap_or("INFO") {
        "ERROR" => 3,
        "WARNING" => 2,
        "INFO" => 1,
        _ => 0,
    }
}
const CATEGORIES: &[&str] = &[
    "system",
    "settings",
    "library",
    "game",
    "services",
    "translation",
    "tasks",
    "workbench",
    "desktop",
    "plugins",
    "storage",
    "network",
];

fn now() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs_f64()
}

#[cfg(test)]
mod tests {
    use super::*;
    struct Profile(PathBuf);
    impl Profile {
        fn new() -> Self {
            let path =
                std::env::temp_dir().join(format!("rl-journal-{:016x}", rand::random::<u64>()));
            fs::create_dir_all(&path).unwrap();
            Self(path)
        }
    }
    impl Drop for Profile {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn nested_credentials_and_unicode_headers_are_redacted() {
        let mut secrets = vec![];
        collect_secrets(
            &json!({"custom_openai_channels":[{"api_key":"nested-secret"}]}),
            false,
            &mut secrets,
        );
        let text = redact("日本語 İ Authorization: Bearer header-secret\nhttps://user:pass@example.test/a?key=url-secret nested-secret\n{\"Authorization\":\"Bearer quoted-secret\"}\nCookie: session=cookie-one; other=cookie-two", &secrets);
        for secret in [
            "header-secret",
            "user:pass",
            "url-secret",
            "nested-secret",
            "quoted-secret",
            "cookie-one",
            "cookie-two",
        ] {
            assert!(!text.contains(secret));
        }
        let mut object = json!({"headers":{"api-key":"unregistered-secret"}});
        sanitize(&mut object, &secrets);
        assert!(!object.to_string().contains("unregistered-secret"));
    }
    #[test]
    fn memory_and_pending_queues_are_bounded_and_errors_survive_debug_overload() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        store.capture(true);
        for _ in 0..10000 {
            store.event("DEBUG", "library", "candidate", &"x".repeat(32000));
        }
        store.event("ERROR", "storage", "failure", "important");
        let state = store.shared.0.lock().unwrap();
        assert!(state.rows.len() <= 2000 && state.bytes <= MEMORY_BYTES);
        assert!(state.pending.len() <= 512 && state.pending_bytes <= MEMORY_BYTES);
        assert!(state.pending.iter().any(|v| v["message"] == "important"));
        assert!(state.dropped > 0);
    }
    #[test]
    fn closing_batch_persists_dropped_count_with_a_new_session_entry_id() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        for _ in 0..520 {
            store.event("INFO", "system", "fixture", "queued");
        }
        let (batch, options) = {
            let mut state = store.shared.0.lock().unwrap();
            state.closing = true;
            assert_eq!(state.dropped, 8);
            (state.take_batch(&store.session), state.options.clone())
        };
        assert_eq!(batch.len(), 513);
        assert_eq!(batch.last().unwrap()["id"], 521);
        JournalWriter::default().write(&store, &batch, &options).unwrap();

        let reopened = LogStore::new(&profile.0);
        let mut exported = Vec::new();
        let summary = reopened.export_run(&mut exported, &store.session).unwrap();
        assert_eq!(summary["dropped_reported"], 8);
        assert_eq!(summary["last_retained_id"], 521);
        let batch_marker: Value = serde_json::from_slice(exported.split(|byte| *byte == b'\n')
            .filter(|line| !line.is_empty()).last().unwrap()).unwrap();
        assert_eq!(batch_marker["event"], "logs.dropped");
        assert_eq!(batch_marker["session_id"], store.session);
        assert_eq!(batch_marker["level"], "WARNING");
        assert!(batch_marker["time"].is_number());
    }
    #[test]
    fn body_and_summary_policy_does_not_suppress_warnings() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        store.record(
            json!({"level":"DEBUG","module":"translation","body":true,"message":"private"}),
        );
        store.configure(&json!({"log_diagnostics":true,"log_modules":["library"]}));
        store.event("DEBUG", "translation", "debug", "hidden");
        store.event("WARNING", "translation", "retry", "retry");
        let page = store.query(&json!({})).unwrap();
        assert_eq!(page["entries"].as_array().unwrap().len(), 1);
        assert_eq!(page["entries"][0]["level"], "WARNING");
        store.record(json!({"level":"ERROR","module":"plugins","body":true,"message":"private"}));
        let page = store.query(&json!({})).unwrap();
        assert_eq!(page["entries"][1]["details"]["body_omitted"], true);
        assert!(!page.to_string().contains("private"));
    }
    #[test]
    fn historical_queries_filter_and_page_by_id_without_a_core() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        fs::create_dir_all(&store.directory).unwrap();
        let session = "1000000000000-12345678";
        let path = store.directory.join(format!("{}-001.jsonl", session));
        let mut file = fs::File::create(path).unwrap();
        for id in 1..=10000 {
            writeln!(file, "{}", json!({"id":id,"time":0,"session_id":session,"level":"INFO","module":"settings","message":"saved"})).unwrap();
        }
        drop(file);
        let page = store.query(&json!({"session_id":session,"limit":200,"before_id":901,"modules":["settings"],"search":"saved"})).unwrap();
        assert_eq!(page["entries"][0]["id"], 701);
        assert_eq!(page["entries"][199]["id"], 900);
        assert_eq!(page["has_more"], true);
        let none = store
            .query(&json!({"session_id":session,"modules":[]}))
            .unwrap();
        assert!(none["entries"].as_array().unwrap().is_empty());
    }
    #[test]
    fn rotation_and_total_retention_preserve_the_active_file() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        let mut writer = JournalWriter::default();
        let entry = json!({"message":"x".repeat(60000)});
        for _ in 0..7 {
            writer
                .write(&store, &vec![entry.clone(); 180], &json!({}))
                .unwrap();
        }
        let files = store.files().unwrap();
        assert!(files.len() > 1);
        assert!(files
            .iter()
            .all(|p| p.metadata().unwrap().len() <= FILE_BYTES));
        assert!(
            files
                .iter()
                .map(|p| p.metadata().unwrap().len())
                .sum::<u64>()
                <= TOTAL_BYTES
        );
        let active = store.shared.0.lock().unwrap().active_file.clone().unwrap();
        store.prune(0, true).unwrap();
        assert!(active.exists());
    }
    #[test]
    fn normal_batches_do_not_scan_and_rotation_and_retention_deadline_do() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        let mut writer = JournalWriter::default();
        let options = json!({});
        let small = json!({"message":"short journal entry"});
        writer.write(&store, std::slice::from_ref(&small), &options).unwrap();
        let scans = || store.shared.0.lock().unwrap().directory_scans;
        assert_eq!(scans(), 1);
        for _ in 0..32 {
            writer.write(&store, std::slice::from_ref(&small), &options).unwrap();
        }
        assert_eq!(scans(), 1, "ordinary nonempty batches scanned the directory");
        for part in 1..=192 {
            fs::File::create(store.directory.join(format!("1000000000000-abcdef01-{part:03}.jsonl"))).unwrap();
        }
        for _ in 0..32 {
            writer.write(&store, std::slice::from_ref(&small), &options).unwrap();
        }
        assert_eq!(scans(), 1, "a large directory caused scans on ordinary batches");

        let block = json!({"message":"x".repeat(1024 * 1024)});
        let bytes = block.to_string().len() as u64 + 1;
        while writer.size + bytes <= FILE_BYTES {
            writer.write(&store, std::slice::from_ref(&block), &options).unwrap();
        }
        assert_eq!(scans(), 1);
        writer.write(&store, &[block], &options).unwrap();
        assert_eq!((writer.part, scans()), (2, 2));
        let total = writer.retained_bytes;
        assert!(writer.size <= FILE_BYTES && total <= TOTAL_BYTES);

        writer.last_cleanup -= RETENTION_INTERVAL;
        writer.write(&store, &[], &options).unwrap();
        assert_eq!(scans(), 3);
        assert_eq!(writer.retained_bytes, total);
    }

    #[test]
    fn incremental_byte_budget_prunes_the_oldest_part_without_needing_rotation() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        fs::create_dir_all(&store.directory).unwrap();
        let mut history = Vec::new();
        for part in 1..=5 {
            let path = store.directory.join(format!("1000000000000-12345678-{part:03}.jsonl"));
            let bytes = if part == 5 { FILE_BYTES - 1024 } else { FILE_BYTES };
            fs::File::create(&path).unwrap().set_len(bytes).unwrap();
            history.push(path);
        }
        let mut writer = JournalWriter::default();
        let options = json!({});
        writer.write(&store, &[json!({"message":"initial"})], &options).unwrap();
        assert!(history[0].exists());
        writer.write(&store, &[json!({"message":"x".repeat(1024)})], &options).unwrap();

        assert_eq!(writer.part, 1);
        assert_eq!(store.shared.0.lock().unwrap().directory_scans, 2);
        assert!(!history[0].exists());
        assert!(history[1..].iter().all(|path| path.exists()));
        assert!(writer.retained_bytes <= TOTAL_BYTES);
        assert_eq!(writer.retained_bytes, FILE_BYTES * 4 - 1024 + writer.size);
    }

    #[test]
    fn realtime_receivers_require_interest_and_focus_while_history_remains_available() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        assert!(store.log_receivers().is_empty());
        {
            let mut viewers = store.viewers.lock().unwrap();
            viewers.insert("main".into(), LogInterest { subscribed: true, focused: Some(false) });
            viewers.insert("workbench".into(), LogInterest { subscribed: false, focused: Some(true) });
        }
        store.event("ERROR", "system", "example.failed", "saved while hidden");
        assert!(store.log_receivers().is_empty());
        assert_eq!(store.query(&json!({})).unwrap()["entries"][0]["event"], "example.failed");
        {
            store.viewers.lock().unwrap().get_mut("main").unwrap().focused = Some(true);
        }
        assert_eq!(store.log_receivers(), ["main"]);
    }
    #[test]
    fn cleanup_only_removes_owned_history_and_age_retention_works() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        fs::create_dir_all(&store.directory).unwrap();
        let history = store.directory.join("1000000000000-12345678-001.jsonl");
        let file = fs::File::create(&history).unwrap();
        file.set_times(fs::FileTimes::new().set_modified(UNIX_EPOCH + Duration::from_secs(1000)))
            .unwrap();
        drop(file);
        let unrelated = store.directory.join("user-data.jsonl");
        fs::write(&unrelated, "keep").unwrap();
        store.prune(7, false).unwrap();
        assert!(!history.exists());
        assert!(unrelated.exists());
    }
    #[test]
    fn file_failure_does_not_remove_the_memory_record() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        fs::write(&store.directory, "not a directory").unwrap();
        store.event("INFO", "system", "test", "retained");
        let page = store.query(&json!({})).unwrap();
        assert!(JournalWriter::default()
            .write(&store, page["entries"].as_array().unwrap(), &json!({}))
            .is_err());
        assert_eq!(
            store.query(&json!({})).unwrap()["entries"][0]["message"],
            "retained"
        );
    }
    #[test]
    fn escaped_body_is_bounded_after_json_serialization() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        store.capture(true);
        store.record(json!({"level":"DEBUG","module":"translation","body":true,"message":"\0".repeat(100000)}));
        let page = store.query(&json!({})).unwrap();
        let bodies = page["entries"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|row| row["body"] == true)
            .collect::<Vec<_>>();
        assert!(bodies.iter().all(|row| row.to_string().len() <= 65536));
        assert!(bodies
            .iter()
            .all(|row| row["message"].to_string().len() <= 32768));
        assert_eq!(
            bodies
                .iter()
                .map(|row| row["message"].as_str().unwrap())
                .collect::<String>(),
            "\0".repeat(100000)
        );
        assert!(bodies
            .iter()
            .all(|row| row["details"]["truncated"].is_null()));
    }
    #[test]
    fn temporary_capture_expires_and_does_not_survive_restart_or_legacy_preferences() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        store.configure(&json!({"log_diagnostics":true,"log_model_body":true}));
        assert_eq!(store.status()["active"], false);
        store.capture(true);
        store.shared.0.lock().unwrap().capture_until =
            Some(Instant::now() - Duration::from_secs(1));
        assert_eq!(store.status()["active"], false);
        store.record(json!({"level":"DEBUG","body":true,"message":"late body"}));
        let rows = store.query(&json!({})).unwrap();
        assert!(!rows.to_string().contains("late body"));
        assert!(rows["entries"]
            .as_array()
            .unwrap()
            .iter()
            .any(|row| row["details"]["reason"] == "expired"));
        store.capture(true);
        assert_eq!(LogStore::new(&profile.0).status()["active"], false);
        store.capture(false);
        assert_eq!(store.status()["active"], false);
    }
    #[test]
    fn capture_budget_ends_collection_and_marks_incomplete_body() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        store.capture(true);
        store.shared.0.lock().unwrap().capture_bytes = CAPTURE_BYTES - 1;
        store.record(
            json!({"level":"DEBUG","module":"translation","body":true,"message":"over budget"}),
        );
        assert_eq!(store.status()["active"], false);
        let rows = store.query(&json!({})).unwrap();
        let last = rows["entries"].as_array().unwrap().last().unwrap();
        assert_eq!(last["details"]["reason"], "capture_limit");
        assert_eq!(last["details"]["truncated"], true);
        assert!(store.shared.0.lock().unwrap().capture_dirty);
    }
    #[test]
    fn info_overload_retains_error_and_same_priority_keeps_latest() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        store.event("ERROR", "translation", "failed", "important");
        for i in 0..1000 {
            store.event("INFO", "translation", "progress", &i.to_string());
        }
        let state = store.shared.0.lock().unwrap();
        assert!(state
            .pending
            .iter()
            .any(|row| row["message"] == "important"));
        assert!(state.pending.iter().any(|row| row["message"] == "999"));
        assert_eq!(state.pending.len(), 512);
        assert!(state.total_dropped > 0);
    }
    #[test]
    fn diagnostic_export_contains_selected_and_previous_runs_with_retention_metadata() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        fs::create_dir_all(&store.directory).unwrap();
        for (session, marker) in [
            ("1000000000001-12345678", "too old"),
            ("1000000000002-12345678", "previous"),
        ] {
            fs::write(
                store.directory.join(format!("{session}-001.jsonl")),
                json!({"id":1,"session_id":session,"message":marker,"level":"INFO","module":"game"})
                    .to_string() + "\n",
            )
            .unwrap();
        }
        store.event("INFO", "translation", "saved", "current");
        store.record(json!({"level":"WARNING","event":"logs.dropped","details":{"count":4}}));
        let mut output = vec![];
        store
            .export_diagnostics(&mut output, "", json!({"available":false}))
            .unwrap();
        let text = String::from_utf8(output).unwrap();
        let rows = text
            .lines()
            .map(|line| serde_json::from_str::<Value>(line).unwrap())
            .collect::<Vec<_>>();
        assert_eq!(
            rows[0]["sessions"],
            json!(["1000000000002-12345678", store.session])
        );
        assert!(text.contains("previous") && text.contains("current") && !text.contains("too old"));
        assert_eq!(rows.last().unwrap()["details"]["dropped_reported"], 4);
        assert_eq!(rows.last().unwrap()["details"]["retained_only"], true);
        assert!(!rows[0]["export_environment"]["version"].is_null());
    }
    #[test]
    fn disabled_or_unavailable_file_logging_still_exports_memory() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        store.configure(&json!({"log_to_file":false,"log_retention_days":14}));
        fs::write(&store.directory, "broken path").unwrap();
        store.event("ERROR", "translation", "failed", "memory event");
        let mut output = vec![];
        store
            .export_diagnostics(&mut output, "", json!({"available":false}))
            .unwrap();
        let text = String::from_utf8(output).unwrap();
        assert!(text.contains("memory event"));
        assert_eq!(store.status()["log_to_file"], false);
        assert_eq!(store.status()["log_retention_days"], 14);
    }
    #[test]
    fn panic_boundary_keeps_location_without_panic_message() {
        let profile = Profile::new();
        let store = LogStore::new(&profile.0);
        let previous = std::panic::take_hook();
        store.install_panic_hook();
        let result = std::panic::catch_unwind(|| panic!("private panic body"));
        std::panic::set_hook(previous);
        assert!(result.is_err());
        let page = store.query(&json!({})).unwrap();
        assert!(!page.to_string().contains("private panic body"));
        assert_eq!(page["entries"][0]["details"]["error_type"], "RustPanic");
        assert!(
            page["entries"][0]["details"]["locations"][0]["line"]
                .as_u64()
                .unwrap()
                > 0
        );
    }
}
fn sensitive(key: &str) -> bool {
    let key = key.to_lowercase();
    [
        "api_key",
        "api-key",
        "apikey",
        "password",
        "secret",
        "token",
        "authorization",
        "cookie",
        "credential",
    ]
    .iter()
    .any(|s| key.contains(s))
}
fn collect_secrets(value: &Value, secret: bool, output: &mut Vec<String>) {
    match value {
        Value::Object(map) => {
            for (key, value) in map {
                collect_secrets(value, secret || sensitive(key), output);
            }
        }
        Value::Array(items) => {
            for value in items {
                collect_secrets(value, secret, output);
            }
        }
        Value::String(text) if secret && !text.is_empty() => {
            if !output.contains(text) {
                output.push(text.clone());
            }
        }
        _ => {}
    }
}
fn redact(text: &str, secrets: &[String]) -> String {
    let mut text = text.to_owned();
    for secret in secrets {
        text = text.replace(secret, "[redacted]");
    }
    // Strip URL userinfo, query credentials and common header forms, including
    // unregistered credentials from native errors and plugin messages.
    for scheme in ["https://", "http://"] {
        let mut offset = 0;
        while let Some(index) = text[offset..].find(scheme) {
            let start = offset + index + scheme.len();
            let end = text[start..]
                .find(['/', ' ', '\n', '"'])
                .map(|v| start + v)
                .unwrap_or(text.len());
            if let Some(at) = text[start..end].rfind('@') {
                text.replace_range(start..start + at, "[redacted]");
            }
            offset = start.min(text.len());
        }
    }
    for marker in [
        "authorization",
        "cookie",
        "api_key",
        "api-key",
        "password",
        "access_token",
        "token",
        "secret",
        "key",
    ] {
        let mut offset = 0;
        loop {
            let lower = text.to_ascii_lowercase();
            let Some(index) = lower[offset..].find(marker) else {
                break;
            };
            let end = offset + index + marker.len();
            let tail = &text[end..];
            let skip = tail.len() - tail.trim_start_matches([' ', '"', '\'']).len();
            let separator = end + skip;
            if matches!(text.as_bytes().get(separator), Some(b':') | Some(b'=')) {
                let raw_start = separator + 1;
                let start = raw_start + text[raw_start..].len()
                    - text[raw_start..].trim_start_matches([' ', '"', '\'']).len();
                let stop = text[start..]
                    .find(|c| {
                        if marker == "cookie" {
                            matches!(c, '\n' | '\r' | '"' | '\'')
                        } else {
                            matches!(c, '\n' | '\r' | ',' | ';' | '}' | '&' | '"' | '\'')
                        }
                    })
                    .map(|v| start + v)
                    .unwrap_or(text.len());
                text.replace_range(start..stop, "[redacted]");
                offset = start + "[redacted]".len();
            } else {
                offset = end;
            }
            if offset >= text.len() {
                break;
            }
        }
    }
    text
}
fn sanitize(value: &mut Value, secrets: &[String]) {
    match value {
        Value::Object(map) => {
            for (key, value) in map {
                if sensitive(key) && !value.is_number() && !value.is_boolean() {
                    *value = json!("[modified]");
                } else {
                    sanitize(value, secrets);
                }
            }
        }
        Value::Array(items) => {
            for value in items {
                sanitize(value, secrets);
            }
        }
        Value::String(text) => *text = redact(text, secrets),
        _ => {}
    }
}

fn collect_plugin_passwords(profile: &std::path::Path, values: &Value, output: &mut Vec<String>) {
    let Some(plugins) = values["plugins"].as_object() else {
        return;
    };
    let Ok(paths) = fs::read_dir(profile.join("plugins")) else {
        return;
    };
    for path in paths.flatten() {
        let Ok(data) = fs::read(path.path().join("plugin.json")) else {
            continue;
        };
        let Ok(manifest) = serde_json::from_slice::<Value>(&data) else {
            continue;
        };
        let Some(id) = manifest["id"].as_str() else {
            continue;
        };
        let Some(configuration) = plugins.get(id) else {
            continue;
        };
        if let Some(fields) = manifest["settings"].as_array() {
            for field in fields {
                if field["type"] == "password" {
                    if let Some(key) = field["id"].as_str() {
                        collect_secrets(&configuration["settings"][key], true, output);
                        collect_secrets(&field["default"], true, output);
                    }
                }
            }
        }
    }
}

struct JournalWriter {
    file: Option<fs::File>,
    part: u32,
    size: u64,
    retained_bytes: u64,
    last_cleanup: Instant,
}
impl Default for JournalWriter {
    fn default() -> Self {
        Self { file: None, part: 0, size: 0, retained_bytes: 0, last_cleanup: Instant::now() }
    }
}
impl JournalWriter {
    fn write(&mut self, store: &LogStore, batch: &[Value], options: &Value) -> std::io::Result<()> {
        let mut opened_part = false;
        for entry in batch {
            let data = entry.to_string() + "\n";
            let bytes = data.len() as u64;
            if self.file.is_none() || self.size + bytes > FILE_BYTES {
                if let Some(mut previous) = self.file.take() {
                    previous.flush()?;
                } else {
                    fs::create_dir_all(&store.directory)?;
                }
                self.part += 1;
                let path = store
                    .directory
                    .join(format!("{}-{:03}.jsonl", store.session, self.part));
                self.file = Some(OpenOptions::new().create(true).append(true).open(&path)?);
                store.shared.0.lock().unwrap().active_file = Some(path);
                self.size = 0;
                opened_part = true;
            }
            self.file.as_mut().unwrap().write_all(data.as_bytes())?;
            self.size += bytes;
            self.retained_bytes += bytes;
        }
        if let Some(file) = self.file.as_mut().filter(|_| !batch.is_empty()) {
            file.flush()?;
        }
        if opened_part || self.retained_bytes > TOTAL_BYTES || self.last_cleanup.elapsed() >= RETENTION_INTERVAL {
            self.retained_bytes = store.prune(options["log_retention_days"].as_u64().unwrap_or(3), false)?;
            self.last_cleanup = Instant::now();
        }
        Ok(())
    }
}

struct State {
    rows: VecDeque<(Value, usize)>,
    bytes: usize,
    next: u64,
    pending: VecDeque<Value>,
    pending_bytes: usize,
    capture_until: Option<Instant>,
    capture_expires_at: f64,
    capture_id: String,
    capture_bytes: usize,
    capture_dirty: bool,
    capture_version: u64,
    total_dropped: u64,
    write_failed: bool,
    latest_snapshot: Value,
    dropped: u64,
    closing: bool,
    done: bool,
    options: Value,
    secrets: Vec<String>,
    active_file: Option<PathBuf>,
    #[cfg(test)]
    directory_scans: usize,
}

impl State {
    fn remember(&mut self, entry: &Value, size: usize) {
        self.next += 1;
        self.bytes += size;
        self.rows.push_back((entry.clone(), size));
        while self.rows.len() > 2000 || self.bytes > MEMORY_BYTES {
            if let Some((_, size)) = self.rows.pop_front() {
                self.bytes -= size;
            }
        }
    }

    fn take_batch(&mut self, session: &str) -> Vec<Value> {
        let mut batch = self.pending.drain(..).collect::<Vec<_>>();
        self.pending_bytes = 0;
        let dropped = std::mem::take(&mut self.dropped);
        if dropped > 0 {
            let entry = json!({"id":self.next + 1,"time":now(),"session_id":session,
                "level":"WARNING","module":"system","event":"logs.dropped",
                "message":"","details":{"count":dropped}});
            self.remember(&entry, entry.to_string().len());
            batch.push(entry);
        }
        batch
    }
}

#[derive(Default)]
struct LogInterest {
    subscribed: bool,
    focused: Option<bool>,
}

impl LogInterest {
    fn receives_batches(&self) -> bool {
        self.subscribed && self.focused == Some(true)
    }
}

#[derive(Clone)]
pub struct LogStore {
    shared: Arc<(Mutex<State>, Condvar)>,
    viewers: Arc<Mutex<HashMap<String, LogInterest>>>,
    pub directory: PathBuf,
    session: String,
}
impl LogStore {
    pub fn new(profile: &std::path::Path) -> Self {
        let options = fs::read(profile.join("config.json"))
            .ok()
            .and_then(|v| serde_json::from_slice::<Value>(&v).ok())
            .filter(Value::is_object)
            .unwrap_or(json!({}));
        let mut secrets = vec![];
        collect_secrets(&options, false, &mut secrets);
        collect_plugin_passwords(profile, &options, &mut secrets);
        secrets.sort_by_key(|v| std::cmp::Reverse(v.len()));
        Self {
            directory: profile.join("logs"),
            viewers: Arc::new(Mutex::new(HashMap::new())),
            session: format!(
                "{:013}-{:08x}",
                (now() * 1000.) as u64,
                rand::random::<u32>()
            ),
            shared: Arc::new((
                Mutex::new(State {
                    rows: VecDeque::new(),
                    bytes: 0,
                    next: 0,
                    pending: VecDeque::new(),
                    dropped: 0,
                    closing: false,
                    done: false,
                    options,
                    secrets,
                    active_file: None,
                    #[cfg(test)]
                    directory_scans: 0,
                    pending_bytes: 0,
                    capture_until: None,
                    capture_expires_at: 0.,
                    capture_id: String::new(),
                    capture_bytes: 0,
                    capture_dirty: false,
                    capture_version: 0,
                    total_dropped: 0,
                    write_failed: false,
                    latest_snapshot: Value::Null,
                }),
                Condvar::new(),
            )),
        }
    }
    pub fn configure(&self, fields: &Value) {
        let mut state = self.shared.0.lock().unwrap();
        collect_secrets(fields, false, &mut state.secrets);
        collect_plugin_passwords(self.directory.parent().unwrap(), fields, &mut state.secrets);
        state.secrets.sort_by_key(|v| std::cmp::Reverse(v.len()));
        if let Some(fields) = fields.as_object() {
            for (key, value) in fields {
                state.options[key] = value.clone();
            }
        }
    }
    pub fn event(&self, level: &str, module: &str, event: &str, message: &str) {
        self.record(
            json!({"level":level,"module":module,"event":event,"message":message,"source":"host"}),
        );
    }
    pub fn install_panic_hook(&self) {
        let store = self.clone();
        std::panic::set_hook(Box::new(move |info| {
            let locations = info.location().map(|location|json!([{
                "file":std::path::Path::new(location.file()).file_name().and_then(|name|name.to_str()),
                "line":location.line(),"function":"panic"}])).unwrap_or(json!([]));
            let entry = json!({"level":"ERROR","module":"system","event":"process.uncaught",
                "source":"host","details":{"error_type":"RustPanic","locations":locations}});
            if store.shared.0.try_lock().is_err() {
                eprintln!("RENPYLENS_DIAGNOSTIC {}", entry);
            } else {
                store.record(entry);
            }
        }));
    }
    fn expire_capture(&self) -> bool {
        let expired = {
            let mut state = self.shared.0.lock().unwrap();
            if state
                .capture_until
                .is_some_and(|until| Instant::now() >= until)
            {
                state.capture_until = None;
                state.capture_expires_at = 0.;
                state.capture_dirty = true;
                state.capture_version += 1;
                true
            } else {
                false
            }
        };
        if expired {
            self.record(json!({"level":"INFO","module":"system","event":"logs.capture_stopped","details":{"reason":"expired"}}));
        }
        expired
    }
    pub fn status(&self) -> Value {
        self.expire_capture();
        let state = self.shared.0.lock().unwrap();
        json!({"session_id":self.session,"active":state.capture_until.is_some(),
            "expires_at":state.capture_expires_at,"capture_id":state.capture_id,
            "capture_bytes":state.capture_bytes,"capture_limit":CAPTURE_BYTES,
            "capture_version":state.capture_version,
            "dropped":state.total_dropped,"write_failed":state.write_failed,
            "log_to_file":state.options["log_to_file"].as_bool().unwrap_or(true),
            "log_retention_days":state.options["log_retention_days"].as_u64().unwrap_or(3)})
    }
    fn capture(&self, enabled: bool) -> Value {
        {
            let mut state = self.shared.0.lock().unwrap();
            state.capture_until = enabled.then(|| Instant::now() + Duration::from_secs(600));
            state.capture_expires_at = if enabled { now() + 600. } else { 0. };
            state.capture_dirty = true;
            state.capture_version += 1;
            if enabled {
                state.capture_id = format!("{:016x}", rand::random::<u64>());
                state.capture_bytes = 0;
            }
        }
        self.event(
            "INFO",
            "system",
            if enabled {
                "logs.capture_started"
            } else {
                "logs.capture_stopped"
            },
            "",
        );
        self.status()
    }
    pub fn record(&self, mut entry: Value) {
        self.expire_capture();
        let mut state = self.shared.0.lock().unwrap();
        if !entry.is_object() || state.closing {
            return;
        }
        if !entry["details"].is_object() {
            entry["details"] = json!({});
        }
        let debug = entry["level"] == "DEBUG";
        let diagnostic = state.capture_until.is_some();
        if debug && !diagnostic {
            return;
        }
        if entry["body"] == true && !diagnostic {
            if entry["level"] != "WARNING" && entry["level"] != "ERROR" {
                return;
            }
            entry["message"] = json!("");
            entry["details"]["body_omitted"] = json!(true);
            entry["body"] = json!(false);
        }
        if entry["summary"] == true && !diagnostic {
            if entry["level"] != "WARNING" && entry["level"] != "ERROR" {
                return;
            }
            entry["message"] = json!("");
            entry["details"]["body_omitted"] = json!(true);
            entry["summary"] = json!(false);
        }
        entry["id"] = json!(state.next + 1);
        entry["session_id"] = json!(self.session);
        if !entry["time"].is_number() {
            entry["time"] = json!(now());
        }
        if !entry["level"].is_string() {
            entry["level"] = json!("INFO");
        }
        if !CATEGORIES.contains(&entry["module"].as_str().unwrap_or("")) {
            entry["module"] = json!("system");
        }
        sanitize(&mut entry, &state.secrets);
        if entry["body"] == true || entry["summary"] == true {
            // Split after redaction, so a credential never straddles fragments.
            // Six JSON bytes per character is the worst case for escaped controls.
            let text = entry["message"].as_str().unwrap_or("");
            if text.chars().count() > 5461 {
                let chars = text.chars().collect::<Vec<_>>();
                let count = chars.len().div_ceil(5461);
                drop(state);
                for (index, chunk) in chars.chunks(5461).enumerate() {
                    let mut fragment = entry.clone();
                    fragment["message"] = json!(chunk.iter().collect::<String>());
                    if !fragment["details"].is_object() {
                        fragment["details"] = json!({});
                    }
                    fragment["details"]["part"] = json!(index);
                    fragment["details"]["parts"] = json!(count);
                    self.record(fragment);
                }
                return;
            }
        }
        if entry["body"] == true || entry["summary"] == true {
            entry["details"]["capture_id"] = json!(state.capture_id);
            if entry["details"]["part"].is_null() {
                entry["details"]["part"] = json!(0);
            }
            if entry["details"]["parts"].is_null() {
                entry["details"]["parts"] = json!(1);
            }
            if entry["details"]["content_type"].is_null() {
                entry["details"]["content_type"] = entry["event"].clone();
            }
            let size = entry.to_string().len();
            if state.capture_bytes + size > CAPTURE_BYTES {
                state.capture_until = None;
                state.capture_expires_at = 0.;
                state.capture_dirty = true;
                state.capture_version += 1;
                drop(state);
                self.record(
                    json!({"level":"WARNING","module":"system","event":"logs.capture_stopped",
                    "message":"","details":{"reason":"capture_limit","truncated":true}}),
                );
                return;
            }
            state.capture_bytes += size;
        }
        if entry.to_string().len() > 65536 {
            let text = entry["message"].as_str().unwrap_or("");
            entry["message"] = json!(text.chars().take(8192).collect::<String>() + "… [truncated]");
            entry["details"] = json!({"truncated":true});
        }
        let entry_size = entry.to_string().len();
        while state.pending.len() >= 512 || state.pending_bytes + entry_size > MEMORY_BYTES {
            let index = state
                .pending
                .iter()
                .enumerate()
                .min_by_key(|(_, value)| priority(value))
                .map(|(index, _)| index)
                .unwrap();
            if priority(&state.pending[index]) > priority(&entry) {
                state.dropped += 1;
                state.total_dropped += 1;
                return;
            }
            if let Some(removed) = state.pending.remove(index) {
                state.pending_bytes -= removed.to_string().len();
            }
            state.dropped += 1;
            state.total_dropped += 1;
        }
        if entry["event"] == "diagnostics.snapshot" {
            state.latest_snapshot = entry["details"].clone();
        }
        state.remember(&entry, entry_size);
        state.pending.push_back(entry);
        state.pending_bytes += entry_size;
        self.shared.1.notify_one();
    }
    pub fn start(&self, app: tauri::AppHandle) {
        let store = self.clone();
        std::thread::Builder::new()
            .name("log-journal".into())
            .spawn(move || {
                let mut writer = JournalWriter::default();
                let mut warned = false;
                loop {
                    store.expire_capture();
                    let capture_changed =
                        std::mem::take(&mut store.shared.0.lock().unwrap().capture_dirty);
                    if capture_changed {
                        let handle = app.clone();
                        let status = store.status();
                        tauri::async_runtime::spawn(async move {
                            handle
                                .state::<crate::runtime::Host>()
                                .sync_capture(status)
                                .await;
                        });
                    }
                    let (batch, options, closing) = {
                        let state = store.shared.0.lock().unwrap();
                        let mut state = store
                            .shared
                            .1
                            .wait_timeout_while(state, Duration::from_secs(1), |s| {
                                s.pending.is_empty() && !s.closing
                            })
                            .unwrap()
                            .0;
                        if !state.closing && !state.pending.is_empty() {
                            state = store
                                .shared
                                .1
                                .wait_timeout_while(state, Duration::from_millis(100), |s| {
                                    !s.closing
                                })
                                .unwrap()
                                .0;
                        }
                        (state.take_batch(&store.session), state.options.clone(), state.closing)
                    };
                    if options["log_to_file"].as_bool().unwrap_or(true) {
                        let result = writer.write(&store, &batch, &options);
                        // An idle tick without I/O cannot confirm recovery.
                        if result.is_err() || !batch.is_empty() {
                            store.shared.0.lock().unwrap().write_failed = result.is_err();
                        }
                        if result.is_err() && !warned {
                            let error = result.as_ref().unwrap_err();
                            warned = true;
                            writer.file = None;
                            store.record(json!({"level":"WARNING","module":"storage","event":"logs.write_failed",
                                "details":{"error_type":"IOError","system_code":error.raw_os_error(),
                                    "locations":[{"file":"logging.rs","function":"JournalWriter::write","line":line!()}]}}));
                        }
                    } else {
                        writer.file = None;
                    }
                    if !batch.is_empty() && !closing && !app.state::<crate::runtime::Host>().is_closing() {
                        store.emit_batch(&app, batch);
                    }
                    if closing {
                        break;
                    }
                }
                let mut state = store.shared.0.lock().unwrap();
                state.done = true;
                store.shared.1.notify_all();
            })
            .expect("Unable to start log writer");
    }
    pub fn close(&self) {
        let mut state = self.shared.0.lock().unwrap();
        state.closing = true;
        self.shared.1.notify_all();
        let _ = self
            .shared
            .1
            .wait_timeout_while(state, Duration::from_secs(2), |s| !s.done);
    }
    fn watch_window(&self, window: &tauri::WebviewWindow, active: bool) -> Result<(), String> {
        let label = window.label().to_owned();
        {
            let mut viewers = self.viewers.lock().unwrap();
            if let Some(interest) = viewers.get_mut(&label) {
                interest.subscribed = active;
                return Ok(());
            }
            if !active {
                return Ok(());
            }
            viewers.insert(label.clone(), LogInterest::default());
        }
        let viewers = self.viewers.clone();
        let watched = label.clone();
        window.on_window_event(move |event| {
            let mut viewers = viewers.lock().unwrap();
            match event {
                tauri::WindowEvent::Focused(focused) => {
                    if let Some(interest) = viewers.get_mut(&watched) {
                        interest.focused = Some(*focused);
                    }
                }
                tauri::WindowEvent::Destroyed => {
                    viewers.remove(&watched);
                }
                _ => {}
            }
        });
        let visible = window.is_visible().map_err(|error| error.to_string())?;
        let focused = visible && window.is_focused().map_err(|error| error.to_string())?;
        if let Some(interest) = self.viewers.lock().unwrap().get_mut(&label) {
            interest.focused.get_or_insert(focused);
            interest.subscribed = true;
        }
        Ok(())
    }
    fn emit_batch(&self, app: &tauri::AppHandle, batch: Vec<Value>) {
        let labels = self.log_receivers();
        if labels.is_empty() {
            return;
        }
        let event = json!({"method":"log_batch","params":batch});
        for label in labels {
            let _ = app.emit_to(label.as_str(), "core-event", &event);
        }
    }
    fn log_receivers(&self) -> Vec<String> {
        self.viewers.lock().unwrap().iter()
            .filter(|(_, interest)| interest.receives_batches())
            .map(|(label, _)| label.clone()).collect()
    }
    fn files(&self) -> std::io::Result<Vec<PathBuf>> {
        if !self.directory.is_dir() {
            return Ok(vec![]);
        }
        #[cfg(test)]
        { self.shared.0.lock().unwrap().directory_scans += 1; }
        let mut files = fs::read_dir(&self.directory)?
            .filter_map(Result::ok)
            .map(|v| v.path())
            .filter(|v| {
                v.extension().is_some_and(|v| v == "jsonl") && Self::file_session(v).is_some()
            })
            .collect::<Vec<_>>();
        files.sort_by_key(|path| {
            (
                Self::file_session(path),
                path.file_stem()
                    .and_then(|s| s.to_str())
                    .and_then(|s| s.rsplit_once('-'))
                    .and_then(|(_, p)| p.parse::<u32>().ok()),
            )
        });
        Ok(files)
    }
    fn file_session(path: &std::path::Path) -> Option<String> {
        let stem = path.file_stem()?.to_str()?;
        let (session, part) = stem.rsplit_once('-')?;
        if session.len() != 22
            || session.as_bytes()[13] != b'-'
            || part.parse::<u32>().is_err()
            || !session[..13].chars().all(|c| c.is_ascii_digit())
            || !session[14..].chars().all(|c| c.is_ascii_hexdigit())
        {
            return None;
        }
        Some(session.into())
    }
    fn prune(&self, days: u64, all: bool) -> std::io::Result<u64> {
        let mut files = Vec::new();
        let mut total = 0;
        for path in self.files()? {
            match path.metadata() {
                Ok(metadata) if metadata.is_file() => {
                    total += metadata.len();
                    files.push((path, metadata));
                }
                Ok(_) => {}
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
                Err(error) => return Err(error),
            }
        }
        let active = self.shared.0.lock().unwrap().active_file.clone();
        for (path, metadata) in files {
            // During rotation only the latest part is active; history cleanup
            // intentionally preserves the entire current run.
            if active.as_ref() == Some(&path)
                || (all && Self::file_session(&path).as_deref() == Some(&self.session))
            {
                continue;
            }
            let age = metadata.modified()?.elapsed().unwrap_or_default().as_secs();
            if all || age > days.saturating_mul(86400) || total > TOTAL_BYTES {
                match fs::remove_file(path) {
                    Ok(()) => {}
                    Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
                    Err(error) => return Err(error),
                }
                total = total.saturating_sub(metadata.len());
            }
        }
        Ok(total)
    }
    pub fn sessions(&self) -> Result<Value, String> {
        let mut runs = vec![self.session.clone()];
        for path in self.files().map_err(|e| e.to_string())? {
            if let Some(session) = Self::file_session(&path) {
                if !runs.contains(&session) {
                    runs.push(session);
                }
            }
        }
        runs.sort_by(|a, b| b.cmp(a));
        Ok(json!(runs
            .into_iter()
            .map(|id| json!({"id":id,"current":id==self.session}))
            .collect::<Vec<_>>()))
    }
    pub fn query(&self, params: &Value) -> Result<Value, String> {
        let session = params["session_id"]
            .as_str()
            .filter(|s| !s.is_empty())
            .unwrap_or(&self.session);
        let after = params["after_id"].as_u64().unwrap_or(0);
        let before = params["before_id"]
            .as_u64()
            .filter(|v| *v > 0)
            .unwrap_or(u64::MAX);
        let limit = params["limit"].as_u64().unwrap_or(2000).clamp(1, 2000) as usize;
        let search = params["search"].as_str().unwrap_or("").to_lowercase();
        let mut rows = VecDeque::new();
        let mut bytes = 0;
        let mut matched = 0;
        let mut accept = |entry: Value| {
            let id = entry["id"].as_u64().unwrap_or(0);
            if id <= after || id >= before {
                return;
            }
            if params["problems"] == true
                && entry["level"] != "WARNING"
                && entry["level"] != "ERROR"
            {
                return;
            }
            if params["level"]
                .as_str()
                .is_some_and(|l| !l.is_empty() && entry["level"] != l)
            {
                return;
            }
            if params["modules"]
                .as_array()
                .is_some_and(|m| !m.contains(&entry["module"]))
            {
                return;
            }
            if !search.is_empty() && !entry.to_string().to_lowercase().contains(&search) {
                return;
            }
            matched += 1;
            bytes += entry.to_string().len();
            rows.push_back(entry);
            while rows.len() > limit || bytes > MEMORY_BYTES {
                if let Some(row) = rows.pop_front() {
                    bytes -= row.to_string().len();
                }
            }
        };
        if session == self.session && before == u64::MAX && params["disk"] != true {
            for (entry, _) in &self.shared.0.lock().unwrap().rows {
                accept(entry.clone());
            }
        } else {
            let mut last = 0;
            for path in self.files().map_err(|e| e.to_string())? {
                if Self::file_session(&path).as_deref() != Some(session) {
                    continue;
                }
                let file = match fs::File::open(path) {
                    Ok(file) => file,
                    Err(error) if error.kind() == std::io::ErrorKind::NotFound => continue,
                    Err(error) => return Err(error.to_string()),
                };
                for line in BufReader::new(file).lines() {
                    if let Ok(entry) =
                        serde_json::from_str::<Value>(&line.map_err(|e| e.to_string())?)
                    {
                        last = last.max(entry["id"].as_u64().unwrap_or(0));
                        accept(entry);
                    }
                }
            }
            if session == self.session {
                for (entry, _) in &self.shared.0.lock().unwrap().rows {
                    if entry["id"].as_u64().unwrap_or(0) > last {
                        accept(entry.clone());
                    }
                }
            }
        }
        let entries = rows.into_iter().collect::<Vec<_>>();
        Ok(
            json!({"session_id":session,"cursor":entries.last().map(|e| e["id"].clone()).unwrap_or(json!(after)),
            "has_more":matched>entries.len(),"entries":entries}),
        )
    }
    fn export_run(&self, target: &mut impl Write, session: &str) -> Result<Value, String> {
        let mut params = json!({"session_id":session,"disk":true,"limit":2000});
        let mut pages = vec![];
        loop {
            let page = self.query(&params)?;
            let rows = page["entries"].as_array().unwrap();
            if rows.is_empty() {
                break;
            }
            pages.push((
                rows.first().unwrap()["id"].as_u64().unwrap(),
                rows.last().unwrap()["id"].as_u64().unwrap(),
            ));
            if page["has_more"] != true {
                break;
            }
            params["before_id"] = rows.first().unwrap()["id"].clone();
        }
        let mut count = 0;
        let mut dropped = 0;
        let mut truncated = 0;
        let first = pages.last().map(|(first, _)| *first);
        let last = pages.first().map(|(_, last)| *last);
        for (first, last) in pages.into_iter().rev() {
            let page = self.query(&json!({"session_id":session,"disk":true,"after_id":first.saturating_sub(1),"before_id":last+1}))?;
            for entry in page["entries"].as_array().unwrap() {
                writeln!(target, "{}", entry).map_err(|e| e.to_string())?;
                count += 1;
                if entry["event"] == "logs.dropped" {
                    dropped += entry["details"]["count"].as_u64().unwrap_or(0);
                }
                if entry["details"]["truncated"] == true {
                    truncated += 1;
                }
            }
        }
        Ok(
            json!({"session_id":session,"first_retained_id":first,"last_retained_id":last,"records":count,
            "dropped_reported":dropped,"truncated_records":truncated,"retained_only":true}),
        )
    }
    fn export_diagnostics(
        &self,
        target: &mut impl Write,
        session: &str,
        snapshot: Value,
    ) -> Result<(), String> {
        let sessions = self.sessions()?;
        let selected = if session.is_empty() {
            &self.session
        } else {
            session
        };
        let names = sessions.as_array().unwrap();
        let index = names
            .iter()
            .position(|row| row["id"] == selected)
            .ok_or("Unknown log session")?;
        let mut runs = vec![selected.to_owned()];
        if let Some(previous) = names.get(index + 1).and_then(|row| row["id"].as_str()) {
            runs.insert(0, previous.to_owned());
        }
        let status = if selected == self.session {
            self.status()
        } else {
            Value::Null
        };
        let mut snapshot = snapshot;
        sanitize(&mut snapshot, &self.shared.0.lock().unwrap().secrets);
        writeln!(target,"{}",json!({"event":"diagnostics.manifest","time":now(),"format_version":1,
            "export_environment":{"version":env!("CARGO_PKG_VERSION"),"platform":std::env::consts::OS,"architecture":std::env::consts::ARCH},
            "sessions":runs,"status":status,"snapshot":snapshot,"retained_only":true})).map_err(|e|e.to_string())?;
        for session in runs {
            let range = self.export_run(target, &session)?;
            writeln!(
                target,
                "{}",
                json!({"event":"diagnostics.retention","details":range})
            )
            .map_err(|e| e.to_string())?;
        }
        target.flush().map_err(|e| e.to_string())
    }
    pub async fn call(
        &self,
        app: &tauri::AppHandle,
        method: &str,
        params: Value,
    ) -> Result<Value, String> {
        match method {
            "logs.watch" => {
                let label = params["window"].as_str()
                    .filter(|label| matches!(*label, "main" | "workbench"))
                    .ok_or("Invalid log viewer window")?;
                let active = params["active"].as_bool().ok_or("Missing log viewer interest")?;
                if let Some(window) = app.get_webview_window(label) {
                    self.watch_window(&window, active)?;
                }
                Ok(Value::Null)
            }
            "logs.status" => Ok(self.status()),
            "logs.capture" => {
                let status = self.capture(params["enabled"].as_bool().unwrap_or(false));
                app.state::<crate::runtime::Host>()
                    .sync_capture(status.clone())
                    .await;
                Ok(status)
            }
            "logs.export_diagnostics" => {
                let current = params["session_id"]
                    .as_str()
                    .map_or(true, |s| s.is_empty() || s == self.session);
                let snapshot = if current {
                    match app
                        .state::<crate::runtime::Host>()
                        .diagnostic_snapshot()
                        .await
                    {
                        Ok(value) => value,
                        _ => {
                            json!({"available":false,"last_snapshot":self.shared.0.lock().unwrap().latest_snapshot})
                        }
                    }
                } else {
                    json!({"available":false,"reason":"historical_run","use_recorded_snapshots":true})
                };
                let store = self.clone();
                let app = app.clone();
                tokio::task::spawn_blocking(move || {
                    let Some(destination) = app
                        .dialog()
                        .file()
                        .set_file_name("RenpyLens-diagnostics.jsonl")
                        .blocking_save_file()
                    else {
                        return Ok(json!({"exported":false}));
                    };
                    let destination = destination.into_path().map_err(|e| e.to_string())?;
                    if destination.parent().and_then(|p| p.canonicalize().ok())
                        == store.directory.canonicalize().ok()
                        && Self::file_session(&destination).is_some()
                    {
                        return Err("Choose a filename outside retained journal files".into());
                    }
                    let mut target = fs::File::create(destination).map_err(|e| e.to_string())?;
                    store.export_diagnostics(
                        &mut target,
                        params["session_id"].as_str().unwrap_or(""),
                        snapshot,
                    )?;
                    Ok(json!({"exported":true}))
                })
                .await
                .map_err(|e| e.to_string())?
            }
            "logs.list" => Ok(self.query(&json!({}))?["entries"].clone()),
            "logs.append" => {
                // Frontend exceptions are untrusted body text. Keep a safe
                // primary event; opt-in diagnostics may include the stack.
                self.record(json!({"level":"ERROR","module":"desktop","event":"frontend.error","source":"frontend","message":"Frontend error",
                    "details":{"error_type":params["error_type"],"locations":params["locations"]}}));
                self.record(json!({"level":"DEBUG","module":"desktop","event":"frontend.detail","source":"frontend","body":true,"message":params["message"]}));
                Ok(Value::Null)
            }
            "logs.open" => {
                fs::create_dir_all(&self.directory).map_err(|e| e.to_string())?;
                tauri_plugin_opener::OpenerExt::opener(app)
                    .open_path(self.directory.to_string_lossy(), None::<&str>)
                    .map_err(|e| e.to_string())?;
                Ok(Value::Null)
            }
            "logs.query" | "logs.sessions" | "logs.cleanup" | "logs.export" => {
                let store = self.clone();
                let app = app.clone();
                let method = method.to_owned();
                tokio::task::spawn_blocking(move || {
                    match method.as_str() {
                        "logs.sessions" => store.sessions(),
                        "logs.query" => store.query(&params),
                        "logs.cleanup" => {
                            store.prune(0, true).map_err(|e| e.to_string())?;
                            Ok(Value::Null)
                        }
                        _ => {
                            let Some(destination) = app
                                .dialog()
                                .file()
                                .set_file_name("RenpyLens-logs.jsonl")
                                .blocking_save_file()
                            else {
                                return Ok(json!({"exported":false}));
                            };
                            let destination = destination.into_path().map_err(|e| e.to_string())?;
                            if destination.parent().and_then(|p| p.canonicalize().ok())
                                == store.directory.canonicalize().ok()
                                && Self::file_session(&destination).is_some()
                            {
                                return Err(
                                    "Choose an export filename outside the retained journal files"
                                        .into(),
                                );
                            }
                            // Export the selected run and filters in bounded pages.
                            let mut target =
                                fs::File::create(destination).map_err(|e| e.to_string())?;
                            let mut params = params;
                            params["limit"] = json!(2000);
                            params["disk"] = json!(true);
                            let mut pages = vec![];
                            loop {
                                let page = store.query(&params)?;
                                let rows = page["entries"].as_array().unwrap();
                                if rows.is_empty() {
                                    break;
                                }
                                // Store page offsets rather than a second full log in memory.
                                pages.push((
                                    rows.first().unwrap()["id"].as_u64().unwrap(),
                                    rows.last().unwrap()["id"].as_u64().unwrap(),
                                ));
                                if page["has_more"] != true {
                                    break;
                                }
                                params["before_id"] = rows.first().unwrap()["id"].clone();
                            }
                            for (first, last) in pages.into_iter().rev() {
                                let mut page_params = params.clone();
                                page_params["after_id"] = json!(first.saturating_sub(1));
                                page_params.as_object_mut().unwrap().remove("before_id");
                                // Query returns latest, so bound by the page range.
                                page_params["before_id"] = json!(last + 1);
                                for entry in
                                    store.query(&page_params)?["entries"].as_array().unwrap()
                                {
                                    writeln!(target, "{}", entry).map_err(|e| e.to_string())?;
                                }
                            }
                            Ok(json!({"exported":true}))
                        }
                    }
                })
                .await
                .map_err(|e| e.to_string())?
            }
            _ => Err("Unknown log operation".into()),
        }
    }
}
