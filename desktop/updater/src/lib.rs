//! Private updater protocol and transaction engine. Production trust is compiled in.
pub mod ipc;
pub mod profile;
pub mod lifecycle;
pub mod platform;
pub mod transaction;

use base64::{engine::general_purpose::STANDARD, Engine};
use ed25519_dalek::{Signature, VerifyingKey};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    io::{Read, Write},
    path::Path,
};

pub const PROTOCOL_VERSION: u32 = 1;
pub const MANIFEST: &str = "portable-manifest.json";
pub const META: [&str; 2] = [MANIFEST, "portable-manifest.json.sig"];
pub const EMBEDDED_TRUST: &[u8] = include_bytes!("../../../assets/update-trust.json");
pub type Result<T> = std::result::Result<T, String>;

pub fn ensure(ok: bool, message: &str) -> Result<()> {
    if ok {
        Ok(())
    } else {
        Err(message.into())
    }
}

pub fn hash(raw: &[u8]) -> String {
    format!("{:x}", Sha256::digest(raw))
}

pub fn hash_file(path: &Path) -> Result<(u64, String)> {
    let mut file = fs::File::open(path).map_err(|e| e.to_string())?;
    let mut digest = Sha256::new();
    let mut buffer = [0u8; 65536];
    let mut count = 0;
    loop {
        let size = file.read(&mut buffer).map_err(|e| e.to_string())?;
        if size == 0 {
            break;
        }
        count += size as u64;
        digest.update(&buffer[..size]);
    }
    Ok((count, format!("{:x}", digest.finalize())))
}

pub fn read_bounded(path: &Path) -> Result<Vec<u8>> {
    platform::check_existing(path, false)?;
    let mut file = fs::File::open(path)
        .map_err(|e| e.to_string())?
        .take(16 * 1024 * 1024 + 1);
    let mut raw = Vec::new();
    file.read_to_end(&mut raw).map_err(|e| e.to_string())?;
    ensure(raw.len() <= 16 * 1024 * 1024, "Metadata too large")?;
    Ok(raw)
}

