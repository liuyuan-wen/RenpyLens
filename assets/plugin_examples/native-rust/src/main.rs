//! Executable plugin: bounded JSON frames, bidirectional calls and cancellation.
use serde_json::{json, Value};
use std::{collections::{HashMap, HashSet}, env, io::{Read, Write}, net::TcpStream,
    sync::{Arc, Mutex, Condvar, atomic::{AtomicU64, Ordering}}, thread, time::{Duration, Instant}};
const MAX_FRAME: usize = 32 * 1024 * 1024;
const METHODS: [&str; 6] = ["callback", "echo", "emit", "fail", "received", "wait"];
fn receive(stream: &mut TcpStream) -> std::io::Result<Value> {
    let mut size = [0u8; 4]; stream.read_exact(&mut size)?;
    let length = u32::from_be_bytes(size) as usize;
    if length > MAX_FRAME { return Err(std::io::Error::other("oversized frame")); }
    let mut data = vec![0; length]; stream.read_exact(&mut data)?;
    serde_json::from_slice(&data).map_err(std::io::Error::other)
}
fn send(stream: &mut TcpStream, value: &Value) -> std::io::Result<()> {
    let data = serde_json::to_vec(value)?;
    if data.len() > MAX_FRAME { return Err(std::io::Error::other("oversized frame")); }
    stream.write_all(&(data.len() as u32).to_be_bytes())?; stream.write_all(&data)
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let port = env::var("RENPYLENS_PLUGIN_PORT")?;
    let token = env::var("RENPYLENS_PLUGIN_TOKEN")?;
    let mut stream = TcpStream::connect(format!("127.0.0.1:{port}"))?;
    send(&mut stream, &json!({"token":token,"protocol":1}))?;
    let output = Arc::new(Mutex::new(stream.try_clone()?));
    let cancelled = Arc::new(Mutex::new(HashSet::<u64>::new()));
    let responses = Arc::new((Mutex::new(HashMap::<u64,Value>::new()), Condvar::new()));
    let sequence = Arc::new(AtomicU64::new(1));
    let received = Arc::new(Mutex::new(String::new()));
    while let Ok(message) = receive(&mut stream) {
        let id = message["id"].as_u64().unwrap_or(0);
        if message["kind"] == "cancel" { cancelled.lock().unwrap().insert(id); continue; }
        if message["kind"] == "response" {
            responses.0.lock().unwrap().insert(id,message); responses.1.notify_all(); continue;
        }
        if message["kind"] != "request" { continue; }
        let (output,cancelled,responses,sequence,received) =
            (output.clone(),cancelled.clone(),responses.clone(),sequence.clone(),received.clone());
        thread::spawn(move || {
            let params = &message["params"];
            let host_call = |method:&str, mut values:Value| -> Result<Value,Value> {
                let call_id = sequence.fetch_add(1,Ordering::SeqCst);
                values["invocation"] = params["context"]["invocation"].clone();
                send(&mut output.lock().unwrap(),&json!({"kind":"request","id":call_id,"method":method,"params":values}))
                    .map_err(|e|json!({"code":"IPC_ERROR","message":e.to_string(),"details":null}))?;
                let deadline = Instant::now()+Duration::from_secs(15);
                let mut pending = responses.0.lock().unwrap();
                loop {
                    if let Some(reply)=pending.remove(&call_id) {
                        return if reply.get("error").is_some(){Err(reply["error"].clone())}else{Ok(reply["result"].clone())};
                    }
                    if Instant::now()>=deadline { return Err(json!({"code":"TIMEOUT","message":"Host callback timed out","details":null})); }
                    pending=responses.1.wait_timeout(pending,Duration::from_millis(50)).unwrap().0;
                }
            };
            let operation = message["method"].as_str().unwrap_or("");
            let method = params["method"].as_str().unwrap_or("");
            let mut result = json!({"kind":"response","id":id});
            if operation == "service" && method == "wait" {
                for _ in 0..200 {
                    if cancelled.lock().unwrap().contains(&id) { break; }
                    thread::sleep(Duration::from_millis(10));
                }
            }
            let value:Result<Value,Value> = if cancelled.lock().unwrap().remove(&id) {
                Err(json!({"code":"CANCELLED","message":"Plugin task cancelled","details":null}))
            } else {
                match operation {
                    "activate" => host_call("events.subscribe",json!({"event":"example.host.changed"})).map(|_|
                        json!({"ready":true,"services":{"example.conformance":METHODS}})),
                    "deactivate" => Ok(json!({"stopped":true})),
                    "event" => { *received.lock().unwrap()=params["payload"]["text"].as_str().unwrap_or("").to_string(); Ok(Value::Null) },
                    "service" if method == "echo" || method == "wait" => Ok(params["params"]["text"].clone()),
                    "service" if method == "received" => Ok(json!(*received.lock().unwrap())),
                    "service" if method == "callback" => host_call("services.call",json!({"service":"example.host","method":"echo","params":params["params"]})),
                    "service" if method == "emit" => host_call("events.emit",json!({"event":"example.conformance.changed","payload":params["params"]})),
                    "service" if method == "fail" => Err(json!({"code":"EXAMPLE_ERROR","message":"Example failure","details":null})),
                    "translate" => Ok(Value::Array(params["entries"].as_array().unwrap_or(&vec![]).iter().map(|entry|
                        json!({"id":entry["id"],"translation":format!("localized {}",entry["source"].as_str().unwrap_or(""))})).collect())),
                    _ => Err(json!({"code":"UNKNOWN_METHOD","message":"Unknown example method","details":null})),
                }
            };
            match value { Ok(value)=>result["result"]=value,Err(error)=>result["error"]=error };
            let _=send(&mut output.lock().unwrap(),&result);
        });
    }
    Ok(())
}
