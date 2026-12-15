use renpylens_updater::{
    ipc::Frame,
    platform::Process,
    transaction::{Plan, Transaction},
    *,
};
use std::os::windows::process::CommandExt;
use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    time::Duration,
};

fn self_copy() -> Result<PathBuf> {
    let source = env::current_exe().map_err(|e| e.to_string())?;
    let directory = env::temp_dir().join(format!("RenpyLens-update-{}", platform::nonce()?));
    let _guards = platform::Directories::new(directory.parent().unwrap())?;
    fs::create_dir(&directory).map_err(|e| e.to_string())?;
    let destination = directory.join("renpylens-updater.exe");
    write_new(&destination, &fs::read(&source).map_err(|e| e.to_string())?)?;
    ensure(
        hash_file(&destination)? == hash_file(&source)?,
        "Helper copy changed",
    )?;
    Ok(destination)
}

fn launch(path: &Path) -> Result<std::process::Child> {
    Command::new(path)
        .current_dir(path.parent().unwrap())
        .env_remove("RENPYLENS_UPDATE_PIPE")
        .env_remove("RENPYLENS_UPDATE_NONCE")
        .env_remove("RENPYLENS_UPDATE_TRANSACTION")
        .env_remove("RENPYLENS_UPDATE_VERSION")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .creation_flags(0x08000000)
        .spawn()
        .map_err(|e| e.to_string())
}

fn apply(path: &Path, pipe: Option<&str>) -> Result<()> {
    let plan: Plan = serde_json::from_slice(&read_bounded(path)?).map_err(|e| e.to_string())?;
    plan.validate()?;
    ensure(
        !env::current_exe()
            .map_err(|e| e.to_string())?
            .starts_with(&plan.install_dir),
        "Copy the updater outside the installation before applying",
    )?;
    let parent = if Process::gone(&plan.parent)? {
        None
    } else {
        Some(Process::open(
            &plan.parent,
            Some(&plan.install_dir.join("RenpyLens.exe")),
        )?)
    };
    let core = if Process::gone(&plan.core)? {
        None
    } else {
        Some(Process::open(
            &plan.core,
            Some(&plan.install_dir.join("runtime/RenpyLensRuntime.exe")),
        )?)
    };
    let trust: TrustStore = serde_json::from_slice(EMBEDDED_TRUST).map_err(|e| e.to_string())?;
    let mut transaction = Transaction::prepare(plan, &trust)?;
    let wait = |process: &Option<Process>, timeout| match process {
        Some(p) => p.wait(timeout),
        None => Ok(true),
    };
    let mut transfer = None;
    let handshake = (|| {
        if let Some(name) = pipe {
            ensure(parent.is_some(), "Handoff host already exited")?;
            transfer = Some(platform::pipe_client(
                name,
                transaction.plan.parent.pid,
                Duration::from_secs(8),
            )?);
        }
        if let Some(channel) = &mut transfer {
            let mut frame = Frame::new(&transaction.plan.transaction_id, "READY");
            frame.helper_pid = Some(std::process::id());
            ipc::send(channel, &frame)?;
            let frame = ipc::receive(channel, Duration::from_secs(30))?;
            frame.expect(&transaction.plan.transaction_id, "ARM")?;
        } else {
            ensure(
                wait(&parent, Duration::ZERO)? && wait(&core, Duration::ZERO)?,
                "A running host requires READY/ARM IPC",
            )?;
        }
        ensure(
            wait(&parent, Duration::from_secs(30))? && wait(&core, Duration::from_secs(30))?,
            "Old processes did not exit",
        )
    })();
    if let Err(error) = handshake {
        transaction.rollback()?;
        transaction.cleanup()?;
        return Err(error);
    }
    if let Err(error) = transaction.install() {
        if transaction.state() == "rolled_back" {
            let executable = transaction.plan.install_dir.join("RenpyLens.exe");
            transaction.cleanup()?;
            let _ = launch(&executable);
        }
        return Err(error);
    }
    health(transaction)
}

fn health(transaction: Transaction) -> Result<()> {
    let old_executable = transaction.plan.install_dir.join("RenpyLens.exe");
    let transaction_id = transaction.plan.transaction_id.clone();
    let result = lifecycle::finish(
        transaction,
        |server, nonce, plan| {
            Command::new(plan.install_dir.join("RenpyLens.exe"))
                .current_dir(&plan.install_dir)
                .env("RENPYLENS_UPDATE_PIPE", &server.name)
                .env("RENPYLENS_UPDATE_NONCE", nonce)
                .env("RENPYLENS_UPDATE_TRANSACTION", &plan.transaction_id)
                .env("RENPYLENS_UPDATE_VERSION", &plan.new_version)
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .creation_flags(0x08000000)
                .spawn()
                .map_err(|e| e.to_string())
        },
        Duration::from_secs(90),
        Duration::from_secs(30),
    );
    if result.is_err() {
        let marker = old_executable
            .parent()
            .unwrap()
            .join(".update-backup/last-result.json");
        if let Ok(raw) = read_bounded(&marker) {
            if serde_json::from_slice::<serde_json::Value>(&raw)
                .ok()
                .is_some_and(|value| {
                    value["result"] == "rolled_back" && value["transaction_id"] == transaction_id
                })
            {
                let _ = launch(&old_executable);
            }
        }
    }
    result
}

fn run() -> Result<()> {
    let arguments: Vec<_> = env::args_os().skip(1).collect();
    if arguments == ["--protocol-version"] {
        println!("{PROTOCOL_VERSION}");
        return Ok(());
    }
    let executable = env::current_exe().map_err(|e| e.to_string())?;
    if arguments.is_empty() {
        let recovery = executable
            .parent()
            .filter(|p| p.file_name().is_some_and(|n| n == "recovery"))
            .ok_or("Use --apply <plan.json> or --recover <transaction-directory>")?;
        let transaction = recovery.parent().ok_or("Missing recovery transaction")?;
        let temporary = self_copy()?;
        Command::new(temporary)
            .arg("--recover")
            .arg(transaction)
            .creation_flags(0x08000000)
            .spawn()
            .map_err(|e| e.to_string())?;
        return Ok(());
    }
    if arguments.first().is_some_and(|a| a == "--recover") && arguments.len() == 2 {
        let directory = Path::new(&arguments[1]);
        if executable.starts_with(directory) {
            Command::new(self_copy()?)
                .args(&arguments)
                .creation_flags(0x08000000)
                .spawn()
                .map_err(|e| e.to_string())?;
            return Ok(());
        }
        let trust: TrustStore =
            serde_json::from_slice(EMBEDDED_TRUST).map_err(|e| e.to_string())?;
        let transaction = Transaction::recover(directory, &trust)?;
        let executable = transaction.plan.install_dir.join("RenpyLens.exe");
        transaction.cleanup()?;
        let _ = launch(&executable);
        return Ok(());
    }
    if arguments.first().is_some_and(|a| a == "--apply") && [2, 4].contains(&arguments.len()) {
        let pipe = if arguments.len() == 4 {
            ensure(arguments[2] == "--ipc-pipe", "Expected --ipc-pipe")?;
            Some(arguments[3].to_str().ok_or("Invalid pipe name")?)
        } else {
            None
        };
        return apply(Path::new(&arguments[1]), pipe);
    }
    Err("Unknown updater arguments".into())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("RenpyLens update failed: {error}");
        std::process::exit(1);
    }
}
