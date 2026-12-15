//! Health confirmation is the final gate before backup removal.
use crate::{
    ipc::{Frame, Server},
    platform::Process,
    transaction::Transaction,
    *,
};
use std::{
    process::Child,
    time::{Duration, Instant},
};

pub fn finish(
    mut transaction: Transaction,
    spawn: impl FnOnce(&Server, &str, &transaction::Plan) -> Result<Child>,
    timeout: Duration,
    shutdown_timeout: Duration,
) -> Result<()> {
    let mut child: Option<Child> = None;
    let mut channel = None;
    let result = (|| {
        let server = Server::new()?;
        let nonce = platform::nonce()?;
        let deadline = Instant::now() + timeout;
        child = Some(spawn(&server, &nonce, &transaction.plan)?);
        let process = child.as_mut().unwrap();
        transaction.record_new_process(Process::inspect(process.id())?)?;
        channel = Some(server.accept(
            process.id(),
            deadline.saturating_duration_since(Instant::now()),
        )?);
        let frame = ipc::receive(
            channel.as_mut().unwrap(),
            deadline.saturating_duration_since(Instant::now()),
        )?;
        frame.expect(&transaction.plan.transaction_id, "HEALTHY")?;
        ensure(
            frame.nonce.as_deref() == Some(nonce.as_str())
                && frame.version.as_deref() == Some(transaction.plan.new_version.as_str()),
            "Health proof mismatch",
        )?;
        ensure(
            process.try_wait().map_err(|e| e.to_string())?.is_none(),
            "New process exited",
        )?;
        transaction.commit()?;
        let _ = ipc::send(
            channel.as_mut().unwrap(),
            &Frame::new(&transaction.plan.transaction_id, "COMMITTED"),
        );
        Ok(())
    })();
    if let Err(error) = result {
        if let Some(pipe) = &mut channel {
            let _ = ipc::send(
                pipe,
                &Frame::new(&transaction.plan.transaction_id, "SHUTDOWN"),
            );
        }
        if let Some(process) = &mut child {
            if process.try_wait().map_err(|e| e.to_string())?.is_none() {
                let identity = Process::inspect(process.id())?;
                ensure(
                    Process::open(&identity, None)?.wait(shutdown_timeout)?,
                    "New process still running; recovery required",
                )?;
            }
        }
        transaction.rollback()?;
        transaction.cleanup()?;
        return Err(error);
    }
    transaction.cleanup()
}
