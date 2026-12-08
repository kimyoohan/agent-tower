use crate::error::AppError;
use codesym_core::RootInfo;
use serde::{Deserialize, Serialize};
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

pub const DEFAULT_MAX_FILE_BYTES: u64 = 2 * 1024 * 1024;
pub const CONFIG_VERSION: u32 = 1;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CodesymConfig {
    #[serde(default = "default_version")]
    pub version: u32,
    #[serde(default = "default_max_bytes")]
    pub max_file_bytes: u64,
    #[serde(default)]
    pub extra_ignore: Vec<String>,
    #[serde(default)]
    pub allow_secret_patterns: Vec<String>,
}

fn default_version() -> u32 {
    CONFIG_VERSION
}

fn default_max_bytes() -> u64 {
    DEFAULT_MAX_FILE_BYTES
}

impl Default for CodesymConfig {
    fn default() -> Self {
        Self {
            version: CONFIG_VERSION,
            max_file_bytes: DEFAULT_MAX_FILE_BYTES,
            extra_ignore: Vec::new(),
            allow_secret_patterns: Vec::new(),
        }
    }
}

impl CodesymConfig {
    pub fn load_from_roots(roots: &[PathBuf]) -> Result<Self, AppError> {
        let mut cfg = Self::default();
        if let Ok(raw_max) = env::var("CODESYM_MAX_FILE_BYTES")
            && let Ok(parsed) = raw_max.trim().parse::<u64>()
            && parsed > 0
        {
            cfg.max_file_bytes = parsed;
        }

        for root in roots {
            let candidate = root.join("codesym.toml");
            if candidate.is_file() {
                let text = fs::read_to_string(&candidate)?;
                let loaded: CodesymConfig = toml::from_str(&text)
                    .map_err(|e| AppError::Config(format!("{}: {e}", candidate.display())))?;
                if loaded.version != CONFIG_VERSION {
                    return Err(AppError::Config(format!(
                        "지원하지 않는 codesym.toml version={} (기대값: {})",
                        loaded.version, CONFIG_VERSION
                    )));
                }
                return Ok(loaded);
            }
        }
        Ok(cfg)
    }
}

#[derive(Debug, Clone)]
pub struct ResolvedRoot {
    pub index: usize,
    pub name: String,
    pub canonical_path: PathBuf,
    pub display_path: String,
}

impl ResolvedRoot {
    pub fn to_root_info(&self) -> RootInfo {
        RootInfo {
            index: self.index,
            name: self.name.clone(),
            path: self.display_path.clone(),
        }
    }
}

pub fn resolve_roots(cli_roots: &[PathBuf]) -> Result<Vec<ResolvedRoot>, AppError> {
    let mut raw_list: Vec<PathBuf> = cli_roots.to_vec();
    if raw_list.is_empty()
        && let Ok(env_roots) = env::var("CODESYM_ROOTS")
    {
        for part in env_roots.split(';') {
            let trimmed = part.trim();
            if !trimmed.is_empty() {
                raw_list.push(PathBuf::from(trimmed));
            }
        }
    }
    if raw_list.is_empty() {
        raw_list.push(env::current_dir()?);
    }

    let mut resolved = Vec::with_capacity(raw_list.len());
    let mut used_names: Vec<String> = Vec::new();
    for (idx, p) in raw_list.into_iter().enumerate() {
        let canon = fs::canonicalize(&p).map_err(|_| {
            AppError::Config(format!("루트 경로를 찾을 수 없습니다: '{}'", p.display()))
        })?;
        if !canon.is_dir() {
            return Err(AppError::Config(format!(
                "루트 경로가 디렉터리가 아닙니다: '{}'",
                p.display()
            )));
        }
        let base_name = canon
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("root")
            .to_string();
        let unique_name = make_unique_root_name(&base_name, idx, &used_names);
        used_names.push(unique_name.clone());
        let display_path = strip_windows_verbatim(&canon.to_string_lossy());
        resolved.push(ResolvedRoot {
            index: idx,
            name: unique_name,
            canonical_path: canon,
            display_path,
        });
    }
    Ok(resolved)
}

fn make_unique_root_name(base: &str, idx: usize, existing: &[String]) -> String {
    let clean = base.replace(['\\', '/', ':'], "_");
    if !existing.iter().any(|e| e == &clean) {
        return clean;
    }
    format!("{clean}_{idx}")
}

pub fn strip_windows_verbatim(s: &str) -> String {
    if let Some(rest) = s.strip_prefix(r"\\?\UNC\") {
        format!(r"\\{rest}")
    } else if let Some(rest) = s.strip_prefix(r"\\?\") {
        rest.to_string()
    } else {
        s.to_string()
    }
}

pub fn local_appdata_codesym_dir() -> PathBuf {
    if let Some(override_dir) = env::var_os("CODESYM_DATA_DIR") {
        let pb = PathBuf::from(override_dir);
        if !pb.as_os_str().is_empty() {
            return pb;
        }
    }
    if let Some(local) = env::var_os("LOCALAPPDATA") {
        return PathBuf::from(local).join("codesym");
    }
    if let Some(home) = env::var_os("USERPROFILE").or_else(|| env::var_os("HOME")) {
        return PathBuf::from(home).join(".codesym");
    }
    env::temp_dir().join("codesym")
}

pub fn now_kst_iso() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    unix_to_kst_iso(secs)
}

/// Converts Unix epoch seconds into KST (`+09:00`) ISO-8601 timestamp using Howard Hinnant's algorithm.
pub fn unix_to_kst_iso(epoch_secs: u64) -> String {
    let kst_secs = epoch_secs.saturating_add(9 * 3600);
    let days = (kst_secs / 86_400) as i64;
    let rem = kst_secs % 86_400;
    let hour = rem / 3600;
    let minute = (rem % 3600) / 60;
    let second = rem % 60;

    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let mut y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    if m <= 2 {
        y += 1;
    }
    format!("{y:04}-{m:02}-{d:02}T{hour:02}:{minute:02}:{second:02}+09:00")
}

pub fn file_mtime_secs(path: &Path) -> u64 {
    fs::metadata(path)
        .and_then(|m| m.modified())
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_secs())
        .unwrap_or(0)
}
