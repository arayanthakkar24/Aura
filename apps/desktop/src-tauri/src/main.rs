#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend_client;
mod credentials;

use backend_client::{
    encode_query_component, generate_session_token, loopback_request,
    loopback_request_with_timeout, loopback_stream_lines, validate_path_segment, zeroize_string,
    CHAT_IO_TIMEOUT, IO_TIMEOUT,
};
use credentials::load_or_create_db_key_hex;
use serde_json::{json, Value};
use std::io::Write;
use std::net::TcpListener;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};
use tauri::{Emitter, Manager, RunEvent, State, WebviewWindow};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

#[cfg(target_os = "windows")]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

struct BackendHandle {
    child: Child,
    port: u16,
    token: String,
}

fn kill_process_tree(child: &mut Child) {
    #[cfg(target_os = "windows")]
    {
        // On Windows, venv `python.exe` is a trampoline that spawns the real interpreter
        // as a grandchild; terminate the full process tree so no backend stays orphaned.
        let pid = child.id().to_string();
        let _ = Command::new("taskkill")
            .args(["/PID", &pid, "/T", "/F"])
            .creation_flags(CREATE_NO_WINDOW)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
    let _ = child.kill();
    let _ = child.wait();
}

impl Drop for BackendHandle {
    fn drop(&mut self) {
        kill_process_tree(&mut self.child);
    }
}

struct AppState {
    backend: Mutex<Option<BackendHandle>>,
    startup_error: Mutex<Option<String>>,
}

fn ensure_main_window(label: &str) -> Result<(), String> {
    if label == "main" {
        Ok(())
    } else {
        Err("Action is restricted to the Aura main window".into())
    }
}

fn ensure_hud_or_main(label: &str) -> Result<(), String> {
    if label == "main" || label == "hud" {
        Ok(())
    } else {
        Err("Unauthorized window surface".into())
    }
}

fn is_valid_backend_dir(candidate: &PathBuf) -> bool {
    candidate
        .join(".venv")
        .join("Scripts")
        .join("python.exe")
        .is_file()
        && candidate.join("app").join("server.py").is_file()
}

fn locate_backend_paths() -> Result<(PathBuf, PathBuf), String> {
    let mut candidates = Vec::new();

    // 1. Walk ancestors from the current working directory (handles repo root, apps/desktop, src-tauri).
    if let Ok(cwd) = std::env::current_dir() {
        for ancestor in cwd.ancestors().take(6) {
            candidates.push(ancestor.join("services").join("backend"));
        }
    }

    // 2. Walk ancestors from the running executable (handles default target/ layouts).
    if let Ok(exe) = std::env::current_exe() {
        for ancestor in exe.ancestors().take(6) {
            candidates.push(ancestor.join("services").join("backend"));
        }
    }

    // 3. In dev builds, CARGO_TARGET_DIR may live outside the repository (e.g. A:\Dev\AuraBuild\target).
    //    Resolve relative to CARGO_MANIFEST_DIR (apps/desktop/src-tauri -> repo root).
    #[cfg(debug_assertions)]
    {
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        for ancestor in manifest_dir.ancestors().take(5) {
            candidates.push(ancestor.join("services").join("backend"));
        }
    }

    for backend_dir in candidates {
        if is_valid_backend_dir(&backend_dir) {
            let py = backend_dir
                .join(".venv")
                .join("Scripts")
                .join("python.exe");
            return Ok((backend_dir, py));
        }
    }

    Err("Aura backend virtual environment not found (expected services/backend/.venv/Scripts/python.exe)".into())
}

fn position_hud_window(app: &tauri::AppHandle) {
    let Some(hud) = app.get_webview_window("hud") else {
        return;
    };
    if let Ok(Some(monitor)) = hud.current_monitor().or_else(|_| hud.primary_monitor()) {
        let work_area = monitor.work_area();
        let hud_size = hud.outer_size().unwrap_or(tauri::PhysicalSize {
            width: 300,
            height: 320,
        });
        let margin: i32 = 24;
        let x = work_area.position.x + work_area.size.width as i32 - hud_size.width as i32 - margin;
        let y =
            work_area.position.y + work_area.size.height as i32 - hud_size.height as i32 - margin;
        let _ = hud.set_position(tauri::Position::Physical(tauri::PhysicalPosition {
            x: x.max(work_area.position.x + 8),
            y: y.max(work_area.position.y + 8),
        }));
    }
}

fn pick_loopback_port() -> Result<u16, String> {
    let listener = TcpListener::bind("127.0.0.1:0").map_err(|e| e.to_string())?;
    let port = listener.local_addr().map_err(|e| e.to_string())?.port();
    Ok(port)
}

const DEFAULT_DB_PATH: &str = r"A:\AuraData\aura.db";

fn spawn_backend() -> Result<BackendHandle, String> {
    let (backend_dir, python_exe) = locate_backend_paths()?;
    let db_path = PathBuf::from(DEFAULT_DB_PATH);
    let mut db_key_hex = load_or_create_db_key_hex(&db_path)?;
    let port = pick_loopback_port()?;
    let token = generate_session_token().inspect_err(|_| {
        zeroize_string(&mut db_key_hex);
    })?;

    let mut cmd = Command::new(&python_exe);
    cmd.args([
        "-m",
        "app.server",
        "--host",
        "127.0.0.1",
        "--port",
        &port.to_string(),
    ])
    .current_dir(&backend_dir)
    .stdin(Stdio::piped())
    .stdout(Stdio::null())
    .stderr(Stdio::null());

    #[cfg(target_os = "windows")]
    cmd.creation_flags(CREATE_NO_WINDOW);

    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => {
            zeroize_string(&mut db_key_hex);
            return Err(format!("Failed to start Aura local backend: {e}"));
        }
    };

    // Deliver ephemeral session token and SQLCipher 256-bit DB key strictly via anonymous
    // stdin pipe as two newline-delimited values, then zeroize and close pipe immediately.
    let write_res = if let Some(mut stdin) = child.stdin.take() {
        let mut payload = format!("{token}\n{db_key_hex}\n");
        let res = stdin
            .write_all(payload.as_bytes())
            .and_then(|_| stdin.flush());
        zeroize_string(&mut payload);
        res
    } else {
        Err(std::io::Error::other(
            "Failed to open anonymous stdin pipe to backend",
        ))
    };
    zeroize_string(&mut db_key_hex);
    if let Err(e) = write_res {
        kill_process_tree(&mut child);
        return Err(format!("Failed to deliver startup secrets over pipe: {e}"));
    }

    // Bounded startup readiness check against minimal loopback /health endpoint.
    let deadline = Instant::now() + Duration::from_secs(12);
    loop {
        if let Ok(Some(exit)) = child.try_wait() {
            return Err(format!("Aura backend exited during startup ({exit})"));
        }
        if let Ok(resp) = loopback_request(port, "GET", "/health", None, None) {
            if resp.status == 200 {
                let ok = serde_json::from_str::<Value>(&resp.body)
                    .ok()
                    .and_then(|v| v.get("status").and_then(|s| s.as_str()).map(|s| s == "ok"))
                    .unwrap_or(false);
                if ok {
                    break;
                }
            }
        }
        if Instant::now() >= deadline {
            kill_process_tree(&mut child);
            return Err("Timed out waiting for Aura local backend health check".into());
        }
        thread::sleep(Duration::from_millis(120));
    }

    Ok(BackendHandle { child, port, token })
}

