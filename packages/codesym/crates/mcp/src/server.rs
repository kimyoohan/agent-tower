use crate::registry::search_api;
use crate::sandbox::{ExecuteInput, execute_js};
use codesym_app::WorkspaceEngine;
use serde_json::{Value, json};
use std::io::{self, BufRead, BufReader, Write};
use std::sync::Arc;

pub const SERVER_NAME: &str = "codesym";
pub const SERVER_VERSION: &str = env!("CARGO_PKG_VERSION");
pub const SUPPORTED_PROTOCOLS: &[&str] = &["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
pub const DEFAULT_PROTOCOL: &str = "2025-03-26";

#[derive(Clone, Copy)]
enum WireFraming {
    JsonLine,
    ContentLength,
}

pub fn serve_stdio(engine: Arc<WorkspaceEngine>) -> io::Result<()> {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut reader = BufReader::new(stdin.lock());
    let mut writer = stdout.lock();

    while let Some((msg, framing)) = read_wire_message(&mut reader)? {
        if let Some(reply) = dispatch_rpc_message(&engine, &msg) {
            write_wire_message(&mut writer, &reply, framing)?;
        }
    }
    Ok(())
}

fn read_wire_message<R: BufRead>(reader: &mut R) -> io::Result<Option<(Value, WireFraming)>> {
    let mut line = String::new();
    loop {
        line.clear();
        let n = reader.read_line(&mut line)?;
        if n == 0 {
            return Ok(None);
        }
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        if trimmed.to_ascii_lowercase().starts_with("content-length:") {
            let len_str = trimmed
                .split_once(':')
                .map(|(_, v)| v.trim())
                .unwrap_or("0");
            let len: usize = len_str.parse().map_err(|_| {
                io::Error::new(io::ErrorKind::InvalidData, "잘못된 Content-Length 헤더")
            })?;
            loop {
                let mut hdr = String::new();
                let hn = reader.read_line(&mut hdr)?;
                if hn == 0 || hdr.trim().is_empty() {
                    break;
                }
            }
            let mut body = vec![0u8; len];
            reader.read_exact(&mut body)?;
            let parsed: Value = serde_json::from_slice(&body)
                .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e.to_string()))?;
            return Ok(Some((parsed, WireFraming::ContentLength)));
        }

        let parsed: Value = serde_json::from_str(trimmed)
            .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e.to_string()))?;
        return Ok(Some((parsed, WireFraming::JsonLine)));
    }
}

fn write_wire_message<W: Write>(
    writer: &mut W,
    msg: &Value,
    framing: WireFraming,
) -> io::Result<()> {
    let encoded = serde_json::to_string(msg)
        .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e.to_string()))?;
    match framing {
        WireFraming::JsonLine => {
            writeln!(writer, "{encoded}")?;
        }
        WireFraming::ContentLength => {
            write!(writer, "Content-Length: {}\r\n\r\n{encoded}", encoded.len())?;
        }
    }
    writer.flush()
}

pub fn dispatch_rpc_message(engine: &Arc<WorkspaceEngine>, msg: &Value) -> Option<Value> {
    let id = msg.get("id").cloned()?;
    let method = msg.get("method").and_then(Value::as_str).unwrap_or("");
    let params = msg.get("params").cloned().unwrap_or_else(|| json!({}));

    match method {
        "initialize" => Some(handle_initialize(id, &params)),
        "ping" => Some(json!({ "jsonrpc": "2.0", "id": id, "result": {} })),
        "tools/list" => Some(json!({
            "jsonrpc": "2.0",
            "id": id,
            "result": { "tools": build_two_tools_schema() }
        })),
        "tools/call" => Some(json!({
            "jsonrpc": "2.0",
            "id": id,
            "result": handle_tools_call(engine, &params)
        })),
        "resources/list" => Some(json!({
            "jsonrpc": "2.0",
            "id": id,
            "result": { "resources": [] }
        })),
        "prompts/list" => Some(json!({
            "jsonrpc": "2.0",
            "id": id,
            "result": { "prompts": [] }
        })),
        _ => Some(json!({
            "jsonrpc": "2.0",
            "id": id,
            "error": {
                "code": -32601,
                "message": format!("지원하지 않는 메서드입니다: '{method}'")
            }
        })),
    }
}

