use crate::sandbox_bridge::{
    TLS_BRIDGE, ThreadBridge, TlsResetGuard, host_done, host_invoke, host_log,
};
pub use crate::sandbox_support::{
    ErrorKind, ExecuteInput, ExecuteOutput, MAX_CODE_BYTES, MAX_LOG_LINE_BYTES, MAX_LOG_LINES,
    MAX_RESULT_BYTES, StructuredError, build_namespace_bindings_js, classify_js_error,
    try_inject_last_expr_return,
};
use boa_engine::module::IdleModuleLoader;
use boa_engine::{Context, JsString, NativeFunction, Source};
use codesym_app::WorkspaceEngine;
use codesym_app::audit_log::{ExecuteLogEntry, append_execute_audit_log};
use codesym_app::error::AppError;
use serde_json::Value;
use std::rc::Rc;
use std::sync::{Arc, mpsc};
use std::thread;
use std::time::{Duration, Instant};

pub fn execute_js(engine: &Arc<WorkspaceEngine>, input: ExecuteInput) -> ExecuteOutput {
    let started = Instant::now();
    let timeout_ms = input.timeout_ms.clamp(1, 30_000);

    if input.code.trim().is_empty() {
        let out = ExecuteOutput::failure(
            StructuredError {
                kind: ErrorKind::Syntax,
                message: "실행할 JavaScript 코드가 비어 있습니다.".to_string(),
                line: Some(1),
                column: Some(1),
                hint: "예: execute({ code: \"return sym.find('parse', { limit: 10 });\" })"
                    .to_string(),
            },
            Vec::new(),
            0,
        );
        log_audit(&input.code, &out);
        return out;
    }

    if input.code.len() > MAX_CODE_BYTES {
        let out = ExecuteOutput::failure(
            StructuredError {
                kind: ErrorKind::Limit,
                message: format!(
                    "코드 크기({} 바이트)가 최대 허용치({} 바이트)를 초과했습니다.",
                    input.code.len(),
                    MAX_CODE_BYTES
                ),
                line: None,
                column: None,
                hint: "스크립트를 64KB 이하로 줄이거나 큰 데이터 리터럴을 제거하세요.".to_string(),
            },
            Vec::new(),
            started.elapsed().as_millis() as u64,
        );
        log_audit(&input.code, &out);
        return out;
    }

    if let Err(err) = engine.prepare_query(timeout_ms) {
        let out = ExecuteOutput::failure(
            map_prepare_error(err),
            Vec::new(),
            started.elapsed().as_millis() as u64,
        );
        log_audit(&input.code, &out);
        return out;
    }

    let remaining_ms = timeout_ms
        .saturating_sub(started.elapsed().as_millis() as u64)
        .max(1);
    let eng_clone = Arc::clone(engine);
    let code_clone = input.code.clone();
    let (tx, rx) = mpsc::channel();

    thread::spawn(move || {
        let deadline = Instant::now() + Duration::from_millis(remaining_ms);
        let res = run_in_fresh_context(eng_clone, &code_clone, deadline);
        let _ = tx.send(res);
    });

    let out = match rx.recv_timeout(Duration::from_millis(remaining_ms.saturating_add(50))) {
        Ok((Ok(val), logs, log_trunc)) => {
            ExecuteOutput::success(val, logs, log_trunc, started.elapsed().as_millis() as u64)
        }
        Ok((Err(struct_err), logs, _)) => {
            ExecuteOutput::failure(struct_err, logs, started.elapsed().as_millis() as u64)
        }
        Err(_) => ExecuteOutput::failure(
            StructuredError {
                kind: ErrorKind::Timeout,
                message: format!("스크립트 실행이 제한 시간({timeout_ms}ms)을 초과했습니다."),
                line: None,
                column: None,
                hint: "루프 범위를 줄이거나 timeout_ms(최대 30000)를 늘려 다시 실행하세요."
                    .to_string(),
            },
            Vec::new(),
            started.elapsed().as_millis() as u64,
        ),
    };

    log_audit(&input.code, &out);
    out
}

fn log_audit(code: &str, out: &ExecuteOutput) {
    let result_bytes = out
        .result
        .as_ref()
        .and_then(|v| serde_json::to_string(v).ok())
        .map(|s| s.len())
        .unwrap_or(0);
    append_execute_audit_log(&ExecuteLogEntry {
        code,
        ok: out.ok,
        result_bytes,
        elapsed_ms: out.elapsed_ms,
        truncated: out.truncated,
    });
}

