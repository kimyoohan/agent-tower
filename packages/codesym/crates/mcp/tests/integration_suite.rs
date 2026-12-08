use codesym_app::WorkspaceEngine;
use codesym_core::{FindOptions, Language, RefOptions, SymbolKind};
use codesym_mcp::{
    API_REGISTRY, ErrorKind, ExecuteInput, dispatch_rpc_message, execute_js, search_api,
};
use serde_json::{Value, json};
use std::fs;
use std::path::PathBuf;

fn polyglot_fixture_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("tests")
        .join("fixtures")
        .join("polyglot")
}

#[test]
fn registry_and_boa_bindings_are_strictly_one_to_one() {
    let root = polyglot_fixture_root();
    let engine = WorkspaceEngine::build_sync(&[root], true).unwrap();

    let out = execute_js(
        &engine,
        ExecuteInput {
            code: r#"
                const namespaces = ['repo', 'files', 'sym', 'text', 'index'];
                const bound = [];
                for (const ns of namespaces) {
                    const obj = globalThis[ns];
                    for (const key of Object.keys(obj)) {
                        if (typeof obj[key] === 'function') {
                            bound.push(ns + '.' + key);
                        }
                    }
                }
                bound.sort();
                return bound;
            "#
            .to_string(),
            timeout_ms: 5_000,
        },
    );

    assert!(out.ok, "error={:?}", out.error);
    let bound_vec: Vec<String> = serde_json::from_value(out.result.unwrap()).unwrap();
    let mut reg_vec: Vec<String> = API_REGISTRY
        .iter()
        .map(|s| s.full_name.to_string())
        .collect();
    reg_vec.sort();
    assert_eq!(bound_vec, reg_vec);
    assert_eq!(reg_vec.len(), 9);
}

