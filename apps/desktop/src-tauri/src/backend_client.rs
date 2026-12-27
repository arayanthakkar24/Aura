use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::time::Duration;

const MAX_RESPONSE_BYTES: usize = 2 * 1024 * 1024;
pub const IO_TIMEOUT: Duration = Duration::from_secs(10);
pub const CHAT_IO_TIMEOUT: Duration = Duration::from_secs(90);

#[derive(Debug, PartialEq, Eq)]
pub struct LoopbackResponse {
    pub status: u16,
    pub body: String,
}

#[cfg(target_os = "windows")]
#[link(name = "bcrypt")]
extern "system" {
    fn BCryptGenRandom(
        h_algorithm: *mut core::ffi::c_void,
        pb_buffer: *mut u8,
        cb_buffer: u32,
        dw_flags: u32,
    ) -> i32;
}

/// Generate 32 OS CSPRNG bytes via Windows BCryptGenRandom.
#[cfg(target_os = "windows")]
pub fn generate_random_bytes() -> Result<[u8; 32], String> {
    const BCRYPT_USE_SYSTEM_PREFERRED_RNG: u32 = 0x0000_0002;
    let mut bytes = [0u8; 32];
    let status = unsafe {
        BCryptGenRandom(
            std::ptr::null_mut(),
            bytes.as_mut_ptr(),
            bytes.len() as u32,
            BCRYPT_USE_SYSTEM_PREFERRED_RNG,
        )
    };
    if status != 0 {
        return Err(format!("OS CSPRNG failed with NTSTATUS {status:#x}"));
    }
    Ok(bytes)
}

#[cfg(not(target_os = "windows"))]
pub fn generate_random_bytes() -> Result<[u8; 32], String> {
    let mut f = std::fs::File::open("/dev/urandom").map_err(|e| e.to_string())?;
    let mut bytes = [0u8; 32];
    f.read_exact(&mut bytes).map_err(|e| e.to_string())?;
    Ok(bytes)
}

/// Generate a 32-byte (256-bit) CSPRNG bearer token encoded as 64 lowercase hex chars.
pub fn generate_session_token() -> Result<String, String> {
    let mut bytes = generate_random_bytes()?;
    let hex = bytes_to_hex(&bytes);
    zeroize_bytes(&mut bytes);
    Ok(hex)
}

pub fn zeroize_bytes(buf: &mut [u8]) {
    for b in buf.iter_mut() {
        unsafe { std::ptr::write_volatile(b, 0) };
    }
    std::sync::atomic::compiler_fence(std::sync::atomic::Ordering::SeqCst);
}

pub fn zeroize_string(s: &mut String) {
    // Safety: overwriting UTF-8 buffer with ASCII zero bytes preserves valid UTF-8.
    unsafe { zeroize_bytes(s.as_bytes_mut()) };
    s.clear();
}

pub fn bytes_to_hex(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0x0f) as usize] as char);
    }
    out
}

pub fn encode_query_component(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    for byte in input.bytes() {
        if byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.' | b'~') {
            out.push(byte as char);
        } else {
            out.push_str(&format!("%{byte:02X}"));
        }
    }
    out
}

pub fn validate_path_segment(id: &str) -> Result<(), String> {
    if id.is_empty() || id.len() > 128 {
        return Err("Invalid identifier length".into());
    }
    if !id
        .bytes()
        .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_'))
    {
        return Err("Invalid identifier characters".into());
    }
    Ok(())
}

