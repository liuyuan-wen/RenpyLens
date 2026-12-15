use base64::{engine::general_purpose::STANDARD, Engine};
use ed25519_dalek::{Signer, SigningKey};
use renpylens_updater::{
    platform::{Process, ProcessIdentity},
    transaction::{Plan, Transaction},
    *,
};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
    time::Duration,
};

fn fixture() -> Value {
    serde_json::from_str(include_str!("fixtures/canonical.json")).unwrap()
}
fn bytes(value: &Value) -> Vec<u8> {
    serde_json::to_vec(value).unwrap()
}
fn put(path: &Path, raw: &[u8]) {
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, raw).unwrap();
}

struct Scenario {
    root: PathBuf,
    plan: Plan,
    trust: TrustStore,
    sentinel_stamps: Vec<(PathBuf, std::time::SystemTime, platform::FileIdentity)>,
}
impl Scenario {
    fn new(kind: &str) -> Self {
        Self::create(kind, false)
    }
    fn create(kind: &str, executable_helper: bool) -> Self {
        let root = std::env::temp_dir().join(format!(
            "RenpyLens 测试 with spaces-{}",
            platform::nonce().unwrap()
        ));
        let install = root.join("installed");
        let tx = "10203040-1234-4567-89ab-0123456789ab";
        let stage = install.join(".update-stage").join(tx);
        let mut data = fixture();
        if executable_helper {
            let seed_raw = hash(platform::nonce().unwrap().as_bytes());
            let mut seed = [0u8; 32];
            seed.copy_from_slice(&seed_raw.as_bytes()[..32]);
            let signing = SigningKey::from_bytes(&seed);
            data["trust"] = json!({"schema_version":1,"keys":[{"key_id":"temporary","public_key":STANDARD.encode(signing.verifying_key().as_bytes())}]});
            let helper = fs::read(std::env::current_exe().unwrap()).unwrap();
            data["old"]["contents"]["renpylens-updater.exe"] = json!(STANDARD.encode(&helper));
            let mut manifest: Manifest =
                serde_json::from_str(data["old"]["raw"].as_str().unwrap()).unwrap();
            let record = manifest
                .files
                .iter_mut()
                .find(|f| f.path == "renpylens-updater.exe")
                .unwrap();
            record.size = helper.len() as u64;
            record.sha256 = hash(&helper);
            data["old"]["raw"] = json!(serde_json::to_string(&manifest).unwrap());
            for name in ["old", kind] {
                let raw = data[name]["raw"].as_str().unwrap();
                let sig = signing.sign(
                    &[
                        b"RenpyLens/portable-manifest/v2\0".as_slice(),
                        raw.as_bytes(),
                    ]
                    .concat(),
                );
                data[name]["signature"] =
                    json!({"key_id":"temporary","signature":STANDARD.encode(sig.to_bytes())});
            }
            let raw = data[kind]["latest_raw"].as_str().unwrap();
            let sig = signing.sign(&[b"RenpyLens/latest/v1\0".as_slice(), raw.as_bytes()].concat());
            data[kind]["latest_signature"] =
                json!({"key_id":"temporary","signature":STANDARD.encode(sig.to_bytes())});
        }
        for (name, base) in [("old", install.clone()), (kind, stage.join("payload"))] {
            for (path, content) in data[name]["contents"].as_object().unwrap() {
                if name != "old" && kind == "patch" && dependency(path) {
                    continue;
                }
                put(
                    &base.join(path),
                    &STANDARD.decode(content.as_str().unwrap()).unwrap(),
                );
            }
            put(
                &base.join(MANIFEST),
                data[name]["raw"].as_str().unwrap().as_bytes(),
            );
            put(&base.join(META[1]), &bytes(&data[name]["signature"]));
        }
        put(
            &stage.join("latest.json"),
            data[kind]["latest_raw"].as_str().unwrap().as_bytes(),
        );
        put(
            &stage.join("latest.json.sig"),
            &bytes(&data[kind]["latest_signature"]),
        );
        let latest: Latest =
            serde_json::from_str(data[kind]["latest_raw"].as_str().unwrap()).unwrap();
        let plan = Plan {
            plan_version: 1,
            transaction_id: tx.into(),
            platform: "windows-x64".into(),
            mode: kind.into(),
            old_version: "v2.0.0".into(),
            new_version: latest.version,
            install_dir: install.clone(),
            stage_dir: stage.clone(),
            old_manifest_path: install.join(MANIFEST),
            new_manifest_path: stage.join("payload").join(MANIFEST),
            latest_path: stage.join("latest.json"),
            package_sha256: if kind == "patch" {
                latest.packages.patch.unwrap().sha256
            } else {
                latest.packages.full.sha256
            },
            parent: Process::current_identity().unwrap(),
            core: Process::current_identity().unwrap(),
        };
        put(&root.join("plan.json"), &serde_json::to_vec(&plan).unwrap());
        put(&root.join("trust.json"), &bytes(&data["trust"]));
        put(&install.join("data/save.dat"), b"user data sentinel");
        put(
            &install.join("runtime/plugins/tool/user-note.txt"),
            b"user custom sentinel",
        );
        put(
            &root.join("LocalAppData/RenpyLens/data/save.dat"),
            b"external sentinel",
        );
        let sentinel_stamps = [
            install.join("data/save.dat"),
            install.join("runtime/plugins/tool/user-note.txt"),
            root.join("LocalAppData/RenpyLens/data/save.dat"),
        ]
        .into_iter()
        .map(|path| {
            let modified = fs::metadata(&path).unwrap().modified().unwrap();
            let identity = platform::identity(&path).unwrap();
            (path, modified, identity)
        })
        .collect();
        Self {
            root,
            plan,
            trust: serde_json::from_value(data["trust"].clone()).unwrap(),
            sentinel_stamps,
        }
    }
    fn prepare(&self) -> Transaction {
        Transaction::prepare(self.plan.clone(), &self.trust).unwrap()
    }
    fn sentinels(&self) {
        for (path, modified, identity) in &self.sentinel_stamps {
            assert_eq!(fs::metadata(path).unwrap().modified().unwrap(), *modified);
            assert_eq!(platform::identity(path).unwrap(), *identity);
        }
        assert_eq!(
            fs::read(self.plan.install_dir.join("data/save.dat")).unwrap(),
            b"user data sentinel"
        );
        assert_eq!(
            fs::read(
                self.plan
                    .install_dir
                    .join("runtime/plugins/tool/user-note.txt")
            )
            .unwrap(),
            b"user custom sentinel"
        );
        assert_eq!(
            fs::read(self.root.join("LocalAppData/RenpyLens/data/save.dat")).unwrap(),
            b"external sentinel"
        );
    }
}
impl Drop for Scenario {
    fn drop(&mut self) {
        assert!(self.root.starts_with(std::env::temp_dir()));
        let _ = fs::remove_dir_all(&self.root);
    }
}

