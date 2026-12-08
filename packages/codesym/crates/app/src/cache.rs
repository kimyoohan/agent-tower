use crate::config::{ResolvedRoot, local_appdata_codesym_dir};
use codesym_core::ParsedFile;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fs;
use std::path::PathBuf;

pub const CACHE_FORMAT_HEADER: &str = "CODESYM_INDEX_CACHE_V1\n";

#[derive(Debug, Serialize, Deserialize)]
struct CachePayload {
    format_version: u32,
    engine_version: String,
    built_at: String,
    files: Vec<ParsedFile>,
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    let digest = hasher.finalize();
    let mut s = String::with_capacity(64);
    for b in digest {
        use std::fmt::Write;
        let _ = write!(&mut s, "{b:02x}");
    }
    s
}

pub fn cache_file_path(roots: &[ResolvedRoot]) -> PathBuf {
    let mut joined = String::new();
    for r in roots {
        joined.push_str(&r.display_path);
        joined.push('\n');
    }
    let root_hash = &sha256_hex(joined.as_bytes())[..24];
    local_appdata_codesym_dir()
        .join("cache")
        .join(root_hash)
        .join("index.bin")
}

pub fn load_cached_files(
    roots: &[ResolvedRoot],
    expected_engine_ver: &str,
) -> HashMap<String, ParsedFile> {
    let path = cache_file_path(roots);
    let Ok(bytes) = fs::read(&path) else {
        return HashMap::new();
    };
    let header_bytes = CACHE_FORMAT_HEADER.as_bytes();
    if !bytes.starts_with(header_bytes) {
        return HashMap::new();
    }
    let body = &bytes[header_bytes.len()..];
    let Ok(payload) = serde_json::from_slice::<CachePayload>(body) else {
        return HashMap::new();
    };
    if payload.format_version != 1 || payload.engine_version != expected_engine_ver {
        return HashMap::new();
    }

    let mut map = HashMap::with_capacity(payload.files.len());
    for f in payload.files {
        map.insert(f.path.clone(), f);
    }
    map
}

pub fn save_cached_files_atomic(
    roots: &[ResolvedRoot],
    engine_version: &str,
    built_at: &str,
    files: &[ParsedFile],
) {
    let target = cache_file_path(roots);
    let Some(parent) = target.parent() else {
        return;
    };
    if fs::create_dir_all(parent).is_err() {
        return;
    }

    let payload = CachePayload {
        format_version: 1,
        engine_version: engine_version.to_string(),
        built_at: built_at.to_string(),
        files: files.to_vec(),
    };
    let Ok(json_bytes) = serde_json::to_vec(&payload) else {
        return;
    };

    let mut out = Vec::with_capacity(CACHE_FORMAT_HEADER.len() + json_bytes.len());
    out.extend_from_slice(CACHE_FORMAT_HEADER.as_bytes());
    out.extend_from_slice(&json_bytes);

    let pid = std::process::id();
    let tmp_path = parent.join(format!("index.bin.tmp.{pid}"));
    if fs::write(&tmp_path, &out).is_err() {
        let _ = fs::remove_file(&tmp_path);
        return;
    }
    if fs::rename(&tmp_path, &target).is_err() {
        let _ = fs::remove_file(&target);
        if fs::rename(&tmp_path, &target).is_err() {
            let _ = fs::remove_file(&tmp_path);
        }
    }
}