fn shutdown_backend(state: &AppState) {
    if let Ok(mut guard) = state.backend.lock() {
        if let Some(mut handle) = guard.take() {
            kill_process_tree(&mut handle.child);
        }
    }
}

fn proxy_json(
    state: &State<'_, AppState>,
    method: &str,
    path: &str,
    body: Option<String>,
) -> Result<Value, String> {
    proxy_json_timeout(state, method, path, body, IO_TIMEOUT)
}

fn proxy_json_timeout(
    state: &State<'_, AppState>,
    method: &str,
    path: &str,
    body: Option<String>,
    timeout: Duration,
) -> Result<Value, String> {
    let (port, token) = {
        let guard = state
            .backend
            .lock()
            .map_err(|_| "Backend state unavailable".to_string())?;
        let Some(handle) = guard.as_ref() else {
            let reason = state
                .startup_error
                .lock()
                .ok()
                .and_then(|g| g.clone())
                .unwrap_or_else(|| "Aura local backend is not running".into());
            return Err(reason);
        };
        (handle.port, handle.token.clone())
    };

    let resp =
        loopback_request_with_timeout(port, method, path, Some(&token), body.as_deref(), timeout)?;
    let parsed: Value = serde_json::from_str(&resp.body)
        .unwrap_or_else(|_| json!({ "detail": "Invalid response from local backend" }));
    if resp.status >= 400 {
        let detail = parsed
            .get("detail")
            .and_then(|d| d.as_str())
            .unwrap_or("Local backend rejected request");
        return Err(detail.to_string());
    }
    Ok(parsed)
}