pub fn parse_http_response(raw: &[u8]) -> Result<LoopbackResponse, String> {
    if raw.is_empty() {
        return Err("Backend closed connection without sending an HTTP response".into());
    }
    let sep = raw
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .ok_or_else(|| "Malformed HTTP response from backend".to_string())?;
    let header_text = std::str::from_utf8(&raw[..sep])
        .map_err(|_| "Non-UTF-8 HTTP response headers".to_string())?;
    let mut lines = header_text.split("\r\n");
    let status_line = lines
        .next()
        .ok_or_else(|| "Missing HTTP status line".to_string())?;
    let status = status_line
        .split_whitespace()
        .nth(1)
        .and_then(|s| s.parse::<u16>().ok())
        .ok_or_else(|| "Invalid HTTP status code".to_string())?;

    let mut content_length: Option<usize> = None;
    for line in lines {
        if let Some((name, val)) = line.split_once(':') {
            if name.trim().eq_ignore_ascii_case("content-length") {
                content_length = val.trim().parse::<usize>().ok();
            }
        }
    }

    let body_slice = &raw[sep + 4..];
    let body_bytes = match content_length {
        Some(len) if len > body_slice.len() => {
            return Err(format!(
                "Truncated HTTP response from backend (expected {len} bytes, got {})",
                body_slice.len()
            ));
        }
        Some(len) => &body_slice[..len],
        None => body_slice,
    };
    let body = std::str::from_utf8(body_bytes)
        .map_err(|_| "Non-UTF-8 HTTP response body".to_string())?
        .to_string();

    Ok(LoopbackResponse { status, body })
}

/// Send an HTTP/1.1 request strictly to 127.0.0.1:<port> with optional Bearer token.
pub fn loopback_request(
    port: u16,
    method: &str,
    path: &str,
    bearer_token: Option<&str>,
    json_body: Option<&str>,
) -> Result<LoopbackResponse, String> {
    loopback_request_with_timeout(port, method, path, bearer_token, json_body, IO_TIMEOUT)
}

pub fn loopback_request_with_timeout(
    port: u16,
    method: &str,
    path: &str,
    bearer_token: Option<&str>,
    json_body: Option<&str>,
    io_timeout: Duration,
) -> Result<LoopbackResponse, String> {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let mut stream =
        TcpStream::connect_timeout(&addr, Duration::from_secs(2)).map_err(|e| e.to_string())?;
    stream
        .set_read_timeout(Some(io_timeout))
        .map_err(|e| e.to_string())?;
    stream
        .set_write_timeout(Some(io_timeout))
        .map_err(|e| e.to_string())?;

    let body_bytes = json_body.unwrap_or("").as_bytes();
    let mut req = format!(
        "{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAccept: application/json\r\nAccept-Encoding: identity\r\nConnection: close\r\n"
    );
    if let Some(tok) = bearer_token {
        req.push_str(&format!("Authorization: Bearer {tok}\r\n"));
    }
    if json_body.is_some() {
        req.push_str("Content-Type: application/json\r\n");
        req.push_str(&format!("Content-Length: {}\r\n", body_bytes.len()));
    }
    req.push_str("\r\n");

    stream
        .write_all(req.as_bytes())
        .map_err(|e| e.to_string())?;
    if !body_bytes.is_empty() {
        stream.write_all(body_bytes).map_err(|e| e.to_string())?;
    }
    stream.flush().map_err(|e| e.to_string())?;
    // Do NOT call stream.shutdown(Shutdown::Write) here: on Windows + Uvicorn/h11,
    // an immediate TCP FIN before reading can abort the response with 0 bytes.
    // `Connection: close` instructs the server to close cleanly after responding.

    let mut raw = Vec::new();
    let mut buf = [0u8; 4096];
    loop {
        match stream.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => {
                if raw.len() + n > MAX_RESPONSE_BYTES {
                    return Err("Backend response exceeded maximum size".into());
                }
                raw.extend_from_slice(&buf[..n]);
            }
            Err(e) => return Err(format!("Loopback read failed: {e}")),
        }
    }

    parse_http_response(&raw)
}