#[test]
fn polyglot_fixture_ground_truth_and_edge_cases() {
    struct TempFileGuard(Vec<PathBuf>);
    impl Drop for TempFileGuard {
        fn drop(&mut self) {
            for p in &self.0 {
                let _ = fs::remove_file(p);
            }
        }
    }

    let root = polyglot_fixture_root();
    let bom_crlf_path = root.join("src").join("bom_crlf.rs");
    let env_fixture_path = root.join(".env");
    let _cleanup = TempFileGuard(vec![bom_crlf_path.clone(), env_fixture_path.clone()]);

    let bom_crlf_content = "\u{FEFF}pub fn bom_target(v: i32) -> i32 {\r\n    // bom_target(0) comment\r\n    v + 1\r\n}\r\npub fn call_bom() -> i32 {\r\n    bom_target(7)\r\n}\r\n";
    fs::write(&bom_crlf_path, bom_crlf_content.as_bytes()).unwrap();
    fs::write(
        &env_fixture_path,
        b"DUMMY_FIXTURE_TOKEN=never_exposed_in_index\n",
    )
    .unwrap();

    let engine = WorkspaceEngine::build_sync(&[root], true).unwrap();

    // 1. .gitignore & .env exclusion
    let ignored = engine
        .find("shouldBeIgnoredByGitignore", &FindOptions::default())
        .unwrap();
    assert!(
        ignored.is_empty(),
        ".gitignore pattern must exclude *.generated.ts"
    );

    let env_hits = engine
        .grep("never_exposed_in_index", &Default::default())
        .unwrap();
    assert!(env_hits.is_empty(), ".env must never be indexed or grepped");

    // 2. Same-name functions across Rust & Python
    let compute_defs = engine.defs("compute", None).unwrap();
    assert_eq!(compute_defs.len(), 2);
    assert!(
        compute_defs
            .iter()
            .any(|s| s.lang == Language::Rust && s.path == "src/calc.rs")
    );
    assert!(
        compute_defs
            .iter()
            .any(|s| s.lang == Language::Python && s.path == "py_pkg/worker.py")
    );

    // 3. Method vs free function across Rust, Python, TypeScript, Go
    let rust_exec = engine.defs("execute", Some(Language::Rust)).unwrap();
    assert_eq!(rust_exec.len(), 1);
    assert_eq!(rust_exec[0].kind, SymbolKind::Method);
    assert_eq!(rust_exec[0].container.as_deref(), Some("Engine"));

    let py_method = engine.defs("run_step", Some(Language::Python)).unwrap();
    assert_eq!(py_method.len(), 1);
    assert_eq!(py_method[0].kind, SymbolKind::Method);
    assert_eq!(py_method[0].container.as_deref(), Some("Processor"));

    let ts_method = engine.defs("checkout", Some(Language::TypeScript)).unwrap();
    assert_eq!(ts_method.len(), 1);
    assert_eq!(ts_method[0].kind, SymbolKind::Method);
    assert_eq!(ts_method[0].container.as_deref(), Some("CartService"));

    let go_method = engine.defs("Save", Some(Language::Go)).unwrap();
    assert_eq!(go_method.len(), 1);
    assert_eq!(go_method[0].kind, SymbolKind::Method);
    assert_eq!(go_method[0].container.as_deref(), Some("Store"));

    // 4. Comments, docstrings, template literals, raw strings excluded from refs
    let compute_refs = engine.refs("compute", &RefOptions::default()).unwrap();
    // Real calls: src/calc.rs (2 calls: inside execute & unused_public_helper) + py_pkg/worker.py (1 call) = 3
    assert_eq!(compute_refs.len(), 3, "refs={compute_refs:?}");

    let helper_refs = engine.refs("top_helper", &RefOptions::default()).unwrap();
    assert_eq!(
        helper_refs.len(),
        1,
        "docstrings/comments/strings must be excluded"
    );

    let price_refs = engine.refs("formatPrice", &RefOptions::default()).unwrap();
    assert_eq!(
        price_refs.len(),
        1,
        "TS template literal & line comment must be excluded"
    );

    let store_refs = engine.refs("OpenStore", &RefOptions::default()).unwrap();
    assert_eq!(
        store_refs.len(),
        0,
        "Go raw string & comment must be excluded"
    );

    // 5. Korean path + Korean identifier + character-based 1-indexed column
    let ko_defs = engine.defs("합계_계산", None).unwrap();
    assert_eq!(ko_defs.len(), 1);
    assert_eq!(ko_defs[0].path, "한글모듈/계산기.rs");
    assert_eq!(ko_defs[0].line, 1);
    assert_eq!(ko_defs[0].col, 8); // `pub fn ` is 7 chars -> `합` starts at char col 8

    let ko_refs = engine.refs("합계_계산", &RefOptions::default()).unwrap();
    assert_eq!(ko_refs.len(), 1);
    assert_eq!(ko_refs[0].line, 8);

    // 6. UTF-8 BOM + CRLF handling
    let bom_defs = engine.defs("bom_target", None).unwrap();
    assert_eq!(bom_defs.len(), 1);
    assert_eq!(bom_defs[0].line, 1);
    assert_eq!(bom_defs[0].col, 8);
    let bom_refs = engine.refs("bom_target", &RefOptions::default()).unwrap();
    assert_eq!(bom_refs.len(), 1);
    assert_eq!(bom_refs[0].line, 6);

    // 7. Nested outline
    let outline = engine.outline("src/calc.rs").unwrap();
    let engine_node = outline.iter().find(|n| n.symbol.name == "Engine").unwrap();
    assert_eq!(engine_node.children.len(), 1);
    assert_eq!(engine_node.children[0].symbol.name, "capacity");
}

