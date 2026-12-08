use crate::FileSlice;
use crate::MAX_READ_LINES;
use crate::REFRESH_THROTTLE;
use crate::WorkspaceEngine;
use crate::error::AppError;
use crate::ignore_rules::discover_files;
use crate::security::{read_utf8_source, resolve_safe_file, split_source_lines};
use codesym_core::{
    CoreError, FileInfo, FileListOptions, FindOptions, GrepHit, GrepOptions, IndexStatus, Language,
    OutlineSymbol, RefOptions, RefRecord, RootInfo, SymbolRecord, glob::compile_glob, query,
};
use regex::Regex;
use std::collections::HashMap;

impl WorkspaceEngine {
    pub fn roots_info(&self) -> Vec<RootInfo> {
        self.roots
            .iter()
            .map(crate::config::ResolvedRoot::to_root_info)
            .collect()
    }

    pub fn list_files(&self, opts: &FileListOptions) -> Result<Vec<FileInfo>, AppError> {
        let g = self
            .state
            .lock()
            .map_err(|_| AppError::Config("락 오류".to_string()))?;
        Ok(query::list_files(&g.index, opts)?)
    }

    pub fn read_file_slice(
        &self,
        raw_vpath: &str,
        start: Option<usize>,
        end: Option<usize>,
    ) -> Result<FileSlice, AppError> {
        let (_, abs_path, norm_vpath) =
            resolve_safe_file(&self.roots, raw_vpath, &self.allow_secrets)?;
        let all_lines =
            split_source_lines(&read_utf8_source(&abs_path, self.config.max_file_bytes)?);
        let total = all_lines.len();
        if total == 0 {
            return Ok(FileSlice {
                path: norm_vpath,
                start: 1,
                end: 0,
                total_lines: 0,
                lines: Vec::new(),
            });
        }
        let s = start.unwrap_or(1).max(1).min(total);
        let max_end = s.saturating_add(MAX_READ_LINES - 1).min(total);
        let e = end.unwrap_or(max_end).max(s).min(max_end);
        Ok(FileSlice {
            path: norm_vpath,
            start: s,
            end: e,
            total_lines: total,
            lines: all_lines[(s - 1)..e].to_vec(),
        })
    }

    pub fn find(&self, q: &str, opts: &FindOptions) -> Result<Vec<SymbolRecord>, AppError> {
        let g = self
            .state
            .lock()
            .map_err(|_| AppError::Config("락 오류".to_string()))?;
        Ok(query::find_symbols(&g.index, q, opts))
    }

    pub fn defs(&self, name: &str, lang: Option<Language>) -> Result<Vec<SymbolRecord>, AppError> {
        let g = self
            .state
            .lock()
            .map_err(|_| AppError::Config("락 오류".to_string()))?;
        Ok(query::find_defs(&g.index, name, lang))
    }

    pub fn refs(&self, name_or_id: &str, opts: &RefOptions) -> Result<Vec<RefRecord>, AppError> {
        let mut list = {
            let g = self
                .state
                .lock()
                .map_err(|_| AppError::Config("락 오류".to_string()))?;
            query::find_refs(&g.index, name_or_id, opts)
        };
        let mut line_cache: HashMap<String, Vec<String>> = HashMap::new();
        for item in &mut list {
            if item.line_text.is_empty() {
                let lines = line_cache
                    .entry(item.path.clone())
                    .or_insert_with(|| self.load_lines_by_vpath(&item.path));
                if let Some(txt) = lines.get(item.line.saturating_sub(1)) {
                    item.line_text = txt.trim_end().to_string();
                }
            }
        }
        Ok(list)
    }

    pub fn outline(&self, raw_vpath: &str) -> Result<Vec<OutlineSymbol>, AppError> {
        let (_, _, norm_vpath) = resolve_safe_file(&self.roots, raw_vpath, &self.allow_secrets)?;
        let g = self
            .state
            .lock()
            .map_err(|_| AppError::Config("락 오류".to_string()))?;
        Ok(query::outline_for_path(&g.index, &norm_vpath))
    }

    pub fn grep(&self, pattern: &str, opts: &GrepOptions) -> Result<Vec<GrepHit>, AppError> {
        if pattern.is_empty() {
            return Ok(Vec::new());
        }
        let glob_rx = match &opts.glob {
            Some(g) if !g.trim().is_empty() => Some(compile_glob(g)?),
            _ => None,
        };
        let pat_rx = if opts.regex {
            Some(Regex::new(pattern).map_err(|e| CoreError::InvalidRegex {
                pattern: pattern.to_string(),
                reason: e.to_string(),
            })?)
        } else {
            None
        };
        let paths: Vec<String> = {
            let g = self
                .state
                .lock()
                .map_err(|_| AppError::Config("락 오류".to_string()))?;
            g.index.files_map().keys().cloned().collect()
        };
        let limit = if opts.limit == 0 { 200 } else { opts.limit };
        let mut hits = Vec::new();
        for vpath in paths {
            if let Some(gx) = &glob_rx
                && !gx.is_match(&vpath)
            {
                continue;
            }
            for (idx, line) in self.load_lines_by_vpath(&vpath).iter().enumerate() {
                let bpos = if let Some(rx) = &pat_rx {
                    rx.find(line).map(|m| m.start())
                } else {
                    line.find(pattern)
                };
                if let Some(b) = bpos {
                    hits.push(GrepHit {
                        path: vpath.clone(),
                        line: idx + 1,
                        col: line[..b].chars().count() + 1,
                        line_text: line.trim_end().to_string(),
                    });
                    if hits.len() >= limit {
                        return Ok(hits);
                    }
                }
            }
        }
        Ok(hits)
    }

    fn load_lines_by_vpath(&self, vpath: &str) -> Vec<String> {
        let Ok((_, abs, _)) = resolve_safe_file(&self.roots, vpath, &self.allow_secrets) else {
            return Vec::new();
        };
        read_utf8_source(&abs, self.config.max_file_bytes)
            .map(|s| split_source_lines(&s))
            .unwrap_or_default()
    }

    pub fn status(&self) -> Result<IndexStatus, AppError> {
        let stale = self.count_stale_files();
        let g = self
            .state
            .lock()
            .map_err(|_| AppError::Config("락 오류".to_string()))?;
        Ok(g.index.status(stale))
    }

    fn count_stale_files(&self) -> usize {
        if let Ok(g) = self.state.lock()
            && g.last_scan
                .is_some_and(|ts| ts.elapsed() < REFRESH_THROTTLE)
        {
            return 0;
        }
        let Ok(discovered) = discover_files(&self.roots, &self.config) else {
            return 0;
        };
        let Ok(g) = self.state.lock() else {
            return 0;
        };
        discovered
            .iter()
            .filter(|df| {
                !g.index
                    .get_file(&df.virtual_path)
                    .is_some_and(|f| f.mtime_secs == df.mtime_secs && f.size_bytes == df.size_bytes)
            })
            .count()
    }
}