fn read_http_stream_body<R: BufRead, F: FnMut(&str)>(
    reader: &mut R,
    chunked: bool,
    mut on_line: F,
) -> Result<(), String> {
    let mut total = 0usize;
    let mut pending = String::new();

    if chunked {
        loop {
            let mut size_line = String::new();
            let n = reader
                .read_line(&mut size_line)
                .map_err(|e| format!("Stream read failed: {e}"))?;
            if n == 0 {
                break;
            }
            let size_hex = size_line.split(';').next().unwrap_or("").trim();
            let chunk_len = usize::from_str_radix(size_hex, 16)
                .map_err(|_| "Malformed chunk size from backend".to_string())?;
            if chunk_len == 0 {
                break;
            }
            total += chunk_len;
            if total > MAX_RESPONSE_BYTES {
                return Err("Streamed response exceeded maximum size".into());
            }
            let mut chunk_buf = vec![0u8; chunk_len];
            reader
                .read_exact(&mut chunk_buf)
                .map_err(|e| format!("Stream chunk read failed: {e}"))?;
            let mut crlf = [0u8; 2];
            reader
                .read_exact(&mut crlf)
                .map_err(|e| format!("Stream chunk terminator failed: {e}"))?;
            let text = std::str::from_utf8(&chunk_buf)
                .map_err(|_| "Non-UTF-8 chunk from backend".to_string())?;
            pending.push_str(text);
            while let Some(pos) = pending.find('\n') {
                let line = pending[..pos].trim().to_string();
                pending.drain(..=pos);
                if !line.is_empty() {
                    on_line(&line);
                }
            }
        }
    } else {
        loop {
            let mut line = String::new();
            let n = reader
                .read_line(&mut line)
                .map_err(|e| format!("Stream read failed: {e}"))?;
            if n == 0 {
                break;
            }
            total += n;
            if total > MAX_RESPONSE_BYTES {
                return Err("Streamed response exceeded maximum size".into());
            }
            let trimmed = line.trim();
            if !trimmed.is_empty() {
                on_line(trimmed);
            }
        }
    }
    let tail = pending.trim();
    if !tail.is_empty() {
        on_line(tail);
    }
    Ok(())
}

