use crate::registry::ApiCallError;
use codesym_app::WorkspaceEngine;
use codesym_app::error::AppError;
use codesym_core::{FileListOptions, FindOptions, GrepOptions, Language, RefOptions, SymbolKind};
use serde_json::Value;
use std::str::FromStr;

fn map_app_err(err: AppError, usage_hint: &str) -> ApiCallError {
    let hint = match &err {
        AppError::PathEscape(_) => {
            "루트 기준 상대경로만 사용할 수 있습니다 ('..' 및 절대경로 불가). files.list()로 유효한 경로를 확인하세요."
        }
        AppError::SecretBlocked(_) => {
            ".env*, *.pem, *.key, id_rsa*, *.pfx 등 비밀 파일은 보안 규칙상 읽을 수 없습니다."
        }
        AppError::FileNotFound(_) => {
            "파일이 존재하지 않습니다. files.list({ glob: '**/*' })로 정확한 상대경로를 먼저 조회하세요."
        }
        _ => usage_hint,
    };
    ApiCallError::new(err.to_string(), hint)
}

fn opt_obj<'a>(
    args: &'a [Value],
    idx: usize,
    fn_name: &str,
    example: &str,
) -> Result<Option<&'a serde_json::Map<String, Value>>, ApiCallError> {
    let Some(v) = args.get(idx) else {
        return Ok(None);
    };
    if v.is_null() {
        return Ok(None);
    }
    v.as_object().map(Some).ok_or_else(|| {
        ApiCallError::new(
            format!("{fn_name}의 {}번째 인자는 옵션 객체여야 합니다.", idx + 1),
            format!("올바른 호출 예시: {example}"),
        )
    })
}

fn req_str<'a>(
    args: &'a [Value],
    idx: usize,
    fn_name: &str,
    example: &str,
) -> Result<&'a str, ApiCallError> {
    args.get(idx).and_then(Value::as_str).ok_or_else(|| {
        ApiCallError::new(
            format!("{fn_name}의 {}번째 인자는 문자열이어야 합니다.", idx + 1),
            format!("올바른 호출 예시: {example}"),
        )
    })
}

pub fn api_repo_roots(engine: &WorkspaceEngine, _args: &[Value]) -> Result<Value, ApiCallError> {
    serde_json::to_value(engine.roots_info())
        .map_err(|e| ApiCallError::new(e.to_string(), "repo.roots()를 인자 없이 호출하세요."))
}

pub fn api_files_list(engine: &WorkspaceEngine, args: &[Value]) -> Result<Value, ApiCallError> {
    let obj = opt_obj(
        args,
        0,
        "files.list",
        "files.list({ glob: '**/*.rs', limit: 50 })",
    )?;
    let mut opts = FileListOptions {
        glob: None,
        lang: None,
        limit: 200,
    };
    if let Some(m) = obj {
        opts.glob = m
            .get("glob")
            .and_then(Value::as_str)
            .map(ToString::to_string);
        if let Some(l) = m.get("lang").and_then(Value::as_str) {
            opts.lang = Some(Language::from_str(l).map_err(|e| {
                ApiCallError::new(
                    e.to_string(),
                    "지원 언어: 'rust', 'python', 'typescript', 'javascript', 'go', 'other'",
                )
            })?);
        }
        if let Some(lim) = m.get("limit").and_then(Value::as_u64) {
            opts.limit = (lim as usize).clamp(1, 2000);
        }
    }
    let list = engine
        .list_files(&opts)
        .map_err(|e| map_app_err(e, "글로브 패턴을 확인하세요: 예 '**/*.rs'"))?;
    serde_json::to_value(list).map_err(|e| ApiCallError::new(e.to_string(), "files.list()"))
}

pub fn api_files_read(engine: &WorkspaceEngine, args: &[Value]) -> Result<Value, ApiCallError> {
    let path = req_str(
        args,
        0,
        "files.read",
        "files.read('src/lib.rs', { start: 1, end: 80 })",
    )?;
    let obj = opt_obj(
        args,
        1,
        "files.read",
        "files.read('src/lib.rs', { start: 1, end: 80 })",
    )?;
    let start = obj
        .and_then(|m| m.get("start"))
        .and_then(Value::as_u64)
        .map(|n| n as usize);
    let end = obj
        .and_then(|m| m.get("end"))
        .and_then(Value::as_u64)
        .map(|n| n as usize);
    let slice = engine
        .read_file_slice(path, start, end)
        .map_err(|e| map_app_err(e, "files.read('상대경로', { start: 1, end: 100 })"))?;
    serde_json::to_value(slice).map_err(|e| ApiCallError::new(e.to_string(), "files.read()"))
}

