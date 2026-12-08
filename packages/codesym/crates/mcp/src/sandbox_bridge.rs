use crate::registry::{ApiCallError, find_api_spec};
use crate::sandbox_support::{ErrorKind, MAX_LOG_LINE_BYTES, MAX_LOG_LINES, StructuredError};
use boa_engine::{Context, JsError, JsNativeError, JsResult, JsString, JsValue};
use codesym_app::WorkspaceEngine;
use serde::Deserialize;
use serde_json::Value;
use std::cell::RefCell;
use std::sync::Arc;
use std::time::Instant;

pub struct ThreadBridge {
    pub engine: Arc<WorkspaceEngine>,
    pub deadline: Instant,
    pub logs: Vec<String>,
    pub log_truncated: bool,
    pub outcome: Option<Value>,
    pub last_host_error: Option<StructuredError>,
}

thread_local! {
    pub static TLS_BRIDGE: RefCell<Option<ThreadBridge>> = const { RefCell::new(None) };
}

pub struct TlsResetGuard;
impl Drop for TlsResetGuard {
    fn drop(&mut self) {
        TLS_BRIDGE.with(|cell| {
            *cell.borrow_mut() = None;
        });
    }
}

fn make_js_err(msg: impl Into<String>) -> JsError {
    JsNativeError::error().with_message(msg.into()).into()
}

fn record_host_error(err: StructuredError) -> JsError {
    let msg = err.message.clone();
    TLS_BRIDGE.with(|cell| {
        if let Some(st) = cell.borrow_mut().as_mut() {
            st.last_host_error = Some(err);
        }
    });
    make_js_err(msg)
}

fn first_arg_string(args: &[JsValue], ctx: &mut Context) -> JsResult<String> {
    let val = args
        .first()
        .ok_or_else(|| make_js_err("브리지 인자가 없습니다."))?;
    Ok(val.to_string(ctx)?.to_std_string_escaped())
}

#[derive(Deserialize)]
struct HostCallPayload {
    op: String,
    #[serde(default)]
    args: Vec<Value>,
}

pub fn host_invoke(_: &JsValue, args: &[JsValue], ctx: &mut Context) -> JsResult<JsValue> {
    let raw = first_arg_string(args, ctx)?;
    let payload: HostCallPayload = serde_json::from_str(&raw)
        .map_err(|e| make_js_err(format!("브리지 JSON 파싱 실패: {e}")))?;

    let engine = TLS_BRIDGE
        .with(|cell| -> Result<Arc<WorkspaceEngine>, StructuredError> {
            let borrow = cell.borrow();
            let st = borrow.as_ref().ok_or_else(|| StructuredError {
                kind: ErrorKind::Runtime,
                message: "브리지가 비활성입니다.".to_string(),
                line: None,
                column: None,
                hint: "다시 시도하세요.".to_string(),
            })?;
            if Instant::now() >= st.deadline {
                return Err(StructuredError {
                    kind: ErrorKind::Timeout,
                    message: "실행 제한 시간을 초과했습니다.".to_string(),
                    line: None,
                    column: None,
                    hint: "반복 범위를 줄이거나 sym.find/sym.refs의 limit 옵션을 낮춰 실행하세요."
                        .to_string(),
                });
            }
            Ok(Arc::clone(&st.engine))
        })
        .map_err(record_host_error)?;

    let spec = find_api_spec(&payload.op).ok_or_else(|| {
        let api_err = ApiCallError::new(
            format!("알 수 없는 API 함수입니다: '{}'", payload.op),
            "search 도구로 지원되는 9개 API 목록을 확인하세요.",
        );
        record_host_error(StructuredError {
            kind: ErrorKind::Api,
            message: api_err.message,
            line: None,
            column: None,
            hint: api_err.hint,
        })
    })?;

    let result_val = (spec.handler)(&engine, &payload.args).map_err(|api_err| {
        record_host_error(StructuredError {
            kind: ErrorKind::Api,
            message: api_err.message,
            line: None,
            column: None,
            hint: api_err.hint,
        })
    })?;

    let json_text = serde_json::to_string(&result_val)
        .map_err(|e| make_js_err(format!("결과 직렬화 실패: {e}")))?;
    Ok(JsString::from(json_text.as_str()).into())
}

pub fn host_log(_: &JsValue, args: &[JsValue], ctx: &mut Context) -> JsResult<JsValue> {
    let text = first_arg_string(args, ctx)?;
    TLS_BRIDGE.with(|cell| {
        let mut borrow = cell.borrow_mut();
        if let Some(st) = borrow.as_mut() {
            if st.logs.len() >= MAX_LOG_LINES {
                st.log_truncated = true;
            } else {
                let mut end = text.len().min(MAX_LOG_LINE_BYTES);
                while end > 0 && !text.is_char_boundary(end) {
                    end -= 1;
                }
                st.logs.push(text[..end].to_string());
            }
        }
    });
    Ok(JsValue::undefined())
}

pub fn host_done(_: &JsValue, args: &[JsValue], ctx: &mut Context) -> JsResult<JsValue> {
    let raw = first_arg_string(args, ctx)?;
    let parsed: Value = serde_json::from_str(&raw).unwrap_or(Value::Null);
    TLS_BRIDGE.with(|cell| {
        let mut borrow = cell.borrow_mut();
        if let Some(st) = borrow.as_mut() {
            st.outcome = Some(parsed);
        }
    });
    Ok(JsValue::undefined())
}