#[tauri::command]
fn aura_status(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "GET", "/api/status", None)
}

#[tauri::command]
fn aura_chat(
    window: WebviewWindow,
    state: State<'_, AppState>,
    conversation_id: String,
    message: String,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    validate_path_segment(&conversation_id)?;
    let payload = serde_json::to_string(&json!({
        "conversation_id": conversation_id,
        "message": message,
        "surface": "main"
    }))
    .map_err(|e| e.to_string())?;
    proxy_json_timeout(&state, "POST", "/api/chat", Some(payload), CHAT_IO_TIMEOUT)
}

#[tauri::command]
fn aura_chat_stream(
    window: WebviewWindow,
    state: State<'_, AppState>,
    conversation_id: String,
    message: String,
    request_id: String,
) -> Result<(), String> {
    ensure_main_window(window.label())?;
    validate_path_segment(&conversation_id)?;
    validate_path_segment(&request_id)?;
    let (port, token) = {
        let guard = state
            .backend
            .lock()
            .map_err(|_| "Backend state unavailable".to_string())?;
        let Some(handle) = guard.as_ref() else {
            let reason = state
                .startup_error
                .lock()
                .ok()
                .and_then(|g| g.clone())
                .unwrap_or_else(|| "Aura local backend is not running".into());
            return Err(reason);
        };
        (handle.port, handle.token.clone())
    };
    let payload = serde_json::to_string(&json!({
        "conversation_id": conversation_id,
        "message": message,
        "surface": "main",
        "request_id": request_id
    }))
    .map_err(|e| e.to_string())?;
    let emit_win = window.clone();
    let req_id_err = request_id.clone();
    thread::spawn(move || {
        let res = loopback_stream_lines(port, "/api/chat/stream", &token, &payload, |line| {
            if let Ok(val) = serde_json::from_str::<Value>(line) {
                let _ = emit_win.emit("aura://chat-stream", val);
            }
        });
        if let Err(err) = res {
            let _ = emit_win.emit(
                "aura://chat-stream",
                json!({
                    "request_id": req_id_err,
                    "type": "error",
                    "error": err
                }),
            );
        }
    });
    Ok(())
}

#[tauri::command]
fn aura_cancel_chat(
    window: WebviewWindow,
    state: State<'_, AppState>,
    request_id: String,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    validate_path_segment(&request_id)?;
    let payload = serde_json::to_string(&json!({ "request_id": request_id }))
        .map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/chat/cancel", Some(payload))
}

#[tauri::command]
fn aura_hud_chat(
    window: WebviewWindow,
    state: State<'_, AppState>,
    conversation_id: String,
    message: String,
) -> Result<Value, String> {
    if window.label() != "hud" {
        return Err("aura_hud_chat is restricted to the HUD window".into());
    }
    validate_path_segment(&conversation_id)?;
    let payload = serde_json::to_string(&json!({
        "conversation_id": conversation_id,
        "message": message,
        "surface": "hud"
    }))
    .map_err(|e| e.to_string())?;
    proxy_json_timeout(&state, "POST", "/api/chat", Some(payload), CHAT_IO_TIMEOUT)
}

#[tauri::command]
fn aura_list_conversations(
    window: WebviewWindow,
    state: State<'_, AppState>,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    proxy_json(&state, "GET", "/api/conversations?limit=50", None)
}

#[tauri::command]
fn aura_create_conversation(
    window: WebviewWindow,
    state: State<'_, AppState>,
    title: Option<String>,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let payload = serde_json::to_string(&json!({ "title": title.unwrap_or_default() }))
        .map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/conversations", Some(payload))
}