pub fn write_new(path: &Path, raw: &[u8]) -> Result<()> {
    let mut file = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|e| e.to_string())?;
    file.write_all(raw).map_err(|e| e.to_string())?;
    file.sync_all().map_err(|e| e.to_string())
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FileRecord {
    pub path: String,
    pub sha256: String,
    pub size: u64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest {
    pub schema_version: u32,
    pub product: String,
    pub version: String,
    pub platform: String,
    pub payload_layout: u32,
    pub updater_protocol: u32,
    pub requirements: String,
    pub runtime_deps_hash: String,
    pub files: Vec<FileRecord>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Package {
    pub asset_name: String,
    pub size: u64,
    pub unpacked_size: u64,
    pub sha256: String,
    pub urls: Vec<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Packages {
    pub full: Package,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub patch: Option<Package>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Latest {
    pub schema_version: u32,
    pub product: String,
    pub channel: String,
    pub version: String,
    pub tag_name: String,
    pub platform: String,
    pub minimum_installed_version: String,
    pub minimum_updater_protocol: u32,
    pub published_at: String,
    pub release_url: String,
    pub notes_summary: BTreeMap<String, String>,
    pub archive_root: String,
    pub manifest_sha256: String,
    pub runtime_deps_hash: String,
    pub packages: Packages,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TrustKey {
    pub key_id: String,
    pub public_key: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TrustStore {
    pub schema_version: u32,
    pub keys: Vec<TrustKey>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Envelope {
    key_id: String,
    signature: String,
}

fn decode(value: &str, length: usize) -> Result<Vec<u8>> {
    let bytes = STANDARD.decode(value).map_err(|e| e.to_string())?;
    ensure(
        bytes.len() == length && STANDARD.encode(&bytes) == value,
        "Noncanonical Base64",
    )?;
    Ok(bytes)
}

pub fn verify(kind: &str, raw: &[u8], envelope: &[u8], trust: &TrustStore) -> Result<()> {
    ensure(trust.schema_version == 1, "Unknown trust format")?;
    let envelope: Envelope = serde_json::from_slice(envelope).map_err(|e| e.to_string())?;
    let mut ids = BTreeSet::new();
    for key in &trust.keys {
        ensure(
            !key.key_id.is_empty()
                && key.key_id.len() <= 64
                && key
                    .key_id
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b"_-".contains(&c))
                && ids.insert(&key.key_id),
            "Invalid trust key ID",
        )?;
        decode(&key.public_key, 32)?;
    }
    let key = trust
        .keys
        .iter()
        .find(|key| key.key_id == envelope.key_id)
        .ok_or("Unknown update signing key")?;
    let public: [u8; 32] = decode(&key.public_key, 32)?.try_into().unwrap();
    let signature =
        Signature::from_slice(&decode(&envelope.signature, 64)?).map_err(|e| e.to_string())?;
    let prefix = match kind {
        "manifest" => b"RenpyLens/portable-manifest/v2\0".as_slice(),
        "latest" => b"RenpyLens/latest/v1\0".as_slice(),
        _ => return Err("Unknown signature domain".into()),
    };
    let public = VerifyingKey::from_bytes(&public).map_err(|e| e.to_string())?;
    ensure(!public.is_weak(), "Weak update signing key")?;
    public
        .verify_strict(&[prefix, raw].concat(), &signature)
        .map_err(|e| e.to_string())
}

pub fn valid_path(path: &str, metadata: bool) -> Result<()> {
    ensure(
        !path.is_empty() && path.len() <= 4096,
        "Invalid update path",
    )?;
    for part in path.split('/') {
        ensure(
            !part.is_empty()
                && part != "."
                && part != ".."
                && !part.ends_with([' ', '.'])
                && !part.chars().any(|c| c < ' ' || "\\:<>\"|?*".contains(c)),
            "Unsafe Windows path",
        )?;
        let stem = part.split('.').next().unwrap().to_uppercase();
        let device = ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"].contains(&stem.as_str())
            || ["COM", "LPT"].iter().any(|prefix| {
                stem.strip_prefix(prefix)
                    .is_some_and(|tail| tail.chars().count() == 1 && "123456789¹²³".contains(tail))
            });
        ensure(!device, "Windows device name")?;
    }
    let key = platform::case_key(path)?;
    ensure(
        !["DATA", ".GIT", ".UPDATE-STAGE", ".UPDATE-BACKUP"]
            .contains(&key.split('/').next().unwrap())
            && (metadata || !META.iter().any(|name| name.to_uppercase() == key)),
        "Protected update path",
    )
}

pub fn dependency(path: &str) -> bool {
    let parts: Vec<_> = path.split('/').collect();
    parts.starts_with(&["runtime", "_internal"])
        && (parts.len() < 4 || !["assets", "profiles", "renpylens_sdk"].contains(&parts[2]))
}

pub fn validate_files(files: &[FileRecord]) -> Result<()> {
    ensure(
        !files.is_empty() && files.len() <= 32768,
        "Invalid file count",
    )?;
    let mut paths = BTreeSet::new();
    let mut dirs = BTreeSet::new();
    let mut total = 0u64;
    for file in files {
        valid_path(&file.path, false)?;
        valid_hash(&file.sha256)?;
        total = total.checked_add(file.size).ok_or("Payload too large")?;
        let key = platform::case_key(&file.path)?;
        ensure(paths.insert(key.clone()), "Case-equivalent duplicate path")?;
        for (i, _) in key.match_indices('/') {
            dirs.insert(key[..i].to_owned());
        }
    }
    ensure(
        total <= 2 * 1024 * 1024 * 1024 && paths.is_disjoint(&dirs),
        "Oversized payload or file/directory collision",
    )
}

pub fn valid_hash(value: &str) -> Result<()> {
    ensure(
        value.len() == 64
            && value
                .bytes()
                .all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c)),
        "Invalid SHA-256",
    )
}

pub fn valid_transaction_id(value: &str) -> Result<()> {
    let bytes = value.as_bytes();
    ensure(
        bytes.len() == 36
            && bytes.iter().enumerate().all(|(i, c)| {
                if [8, 13, 18, 23].contains(&i) {
                    *c == b'-'
                } else {
                    c.is_ascii_digit() || (b'a'..=b'f').contains(c)
                }
            }),
        "Invalid transaction ID",
    )
}

pub fn runtime_hash(files: &[FileRecord]) -> Result<String> {
    validate_files(files)?;
    let mut ordered: Vec<_> = files.iter().filter(|file| dependency(&file.path)).collect();
    ordered.sort_by(|a, b| a.path.as_bytes().cmp(b.path.as_bytes()));
    let mut hash = Sha256::new();
    hash.update(b"RenpyLens/runtime-deps/v1\0");
    for file in ordered {
        hash.update(format!("{}\0{}\0{}\n", file.path, file.size, file.sha256).as_bytes());
    }
    Ok(format!("{:x}", hash.finalize()))
}

pub fn version(value: &str) -> Result<[u32; 3]> {
    let parts: Vec<_> = value
        .strip_prefix('v')
        .ok_or("Expected stable version")?
        .split('.')
        .collect();
    ensure(parts.len() == 3, "Expected vX.Y.Z")?;
    let mut result = [0; 3];
    for (i, part) in parts.iter().enumerate() {
        ensure(
            !part.is_empty()
                && (part.len() == 1 || !part.starts_with('0'))
                && part.bytes().all(|c| c.is_ascii_digit()),
            "Invalid version component",
        )?;
        result[i] = part.parse().map_err(|_| "Version component too large")?;
    }
    Ok(result)
}

impl Manifest {
    pub fn validate(&self) -> Result<()> {
        ensure(
            self.schema_version == 2
                && self.product == "RenpyLens"
                && self.platform == "windows-x64"
                && self.payload_layout == 1
                && self.updater_protocol == 1,
            "Unsupported manifest",
        )?;
        version(&self.version)?;
        ensure(
            self.runtime_deps_hash == runtime_hash(&self.files)?,
            "Runtime dependency fingerprint mismatch",
        )
    }
    pub fn records(&self) -> BTreeMap<&str, &FileRecord> {
        self.files.iter().map(|f| (f.path.as_str(), f)).collect()
    }
}

impl Latest {
    pub fn validate(&self) -> Result<()> {
        ensure(
            self.schema_version == 1
                && self.product == "RenpyLens"
                && self.channel == "stable"
                && self.platform == "windows-x64"
                && self.minimum_updater_protocol == 1
                && self.tag_name == self.version,
            "Unsupported release",
        )?;
        ensure(
            version(&self.minimum_installed_version)? <= version(&self.version)?,
            "Minimum version exceeds target",
        )?;
        ensure(
            self.archive_root == format!("RenpyLens_{}_windows_x64", self.version)
                && self.release_url
                    == format!(
                        "https://github.com/liuyuan-wen/RenpyLens/releases/tag/{}",
                        self.version
                    ),
            "Unexpected release identity",
        )?;
        valid_hash(&self.manifest_sha256)?;
        valid_hash(&self.runtime_deps_hash)?;
        let stamp = self.published_at.as_bytes();
        ensure(
            stamp.len() == 20
                && stamp.iter().enumerate().all(|(i, c)| match i {
                    4 | 7 => *c == b'-',
                    10 => *c == b'T',
                    13 | 16 => *c == b':',
                    19 => *c == b'Z',
                    _ => c.is_ascii_digit(),
                }),
            "Invalid publication time",
        )?;
        ensure(
            !self.notes_summary.is_empty()
                && self
                    .notes_summary
                    .values()
                    .all(|v| v.chars().count() <= 4096),
            "Invalid release notes",
        )?;
        for (kind, package) in [
            ("full", Some(&self.packages.full)),
            ("patch", self.packages.patch.as_ref()),
        ] {
            let Some(package) = package else {
                continue;
            };
            let suffix = if kind == "patch" { "_app_patch" } else { "" };
            ensure(
                package.asset_name == format!("{}{suffix}.zip", self.archive_root)
                    && package.size > 0
                    && package.size <= 1024 * 1024 * 1024
                    && package.unpacked_size > 0
                    && package.unpacked_size <= 2 * 1024 * 1024 * 1024,
                "Invalid package",
            )?;
            valid_hash(&package.sha256)?;
            ensure(
                !package.urls.is_empty() && package.urls.len() <= 16,
                "Invalid mirror count",
            )?;
            for url in &package.urls {
                let authority = url
                    .strip_prefix("https://")
                    .ok_or("Expected HTTPS mirror")?
                    .split('/')
                    .next()
                    .unwrap_or("");
                ensure(
                    !authority.is_empty()
                        && !authority.contains(['@', '#', '?', '\\', ' '])
                        && !url.contains('#')
                        && !url.chars().any(|c| c < ' '),
                    "Invalid mirror URL",
                )?;
            }
        }
        Ok(())
    }
}
