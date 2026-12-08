use crate::registry::{API_REGISTRY, ApiCallError};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;

pub const API_ERR_PREFIX: &str = "__CODESYM_API_ERR__:";
pub const TIMEOUT_ERR_PREFIX: &str = "__CODESYM_TIMEOUT__:";
pub const MAX_CODE_BYTES: usize = 64 * 1024;
pub const MAX_RESULT_BYTES: usize = 256 * 1024;
pub const MAX_LOG_LINES: usize = 200;
pub const MAX_LOG_LINE_BYTES: usize = 2048;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ErrorKind {
    Syntax,
    Runtime,
    Timeout,
    Limit,
    Api,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StructuredError {
    pub kind: ErrorKind,
    pub message: String,
    pub line: Option<usize>,
    pub column: Option<usize>,
    pub hint: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ExecuteInput {
    pub code: String,
    #[serde(default = "default_timeout_ms")]
    pub timeout_ms: u64,
}

fn default_timeout_ms() -> u64 {
    5_000
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExecuteOutput {
    pub ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<StructuredError>,
    pub logs: Vec<String>,
    pub truncated: bool,
    pub elapsed_ms: u64,
}

impl ExecuteOutput {
    pub fn success(
        raw_result: Value,
        logs: Vec<String>,
        log_truncated: bool,
        elapsed_ms: u64,
    ) -> Self {
        let (final_val, val_truncated) = enforce_result_limit(raw_result);
        Self {
            ok: true,
            result: Some(final_val),
            error: None,
            logs,
            truncated: log_truncated || val_truncated,
            elapsed_ms,
        }
    }

    pub fn failure(err: StructuredError, logs: Vec<String>, elapsed_ms: u64) -> Self {
        Self {
            ok: false,
            result: None,
            error: Some(err),
            logs,
            truncated: false,
            elapsed_ms,
        }
    }
}

pub fn build_namespace_bindings_js() -> String {
    let mut grouped: BTreeMap<&'static str, Vec<&'static str>> = BTreeMap::new();
    for spec in API_REGISTRY {
        grouped.entry(spec.namespace).or_default().push(spec.method);
    }

    let mut js = String::new();
    for (ns, methods) in grouped {
        js.push_str("const __ns_");
        js.push_str(ns);
        js.push_str(" = Object.freeze({\n");
        for m in methods {
            let full = format!("{ns}.{m}");
            js.push_str("  ");
            js.push_str(m);
            js.push_str(": (...a) => __invoke(\"");
            js.push_str(&full);
            js.push_str("\", a),\n");
        }
        js.push_str("});\n");
        js.push_str("Object.defineProperty(globalThis, \"");
        js.push_str(ns);
        js.push_str("\", { value: __ns_");
        js.push_str(ns);
        js.push_str(", writable: false, configurable: false, enumerable: true });\n");
    }
    js
}

pub fn try_inject_last_expr_return(code: &str) -> Option<String> {
    let trimmed = code.trim();
    if trimmed.is_empty() || contains_return_keyword(trimmed) {
        return None;
    }
    let without_trailing_semi = trimmed.trim_end_matches(';').trim_end();
    if without_trailing_semi.is_empty() {
        return None;
    }

    if let Some(pos) = find_last_top_level_split(without_trailing_semi) {
        let head = &without_trailing_semi[..=pos];
        let tail = without_trailing_semi[pos + 1..].trim();
        if tail.is_empty() || starts_with_statement_kw(tail) {
            return None;
        }
        Some(format!("{head}\nreturn (\n{tail}\n);"))
    } else if !starts_with_statement_kw(without_trailing_semi) {
        Some(format!("return (\n{without_trailing_semi}\n);"))
    } else {
        None
    }
}

fn contains_return_keyword(code: &str) -> bool {
    code.split(|c: char| !c.is_alphanumeric() && c != '_')
        .any(|tok| tok == "return")
}

fn starts_with_statement_kw(stmt: &str) -> bool {
    const KWS: &[&str] = &[
        "const ",
        "let ",
        "var ",
        "for ",
        "for(",
        "while ",
        "while(",
        "if ",
        "if(",
        "switch ",
        "switch(",
        "try ",
        "try{",
        "throw ",
        "function ",
        "class ",
    ];
    KWS.iter().any(|kw| stmt.starts_with(kw))
}

fn find_last_top_level_split(code: &str) -> Option<usize> {
    let bytes = code.as_bytes();
    let mut depth = 0i32;
    let mut in_str: Option<u8> = None;
    let mut last_split = None;
    let mut i = 0;

    while i < bytes.len() {
        let b = bytes[i];
        if let Some(q) = in_str {
            if b == b'\\' {
                i += 2;
                continue;
            }
            if b == q {
                in_str = None;
            }
            i += 1;
            continue;
        }
        match b {
            b'"' | b'\'' | b'`' => in_str = Some(b),
            b'(' | b'[' | b'{' => depth += 1,
            b')' | b']' | b'}' => depth -= 1,
            b';' | b'\n' if depth == 0 => last_split = Some(i),
            _ => {}
        }
        i += 1;
    }
    last_split
}

pub fn classify_js_error(raw_msg: &str) -> StructuredError {
    if let Some((_, rest)) = raw_msg.split_once(API_ERR_PREFIX)
        && let Ok(api_err) = serde_json::from_str::<ApiCallError>(rest.trim())
    {
        return StructuredError {
            kind: ErrorKind::Api,
            message: api_err.message,
            line: None,
            column: None,
            hint: api_err.hint,
        };
    }
    if let Some((_, rest)) = raw_msg.split_once(TIMEOUT_ERR_PREFIX) {
        return StructuredError {
            kind: ErrorKind::Timeout,
            message: rest.trim().to_string(),
            line: None,
            column: None,
            hint: "반복 범위를 줄이거나 sym.find/sym.refs의 limit 옵션을 낮춰 실행하세요."
                .to_string(),
        };
    }

    let low = raw_msg.to_ascii_lowercase();
    if low.contains("loop") {
        return StructuredError {
            kind: ErrorKind::Timeout,
            message: format!("루프 반복 한도를 초과해 실행이 중단되었습니다: {raw_msg}"),
            line: None,
            column: None,
            hint: "무한 루프(while(true) 등)를 제거하고 유한 배열 순회(for..of)를 사용하세요."
                .to_string(),
        };
    }
    if low.contains("recursion") || low.contains("stack") || low.contains("runtimelimit") {
        return StructuredError {
            kind: ErrorKind::Limit,
            message: format!("재귀 깊이 또는 호출 스택 상한을 초과했습니다: {raw_msg}"),
            line: None,
            column: None,
            hint: "깊은 재귀 대신 반복문(while/for)과 명시적 배열 스택을 사용하세요.".to_string(),
        };
    }
    if low.contains("syntaxerror") {
        let (line, col) = extract_line_col(raw_msg);
        return StructuredError {
            kind: ErrorKind::Syntax,
            message: raw_msg.to_string(),
            line,
            column: col,
            hint: "순수 동기 JavaScript 문법만 지원합니다 (import/export/async/await 없이 작성하세요).".to_string(),
        };
    }

    let hint = if low.contains("require") || low.contains("fetch") || low.contains("process") {
        "외부 모듈(require/import) 및 파일·네트워크 접근은 격리되어 있습니다. 내장 객체(repo, files, sym, text, index)를 사용하세요."
    } else {
        "search 도구로 정확한 JS API 시그니처와 예시를 확인한 뒤 다시 호출하세요."
    };
    StructuredError {
        kind: ErrorKind::Runtime,
        message: raw_msg.to_string(),
        line: None,
        column: None,
        hint: hint.to_string(),
    }
}

fn extract_line_col(msg: &str) -> (Option<usize>, Option<usize>) {
    for part in msg.split_whitespace() {
        let clean = part.trim_matches(|c: char| !c.is_ascii_digit() && c != ':');
        let mut nums = clean.split(':').filter_map(|s| s.parse::<usize>().ok());
        if let (Some(l), Some(c)) = (nums.next(), nums.next()) {
            return (Some(l), Some(c));
        }
    }
    (None, None)
}

fn enforce_result_limit(val: Value) -> (Value, bool) {
    let Ok(serialized) = serde_json::to_string(&val) else {
        return (Value::Null, false);
    };
    if serialized.len() <= MAX_RESULT_BYTES {
        return (val, false);
    }

    if let Value::Array(items) = val {
        let mut kept = Vec::new();
        let mut used = 2usize;
        for item in items {
            let item_len = serde_json::to_string(&item).map(|s| s.len()).unwrap_or(0);
            if used + item_len + 2 > MAX_RESULT_BYTES {
                break;
            }
            used += item_len + 1;
            kept.push(item);
        }
        return (Value::Array(kept), true);
    }

    let safe_budget = MAX_RESULT_BYTES.saturating_sub(128);
    let mut end = serialized.len().min(safe_budget);
    while end > 0 && !serialized.is_char_boundary(end) {
        end -= 1;
    }
    (
        json!({
            "truncated_json_preview": &serialized[..end],
        }),
        true,
    )
}
