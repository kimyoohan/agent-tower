use crate::cache::sha256_hex;
use crate::config::{local_appdata_codesym_dir, now_kst_iso};
use serde_json::json;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;

const MAX_LOG_FILE_BYTES: u64 = 10 * 1024 * 1024;

pub struct ExecuteLogEntry<'a> {
    pub code: &'a str,
    pub ok: bool,
    pub result_bytes: usize,
    pub elapsed_ms: u64,
    pub truncated: bool,
}

pub fn append_execute_audit_log(entry: &ExecuteLogEntry<'_>) {
    let log_dir = local_appdata_codesym_dir().join("logs");
    if fs::create_dir_all(&log_dir).is_err() {
        return;
    }
    let active = log_dir.join("execute.jsonl");
    rotate_if_needed(&log_dir, &active);

    let record = json!({
        "ts": now_kst_iso(),
        "code_sha256": sha256_hex(entry.code.as_bytes()),
        "code_bytes": entry.code.len(),
        "ok": entry.ok,
        "result_bytes": entry.result_bytes,
        "truncated": entry.truncated,
        "elapsed_ms": entry.elapsed_ms,
    });

    if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(&active) {
        let _ = writeln!(f, "{record}");
    }
}

fn rotate_if_needed(log_dir: &Path, active: &Path) {
    let cur_len = fs::metadata(active).map(|m| m.len()).unwrap_or(0);
    if cur_len < MAX_LOG_FILE_BYTES {
        return;
    }
    let bak2 = log_dir.join("execute.jsonl.2");
    let bak1 = log_dir.join("execute.jsonl.1");
    let _ = fs::remove_file(&bak2);
    if bak1.exists() {
        let _ = fs::rename(&bak1, &bak2);
    }
    let _ = fs::rename(active, &bak1);
}
