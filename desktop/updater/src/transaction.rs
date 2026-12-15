//! Same-volume, write-ahead file replacement. Only manifest-owned leaves are moved.
use crate::{
    platform::{Directories, FileIdentity, InstallLock, ProcessIdentity},
    *,
};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::{Path, PathBuf},
};

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Plan {
    pub plan_version: u32,
    pub transaction_id: String,
    pub platform: String,
    pub mode: String,
    pub old_version: String,
    pub new_version: String,
    pub install_dir: PathBuf,
    pub stage_dir: PathBuf,
    pub old_manifest_path: PathBuf,
    pub new_manifest_path: PathBuf,
    pub latest_path: PathBuf,
    pub package_sha256: String,
    pub parent: ProcessIdentity,
    pub core: ProcessIdentity,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Image {
    size: u64,
    sha256: String,
    identity: FileIdentity,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Action {
    path: String,
    old: Option<Image>,
    new: Option<FileRecord>,
    phase: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct CreatedDirectory {
    path: String,
    identity: Option<FileIdentity>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct LastResult {
    schema_version: u32,
    install_identity: FileIdentity,
    transaction_id: String,
    result: String,
    version: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Journal {
    schema_version: u32,
    transaction_id: String,
    install_identity: FileIdentity,
    state: String,
    actions: Vec<Action>,
    created_dirs: Vec<CreatedDirectory>,
    new_process: Option<ProcessIdentity>,
}

pub struct Transaction {
    pub plan: Plan,
    pub old_manifest: Manifest,
    pub new_manifest: Manifest,
    pub directory: PathBuf,
    journal: Journal,
    _lock: InstallLock,
    directories: Directories,
}

fn exists(path: &Path) -> Result<bool> {
    match fs::symlink_metadata(path) {
        Ok(_) => Ok(true),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(false),
        Err(e) => Err(e.to_string()),
    }
}

fn signed_manifest(path: &Path, trust: &TrustStore) -> Result<(Vec<u8>, Manifest)> {
    let raw = read_bounded(path)?;
    let signature = read_bounded(&path.with_file_name(format!(
        "{}.sig",
        path.file_name().unwrap().to_string_lossy()
    )))?;
    verify("manifest", &raw, &signature, trust)?;
    let value: Manifest = serde_json::from_slice(&raw).map_err(|e| e.to_string())?;
    value.validate()?;
    Ok((raw, value))
}

fn snapshot(path: &Path) -> Result<Image> {
    platform::check_existing(path, false)?;
    let before = platform::identity(path)?;
    let (size, sha256) = hash_file(path)?;
    ensure(
        before == platform::identity(path)?,
        "File changed while hashing",
    )?;
    Ok(Image {
        size,
        sha256,
        identity: before,
    })
}

fn same_image(path: &Path, image: &Image) -> Result<()> {
    let actual = snapshot(path)?;
    ensure(
        actual.identity == image.identity
            && actual.size == image.size
            && actual.sha256 == image.sha256,
        "Old file changed during transaction",
    )
}

pub fn check_record(path: &Path, record: &FileRecord) -> Result<()> {
    platform::check_existing(path, false)?;
    let actual = hash_file(path)?;
    ensure(
        actual == (record.size, record.sha256.clone()),
        "Managed file digest mismatch",
    )
}

impl Plan {
    pub fn validate(&self) -> Result<()> {
        ensure(
            self.plan_version == 1
                && self.platform == "windows-x64"
                && ["full", "patch"].contains(&self.mode.as_str()),
            "Unsupported update plan",
        )?;
        valid_transaction_id(&self.transaction_id)?;
        ensure(
            self.install_dir.is_absolute(),
            "Expected absolute installation root",
        )?;
        ensure(
            !self
                .install_dir
                .components()
                .any(|c| matches!(c, std::path::Component::ParentDir)),
            "Installation path is not normalized",
        )?;
        ensure(
            self.stage_dir
                == self
                    .install_dir
                    .join(".update-stage")
                    .join(&self.transaction_id)
                && self.old_manifest_path == self.install_dir.join(MANIFEST)
                && self.new_manifest_path == self.stage_dir.join("payload").join(MANIFEST)
                && self.latest_path == self.stage_dir.join("latest.json"),
            "Plan paths do not belong to this transaction",
        )?;
        ensure(
            version(&self.new_version)? > version(&self.old_version)?,
            "Update target must be newer",
        )?;
        valid_hash(&self.package_sha256)
    }
}

impl Transaction {
    pub fn prepare(plan: Plan, trust: &TrustStore) -> Result<Self> {
        plan.validate()?;
        let mut directories = Directories::new(&plan.install_dir)?;
        for ancestor in plan.install_dir.ancestors() {
            ensure(
                !exists(&ancestor.join(".git"))?,
                "Cannot update a Git worktree",
            )?;
        }
        let lock = InstallLock::acquire(&plan.install_dir)?;
        directories.parents(
            &plan.install_dir,
            &format!(".update-stage/{}/payload/placeholder", plan.transaction_id),
            false,
        )?;
        ensure(
            platform::identity(&plan.stage_dir)?.volume == lock.identity.volume,
            "Stage must share installation volume",
        )?;
        let (old_raw, old_manifest) = signed_manifest(&plan.old_manifest_path, trust)?;
        let (new_raw, new_manifest) = signed_manifest(&plan.new_manifest_path, trust)?;
        let managed: Vec<_> = old_manifest.files.iter().chain(&new_manifest.files).cloned().collect();
        profile::validate_current(&plan.install_dir, &managed)?;
        let latest_raw = read_bounded(&plan.latest_path)?;
        let latest_sig = read_bounded(&plan.stage_dir.join("latest.json.sig"))?;
        verify("latest", &latest_raw, &latest_sig, trust)?;
        let latest: Latest = serde_json::from_slice(&latest_raw).map_err(|e| e.to_string())?;
        latest.validate()?;
        let package = if plan.mode == "full" {
            &latest.packages.full
        } else {
            latest.packages.patch.as_ref().ok_or("Patch unavailable")?
        };
        ensure(
            old_manifest.version == plan.old_version
                && new_manifest.version == plan.new_version
                && latest.version == plan.new_version
                && latest.manifest_sha256 == hash(&new_raw)
                && latest.runtime_deps_hash == new_manifest.runtime_deps_hash
                && package.sha256 == plan.package_sha256
                && version(&old_manifest.version)? >= version(&latest.minimum_installed_version)?,
            "Signed release/plan mismatch",
        )?;
        let old = old_manifest.records();
        let new = new_manifest.records();
        for required in [
            "RenpyLens.exe",
            "renpylens-updater.exe",
            "runtime/RenpyLensRuntime.exe",
        ] {
            ensure(
                old.contains_key(required) && new.contains_key(required),
                "Required managed executable absent",
            )?;
        }
        check_record(
            &plan.install_dir.join("renpylens-updater.exe"),
            old["renpylens-updater.exe"],
        )?;
        let mut union: BTreeMap<String, FileRecord> = BTreeMap::new();
        for file in old_manifest.files.iter().chain(&new_manifest.files) {
            union.insert(file.path.clone(), file.clone());
        }
        validate_files(&union.into_values().collect::<Vec<_>>())?;
        if plan.mode == "patch" {
            ensure(
                old_manifest.runtime_deps_hash == new_manifest.runtime_deps_hash,
                "Patch base changed; full package required",
            )?;
            let before: BTreeMap<_, _> = old
                .iter()
                .filter(|(p, _)| dependency(p))
                .map(|(p, r)| (*p, (r.size, r.sha256.as_str())))
                .collect();
            let after: BTreeMap<_, _> = new
                .iter()
                .filter(|(p, _)| dependency(p))
                .map(|(p, r)| (*p, (r.size, r.sha256.as_str())))
                .collect();
            ensure(before == after, "Patch omitted dependency set changed")?;
        }
        let payload = plan.stage_dir.join("payload");
        let mut expected = BTreeSet::new();
        for file in &new_manifest.files {
            let omitted = plan.mode == "patch" && dependency(&file.path);
            let base = if omitted { &plan.install_dir } else { &payload };
            directories.parents(base, &file.path, false)?;
            check_record(&base.join(&file.path), file)?;
            if !omitted {
                expected.insert(file.path.clone());
            }
        }
        expected.extend(META.map(str::to_owned));
        ensure(
            scan_payload(&payload)? == expected,
            "Unexpected staged payload members",
        )?;
        let mut actions = Vec::new();
        let paths: BTreeSet<_> = old.keys().chain(new.keys()).copied().collect();
        for path in paths {
            directories.parents(&plan.install_dir, path, false)?;
            let destination = plan.install_dir.join(path);
            let present = exists(&destination)?;
            ensure(
                old.contains_key(path) || !present,
                "Unmanaged target collision",
            )?;
            let previous = if present {
                Some(snapshot(&destination)?)
            } else {
                None
            };
            let incoming = new.get(path).copied();
            if previous
                .as_ref()
                .zip(incoming)
                .is_some_and(|(a, b)| a.size == b.size && a.sha256 == b.sha256)
            {
                continue;
            }
            if plan.mode == "patch" && dependency(path) {
                return Err("Patch base changed".into());
            }
            actions.push(Action {
                path: path.to_owned(),
                old: previous,
                new: incoming.cloned(),
                phase: "pending".into(),
            });
        }
        for name in META {
            actions.push(Action {
                path: name.into(),
                old: Some(snapshot(&plan.install_dir.join(name))?),
                new: Some(FileRecord {
                    path: name.into(),
                    size: fs::metadata(payload.join(name))
                        .map_err(|e| e.to_string())?
                        .len(),
                    sha256: hash(&read_bounded(&payload.join(name))?),
                }),
                phase: "pending".into(),
            });
        }
        actions.sort_by_key(|a| (a.path == "RenpyLens.exe", a.path.clone()));
        let directory = plan
            .install_dir
            .join(".update-backup")
            .join(&plan.transaction_id);
        ensure(
            !exists(&directory)?,
            "Transaction already exists; recover it first",
        )?;
        directories.parents(
            &plan.install_dir,
            &format!(
                ".update-backup/{}/recovery/placeholder",
                plan.transaction_id
            ),
            true,
        )?;
        directories.parents(&directory, "old/placeholder", true)?;
        let journal = Journal {
            schema_version: 1,
            transaction_id: plan.transaction_id.clone(),
            install_identity: lock.identity.clone(),
            state: "prepared".into(),
            actions,
            created_dirs: Vec::new(),
            new_process: None,
        };
        write_new(
            &directory.join("plan.json"),
            &serde_json::to_vec(&plan).map_err(|e| e.to_string())?,
        )?;
        for (name, bytes) in [
            ("old-manifest.json", old_raw),
            (
                "old-manifest.json.sig",
                read_bounded(&plan.install_dir.join(META[1]))?,
            ),
            ("new-manifest.json", new_raw),
            (
                "new-manifest.json.sig",
                read_bounded(&payload.join(META[1]))?,
            ),
            ("latest.json", latest_raw),
            ("latest.json.sig", latest_sig),
        ] {
            write_new(&directory.join(name), &bytes)?;
        }
        write_new(
            &directory.join("recovery/renpylens-updater.exe"),
            &fs::read(plan.install_dir.join("renpylens-updater.exe")).map_err(|e| e.to_string())?,
        )?;
        let result = Self {
            plan,
            old_manifest,
            new_manifest,
            directory,
            journal,
            _lock: lock,
            directories,
        };
        result.save()?;
        Ok(result)
    }

    fn save(&self) -> Result<()> {
        let path = self.directory.join("journal.next");
        // This exact leaf belongs to this transaction, including a crash during flush.
        if exists(&path)? {
            platform::check_existing(&path, false)?;
            fs::remove_file(&path).map_err(|e| e.to_string())?;
        }
        write_new(
            &path,
            &serde_json::to_vec(&self.journal).map_err(|e| e.to_string())?,
        )?;
        platform::rename(&path, &self.directory.join("journal.json"), true)
    }

    fn create_install_parents(&mut self, path: &str) -> Result<()> {
        let parts: Vec<_> = path.split('/').collect();
        for i in 1..parts.len() {
            let relative = parts[..i].join("/");
            let directory = self.plan.install_dir.join(&relative);
            if !exists(&directory)? {
                self.journal.created_dirs.push(CreatedDirectory {
                    path: relative,
                    identity: None,
                });
                self.save()?;
                fs::create_dir(&directory).map_err(|e| e.to_string())?;
                self.journal.created_dirs.last_mut().unwrap().identity =
                    Some(platform::identity(&directory)?);
                self.save()?;
            }
            self.directories.hold(&directory)?;
        }
        Ok(())
    }

    pub fn install(&mut self) -> Result<()> {
        self.install_with(|_, _| Ok(()))
    }

    /// Observer supports deterministic failure and process-death integration tests.
    pub fn install_with(
        &mut self,
        mut observer: impl FnMut(&str, &str) -> Result<()>,
    ) -> Result<()> {
        self.journal.state = "installing".into();
        self.save()?;
        let result = (|| {
            for action in &self.journal.actions {
                if action.old.is_some() {
                    platform::deletion_access(&self.plan.install_dir.join(&action.path))?;
                }
            }
            for i in 0..self.journal.actions.len() {
                let action = self.journal.actions[i].clone();
                let target = self.plan.install_dir.join(&action.path);
                let backup = self.directory.join("old").join(&action.path);
                let source = self.plan.stage_dir.join("payload").join(&action.path);
                self.create_install_parents(&action.path)?;
                self.directories
                    .parents(&self.directory.join("old"), &action.path, true)?;
                self.journal.actions[i].phase = "backup_intent".into();
                self.save()?;
                if let Some(previous) = &action.old {
                    same_image(&target, previous)?;
                    platform::rename(&target, &backup, false)?;
                } else {
                    ensure(!exists(&target)?, "Target appeared during update")?;
                }
                observer("after_backup", &action.path)?;
                self.journal.actions[i].phase = "backed_up".into();
                self.save()?;
                if let Some(new) = &action.new {
                    check_record(&source, new)?;
                    self.journal.actions[i].phase = "place_intent".into();
                    self.save()?;
                    platform::rename(&source, &target, false)?;
                    observer("after_place", &action.path)?;
                }
                self.journal.actions[i].phase = "placed".into();
                self.save()?;
            }
            self.verify_installed()?;
            self.journal.state = "awaiting_health".into();
            self.save()
        })();
        if let Err(error) = result {
            if let Err(rollback) = self.rollback() {
                return Err(format!("{error}; rollback_pending: {rollback}"));
            }
            return Err(error);
        }
        Ok(())
    }

    pub fn verify_installed(&mut self) -> Result<()> {
        for file in &self.new_manifest.files {
            self.directories
                .parents(&self.plan.install_dir, &file.path, false)?;
            check_record(&self.plan.install_dir.join(&file.path), file)?;
        }
        for name in META {
            let snapshot = if name == MANIFEST {
                "new-manifest.json"
            } else {
                "new-manifest.json.sig"
            };
            ensure(
                read_bounded(&self.plan.install_dir.join(name))?
                    == read_bounded(&self.directory.join(snapshot))?,
                "Installed metadata changed",
            )?;
        }
        Ok(())
    }

    pub fn rollback(&mut self) -> Result<()> {
        self.journal.state = "rollback_pending".into();
        self.save()?;
        for i in (0..self.journal.actions.len()).rev() {
            let action = self.journal.actions[i].clone();
            if action.phase == "pending" || action.phase == "restored" {
                continue;
            }
            let target = self.plan.install_dir.join(&action.path);
            let backup = self.directory.join("old").join(&action.path);
            self.directories
                .parents(&self.plan.install_dir, &action.path, false)?;
            if exists(&backup)? {
                self.directories
                    .parents(&self.directory.join("old"), &action.path, false)?;
                let previous = action.old.as_ref().ok_or("Unexpected old backup")?;
                same_image(&backup, previous)?;
                if exists(&target)? {
                    let new = action
                        .new
                        .as_ref()
                        .ok_or("Unexpected target during rollback")?;
                    check_record(&target, new)?;
                    fs::remove_file(&target).map_err(|e| e.to_string())?;
                }
                platform::rename(&backup, &target, false)?;
            } else if let Some(previous) = &action.old {
                same_image(&target, previous)?;
            } else if exists(&target)? {
                check_record(&target, action.new.as_ref().ok_or("Unexpected target")?)?;
                fs::remove_file(&target).map_err(|e| e.to_string())?;
            }
            self.journal.actions[i].phase = "restored".into();
            self.save()?;
        }
        self.journal.state = "rolled_back".into();
        self.save()?;
        Ok(())
    }

    pub fn commit(&mut self) -> Result<()> {
        ensure(
            self.journal.state == "awaiting_health",
            "Transaction is not awaiting health",
        )?;
        self.verify_installed()?;
        self.journal.state = "committed".into();
        self.save()
    }

    pub fn state(&self) -> &str {
        &self.journal.state
    }

    pub fn record_new_process(&mut self, identity: ProcessIdentity) -> Result<()> {
        self.journal.new_process = Some(identity);
        self.save()
    }

    pub fn recover(directory: &Path, trust: &TrustStore) -> Result<Self> {
        ensure(
            directory
                .parent()
                .and_then(Path::file_name)
                .is_some_and(|name| name == ".update-backup"),
            "Expected an installation transaction directory",
        )?;
        let install = directory
            .parent()
            .and_then(Path::parent)
            .ok_or("Missing installation root")?;
        let mut initial_guards = Directories::new(install)?;
        let relative = directory
            .file_name()
            .and_then(|s| s.to_str())
            .ok_or("Invalid transaction directory")?;
        valid_path(relative, false)?;
        initial_guards.parents(
            install,
            &format!(".update-backup/{relative}/placeholder"),
            false,
        )?;
        restore_cleanup_proofs(directory, trust)?;
        let plan: Plan = serde_json::from_slice(&read_bounded(&directory.join("plan.json"))?)
            .map_err(|e| e.to_string())?;
        plan.validate()?;
        ensure(
            directory
                == plan
                    .install_dir
                    .join(".update-backup")
                    .join(&plan.transaction_id),
            "Recovery directory mismatch",
        )?;
        let mut directories = Directories::new(&plan.install_dir)?;
        directories.parents(
            &plan.install_dir,
            &format!(".update-backup/{}/placeholder", plan.transaction_id),
            false,
        )?;
        let lock = InstallLock::acquire(&plan.install_dir)?;
        let (_, old_manifest) = signed_manifest(&directory.join("old-manifest.json"), trust)?;
        let (raw, new_manifest) = signed_manifest(&directory.join("new-manifest.json"), trust)?;
        let latest_raw = read_bounded(&directory.join("latest.json"))?;
        verify(
            "latest",
            &latest_raw,
            &read_bounded(&directory.join("latest.json.sig"))?,
            trust,
        )?;
        let latest: Latest = serde_json::from_slice(&latest_raw).map_err(|e| e.to_string())?;
        latest.validate()?;
        ensure(
            hash(&raw) == latest.manifest_sha256
                && latest.version == new_manifest.version
                && old_manifest.version == plan.old_version
                && new_manifest.version == plan.new_version
                && latest.runtime_deps_hash == new_manifest.runtime_deps_hash,
            "Recovery release mismatch",
        )?;
        let journal: Journal =
            serde_json::from_slice(&read_bounded(&directory.join("journal.json"))?)
                .map_err(|e| e.to_string())?;
        if let Some(process) = &journal.new_process {
            if journal.state != "committed" {
                ensure(
                    platform::Process::gone(process)?,
                    "New application still running; close it before recovery",
                )?;
            }
        }
        ensure(
            journal.schema_version == 1
                && journal.transaction_id == plan.transaction_id
                && journal.install_identity == lock.identity
                && [
                    "prepared",
                    "installing",
                    "awaiting_health",
                    "rollback_pending",
                    "rolled_back",
                    "committed",
                ]
                .contains(&journal.state.as_str()),
            "Invalid recovery journal",
        )?;
        let old = old_manifest.records();
        let new = new_manifest.records();
        let mut seen = BTreeSet::new();
        for action in &journal.actions {
            valid_path(&action.path, META.contains(&action.path.as_str()))?;
            ensure(
                seen.insert(platform::case_key(&action.path)?)
                    && (old.contains_key(action.path.as_str())
                        || new.contains_key(action.path.as_str())
                        || META.contains(&action.path.as_str())),
                "Unowned recovery action",
            )?;
            ensure(
                [
                    "pending",
                    "backup_intent",
                    "backed_up",
                    "place_intent",
                    "placed",
                    "restored",
                ]
                .contains(&action.phase.as_str()),
                "Invalid recovery phase",
            )?;
            if let Some(record) = &action.new {
                let expected = if META.contains(&action.path.as_str()) {
                    let name = if action.path == MANIFEST {
                        "new-manifest.json"
                    } else {
                        "new-manifest.json.sig"
                    };
                    let raw = read_bounded(&directory.join(name))?;
                    (raw.len() as u64, hash(&raw))
                } else {
                    let f = new
                        .get(action.path.as_str())
                        .ok_or("Unexpected incoming recovery file")?;
                    (f.size, f.sha256.clone())
                };
                ensure(
                    record.path == action.path && (record.size, record.sha256.clone()) == expected,
                    "Recovery incoming proof mismatch",
                )?;
            }
            if action.old.is_some() {
                ensure(
                    old.contains_key(action.path.as_str()) || META.contains(&action.path.as_str()),
                    "Unowned previous file",
                )?;
            }
        }
        for relative in &journal.created_dirs {
            valid_path(&relative.path, false)?;
            ensure(
                seen.iter().any(|key| {
                    key.starts_with(&(platform::case_key(&relative.path).unwrap_or_default() + "/"))
                }),
                "Unowned created directory",
            )?;
        }
        let mut result = Self {
            plan,
            old_manifest,
            new_manifest,
            directory: directory.to_owned(),
            journal,
            _lock: lock,
            directories,
        };
        if result.journal.state == "committed" {
            result.verify_installed()?;
        } else if result.journal.state != "rolled_back" {
            result.rollback()?;
        }
        Ok(result)
    }

    pub fn cleanup(mut self) -> Result<()> {
        ensure(
            ["committed", "rolled_back"].contains(&self.journal.state.as_str()),
            "Cannot clean an incomplete transaction",
        )?;
        let receipt = self.directory.join("cleanup-receipt.json");
        if !exists(&receipt)? {
            let mut proofs = BTreeMap::new();
            for name in PROOFS {
                proofs.insert(name, read_bounded(&self.directory.join(name))?);
            }
            write_new(
                &receipt,
                &serde_json::to_vec(&proofs).map_err(|e| e.to_string())?,
            )?;
        }
        let state = self.journal.state.clone();
        let result = json_bytes_result(&self.plan, &state, &self.journal.install_identity)?;
        let result_path = self
            .plan
            .install_dir
            .join(".update-backup")
            .join("last-result.json");
        if exists(&result_path)? {
            validate_result_file(&result_path, &self.journal.install_identity)?;
        }
        let next = result_path.with_extension("next");
        if exists(&next)? {
            validate_result_file(&next, &self.journal.install_identity)?;
            fs::remove_file(&next).map_err(|e| e.to_string())?;
        }
        write_new(&next, &result)?;
        platform::rename(&next, &result_path, true)?;
        // Remove only known leaves. Unknown files stop cleanup and remain available for inspection.
        for action in &self.journal.actions {
            let old = self.directory.join("old").join(&action.path);
            if exists(&old)? {
                same_image(&old, action.old.as_ref().ok_or("Unexpected cleanup file")?)?;
                fs::remove_file(old).map_err(|e| e.to_string())?;
            }
            let stage = self.plan.stage_dir.join("payload").join(&action.path);
            if exists(&stage)? {
                check_record(&stage, action.new.as_ref().ok_or("Unexpected staged file")?)?;
                fs::remove_file(stage).map_err(|e| e.to_string())?;
            }
        }
        for file in &self.new_manifest.files {
            let path = self.plan.stage_dir.join("payload").join(&file.path);
            if exists(&path)? {
                check_record(&path, file)?;
                fs::remove_file(path).map_err(|e| e.to_string())?;
            }
        }
        for name in META {
            let path = self.plan.stage_dir.join("payload").join(name);
            if exists(&path)? {
                platform::check_existing(&path, false)?;
                fs::remove_file(path).map_err(|e| e.to_string())?;
            }
        }
        self.directories = Directories::new(&self.plan.install_dir)?;
        remove_owned_parents(
            &self.directory.join("old"),
            self.journal.actions.iter().map(|a| a.path.as_str()),
        )?;
        remove_owned_parents(
            &self.plan.stage_dir.join("payload"),
            self.new_manifest.files.iter().map(|f| f.path.as_str()),
        )?;
        for name in ["latest.json", "latest.json.sig"] {
            let path = self.plan.stage_dir.join(name);
            if exists(&path)? {
                ensure(
                    read_bounded(&path)? == read_bounded(&self.directory.join(name))?,
                    "Staged metadata changed",
                )?;
                fs::remove_file(path).map_err(|e| e.to_string())?;
            }
        }
        // The host owns downloaded ZIPs and cleans its content-addressed cache in Wave 2.
        if exists(&self.plan.stage_dir)? {
            fs::remove_dir(&self.plan.stage_dir).map_err(|e| e.to_string())?;
        }
        let recovery = self.directory.join("recovery/renpylens-updater.exe");
        if exists(&recovery)? {
            check_record(
                &recovery,
                self.old_manifest.records()["renpylens-updater.exe"],
            )?;
            platform::deletion_access(&recovery)?;
            fs::remove_file(recovery).map_err(|e| e.to_string())?;
        }
        if exists(&self.directory.join("recovery"))? {
            fs::remove_dir(self.directory.join("recovery")).map_err(|e| e.to_string())?;
        }
        for name in PROOFS {
            let path = self.directory.join(name);
            if exists(&path)? {
                platform::check_existing(&path, false)?;
                fs::remove_file(path).map_err(|e| e.to_string())?;
            }
        }
        // Keep the recovery receipt until every other owned leaf has been removed.
        ensure(
            fs::read_dir(&self.directory)
                .map_err(|e| e.to_string())?
                .count()
                == 1,
            "Unknown file prevents transaction cleanup",
        )?;
        fs::remove_file(receipt).map_err(|e| e.to_string())?;
        fs::remove_dir(&self.directory).map_err(|e| e.to_string())?;
        for relative in self.journal.created_dirs.iter().rev() {
            let path = self.plan.install_dir.join(&relative.path);
            if exists(&path)? && relative.identity.as_ref() == Some(&platform::identity(&path)?) {
                platform::check_existing(&path, true)?;
                let _ = fs::remove_dir(path);
            }
        }
        Ok(())
    }
}

const PROOFS: [&str; 8] = [
    "old-manifest.json",
    "old-manifest.json.sig",
    "new-manifest.json",
    "new-manifest.json.sig",
    "latest.json",
    "latest.json.sig",
    "plan.json",
    "journal.json",
];

fn restore_cleanup_proofs(directory: &Path, trust: &TrustStore) -> Result<()> {
    let path = directory.join("cleanup-receipt.json");
    if !exists(&path)? {
        return Ok(());
    }
    let proofs: BTreeMap<String, Vec<u8>> =
        serde_json::from_slice(&read_bounded(&path)?).map_err(|e| e.to_string())?;
    ensure(
        proofs.len() == PROOFS.len() && PROOFS.iter().all(|name| proofs.contains_key(*name)),
        "Invalid cleanup receipt",
    )?;
    for (kind, raw, signature) in [
        ("manifest", "old-manifest.json", "old-manifest.json.sig"),
        ("manifest", "new-manifest.json", "new-manifest.json.sig"),
        ("latest", "latest.json", "latest.json.sig"),
    ] {
        verify(kind, &proofs[raw], &proofs[signature], trust)?;
    }
    let plan: Plan = serde_json::from_slice(&proofs["plan.json"]).map_err(|e| e.to_string())?;
    plan.validate()?;
    ensure(
        directory
            == plan
                .install_dir
                .join(".update-backup")
                .join(&plan.transaction_id),
        "Cleanup receipt destination mismatch",
    )?;
    let _lock = InstallLock::acquire(&plan.install_dir)?;
    let mut guards = Directories::new(&plan.install_dir)?;
    guards.parents(
        &plan.install_dir,
        &format!(".update-backup/{}/placeholder", plan.transaction_id),
        false,
    )?;
    for (name, raw) in proofs {
        let path = directory.join(name);
        if !exists(&path)? {
            write_new(&path, &raw)?;
        } else {
            ensure(read_bounded(&path)? == raw, "Cleanup proof changed")?;
        }
    }
    Ok(())
}

fn json_bytes_result(plan: &Plan, state: &str, identity: &FileIdentity) -> Result<Vec<u8>> {
    let result = LastResult {
        schema_version: 1,
        install_identity: identity.clone(),
        transaction_id: plan.transaction_id.clone(),
        result: state.into(),
        version: if state == "committed" {
            plan.new_version.clone()
        } else {
            plan.old_version.clone()
        },
    };
    serde_json::to_vec(&result).map_err(|e| e.to_string())
}

fn validate_result_file(path: &Path, identity: &FileIdentity) -> Result<()> {
    let result: LastResult = serde_json::from_slice(&read_bounded(path)?)
        .map_err(|_| "Unrecognized result file; user content preserved")?;
    ensure(
        result.schema_version == 1
            && result.install_identity == *identity
            && ["committed", "rolled_back"].contains(&result.result.as_str()),
        "Result file belongs to another installation",
    )?;
    version(&result.version)?;
    valid_transaction_id(&result.transaction_id)
}

fn scan_payload(root: &Path) -> Result<BTreeSet<String>> {
    let mut files = BTreeSet::new();
    let mut pending = vec![root.to_path_buf()];
    while let Some(directory) = pending.pop() {
        platform::check_existing(&directory, true)?;
        for entry in fs::read_dir(directory).map_err(|e| e.to_string())? {
            let entry = entry.map_err(|e| e.to_string())?;
            let path = entry.path();
            let relative = path
                .strip_prefix(root)
                .unwrap()
                .to_str()
                .ok_or("Non-Unicode update path")?
                .replace('\\', "/");
            valid_path(&relative, META.contains(&relative.as_str()))?;
            if entry.file_type().map_err(|e| e.to_string())?.is_dir() {
                pending.push(path);
            } else {
                platform::check_existing(&path, false)?;
                files.insert(relative);
            }
            ensure(
                files.len() + pending.len() <= 32770,
                "Too many staged entries",
            )?;
        }
    }
    Ok(files)
}

fn remove_owned_parents<'a>(root: &Path, paths: impl Iterator<Item = &'a str>) -> Result<()> {
    if !exists(root)? {
        return Ok(());
    }
    let mut parents = BTreeSet::new();
    for path in paths {
        for (i, _) in path.match_indices('/') {
            parents.insert(path[..i].to_owned());
        }
    }
    let mut parents: Vec<_> = parents.into_iter().collect();
    parents.sort_by_key(|path| std::cmp::Reverse(path.len()));
    for relative in parents {
        let path = root.join(relative);
        if exists(&path)? {
            platform::check_existing(&path, true)?;
            fs::remove_dir(path).map_err(|e| e.to_string())?;
        }
    }
    platform::check_existing(root, true)?;
    fs::remove_dir(root).map_err(|e| e.to_string())
}