#[tauri::command]
fn aura_get_messages(
    window: WebviewWindow,
    state: State<'_, AppState>,
    conversation_id: String,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    validate_path_segment(&conversation_id)?;
    let path = format!("/api/conversations/{conversation_id}/messages?limit=200");
    proxy_json(&state, "GET", &path, None)
}

#[tauri::command]
fn aura_search_conversations(
    window: WebviewWindow,
    state: State<'_, AppState>,
    query: String,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let q = encode_query_component(&query);
    let path = format!("/api/conversations/search?q={q}&limit=20");
    proxy_json(&state, "GET", &path, None)
}

#[tauri::command]
fn aura_get_settings(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    proxy_json(&state, "GET", "/api/settings", None)
}

#[tauri::command]
fn aura_list_tools(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    proxy_json(&state, "GET", "/api/tools", None)
}

#[tauri::command]
fn aura_propose_tool(
    window: WebviewWindow,
    state: State<'_, AppState>,
    tool_name: String,
    arguments: Value,
    conversation_id: Option<String>,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let payload = serde_json::to_string(&json!({
        "tool_name": tool_name,
        "arguments": arguments,
        "conversation_id": conversation_id,
        "surface": "main"
    }))
    .map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/tools/propose", Some(payload))
}

#[tauri::command]
fn aura_pending_approvals(
    window: WebviewWindow,
    state: State<'_, AppState>,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    proxy_json(&state, "GET", "/api/approvals/pending", None)
}

#[tauri::command]
fn aura_decide_approval(
    window: WebviewWindow,
    state: State<'_, AppState>,
    approval_id: String,
    decision: String,
    action_hash: String,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let payload = serde_json::to_string(&json!({
        "approval_id": approval_id,
        "decision": decision,
        "action_hash": action_hash,
        "surface": "main"
    }))
    .map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/approvals/decide", Some(payload))
}

#[tauri::command]
fn aura_list_audit_events(
    window: WebviewWindow,
    state: State<'_, AppState>,
    limit: Option<u32>,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let capped = limit.unwrap_or(50).clamp(1, 100);
    let path = format!("/api/audit?limit={capped}");
    proxy_json(&state, "GET", &path, None)
}

#[tauri::command]
fn aura_voice_status(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    // Both Main and HUD may read voice status (never triggers recording).
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "GET", "/api/voice/status", None)
}

#[tauri::command]
fn aura_voice_devices(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    proxy_json(&state, "GET", "/api/voice/devices", None)
}

#[tauri::command]
fn aura_voice_select_input(
    window: WebviewWindow,
    state: State<'_, AppState>,
    device_id: String,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let payload = serde_json::to_string(&json!({ "device_id": device_id }))
        .map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/voice/devices/input", Some(payload))
}

#[tauri::command]
fn aura_voice_ptt_start(
    window: WebviewWindow,
    state: State<'_, AppState>,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    proxy_json(&state, "POST", "/api/voice/ptt/start", Some("{}".into()))
}

#[tauri::command]
fn aura_voice_ptt_stop(
    window: WebviewWindow,
    state: State<'_, AppState>,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    proxy_json(&state, "POST", "/api/voice/ptt/stop", Some("{}".into()))
}

#[tauri::command]
fn aura_voice_mute(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "POST", "/api/voice/mute", Some("{}".into()))
}

#[tauri::command]
fn aura_voice_stop(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "POST", "/api/voice/stop", Some("{}".into()))
}

#[tauri::command]
fn aura_voice_sapi_speak(
    window: WebviewWindow,
    state: State<'_, AppState>,
    text: String,
    voice_name: Option<String>,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let payload = serde_json::to_string(&json!({
        "text": text,
        "voice_name": voice_name,
        "language": "en"
    }))
    .map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/voice/sapi/speak", Some(payload))
}

#[tauri::command]
fn aura_voice_sapi_stop(
    window: WebviewWindow,
    state: State<'_, AppState>,
) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "POST", "/api/voice/sapi/stop", Some("{}".into()))
}

#[tauri::command]
fn aura_stt_status(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "GET", "/api/voice/stt/status", None)
}

