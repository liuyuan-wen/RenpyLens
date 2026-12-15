//! v1 wire frames are bounded UTF-8 JSON lines on local byte-mode named pipes.
use crate::{ensure, platform, Result};
use serde::{Deserialize, Serialize};
use std::{
    fs::File,
    io::{Read, Write},
    path::Path,
    ptr,
    time::{Duration, Instant},
};
use windows_sys::Win32::{Foundation::*, Storage::FileSystem::*, System::Pipes::*};

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Frame {
    pub protocol_version: u32,
    pub transaction_id: String,
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub nonce: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub version: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub helper_pid: Option<u32>,
}

impl Frame {
    pub fn new(transaction_id: &str, message: &str) -> Self {
        Self {
            protocol_version: 1,
            transaction_id: transaction_id.into(),
            message: message.into(),
            nonce: None,
            version: None,
            helper_pid: None,
        }
    }
    pub fn expect(&self, transaction_id: &str, message: &str) -> Result<()> {
        ensure(
            self.protocol_version == 1
                && self.transaction_id == transaction_id
                && self.message == message,
            "Unexpected IPC frame",
        )
    }
}

pub fn send(pipe: &mut File, frame: &Frame) -> Result<()> {
    let mut bytes = serde_json::to_vec(frame).map_err(|e| e.to_string())?;
    ensure(bytes.len() < 65536, "IPC frame too large")?;
    bytes.push(b'\n');
    pipe.write_all(&bytes).map_err(|e| e.to_string())
}

pub fn receive(pipe: &mut File, timeout: Duration) -> Result<Frame> {
    let until = Instant::now() + timeout;
    let mut output = Vec::new();
    loop {
        let mut available = 0;
        ensure(
            unsafe {
                PeekNamedPipe(
                    platform::raw_handle(pipe),
                    ptr::null_mut(),
                    0,
                    ptr::null_mut(),
                    &mut available,
                    ptr::null_mut(),
                )
            } != 0,
            "IPC disconnected",
        )?;
        if available > 0 {
            let mut byte = [0];
            pipe.read_exact(&mut byte).map_err(|e| e.to_string())?;
            if byte[0] == b'\n' {
                return serde_json::from_slice(&output).map_err(|e| e.to_string());
            }
            output.push(byte[0]);
            ensure(output.len() < 65536, "IPC frame too large")?;
        } else {
            ensure(Instant::now() < until, "IPC timed out")?;
            std::thread::sleep(Duration::from_millis(10));
        }
    }
}

pub struct Server {
    pub name: String,
    handle: platform::Handle,
}
impl Server {
    pub fn new() -> Result<Self> {
        let name = format!("\\\\.\\pipe\\RenpyLens-update-{}", platform::nonce()?);
        let mut descriptor = ptr::null_mut();
        let sddl = platform::wide(Path::new("D:P(A;;GA;;;OW)(A;;GA;;;SY)"));
        ensure(
            unsafe {
                windows_sys::Win32::Security::Authorization::ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl.as_ptr(),1,&mut descriptor,ptr::null_mut())
            } != 0,
            "Unable to restrict IPC permissions",
        )?;
        let security = windows_sys::Win32::Security::SECURITY_ATTRIBUTES {
            nLength: std::mem::size_of::<windows_sys::Win32::Security::SECURITY_ATTRIBUTES>()
                as u32,
            lpSecurityDescriptor: descriptor,
            bInheritHandle: 0,
        };
        let raw = unsafe {
            CreateNamedPipeW(
                platform::wide(Path::new(&name)).as_ptr(),
                PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE,
                PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_NOWAIT | PIPE_REJECT_REMOTE_CLIENTS,
                1,
                65536,
                65536,
                1000,
                &security,
            )
        };
        unsafe {
            LocalFree(descriptor);
        }
        ensure(raw != INVALID_HANDLE_VALUE, "Unable to create private IPC")?;
        Ok(Self {
            name,
            handle: platform::Handle(raw),
        })
    }
    pub fn accept(&self, expected_pid: u32, timeout: Duration) -> Result<File> {
        use std::os::windows::io::FromRawHandle;
        let until = Instant::now() + timeout;
        loop {
            let connected = unsafe { ConnectNamedPipe(self.handle.0, ptr::null_mut()) } != 0;
            let error = unsafe { GetLastError() };
            if connected || error == ERROR_PIPE_CONNECTED {
                let mut pid = 0;
                ensure(
                    unsafe { GetNamedPipeClientProcessId(self.handle.0, &mut pid) } != 0
                        && pid == expected_pid,
                    "Unexpected IPC client",
                )?;
                let mut duplicated = ptr::null_mut();
                ensure(
                    unsafe {
                        DuplicateHandle(
                            windows_sys::Win32::System::Threading::GetCurrentProcess(),
                            self.handle.0,
                            windows_sys::Win32::System::Threading::GetCurrentProcess(),
                            &mut duplicated,
                            0,
                            0,
                            DUPLICATE_SAME_ACCESS,
                        )
                    } != 0,
                    "Unable to duplicate pipe",
                )?;
                return Ok(unsafe { File::from_raw_handle(duplicated) });
            }
            ensure(
                error == ERROR_PIPE_LISTENING || error == ERROR_NO_DATA,
                "Unable to accept IPC",
            )?;
            ensure(Instant::now() < until, "Health connection timed out")?;
            std::thread::sleep(Duration::from_millis(20));
        }
    }
}
