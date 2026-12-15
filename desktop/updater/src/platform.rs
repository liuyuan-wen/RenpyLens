//! Win32 handles keep directory identities fixed throughout a transaction.
use crate::{ensure, Result};
use serde::{Deserialize, Serialize};
use std::{
    collections::BTreeMap,
    fs,
    os::windows::{
        ffi::OsStrExt,
        io::{AsRawHandle, FromRawHandle},
    },
    path::{Path, PathBuf},
    ptr,
    time::{Duration, Instant},
};
use windows_sys::Win32::{
    Foundation::*, Globalization::LCMapStringEx, Security::Cryptography::*, Storage::FileSystem::*,
    System::Threading::*,
};

pub fn wide(path: &Path) -> Vec<u16> {
    path.as_os_str().encode_wide().chain(Some(0)).collect()
}
pub fn error() -> String {
    std::io::Error::last_os_error().to_string()
}

pub struct Handle(pub HANDLE);
impl Drop for Handle {
    fn drop(&mut self) {
        unsafe {
            CloseHandle(self.0);
        }
    }
}

pub fn case_key(value: &str) -> Result<String> {
    let input: Vec<_> = value.encode_utf16().collect();
    let locale = [0u16];
    let n = unsafe {
        LCMapStringEx(
            locale.as_ptr(),
            0x200,
            input.as_ptr(),
            input.len() as i32,
            ptr::null_mut(),
            0,
            ptr::null(),
            ptr::null(),
            0,
        )
    };
    ensure(n > 0, "Windows case mapping failed")?;
    let mut output = vec![0u16; n as usize];
    let n = unsafe {
        LCMapStringEx(
            locale.as_ptr(),
            0x200,
            input.as_ptr(),
            input.len() as i32,
            output.as_mut_ptr(),
            n,
            ptr::null(),
            ptr::null(),
            0,
        )
    };
    ensure(n > 0, "Windows case mapping failed")?;
    String::from_utf16(&output).map_err(|e| e.to_string())
}

