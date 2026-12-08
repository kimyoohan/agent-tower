pub mod audit_log;
pub mod cache;
pub mod config;
pub mod engine_queries;
pub mod error;
pub mod ignore_rules;
pub mod lexer;
pub mod parse_polyglot;
pub mod parse_python;
pub mod parse_rust;
pub mod parse_rust_tokens;
pub mod parse_ts;
pub mod parse_ts_go;
pub mod security;

use crate::cache::{load_cached_files, save_cached_files_atomic, sha256_hex};
use crate::config::{CodesymConfig, ResolvedRoot, now_kst_iso, resolve_roots};
use crate::error::AppError;
use crate::ignore_rules::{DiscoveredFile, discover_files};
use crate::parse_polyglot::parse_source_file;
use crate::security::{compile_allow_patterns, read_utf8_source, split_source_lines};
use codesym_core::{CodeIndex, ParsedFile};
use regex::Regex;
use serde::Serialize;
use std::collections::{BTreeSet, HashMap};
use std::path::PathBuf;
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::{Duration, Instant};

pub const ENGINE_VERSION: &str = env!("CARGO_PKG_VERSION");
pub const MAX_READ_LINES: usize = 400;
pub(crate) const REFRESH_THROTTLE: Duration = Duration::from_secs(2);

#[derive(Debug, Clone, Serialize)]
pub struct FileSlice {
    pub path: String,
    pub start: usize,
    pub end: usize,
    pub total_lines: usize,
    pub lines: Vec<String>,
}

pub(crate) struct BuildState {
    pub(crate) ready: bool,
    pub(crate) done_files: usize,
    pub(crate) total_files: usize,
    pub(crate) failed: Option<String>,
    pub(crate) last_scan: Option<Instant>,
    pub(crate) index: CodeIndex,
}

pub struct WorkspaceEngine {
    pub(crate) roots: Vec<ResolvedRoot>,
    pub(crate) config: CodesymConfig,
    pub(crate) allow_secrets: Vec<Regex>,
    pub(crate) state: Mutex<BuildState>,
    pub(crate) condvar: Condvar,
}

impl WorkspaceEngine {
    fn new_unbuilt(cli_roots: &[PathBuf]) -> Result<Arc<Self>, AppError> {
        let roots = resolve_roots(cli_roots)?;
        let raw_paths: Vec<PathBuf> = roots.iter().map(|r| r.canonical_path.clone()).collect();
        let config = CodesymConfig::load_from_roots(&raw_paths)?;
        let allow_secrets = compile_allow_patterns(&config.allow_secret_patterns)?;

        Ok(Arc::new(Self {
            roots,
            config,
            allow_secrets,
            state: Mutex::new(BuildState {
                ready: false,
                done_files: 0,
                total_files: 0,
                failed: None,
                last_scan: None,
                index: CodeIndex::new(ENGINE_VERSION, now_kst_iso()),
            }),
            condvar: Condvar::new(),
        }))
    }

    pub fn start_background(cli_roots: &[PathBuf]) -> Result<Arc<Self>, AppError> {
        let engine = Self::new_unbuilt(cli_roots)?;
        let worker_ref = Arc::clone(&engine);
        thread::spawn(move || worker_ref.run_initial_build(false));
        Ok(engine)
    }

    pub fn build_sync(cli_roots: &[PathBuf], force_rebuild: bool) -> Result<Arc<Self>, AppError> {
        let engine = Self::new_unbuilt(cli_roots)?;
        engine.run_initial_build(force_rebuild);
        engine.wait_ready(60_000)?;
        Ok(engine)
    }

    fn run_initial_build(&self, force_rebuild: bool) {
        let discovered = match discover_files(&self.roots, &self.config) {
            Ok(list) => list,
            Err(e) => {
                self.finish_with_error(e.to_string());
                return;
            }
        };
        if let Ok(mut g) = self.state.lock() {
            g.total_files = discovered.len();
        }

        let mut cached = if force_rebuild {
            HashMap::new()
        } else {
            load_cached_files(&self.roots, ENGINE_VERSION)
        };
        let mut parsed_files = Vec::with_capacity(discovered.len());
        let mut reused = 0usize;

        for (idx, df) in discovered.iter().enumerate() {
            if let Some(mut pf) = self.load_or_parse_file(df, &mut cached, &mut reused) {
                pf.lines.clear();
                parsed_files.push(pf);
            }
            if idx % 16 == 0
                && let Ok(mut g) = self.state.lock()
            {
                g.done_files = idx + 1;
            }
        }

        let built_at = now_kst_iso();
        save_cached_files_atomic(&self.roots, ENGINE_VERSION, &built_at, &parsed_files);
        let built_index = CodeIndex::from_files(parsed_files, ENGINE_VERSION, built_at, reused);

        if let Ok(mut g) = self.state.lock() {
            g.done_files = discovered.len();
            g.index = built_index;
            g.last_scan = Some(Instant::now());
            g.ready = true;
            self.condvar.notify_all();
        }
    }