#[test]
fn sandbox_isolation_enforces_all_seven_guards_and_context_reset() {
    let root = polyglot_fixture_root();
    let engine = WorkspaceEngine::build_sync(&[root], false).unwrap();

    // 1. Infinite loop -> Timeout
    let r_loop = execute_js(
        &engine,
        ExecuteInput {
            code: "while(true){}".to_string(),
            timeout_ms: 1_000,
        },
    );
    assert!(!r_loop.ok);
    assert_eq!(r_loop.error.unwrap().kind, ErrorKind::Timeout);

    // 2. Deep recursion -> Limit
    let r_rec = execute_js(
        &engine,
        ExecuteInput {
            code: "function dive(){ return dive(); } return dive();".to_string(),
            timeout_ms: 2_000,
        },
    );
    assert!(!r_rec.ok);
    assert_eq!(r_rec.error.unwrap().kind, ErrorKind::Limit);

    // 3. require('fs') -> Runtime
    let r_req = execute_js(
        &engine,
        ExecuteInput {
            code: "const fs = require('fs'); return fs;".to_string(),
            timeout_ms: 2_000,
        },
    );
    assert!(!r_req.ok);
    let err_req = r_req.error.unwrap();
    assert_eq!(err_req.kind, ErrorKind::Runtime);
    assert!(err_req.hint.contains("격리"));

    // 4. Path escape ../../x -> Api
    let r_esc = execute_js(
        &engine,
        ExecuteInput {
            code: "return files.read('../../x');".to_string(),
            timeout_ms: 2_000,
        },
    );
    assert!(!r_esc.ok);
    assert_eq!(r_esc.error.unwrap().kind, ErrorKind::Api);

    // 5. Secret .env read -> Api
    let r_env = execute_js(
        &engine,
        ExecuteInput {
            code: "return files.read('.env');".to_string(),
            timeout_ms: 2_000,
        },
    );
    assert!(!r_env.ok);
    assert_eq!(r_env.error.unwrap().kind, ErrorKind::Api);

    // 6. 300KB result -> truncated: true within 256KB
    let r_big = execute_js(
        &engine,
        ExecuteInput {
            code: "return 'A'.repeat(300 * 1024);".to_string(),
            timeout_ms: 3_000,
        },
    );
    assert!(r_big.ok, "r_big error = {:?}", r_big.error);
    assert!(r_big.truncated);
    let encoded_big = serde_json::to_string(&r_big.result).unwrap();
    assert!(encoded_big.len() <= 256 * 1024);

    // 7. >64KB code -> Limit
    let huge_code = format!("// {}\nreturn 1;", "x".repeat(66 * 1024));
    let r_code_limit = execute_js(
        &engine,
        ExecuteInput {
            code: huge_code,
            timeout_ms: 2_000,
        },
    );
    assert!(!r_code_limit.ok);
    assert_eq!(r_code_limit.error.unwrap().kind, ErrorKind::Limit);

    // 8. Global state isolation across executions
    let _ = execute_js(
        &engine,
        ExecuteInput {
            code: "globalThis.__secret_state = 999; return 1;".to_string(),
            timeout_ms: 1_000,
        },
    );
    let r_clean = execute_js(
        &engine,
        ExecuteInput {
            code: "return typeof globalThis.__secret_state;".to_string(),
            timeout_ms: 1_000,
        },
    );
    assert!(r_clean.ok);
    assert_eq!(r_clean.result.unwrap(), json!("undefined"));
}

#[test]
fn mcp_rpc_exposes_only_two_tools_and_enables_search_to_execute_flow() {
    let root = polyglot_fixture_root();
    let engine = WorkspaceEngine::start_background(&[root]).unwrap();

    let init_resp = dispatch_rpc_message(
        &engine,
        &json!({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": { "protocolVersion": "2025-03-26" }
        }),
    )
    .unwrap();
    assert_eq!(init_resp["result"]["serverInfo"]["name"], "codesym");

    let list_resp = dispatch_rpc_message(
        &engine,
        &json!({ "jsonrpc": "2.0", "id": 2, "method": "tools/list" }),
    )
    .unwrap();
    let tools = list_resp["result"]["tools"].as_array().unwrap();
    assert_eq!(tools.len(), 2);
    let names: Vec<&str> = tools
        .iter()
        .filter_map(|t| t.get("name").and_then(Value::as_str))
        .collect();
    assert_eq!(names, vec!["search", "execute"]);

    let search_hits = search_api("refs", 5);
    assert!(search_hits["matched"].as_u64().unwrap() >= 1);

    let exec_resp = dispatch_rpc_message(
        &engine,
        &json!({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "execute",
                "arguments": {
                    "code": "const defs = sym.defs('compute', { lang: 'rust' }); const refs = sym.refs(defs[0].id); return { defLine: defs[0].line, refCount: refs.length };"
                }
            }
        }),
    )
    .unwrap();
    assert_eq!(exec_resp["result"]["isError"], false);
    let body_txt = exec_resp["result"]["content"][0]["text"].as_str().unwrap();
    let body_json: Value = serde_json::from_str(body_txt).unwrap();
    assert_eq!(body_json["ok"], true);
    assert_eq!(body_json["result"]["refCount"], 3);
}