#[test]
fn canonical_vectors_hash_signatures_and_tamper_rejection() {
    let data = fixture();
    let trust: TrustStore = serde_json::from_value(data["trust"].clone()).unwrap();
    let mut files: Vec<FileRecord> =
        serde_json::from_value(data["hash_vector"]["files"].clone()).unwrap();
    files.reverse();
    assert_eq!(
        runtime_hash(&files).unwrap(),
        data["hash_vector"]["expected"].as_str().unwrap()
    );
    for case in data["reject_vectors"].as_array().unwrap() {
        let raw = format!(
            "{}{}",
            data[case["source"].as_str().unwrap()]["raw"]
                .as_str()
                .unwrap(),
            case["append"].as_str().unwrap()
        );
        assert!(
            verify(
                case["kind"].as_str().unwrap(),
                raw.as_bytes(),
                &bytes(&case["signature"]),
                &trust
            )
            .is_err(),
            "{}",
            case["name"]
        );
    }
    for name in ["old", "patch", "full"] {
        let raw = data[name]["raw"].as_str().unwrap().as_bytes();
        let manifest: Manifest = serde_json::from_slice(raw).unwrap();
        manifest.validate().unwrap();
        assert_eq!(
            runtime_hash(&manifest.files).unwrap(),
            manifest.runtime_deps_hash
        );
        verify("manifest", raw, &bytes(&data[name]["signature"]), &trust).unwrap();
        assert!(verify("latest", raw, &bytes(&data[name]["signature"]), &trust).is_err());
        assert!(verify(
            "manifest",
            &[raw, b" "].concat(),
            &bytes(&data[name]["signature"]),
            &trust
        )
        .is_err());
        if name != "old" {
            let raw = data[name]["latest_raw"].as_str().unwrap().as_bytes();
            let latest: Latest = serde_json::from_slice(raw).unwrap();
            latest.validate().unwrap();
            verify(
                "latest",
                raw,
                &bytes(&data[name]["latest_signature"]),
                &trust,
            )
            .unwrap();
        }
    }
    let production: TrustStore = serde_json::from_slice(EMBEDDED_TRUST).unwrap();
    assert!(!production.keys.is_empty());
    let empty: TrustStore = serde_json::from_str(r#"{"schema_version":1,"keys":[]}"#).unwrap();
    assert!(verify(
        "manifest",
        data["old"]["raw"].as_str().unwrap().as_bytes(),
        &bytes(&data["old"]["signature"]),
        &empty
    )
    .is_err());
}

#[test]
fn windows_paths_and_case_conflicts() {
    for path in [
        "/x",
        "C:/x",
        "//server/x",
        "a\\b",
        "a/../b",
        "a/./b",
        "a//b",
        "a:x",
        "NUL.txt",
        "COM1/x",
        "LPT³.txt",
        "a.",
        "a ",
        "data/x",
        "DATA/x",
        ".git/x",
        ".update-stage/x",
        ".update-backup/x",
        MANIFEST,
        "portable-manifest.json.SIG",
    ] {
        assert!(valid_path(path, false).is_err(), "{path}");
    }
    valid_path("runtime/plugins/字符 with spaces/😀.txt", false).unwrap();
    for paths in [
        ["Folder/a", "folder/A"],
        ["Folder", "folder/a"],
        ["folder/ä", "FOLDER/Ä"],
    ] {
        let records: Vec<_> = paths
            .iter()
            .map(|p| FileRecord {
                path: p.to_string(),
                sha256: "0".repeat(64),
                size: 1,
            })
            .collect();
        assert!(validate_files(&records).is_err());
    }
}

#[test]
fn full_and_patch_commit_delete_obsolete_preserve_data_and_unknown_files() {
    for kind in ["full", "patch"] {
        let scenario = Scenario::new(kind);
        let mut tx = scenario.prepare();
        tx.install().unwrap();
        assert_eq!(
            fs::read(scenario.plan.install_dir.join("RenpyLens.exe")).unwrap(),
            b"new host"
        );
        assert!(!scenario
            .plan
            .install_dir
            .join("runtime/plugins/tool/obsolete.txt")
            .exists());
        assert_eq!(
            fs::read(
                scenario
                    .plan
                    .install_dir
                    .join("runtime/plugins/tool/added.txt")
            )
            .unwrap(),
            b"new managed"
        );
        scenario.sentinels();
        tx.commit().unwrap();
        let directory = tx.directory.clone();
        tx.cleanup().unwrap();
        assert!(!directory.exists());
        assert!(!scenario.plan.stage_dir.exists());
        scenario.sentinels();
    }
}

#[test]
fn patch_base_corruption_requires_full() {
    let scenario = Scenario::new("patch");
    fs::write(
        scenario
            .plan
            .install_dir
            .join("runtime/_internal/base_library.zip"),
        b"tampered",
    )
    .unwrap();
    assert!(Transaction::prepare(scenario.plan.clone(), &scenario.trust).is_err());
    scenario.sentinels();
}

#[test]
fn unmanaged_target_collision_is_never_overwritten() {
    let scenario = Scenario::new("patch");
    put(
        &scenario
            .plan
            .install_dir
            .join("runtime/plugins/tool/added.txt"),
        b"user-owned collision",
    );
    assert!(Transaction::prepare(scenario.plan.clone(), &scenario.trust).is_err());
    assert_eq!(
        fs::read(
            scenario
                .plan
                .install_dir
                .join("runtime/plugins/tool/added.txt")
        )
        .unwrap(),
        b"user-owned collision"
    );
}

#[test]
fn profile_guard_worker() {
    if std::env::var_os("RENPYLENS_TEST_PROFILE_GUARD").is_none() { return; }
    let scenario = Scenario::new("patch");
    std::env::set_var("RENPYLENS_CONFIG_DIR", scenario.plan.install_dir.join("runtime"));
    let error = Transaction::prepare(scenario.plan.clone(), &scenario.trust).err().unwrap();
    assert!(error.contains("profile_conflict"), "{error}");
    assert_eq!(fs::read(scenario.plan.install_dir.join("RenpyLens.exe")).unwrap(), b"old host");
    assert!(!scenario.plan.install_dir.join(".update-backup").exists());
}

#[test]
fn transaction_refuses_profile_overlap_before_writing_a_backup_or_replacing_files() {
    let result = std::process::Command::new(std::env::current_exe().unwrap())
        .args(["--exact", "profile_guard_worker", "--nocapture"])
        .env("RENPYLENS_TEST_PROFILE_GUARD", "1").output().unwrap();
    assert!(result.status.success(), "{}{}", String::from_utf8_lossy(&result.stdout), String::from_utf8_lossy(&result.stderr));
}

#[test]
fn signatures_and_plan_paths_refuse_untrusted_input() {
    let scenario = Scenario::new("full");
    let mut plan = scenario.plan.clone();
    plan.new_manifest_path = scenario.root.join("data");
    assert!(Transaction::prepare(plan, &scenario.trust).is_err());
    let mut trust = scenario.trust.clone();
    trust.keys[0].key_id = "unknown".into();
    assert!(Transaction::prepare(scenario.plan.clone(), &trust).is_err());
    fs::write(&scenario.plan.new_manifest_path, b"tamper").unwrap();
    assert!(Transaction::prepare(scenario.plan.clone(), &scenario.trust).is_err());
    scenario.sentinels();
}

#[test]
fn file_lock_preflight_and_mid_transaction_failure_restore_old_tree() {
    use std::os::windows::fs::OpenOptionsExt;
    for middle in [false, true] {
        let scenario = Scenario::new("full");
        let mut tx = scenario.prepare();
        let target = scenario
            .plan
            .install_dir
            .join("runtime/RenpyLensRuntime.exe");
        let mut locked = None;
        if !middle {
            locked = Some(
                fs::OpenOptions::new()
                    .read(true)
                    .share_mode(1)
                    .open(&target)
                    .unwrap(),
            );
        }
        let result = tx.install_with(|phase, path| {
            if middle && phase == "after_place" && path == META[1] {
                locked = Some(
                    fs::OpenOptions::new()
                        .read(true)
                        .share_mode(1)
                        .open(&target)
                        .unwrap(),
                );
            }
            Ok(())
        });
        assert!(result.is_err());
        drop(locked);
        if tx.state() != "rolled_back" {
            tx.rollback().unwrap();
        }
        assert_eq!(
            fs::read(scenario.plan.install_dir.join("RenpyLens.exe")).unwrap(),
            b"old host"
        );
        assert_eq!(fs::read(&target).unwrap(), b"old core");
        scenario.sentinels();
        tx.cleanup().unwrap();
    }
}

#[test]
fn failures_at_every_rename_boundary_are_reversible() {
    for phase in ["after_backup", "after_place"] {
        for fail_at in 1..=8 {
            let scenario = Scenario::new("patch");
            let mut tx = scenario.prepare();
            let mut count = 0;
            let result = tx.install_with(|point, _| {
                if point == phase {
                    count += 1;
                    if count == fail_at {
                        return Err("injected failure".into());
                    }
                }
                Ok(())
            });
            if result.is_ok() {
                tx.rollback().unwrap();
            }
            assert_eq!(
                fs::read(scenario.plan.install_dir.join("RenpyLens.exe")).unwrap(),
                b"old host"
            );
            assert!(scenario
                .plan
                .install_dir
                .join("runtime/plugins/tool/obsolete.txt")
                .exists());
            assert!(!scenario
                .plan
                .install_dir
                .join("runtime/plugins/tool/added.txt")
                .exists());
            scenario.sentinels();
            tx.cleanup().unwrap();
        }
    }
}

#[test]
fn install_lock_and_hardlink_or_junction_protection() {
    let scenario = Scenario::new("patch");
    let tx = scenario.prepare();
    // Named mutexes are recursive on one thread, so check contention on another thread.
    let root = scenario.plan.install_dir.clone();
    assert!(
        std::thread::spawn(move || platform::InstallLock::acquire(&root).is_err())
            .join()
            .unwrap()
    );
    drop(tx);
    let target = scenario.plan.install_dir.join("RenpyLens.exe");
    fs::hard_link(&target, scenario.root.join("alias")).unwrap();
    assert!(Transaction::prepare(scenario.plan.clone(), &scenario.trust).is_err());
}

#[test]
fn process_identity_wait_and_pid_reuse_rejection() {
    let mut child = Command::new("cmd")
        .args(["/c", "ping -n 2 127.0.0.1 >nul"])
        .spawn()
        .unwrap();
    let identity = Process::inspect(child.id()).unwrap();
    let process = Process::open(&identity, None).unwrap();
    assert!(!process.wait(Duration::from_millis(1)).unwrap());
    assert!(Process::open(
        &ProcessIdentity {
            pid: identity.pid,
            creation_time_100ns: identity.creation_time_100ns + 1
        },
        None
    )
    .is_err());
    child.wait().unwrap();
    assert!(process.wait(Duration::from_secs(3)).unwrap());
}

#[test]
fn crash_worker() {
    let Some(root) = std::env::var_os("WAVE1_CRASH_ROOT") else {
        return;
    };
    let root = PathBuf::from(root);
    let plan: Plan = serde_json::from_slice(&fs::read(root.join("plan.json")).unwrap()).unwrap();
    let trust: TrustStore =
        serde_json::from_slice(&fs::read(root.join("trust.json")).unwrap()).unwrap();
    let mut tx = Transaction::prepare(plan, &trust).unwrap();
    let _ = tx.install_with(|point, _| {
        if point == std::env::var("WAVE1_CRASH_POINT").unwrap_or_else(|_| "after_backup".into()) {
            std::process::exit(72);
        }
        Ok(())
    });
    panic!("Crash point was not reached");
}

#[test]
fn recovery_worker() {
    let Some(root) = std::env::var_os("WAVE1_RECOVERY_ROOT") else {
        return;
    };
    let root = PathBuf::from(root);
    let plan: Plan = serde_json::from_slice(&fs::read(root.join("plan.json")).unwrap()).unwrap();
    let trust: TrustStore =
        serde_json::from_slice(&fs::read(root.join("trust.json")).unwrap()).unwrap();
    let directory = plan
        .install_dir
        .join(".update-backup")
        .join(&plan.transaction_id);
    Transaction::recover(&directory, &trust)
        .unwrap()
        .cleanup()
        .unwrap();
}

#[test]
fn process_death_recovers_from_the_real_copied_recovery_executable() {
    for point in ["after_backup", "after_place"] {
        let scenario = Scenario::create("patch", true);
        let status = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", "crash_worker", "--nocapture"])
            .env("WAVE1_CRASH_ROOT", &scenario.root)
            .env("WAVE1_CRASH_POINT", point)
            .status()
            .unwrap();
        assert_eq!(status.code(), Some(72));
        let directory = scenario
            .plan
            .install_dir
            .join(".update-backup")
            .join(&scenario.plan.transaction_id);
        let recovery = directory.join("recovery/renpylens-updater.exe");
        assert!(recovery.is_file());
        // A recovery executable must leave its own transaction before removing it.
        let temporary = scenario.root.join("recovery-copy.exe");
        fs::copy(&recovery, &temporary).unwrap();
        let status = Command::new(temporary)
            .args(["--exact", "recovery_worker", "--nocapture"])
            .env("WAVE1_RECOVERY_ROOT", &scenario.root)
            .status()
            .unwrap();
        assert!(status.success());
        assert_eq!(
            fs::read(scenario.plan.install_dir.join("RenpyLens.exe")).unwrap(),
            b"old host"
        );
        assert!(!directory.exists());
        scenario.sentinels();
    }
}

#[test]
fn rollback_pending_retains_backup_until_foreign_lock_is_released() {
    use std::os::windows::fs::OpenOptionsExt;
    let scenario = Scenario::new("full");
    let mut tx = scenario.prepare();
    let mut locked = None;
    let target = scenario.plan.install_dir.join("portable-manifest.json");
    let result = tx.install_with(|point, path| {
        if point == "after_place" && path == MANIFEST {
            locked = Some(
                fs::OpenOptions::new()
                    .read(true)
                    .share_mode(1)
                    .open(&target)
                    .unwrap(),
            );
            return Err("failure after placing locked file".into());
        }
        Ok(())
    });
    assert!(result.unwrap_err().contains("rollback_pending"));
    assert_eq!(tx.state(), "rollback_pending");
    let directory = tx.directory.clone();
    assert!(directory.join("old/portable-manifest.json").is_file());
    drop(locked);
    drop(tx);
    Transaction::recover(&directory, &scenario.trust)
        .unwrap()
        .cleanup()
        .unwrap();
    assert_eq!(
        fs::read(scenario.plan.install_dir.join("RenpyLens.exe")).unwrap(),
        b"old host"
    );
    scenario.sentinels();
}

#[test]
fn ipc_frames_bound_to_transaction_and_actual_process() {
    use renpylens_updater::ipc::{self, Frame, Server};
    let server = Server::new().unwrap();
    let name = server.name.clone();
    let pid = std::process::id();
    let client = std::thread::spawn(move || {
        let mut file = platform::pipe_client(&name, pid, Duration::from_secs(2)).unwrap();
        ipc::send(&mut file, &Frame::new("tx", "READY")).unwrap();
        ipc::receive(&mut file, Duration::from_secs(2))
            .unwrap()
            .expect("tx", "ARM")
            .unwrap();
    });
    let mut file = server.accept(pid, Duration::from_secs(2)).unwrap();
    let frame = ipc::receive(&mut file, Duration::from_secs(2)).unwrap();
    frame.expect("tx", "READY").unwrap();
    assert!(frame.expect("other", "READY").is_err());
    ipc::send(&mut file, &Frame::new("tx", "ARM")).unwrap();
    client.join().unwrap();
}

#[test]
fn health_worker() {
    let Some(name) = std::env::var_os("WAVE1_HEALTH_PIPE") else {
        return;
    };
    let server: u32 = std::env::var("WAVE1_HEALTH_SERVER")
        .unwrap()
        .parse()
        .unwrap();
    let mut pipe =
        platform::pipe_client(name.to_str().unwrap(), server, Duration::from_secs(3)).unwrap();
    let tx = std::env::var("WAVE1_HEALTH_TX").unwrap();
    let mode = std::env::var("WAVE1_HEALTH_MODE").unwrap();
    if mode == "crash" {
        std::process::exit(73);
    }
    if mode != "timeout" {
        let mut frame = ipc::Frame::new(&tx, "HEALTHY");
        frame.nonce = Some(if mode == "wrong_nonce" {
            "wrong".into()
        } else {
            std::env::var("WAVE1_HEALTH_NONCE").unwrap()
        });
        frame.version = Some(std::env::var("WAVE1_HEALTH_VERSION").unwrap());
        ipc::send(&mut pipe, &frame).unwrap();
    }
    let frame = ipc::receive(&mut pipe, Duration::from_secs(4)).unwrap();
    frame
        .expect(
            &tx,
            if mode == "healthy" {
                "COMMITTED"
            } else {
                "SHUTDOWN"
            },
        )
        .unwrap();
}

#[test]
fn health_success_timeout_crash_and_nonce_mismatch() {
    for mode in ["healthy", "timeout", "crash", "wrong_nonce"] {
        let scenario = Scenario::new("patch");
        let mut tx = scenario.prepare();
        tx.install().unwrap();
        let result = lifecycle::finish(
            tx,
            |server, nonce, plan| {
                Command::new(std::env::current_exe().unwrap())
                    .args(["--exact", "health_worker", "--nocapture"])
                    .env("WAVE1_HEALTH_PIPE", &server.name)
                    .env("WAVE1_HEALTH_SERVER", std::process::id().to_string())
                    .env("WAVE1_HEALTH_TX", &plan.transaction_id)
                    .env("WAVE1_HEALTH_NONCE", nonce)
                    .env("WAVE1_HEALTH_VERSION", &plan.new_version)
                    .env("WAVE1_HEALTH_MODE", mode)
                    .spawn()
                    .map_err(|e| e.to_string())
            },
            Duration::from_millis(800),
            Duration::from_secs(3),
        );
        if mode == "healthy" {
            assert!(result.is_ok(), "{result:?}");
        } else {
            assert!(result.is_err());
        }
        assert_eq!(
            fs::read(scenario.plan.install_dir.join("RenpyLens.exe")).unwrap(),
            if mode == "healthy" {
                b"new host".as_slice()
            } else {
                b"old host".as_slice()
            }
        );
        scenario.sentinels();
    }
}

#[test]
fn junction_install_subtree_and_extra_payload_are_rejected() {
    let scenario = Scenario::new("patch");
    put(
        &scenario.plan.stage_dir.join("payload/data/save.dat"),
        b"forbidden payload",
    );
    assert!(Transaction::prepare(scenario.plan.clone(), &scenario.trust).is_err());
    fs::remove_dir_all(scenario.plan.stage_dir.join("payload/data")).unwrap();
    let directory = scenario.plan.install_dir.join("runtime/plugins/tool");
    fs::rename(&directory, scenario.root.join("external-tool")).unwrap();
    let status = Command::new("cmd")
        .args(["/c", "mklink", "/J"])
        .arg(&directory)
        .arg(scenario.root.join("external-tool"))
        .status()
        .unwrap();
    assert!(status.success());
    assert!(Transaction::prepare(scenario.plan.clone(), &scenario.trust).is_err());
}

#[test]
fn full_repairs_missing_managed_files_and_keeps_prior_absence_on_rollback() {
    let scenario = Scenario::new("full");
    let path = scenario
        .plan
        .install_dir
        .join("runtime/RenpyLensRuntime.exe");
    fs::remove_file(&path).unwrap();
    let mut tx = scenario.prepare();
    tx.install().unwrap();
    assert!(path.exists());
    tx.rollback().unwrap();
    assert!(!path.exists());
    tx.cleanup().unwrap();
    scenario.sentinels();
}

#[test]
fn committed_cleanup_resumes_after_proof_files_were_removed() {
    let scenario = Scenario::new("patch");
    let mut tx = scenario.prepare();
    tx.install().unwrap();
    tx.commit().unwrap();
    let directory = tx.directory.clone();
    put(
        &directory.join("unknown-user-note"),
        b"preserve unknown backup file",
    );
    assert!(tx.cleanup().is_err());
    assert!(directory.join("cleanup-receipt.json").exists());
    fs::remove_file(directory.join("unknown-user-note")).unwrap();
    Transaction::recover(&directory, &scenario.trust)
        .unwrap()
        .cleanup()
        .unwrap();
    assert!(!directory.exists());
    scenario.sentinels();
}

#[test]
fn cleanup_does_not_overwrite_an_unrecognized_result_file() {
    let scenario = Scenario::new("patch");
    let mut tx = scenario.prepare();
    tx.install().unwrap();
    tx.commit().unwrap();
    let path = scenario
        .plan
        .install_dir
        .join(".update-backup/last-result.json");
    put(&path, b"user-owned result filename");
    assert!(tx.cleanup().is_err());
    assert_eq!(fs::read(path).unwrap(), b"user-owned result filename");
    scenario.sentinels();
}