    fn finish_with_error(&self, message: String) {
        if let Ok(mut g) = self.state.lock() {
            g.failed = Some(message);
            g.ready = true;
            self.condvar.notify_all();
        }
    }

    fn load_or_parse_file(
        &self,
        df: &DiscoveredFile,
        cached: &mut HashMap<String, ParsedFile>,
        reused: &mut usize,
    ) -> Option<ParsedFile> {
        if let Some(prev) = cached.get(&df.virtual_path)
            && prev.mtime_secs == df.mtime_secs
            && prev.size_bytes == df.size_bytes
        {
            *reused += 1;
            return cached.remove(&df.virtual_path);
        }
        let clean = read_utf8_source(&df.abs_path, self.config.max_file_bytes).ok()?;
        let hash = sha256_hex(clean.as_bytes());
        if let Some(mut prev) = cached.remove(&df.virtual_path)
            && prev.content_hash == hash
        {
            prev.mtime_secs = df.mtime_secs;
            prev.size_bytes = df.size_bytes;
            *reused += 1;
            return Some(prev);
        }
        let lines = split_source_lines(&clean);
        Some(parse_source_file(
            &df.virtual_path,
            df.lang,
            &clean,
            lines,
            df.size_bytes,
            df.mtime_secs,
            hash,
        ))
    }

    pub fn wait_ready(&self, timeout_ms: u64) -> Result<(), AppError> {
        let deadline = Instant::now() + Duration::from_millis(timeout_ms.max(1));
        let Ok(mut g) = self.state.lock() else {
            return Err(AppError::Config("인덱스 락 오류".to_string()));
        };
        while !g.ready {
            let now = Instant::now();
            if now >= deadline {
                return Err(AppError::IndexTimeout {
                    timeout_ms,
                    done: g.done_files,
                    total: g.total_files,
                });
            }
            match self
                .condvar
                .wait_timeout(g, deadline.saturating_duration_since(now))
            {
                Ok((ng, _)) => g = ng,
                Err(_) => return Err(AppError::Config("인덱스 동기화 오류".to_string())),
            }
        }
        if let Some(err) = &g.failed {
            return Err(AppError::Config(err.clone()));
        }
        Ok(())
    }

    pub fn prepare_query(&self, timeout_ms: u64) -> Result<(), AppError> {
        self.wait_ready(timeout_ms)?;
        if let Ok(g) = self.state.lock()
            && g.last_scan
                .is_some_and(|ts| ts.elapsed() < REFRESH_THROTTLE)
        {
            return Ok(());
        }
        let discovered = discover_files(&self.roots, &self.config)?;
        let Ok(mut g) = self.state.lock() else {
            return Ok(());
        };
        g.last_scan = Some(Instant::now());

        let mut seen = BTreeSet::new();
        let mut changed = false;
        for df in &discovered {
            seen.insert(df.virtual_path.clone());
            let same = g
                .index
                .get_file(&df.virtual_path)
                .is_some_and(|ex| ex.mtime_secs == df.mtime_secs && ex.size_bytes == df.size_bytes);
            if !same && let Ok(clean) = read_utf8_source(&df.abs_path, self.config.max_file_bytes) {
                let hash = sha256_hex(clean.as_bytes());
                let mut pf = parse_source_file(
                    &df.virtual_path,
                    df.lang,
                    &clean,
                    split_source_lines(&clean),
                    df.size_bytes,
                    df.mtime_secs,
                    hash,
                );
                pf.lines.clear();
                g.index.upsert_file(pf);
                changed = true;
            }
        }
        let keys: Vec<String> = g.index.files_map().keys().cloned().collect();
        for k in keys {
            if !seen.contains(&k) && g.index.remove_file(&k) {
                changed = true;
            }
        }
        if changed {
            g.index.built_at = now_kst_iso();
            let all: Vec<ParsedFile> = g.index.files_map().values().cloned().collect();
            save_cached_files_atomic(&self.roots, ENGINE_VERSION, &g.index.built_at, &all);
        }
        Ok(())
    }
}