pub fn open(path: &Path, access: u32, sharing: u32) -> Result<Handle> {
    let h = unsafe {
        CreateFileW(
            wide(path).as_ptr(),
            access,
            sharing,
            ptr::null(),
            OPEN_EXISTING,
            FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS,
            ptr::null_mut(),
        )
    };
    if h == INVALID_HANDLE_VALUE {
        Err(error())
    } else {
        Ok(Handle(h))
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FileIdentity {
    pub volume: u32,
    pub index: u64,
}

pub fn information(handle: &Handle) -> Result<BY_HANDLE_FILE_INFORMATION> {
    let mut info = unsafe { std::mem::zeroed() };
    ensure(
        unsafe { GetFileInformationByHandle(handle.0, &mut info) } != 0,
        "File identity unavailable",
    )?;
    ensure(
        info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT == 0,
        "Reparse point rejected",
    )?;
    ensure(
        info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY != 0 || info.nNumberOfLinks == 1,
        "Hard link rejected",
    )?;
    Ok(info)
}

pub fn identity(path: &Path) -> Result<FileIdentity> {
    let h = open(
        path,
        FILE_READ_ATTRIBUTES,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
    )?;
    let info = information(&h)?;
    Ok(FileIdentity {
        volume: info.dwVolumeSerialNumber,
        index: ((info.nFileIndexHigh as u64) << 32) | info.nFileIndexLow as u64,
    })
}

pub fn check_existing(path: &Path, directory: bool) -> Result<()> {
    let h = open(
        path,
        FILE_READ_ATTRIBUTES,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
    )?;
    let info = information(&h)?;
    ensure(
        (info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY != 0) == directory,
        "Unexpected file type",
    )
}

pub struct Directories {
    held: BTreeMap<PathBuf, Handle>,
}
impl Directories {
    pub fn new(root: &Path) -> Result<Self> {
        ensure(root.is_absolute(), "Expected absolute installation path")?;
        let mut result = Self {
            held: BTreeMap::new(),
        };
        let mut ancestors: Vec<_> = root.ancestors().collect();
        ancestors.reverse();
        for directory in ancestors {
            result.hold(directory)?;
        }
        Ok(result)
    }
    pub fn hold(&mut self, path: &Path) -> Result<()> {
        if self.held.contains_key(path) {
            return Ok(());
        }
        let h = open(
            path,
            FILE_READ_ATTRIBUTES,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
        )?;
        let info = information(&h)?;
        ensure(
            info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY != 0,
            "Expected directory",
        )?;
        self.held.insert(path.to_path_buf(), h);
        Ok(())
    }
    pub fn parents(&mut self, root: &Path, relative: &str, create: bool) -> Result<()> {
        let mut directory = root.to_path_buf();
        let parts: Vec<_> = relative.split('/').collect();
        for part in &parts[..parts.len() - 1] {
            directory.push(part);
            if !create && !directory.try_exists().map_err(|e| e.to_string())? {
                return Ok(());
            }
            if create && !directory.try_exists().map_err(|e| e.to_string())? {
                fs::create_dir(&directory).map_err(|e| e.to_string())?;
            }
            self.hold(&directory)?;
        }
        Ok(())
    }
}

pub struct InstallLock {
    mutex: Handle,
    pub identity: FileIdentity,
    _root: Handle,
}
impl InstallLock {
    pub fn acquire(root: &Path) -> Result<Self> {
        let h = open(
            root,
            FILE_READ_ATTRIBUTES,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
        )?;
        let info = information(&h)?;
        let id = identity(root)?;
        ensure(
            info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY != 0,
            "Expected installation directory",
        )?;
        let name = wide(Path::new(&format!(
            "Global\\RenpyLens-update-{:x}-{:x}",
            id.volume, id.index
        )));
        let raw = unsafe { CreateMutexW(ptr::null(), 0, name.as_ptr()) };
        ensure(!raw.is_null(), "Unable to open update lock")?;
        let mutex = Handle(raw);
        let wait = unsafe { WaitForSingleObject(raw, 0) };
        ensure(
            wait == WAIT_OBJECT_0 || wait == WAIT_ABANDONED,
            "Another updater owns this installation",
        )?;
        Ok(Self {
            mutex,
            identity: id,
            _root: h,
        })
    }
}
impl Drop for InstallLock {
    fn drop(&mut self) {
        unsafe {
            ReleaseMutex(self.mutex.0);
        }
    }
}

pub fn rename(source: &Path, destination: &Path, replace: bool) -> Result<()> {
    let flags = MOVEFILE_WRITE_THROUGH
        | if replace {
            MOVEFILE_REPLACE_EXISTING
        } else {
            0
        };
    if unsafe { MoveFileExW(wide(source).as_ptr(), wide(destination).as_ptr(), flags) } == 0 {
        Err(error())
    } else {
        Ok(())
    }
}

pub fn deletion_access(path: &Path) -> Result<()> {
    let until = Instant::now() + Duration::from_secs(1);
    loop {
        let raw = unsafe {
            CreateFileW(
                wide(path).as_ptr(),
                FILE_READ_ATTRIBUTES | DELETE,
                FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                ptr::null(),
                OPEN_EXISTING,
                FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS,
                ptr::null_mut(),
            )
        };
        if raw != INVALID_HANDLE_VALUE {
            information(&Handle(raw))?;
            return Ok(());
        }
        let code = unsafe { GetLastError() };
        if ![ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION].contains(&code)
            || Instant::now() >= until
        {
            return Err(std::io::Error::from_raw_os_error(code as i32).to_string());
        }
        std::thread::sleep(Duration::from_millis(25));
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProcessIdentity {
    pub pid: u32,
    pub creation_time_100ns: u64,
}

pub struct Process {
    handle: Handle,
    pub pid: u32,
}
impl Process {
    pub fn open(expected: &ProcessIdentity, image: Option<&Path>) -> Result<Self> {
        let raw = unsafe {
            OpenProcess(
                SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION,
                0,
                expected.pid,
            )
        };
        ensure(!raw.is_null(), "Unable to open expected process")?;
        let process = Self {
            handle: Handle(raw),
            pid: expected.pid,
        };
        ensure(
            process.creation_time()? == expected.creation_time_100ns,
            "Process identity changed",
        )?;
        if let Some(image) = image {
            ensure(
                identity(&process.image()?)? == identity(image)?,
                "Unexpected process executable",
            )?;
        }
        Ok(process)
    }
    pub fn current_identity() -> Result<ProcessIdentity> {
        Self::inspect(unsafe { GetCurrentProcessId() })
    }
    pub fn inspect(pid: u32) -> Result<ProcessIdentity> {
        let raw = unsafe { OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, 0, pid) };
        ensure(!raw.is_null(), "Unable to inspect process")?;
        let process = Self {
            handle: Handle(raw),
            pid,
        };
        Ok(ProcessIdentity {
            pid,
            creation_time_100ns: process.creation_time()?,
        })
    }
    pub fn gone(expected: &ProcessIdentity) -> Result<bool> {
        let raw = unsafe {
            OpenProcess(
                SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION,
                0,
                expected.pid,
            )
        };
        if raw.is_null() {
            return if unsafe { GetLastError() } == ERROR_INVALID_PARAMETER {
                Ok(true)
            } else {
                Err(error())
            };
        }
        let process = Self {
            handle: Handle(raw),
            pid: expected.pid,
        };
        if process.creation_time()? != expected.creation_time_100ns {
            return Ok(true);
        }
        process.wait(Duration::ZERO)
    }
    pub fn creation_time(&self) -> Result<u64> {
        let mut times = [FILETIME {
            dwLowDateTime: 0,
            dwHighDateTime: 0,
        }; 4];
        let ptr = times.as_mut_ptr();
        ensure(
            unsafe { GetProcessTimes(self.handle.0, ptr, ptr.add(1), ptr.add(2), ptr.add(3)) } != 0,
            "Process time unavailable",
        )?;
        Ok(((times[0].dwHighDateTime as u64) << 32) | times[0].dwLowDateTime as u64)
    }
    pub fn image(&self) -> Result<PathBuf> {
        let mut buffer = vec![0u16; 32768];
        let mut size = buffer.len() as u32;
        ensure(
            unsafe { QueryFullProcessImageNameW(self.handle.0, 0, buffer.as_mut_ptr(), &mut size) }
                != 0,
            "Process image unavailable",
        )?;
        Ok(PathBuf::from(
            String::from_utf16(&buffer[..size as usize]).map_err(|e| e.to_string())?,
        ))
    }
    pub fn wait(&self, duration: Duration) -> Result<bool> {
        match unsafe {
            WaitForSingleObject(
                self.handle.0,
                duration.as_millis().min(u32::MAX as u128) as u32,
            )
        } {
            WAIT_OBJECT_0 => Ok(true),
            WAIT_TIMEOUT => Ok(false),
            _ => Err(error()),
        }
    }
}

pub fn nonce() -> Result<String> {
    let mut bytes = [0u8; 32];
    ensure(
        unsafe {
            BCryptGenRandom(
                ptr::null_mut(),
                bytes.as_mut_ptr(),
                32,
                BCRYPT_USE_SYSTEM_PREFERRED_RNG,
            )
        } == 0,
        "Random generator failed",
    )?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

pub fn pipe_client(name: &str, expected_server: u32, deadline: Duration) -> Result<fs::File> {
    ensure(
        name.starts_with("\\\\.\\pipe\\RenpyLens-update-") && !name[9..].contains(['/', ':']),
        "Invalid private pipe name",
    )?;
    let until = Instant::now() + deadline;
    loop {
        let raw = unsafe {
            CreateFileW(
                wide(Path::new(name)).as_ptr(),
                FILE_GENERIC_READ | FILE_GENERIC_WRITE,
                0,
                ptr::null(),
                OPEN_EXISTING,
                0,
                ptr::null_mut(),
            )
        };
        if raw != INVALID_HANDLE_VALUE {
            let handle = Handle(raw);
            let mut pid = 0;
            ensure(
                unsafe {
                    windows_sys::Win32::System::Pipes::GetNamedPipeServerProcessId(raw, &mut pid)
                } != 0
                    && pid == expected_server,
                "IPC server identity mismatch",
            )?;
            let file = unsafe { fs::File::from_raw_handle(handle.0) };
            std::mem::forget(handle);
            return Ok(file);
        }
        if Instant::now() >= until {
            return Err("IPC connection timed out".into());
        }
        std::thread::sleep(Duration::from_millis(25));
    }
}

pub fn raw_handle(file: &fs::File) -> HANDLE {
    file.as_raw_handle()
}