fn handle_initialize(id: Value, params: &Value) -> Value {
    let requested = params
        .get("protocolVersion")
        .and_then(Value::as_str)
        .unwrap_or(DEFAULT_PROTOCOL);
    let negotiated = if SUPPORTED_PROTOCOLS.contains(&requested) {
        requested
    } else {
        DEFAULT_PROTOCOL
    };

    json!({
        "jsonrpc": "2.0",
        "id": id,
        "result": {
            "protocolVersion": negotiated,
            "capabilities": {
                "tools": { "listChanged": false }
            },
            "serverInfo": {
                "name": SERVER_NAME,
                "version": SERVER_VERSION
            },
            "instructions": "codesym (Rust + Boa JS 2-Tool Code Mode 읽기 전용 심볼 탐색기). 1) 먼저 search({ query })로 내장 JS API 시그니처와 예시를 조회하고, 2) execute({ code })에서 sym.find, sym.defs, sym.refs, sym.outline, files.read, text.grep을 조합해 한 번의 호출로 코드 탐색을 완료하세요."
        }
    })
}

fn build_two_tools_schema() -> Value {
    json!([
        {
            "name": "search",
            "description": "Code Mode 1단계: codesym Boa 격리 공간에서 사용할 수 있는 읽기 전용 JS API(repo, files, sym, text, index)의 TypeScript 시그니처, 설명, 예시를 검색합니다. query에 빈 문자열(\"\")을 넣으면 전체 API 목록과 .d.ts 선언 전문을 반환합니다.",
            "inputSchema": {
                "type": "object",
                "additionalProperties": false,
                "required": ["query"],
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "검색 키워드 (예: 'refs', 'outline', 'find', 'files', 또는 전체 조회 시 '')"
                    },
                    "limit": {
                        "type": "integer",
                        "default": 10,
                        "minimum": 1,
                        "maximum": 50,
                        "description": "반환할 최대 API 항목 수 (기본 10)"
                    }
                }
            }
        },
        {
            "name": "execute",
            "description": "Code Mode 2단계: 파일·네트워크·외부 모듈이 차단된 순수 동기 Boa JS 격리 공간에서 읽기 전용 코드 탐색 스크립트를 실행합니다. 전역 객체 repo, files, sym, text, index와 console.log를 사용할 수 있으며 마지막 표현식 또는 return 값이 result로 반환됩니다.",
            "inputSchema": {
                "type": "object",
                "additionalProperties": false,
                "required": ["code"],
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "실행할 동기 JS 스크립트 (최대 64KB). 예: \"const defs = sym.defs('CodeIndex'); return { defs, refs: sym.refs('CodeIndex', { limit: 20 }) };\""
                    },
                    "timeout_ms": {
                        "type": "integer",
                        "default": 5000,
                        "minimum": 1,
                        "maximum": 30000,
                        "description": "실행 제한 시간(밀리초, 기본 5000, 최대 30000)"
                    }
                }
            }
        }
    ])
}

fn handle_tools_call(engine: &Arc<WorkspaceEngine>, params: &Value) -> Value {
    let tool_name = params.get("name").and_then(Value::as_str).unwrap_or("");
    let args = params
        .get("arguments")
        .cloned()
        .unwrap_or_else(|| json!({}));

    match tool_name {
        "search" => {
            let query = args.get("query").and_then(Value::as_str).unwrap_or("");
            let limit = args.get("limit").and_then(Value::as_u64).unwrap_or(10) as usize;
            let payload = search_api(query, limit);
            let text = serde_json::to_string_pretty(&payload).unwrap_or_else(|_| "{}".to_string());
            json!({
                "content": [{ "type": "text", "text": text }],
                "isError": false
            })
        }
        "execute" => match serde_json::from_value::<ExecuteInput>(args) {
            Ok(input) => {
                let out = execute_js(engine, input);
                let is_err = !out.ok;
                let text = serde_json::to_string_pretty(&out).unwrap_or_else(|_| "{}".to_string());
                json!({
                    "content": [{ "type": "text", "text": text }],
                    "isError": is_err
                })
            }
            Err(e) => {
                let err_payload = json!({
                    "ok": false,
                    "error": {
                        "kind": "api",
                        "message": format!("execute 도구 입력 형식이 잘못되었습니다: {e}"),
                        "line": null,
                        "column": null,
                        "hint": "execute({ code: \"return index.status();\", timeout_ms: 5000 }) 형식으로 호출하세요."
                    },
                    "logs": [],
                    "truncated": false,
                    "elapsed_ms": 0
                });
                let text = serde_json::to_string_pretty(&err_payload).unwrap_or_default();
                json!({
                    "content": [{ "type": "text", "text": text }],
                    "isError": true
                })
            }
        },
        other => {
            let err_payload = json!({
                "ok": false,
                "error": {
                    "kind": "api",
                    "message": format!("존재하지 않는 도구입니다: '{other}'"),
                    "line": null,
                    "column": null,
                    "hint": "노출된 도구는 'search'와 'execute' 두 개뿐입니다."
                }
            });
            let text = serde_json::to_string_pretty(&err_payload).unwrap_or_default();
            json!({
                "content": [{ "type": "text", "text": text }],
                "isError": true
            })
        }
    }
}