/// Stream NDJSON lines strictly from 127.0.0.1:<port> with Bearer auth.
pub fn loopback_stream_lines<F: FnMut(&str)>(
    port: u16,
    path: &str,
    bearer_token: &str,
    json_body: &str,
    on_line: F,
) -> Result<u16, String> {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let mut stream =
        TcpStream::connect_timeout(&addr, Duration::from_secs(2)).map_err(|e| e.to_string())?;
    stream
        .set_read_timeout(Some(CHAT_IO_TIMEOUT))
        .map_err(|e| e.to_string())?;
    stream
        .set_write_timeout(Some(IO_TIMEOUT))
        .map_err(|e| e.to_string())?;

    let body_bytes = json_body.as_bytes();
    let req = format!(
        "POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {bearer_token}\r\nAccept: application/x-ndjson\r\nAccept-Encoding: identity\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
        body_bytes.len()
    );
    stream
        .write_all(req.as_bytes())
        .map_err(|e| e.to_string())?;
    stream.write_all(body_bytes).map_err(|e| e.to_string())?;
    stream.flush().map_err(|e| e.to_string())?;

    let mut reader = BufReader::new(stream);
    let mut status_line = String::new();
    let n = reader
        .read_line(&mut status_line)
        .map_err(|e| format!("Stream header read failed: {e}"))?;
    if n == 0 {
        return Err("Backend closed stream without HTTP status".into());
    }
    let status = status_line
        .split_whitespace()
        .nth(1)
        .and_then(|s| s.parse::<u16>().ok())
        .ok_or_else(|| "Invalid HTTP status code from stream".to_string())?;

    let mut chunked = false;
    loop {
        let mut hline = String::new();
        let hn = reader
            .read_line(&mut hline)
            .map_err(|e| format!("Stream header read failed: {e}"))?;
        if hn == 0 || hline == "\r\n" || hline == "\n" {
            break;
        }
        if let Some((name, val)) = hline.split_once(':') {
            if name.trim().eq_ignore_ascii_case("transfer-encoding")
                && val.to_ascii_lowercase().contains("chunked")
            {
                chunked = true;
            }
        }
    }

    if status >= 400 {
        let mut err_text = String::new();
        let _ = read_http_stream_body(&mut reader, chunked, |l| err_text.push_str(l));
        return Err(if err_text.is_empty() {
            format!("Backend rejected stream (HTTP {status})")
        } else {
            err_text
        });
    }

    read_http_stream_body(&mut reader, chunked, on_line)?;
    Ok(status)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn token_is_64_hex_and_unique() {
        let a = generate_session_token().expect("token a");
        let b = generate_session_token().expect("token b");
        assert_eq!(a.len(), 64);
        assert!(a.bytes().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(a, b);
    }

    #[test]
    fn query_encoder_escapes_reserved_chars() {
        assert_eq!(encode_query_component("hello aura?"), "hello%20aura%3F");
        assert_eq!(encode_query_component("a&b=c"), "a%26b%3Dc");
    }

    #[test]
    fn path_segment_validator_blocks_traversal() {
        assert!(validate_path_segment("abc-123_def").is_ok());
        assert!(validate_path_segment("../secret").is_err());
        assert!(validate_path_segment("a/b").is_err());
        assert!(validate_path_segment("").is_err());
    }

    #[test]
    fn parse_http_response_reads_status_and_body() {
        let raw = b"HTTP/1.1 200 OK\r\nContent-Length: 15\r\n\r\n{\"status\":\"ok\"}";
        let resp = parse_http_response(raw).expect("parse ok");
        assert_eq!(resp.status, 200);
        assert_eq!(resp.body, "{\"status\":\"ok\"}");
    }

    #[test]
    fn parse_http_response_handles_401() {
        let raw = b"HTTP/1.1 401 Unauthorized\r\nContent-Length: 36\r\n\r\n{\"detail\":\"Authentication required\"}";
        let resp = parse_http_response(raw).expect("parse 401");
        assert_eq!(resp.status, 401);
        assert!(resp.body.contains("Authentication required"));
    }

    #[test]
    fn parse_http_response_rejects_empty_and_truncated() {
        assert!(parse_http_response(b"").is_err());
        let truncated = b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\n{\"status\":\"ok\"}";
        assert!(parse_http_response(truncated).is_err());
    }

    #[test]
    fn loopback_request_receives_full_response_without_premature_fin() {
        use std::net::TcpListener;
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind");
        let port = listener.local_addr().expect("addr").port();
        let server = std::thread::spawn(move || {
            let (mut sock, _) = listener.accept().expect("accept");
            let mut req_buf = [0u8; 512];
            let _ = sock.read(&mut req_buf);
            let resp = b"HTTP/1.1 200 OK\r\nContent-Length: 15\r\nConnection: close\r\n\r\n{\"status\":\"ok\"}";
            sock.write_all(resp).expect("write");
            sock.flush().expect("flush");
        });
        let resp = loopback_request(port, "GET", "/health", None, None).expect("loopback ok");
        assert_eq!(resp.status, 200);
        assert_eq!(resp.body, "{\"status\":\"ok\"}");
        server.join().expect("server join");
    }

    #[test]
    fn stream_body_decodes_chunked_ndjson() {
        let c1 = "{\"type\":\"token\",\"token\":\"Hi \"}\n";
        let c2 = "{\"type\":\"done\",\"reply\":\"Hi !\"}\n";
        let raw = format!(
            "{:x}\r\n{}\r\n{:x}\r\n{}\r\n0\r\n\r\n",
            c1.len(),
            c1,
            c2.len(),
            c2
        );
        let mut reader = BufReader::new(raw.as_bytes());
        let mut lines = Vec::new();
        read_http_stream_body(&mut reader, true, |l| lines.push(l.to_string()))
            .expect("chunked decode");
        assert_eq!(lines.len(), 2);
        assert!(lines[0].contains("\"token\""));
        assert!(lines[1].contains("\"done\""));
    }
}