pub fn api_sym_find(engine: &WorkspaceEngine, args: &[Value]) -> Result<Value, ApiCallError> {
    let query = req_str(
        args,
        0,
        "sym.find",
        "sym.find('parse', { kind: 'function', limit: 20 })",
    )?;
    let obj = opt_obj(
        args,
        1,
        "sym.find",
        "sym.find('parse', { kind: 'function', limit: 20 })",
    )?;
    let mut opts = FindOptions {
        kind: None,
        lang: None,
        path: None,
        exact: false,
        limit: 50,
    };
    if let Some(m) = obj {
        if let Some(k) = m.get("kind").and_then(Value::as_str) {
            opts.kind = Some(SymbolKind::from_str(k).map_err(|e| {
                ApiCallError::new(
                    e.to_string(),
                    "지원 kind: function, method, struct, class, enum, trait, interface, type, const, var, module, field, macro",
                )
            })?);
        }
        if let Some(l) = m.get("lang").and_then(Value::as_str) {
            opts.lang = Some(Language::from_str(l).map_err(|e| {
                ApiCallError::new(
                    e.to_string(),
                    "지원 lang: rust, python, typescript, javascript, go, other",
                )
            })?);
        }
        opts.path = m
            .get("path")
            .and_then(Value::as_str)
            .map(ToString::to_string);
        opts.exact = m.get("exact").and_then(Value::as_bool).unwrap_or(false);
        if let Some(lim) = m.get("limit").and_then(Value::as_u64) {
            opts.limit = (lim as usize).clamp(1, 500);
        }
    }
    let res = engine
        .find(query, &opts)
        .map_err(|e| map_app_err(e, "sym.find('이름', { limit: 20 })"))?;
    serde_json::to_value(res).map_err(|e| ApiCallError::new(e.to_string(), "sym.find()"))
}

pub fn api_sym_defs(engine: &WorkspaceEngine, args: &[Value]) -> Result<Value, ApiCallError> {
    let name = req_str(
        args,
        0,
        "sym.defs",
        "sym.defs('CodeIndex', { lang: 'rust' })",
    )?;
    let obj = opt_obj(
        args,
        1,
        "sym.defs",
        "sym.defs('CodeIndex', { lang: 'rust' })",
    )?;
    let lang = if let Some(l) = obj.and_then(|m| m.get("lang")).and_then(Value::as_str) {
        Some(Language::from_str(l).map_err(|e| {
            ApiCallError::new(
                e.to_string(),
                "지원 lang: rust, python, typescript, javascript, go, other",
            )
        })?)
    } else {
        None
    };
    let res = engine
        .defs(name, lang)
        .map_err(|e| map_app_err(e, "sym.defs('정확한심볼명')"))?;
    serde_json::to_value(res).map_err(|e| ApiCallError::new(e.to_string(), "sym.defs()"))
}

pub fn api_sym_refs(engine: &WorkspaceEngine, args: &[Value]) -> Result<Value, ApiCallError> {
    let target = req_str(args, 0, "sym.refs", "sym.refs('parse', { limit: 50 })")?;
    let obj = opt_obj(args, 1, "sym.refs", "sym.refs('parse', { limit: 50 })")?;
    let mut opts = RefOptions {
        path: None,
        limit: 200,
    };
    if let Some(m) = obj {
        opts.path = m
            .get("path")
            .and_then(Value::as_str)
            .map(ToString::to_string);
        if let Some(lim) = m.get("limit").and_then(Value::as_u64) {
            opts.limit = (lim as usize).clamp(1, 1000);
        }
    }
    let res = engine
        .refs(target, &opts)
        .map_err(|e| map_app_err(e, "sym.refs('심볼명', { limit: 50 })"))?;
    serde_json::to_value(res).map_err(|e| ApiCallError::new(e.to_string(), "sym.refs()"))
}

pub fn api_sym_outline(engine: &WorkspaceEngine, args: &[Value]) -> Result<Value, ApiCallError> {
    let path = req_str(
        args,
        0,
        "sym.outline",
        "sym.outline('crates/core/src/model.rs')",
    )?;
    let res = engine.outline(path).map_err(|e| {
        map_app_err(
            e,
            "files.list()에 나오는 상대경로를 전달하세요: sym.outline('src/main.rs')",
        )
    })?;
    serde_json::to_value(res).map_err(|e| ApiCallError::new(e.to_string(), "sym.outline()"))
}

pub fn api_text_grep(engine: &WorkspaceEngine, args: &[Value]) -> Result<Value, ApiCallError> {
    let pattern = req_str(
        args,
        0,
        "text.grep",
        "text.grep('TODO', { regex: false, limit: 50 })",
    )?;
    let obj = opt_obj(
        args,
        1,
        "text.grep",
        "text.grep('TODO', { regex: false, limit: 50 })",
    )?;
    let mut opts = GrepOptions {
        regex: false,
        glob: None,
        limit: 200,
    };
    if let Some(m) = obj {
        opts.regex = m.get("regex").and_then(Value::as_bool).unwrap_or(false);
        opts.glob = m
            .get("glob")
            .and_then(Value::as_str)
            .map(ToString::to_string);
        if let Some(lim) = m.get("limit").and_then(Value::as_u64) {
            opts.limit = (lim as usize).clamp(1, 1000);
        }
    }
    let res = engine.grep(pattern, &opts).map_err(|e| {
        map_app_err(
            e,
            "정규식 문법 오류일 경우 { regex: false }로 리터럴 검색을 사용하세요.",
        )
    })?;
    serde_json::to_value(res).map_err(|e| ApiCallError::new(e.to_string(), "text.grep()"))
}

pub fn api_index_status(engine: &WorkspaceEngine, _args: &[Value]) -> Result<Value, ApiCallError> {
    let st = engine
        .status()
        .map_err(|e| map_app_err(e, "index.status()를 인자 없이 호출하세요."))?;
    serde_json::to_value(st).map_err(|e| ApiCallError::new(e.to_string(), "index.status()"))
}