fn map_prepare_error(err: AppError) -> StructuredError {
    match err {
        AppError::IndexTimeout { .. } => StructuredError {
            kind: ErrorKind::Timeout,
            message: err.to_string(),
            line: None,
            column: None,
            hint: "초기 인덱싱이 진행 중입니다. 잠시 후 다시 호출하거나 timeout_ms를 15000 이상으로 지정하세요."
                .to_string(),
        },
        other => StructuredError {
            kind: ErrorKind::Api,
            message: other.to_string(),
            line: None,
            column: None,
            hint: "저장소 루트 경로와 codesym.toml 설정을 확인하세요.".to_string(),
        },
    }
}

fn run_in_fresh_context(
    engine: Arc<WorkspaceEngine>,
    user_code: &str,
    deadline: Instant,
) -> (Result<Value, StructuredError>, Vec<String>, bool) {
    let Ok(mut ctx) = Context::builder()
        .module_loader(Rc::new(IdleModuleLoader))
        .build()
    else {
        return (
            Err(classify_js_error("Boa JS 컨텍스트 생성 실패")),
            Vec::new(),
            false,
        );
    };
    ctx.strict(true);
    ctx.runtime_limits_mut().set_loop_iteration_limit(2_000_000);
    ctx.runtime_limits_mut().set_recursion_limit(128);
    ctx.runtime_limits_mut().set_stack_size_limit(8192);
    ctx.runtime_limits_mut().set_backtrace_limit(16);

    let syntax_probe = format!("(function() {{ \"use strict\";\n{user_code}\n}});");
    if let Err(syntax_err) = ctx.eval(Source::from_bytes(syntax_probe.as_bytes())) {
        return (
            Err(classify_js_error(&syntax_err.to_string())),
            Vec::new(),
            false,
        );
    }

    let body_to_run = select_executable_body(&mut ctx, user_code);

    TLS_BRIDGE.with(|cell| {
        *cell.borrow_mut() = Some(ThreadBridge {
            engine,
            deadline,
            logs: Vec::new(),
            log_truncated: false,
            outcome: None,
            last_host_error: None,
        });
    });
    let _guard = TlsResetGuard;

    for (name, func) in [
        (
            "__cs_call",
            host_invoke as boa_engine::native_function::NativeFunctionPointer,
        ),
        ("__cs_log", host_log),
        ("__cs_done", host_done),
    ] {
        if let Err(e) = ctx.register_global_builtin_callable(
            JsString::from(name),
            1,
            NativeFunction::from_fn_ptr(func),
        ) {
            return (Err(classify_js_error(&e.to_string())), Vec::new(), false);
        }
    }

    let ns_js = build_namespace_bindings_js();
    let full_script = format!(
        r#"(function() {{ "use strict";
const __raw_call = globalThis.__cs_call;
const __raw_log = globalThis.__cs_log;
const __raw_done = globalThis.__cs_done;
delete globalThis.__cs_call;
delete globalThis.__cs_log;
delete globalThis.__cs_done;

const __stringify = JSON.stringify.bind(JSON);
const __parse = JSON.parse.bind(JSON);
const __invoke = (op, args) => __parse(__raw_call(__stringify({{ op, args }})));

{ns_js}

const __emitLog = (...vals) => __raw_log(vals.map(v => {{
  try {{ return typeof v === "string" ? v : __stringify(v); }}
  catch (_) {{ return String(v); }}
}}).join(" "));
Object.defineProperty(globalThis, "console", {{
  value: Object.freeze({{ log: __emitLog, warn: __emitLog, error: __emitLog }}),
  writable: false,
  configurable: false,
}});

const __userFn = function() {{
{body_to_run}
}};
const __out = __userFn();
__raw_done(__stringify(__out === undefined ? null : __out));
}})();"#
    );

    let eval_res = ctx.eval(Source::from_bytes(full_script.as_bytes()));

    TLS_BRIDGE.with(|cell| {
        let mut borrow = cell.borrow_mut();
        let Some(st) = borrow.take() else {
            return (
                Err(classify_js_error("실행 브리지가 유실되었습니다.")),
                Vec::new(),
                false,
            );
        };
        if let Some(val) = st.outcome {
            return (Ok(val), st.logs, st.log_truncated);
        }
        if let Some(host_err) = st.last_host_error {
            return (Err(host_err), st.logs, st.log_truncated);
        }
        match eval_res {
            Err(e) => (
                Err(classify_js_error(&e.to_string())),
                st.logs,
                st.log_truncated,
            ),
            Ok(_) => (Ok(Value::Null), st.logs, st.log_truncated),
        }
    })
}

fn select_executable_body(ctx: &mut Context, user_code: &str) -> String {
    if let Some(candidate) = try_inject_last_expr_return(user_code) {
        let probe = format!("(function() {{ \"use strict\";\n{candidate}\n}});");
        if ctx.eval(Source::from_bytes(probe.as_bytes())).is_ok() {
            return candidate;
        }
    }
    user_code.to_string()
}