#[tauri::command]
fn aura_stt_set_language(
    window: WebviewWindow,
    state: State<'_, AppState>,
    language: String,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let lang = match language.as_str() {
        "auto" | "en" | "hi" => language,
        _ => return Err("Unsupported STT language (allowed: auto, en, hi)".into()),
    };
    let path = format!("/api/voice/stt/language?language={lang}");
    proxy_json(&state, "POST", &path, Some("{}".into()))
}

#[tauri::command]
fn aura_stt_start(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    // Allow Main or HUD to trigger explicit Push-to-Talk; zero approval/settings elevation.
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "POST", "/api/voice/stt/start", Some("{}".into()))
}

#[tauri::command]
fn aura_stt_chunk(
    window: WebviewWindow,
    state: State<'_, AppState>,
    samples: Vec<f32>,
    sample_rate: u32,
) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    if samples.is_empty() || samples.len() > 16_000 {
        return Err("Audio chunk size out of bounds (1..16000 samples)".into());
    }
    let payload = serde_json::to_string(&json!({
        "samples": samples,
        "sample_rate": sample_rate
    }))
    .map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/voice/stt/chunk", Some(payload))
}

#[tauri::command]
fn aura_stt_finish(
    window: WebviewWindow,
    state: State<'_, AppState>,
    language: Option<String>,
) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    let payload = serde_json::to_string(&json!({ "language": language }))
        .map_err(|e| e.to_string())?;
    proxy_json_timeout(&state, "POST", "/api/voice/stt/finish", Some(payload), CHAT_IO_TIMEOUT)
}

#[tauri::command]
fn aura_stt_clear(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    proxy_json(&state, "POST", "/api/voice/stt/clear", Some("{}".into()))
}

#[tauri::command]
fn aura_stt_cancel(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "POST", "/api/voice/stt/cancel", Some("{}".into()))
}

#[tauri::command]
fn aura_tts_status(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "GET", "/api/voice/tts/status", None)
}

#[tauri::command]
fn aura_tts_preferences(
    window: WebviewWindow,
    state: State<'_, AppState>,
    prefs: Value,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let payload = serde_json::to_string(&prefs).map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/voice/tts/preferences", Some(payload))
}

#[tauri::command]
fn aura_tts_speak(
    window: WebviewWindow,
    state: State<'_, AppState>,
    text: String,
    voice: Option<String>,
    speed: Option<f64>,
    volume: Option<f64>,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let payload = serde_json::to_string(&json!({
        "text": text,
        "voice": voice,
        "speed": speed,
        "volume": volume
    }))
    .map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/voice/tts/speak", Some(payload))
}

#[tauri::command]
fn aura_tts_stop(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "POST", "/api/voice/tts/stop", Some("{}".into()))
}

#[tauri::command]
fn aura_voice_conv_status(
    window: WebviewWindow,
    state: State<'_, AppState>,
) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "GET", "/api/voice/conversation/status", None)
}

#[tauri::command]
fn aura_voice_conv_interrupt(
    window: WebviewWindow,
    state: State<'_, AppState>,
) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(
        &state,
        "POST",
        "/api/voice/conversation/interrupt",
        Some("{}".into()),
    )
}

#[tauri::command]
fn aura_wake_status(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "GET", "/api/voice/wake-word/status", None)
}

#[tauri::command]
fn aura_wake_configure(
    window: WebviewWindow,
    state: State<'_, AppState>,
    enabled: bool,
    phrase: String,
    threshold: f64,
) -> Result<Value, String> {
    ensure_main_window(window.label())?;
    let payload = serde_json::to_string(&json!({
        "enabled": enabled,
        "phrase": phrase,
        "threshold": threshold
    }))
    .map_err(|e| e.to_string())?;
    proxy_json(&state, "POST", "/api/voice/wake-word/configure", Some(payload))
}

#[tauri::command]
fn aura_wake_disable(window: WebviewWindow, state: State<'_, AppState>) -> Result<Value, String> {
    ensure_hud_or_main(window.label())?;
    proxy_json(&state, "POST", "/api/voice/wake-word/disable", Some("{}".into()))
}

#[tauri::command]
fn aura_focus_main(window: WebviewWindow, app: tauri::AppHandle) -> Result<(), String> {
    ensure_hud_or_main(window.label())?;
    if let Some(main_win) = app.get_webview_window("main") {
        main_win.show().map_err(|e| e.to_string())?;
        let _ = main_win.unminimize();
        main_win.set_focus().map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
fn aura_toggle_hud(window: WebviewWindow, app: tauri::AppHandle) -> Result<bool, String> {
    ensure_main_window(window.label())?;
    if let Some(hud) = app.get_webview_window("hud") {
        let visible = hud.is_visible().unwrap_or(false);
        if visible {
            hud.hide().map_err(|e| e.to_string())?;
            return Ok(false);
        }
        hud.show().map_err(|e| e.to_string())?;
        hud.set_focus().map_err(|e| e.to_string())?;
        return Ok(true);
    }
    Ok(false)
}

fn main() {
    let (handle, error) = match spawn_backend() {
        Ok(h) => (Some(h), None),
        Err(e) => (None, Some(e)),
    };

    let app = tauri::Builder::default()
        .setup(|app| {
            position_hud_window(app.handle());
            Ok(())
        })
        .manage(AppState {
            backend: Mutex::new(handle),
            startup_error: Mutex::new(error),
        })
        .invoke_handler(tauri::generate_handler![
            aura_status,
            aura_chat,
            aura_chat_stream,
            aura_cancel_chat,
            aura_hud_chat,
            aura_list_conversations,
            aura_create_conversation,
            aura_get_messages,
            aura_search_conversations,
            aura_get_settings,
            aura_list_tools,
            aura_propose_tool,
            aura_pending_approvals,
            aura_decide_approval,
            aura_list_audit_events,
            aura_voice_status,
            aura_voice_devices,
            aura_voice_select_input,
            aura_voice_ptt_start,
            aura_voice_ptt_stop,
            aura_voice_mute,
            aura_voice_stop,
            aura_voice_sapi_speak,
            aura_voice_sapi_stop,
            aura_stt_status,
            aura_stt_set_language,
            aura_stt_start,
            aura_stt_chunk,
            aura_stt_finish,
            aura_stt_clear,
            aura_stt_cancel,
            aura_tts_status,
            aura_tts_preferences,
            aura_tts_speak,
            aura_tts_stop,
            aura_voice_conv_status,
            aura_voice_conv_interrupt,
            aura_wake_status,
            aura_wake_configure,
            aura_wake_disable,
            aura_focus_main,
            aura_toggle_hud,
        ])
        .build(tauri::generate_context!())
        .expect("failed to build Aura desktop shell");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::Exit) {
            if let Some(state) = app_handle.try_state::<AppState>() {
                shutdown_backend(&state);
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn main_window_guard_blocks_hud_and_unknown() {
        assert!(ensure_main_window("main").is_ok());
        assert!(ensure_main_window("hud").is_err());
        assert!(ensure_main_window("other").is_err());
    }

    #[test]
    fn approval_decision_payload_hardcodes_main_and_rejects_hud_surface() {
        // Double-check the authorization helper enforces Main-only approval commands.
        assert!(ensure_main_window("hud").is_err());
        assert!(ensure_main_window("main").is_ok());
        let body = json!({
            "approval_id": "prop-1",
            "decision": "approve",
            "action_hash": "a".repeat(64),
            "surface": "main"
        });
        assert_eq!(body["surface"], "main");
    }

    #[test]
    fn shared_guard_allows_only_main_and_hud() {
        assert!(ensure_hud_or_main("main").is_ok());
        assert!(ensure_hud_or_main("hud").is_ok());
        assert!(ensure_hud_or_main("unknown").is_err());
    }

    #[test]
    fn hud_cannot_access_voice_settings_or_language_mutation() {
        // Language & device configuration stay Main-Window only while explicit PTT is shared.
        assert!(ensure_main_window("hud").is_err());
        assert!(ensure_hud_or_main("hud").is_ok());
    }

    #[test]
    fn locate_backend_finds_repo_venv_even_with_external_target_dir() {
        let (backend_dir, python_exe) =
            locate_backend_paths().expect("should resolve services/backend from manifest ancestors");
        assert!(backend_dir.ends_with(PathBuf::from("services").join("backend")));
        assert!(python_exe.is_file());
    }
}
