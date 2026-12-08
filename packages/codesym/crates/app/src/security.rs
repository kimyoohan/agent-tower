use crate::config::ResolvedRoot;
use crate::error::AppError;
use codesym_core::glob::compile_glob;
use regex::Regex;
use std::fs;
use std::path::{Component, Path, PathBuf};

pub fn compile_allow_patterns(patterns: &[String]) -> Result<Vec<Regex>, AppError> {
    let mut out = Vec::with_capacity(patterns.len());
    for pat in patterns {
        out.push(compile_glob(pat)?);
    }
    Ok(out)
}

pub fn is_secret_virtual_path(vpath: &str, allow_list: &[Regex]) -> bool {
    let norm = vpath.replace('\\', "/");
    if allow_list.iter().any(|rx| rx.is_match(&norm)) {
        return false;
    }
    let low = norm.to_ascii_lowercase();
    let file_name = low.rsplit('/').next().unwrap_or(low.as_str());

    if file_name == ".env"
        || file_name.starts_with(".env.")
        || file_name.starts_with("id_rsa")
        || file_name.ends_with(".pem")
        || file_name.ends_with(".key")
        || file_name.ends_with(".pfx")
        || file_name == "auth.json"
        || file_name == "cookies"
        || file_name == "login data"
        || file_name.contains("credentials")
    {
        return true;
    }
    low.split('/')
        .any(|seg| seg == ".secrets" || seg == ".sandbox-secrets")
}

pub fn to_virtual_path(roots: &[ResolvedRoot], root_idx: usize, rel_slash: &str) -> String {
    if roots.len() <= 1 {
        rel_slash.to_string()
    } else if let Some(r) = roots.get(root_idx) {
        if rel_slash.is_empty() {
            r.name.clone()
        } else {
            format!("{}/{rel_slash}", r.name)
        }
    } else {
        rel_slash.to_string()
    }
}

/// Validates and maps a user-supplied virtual path to `(root_index, canonical_file_path, normalized_vpath)`.
/// Rejects empty paths, absolute paths, Windows drive prefixes, `..` traversal, and symlinks pointing outside root.
pub fn resolve_safe_file(
    roots: &[ResolvedRoot],
    raw_vpath: &str,
    allow_secrets: &[Regex],
) -> Result<(usize, PathBuf, String), AppError> {
    let trimmed = raw_vpath.trim();
    if trimmed.is_empty() {
        return Err(AppError::PathEscape(raw_vpath.to_string()));
    }
    if trimmed.starts_with('/') || trimmed.starts_with('\\') || trimmed.contains(':') {
        return Err(AppError::PathEscape(raw_vpath.to_string()));
    }

    let norm = trimmed.replace('\\', "/");
    let rel_path = Path::new(&norm);
    for comp in rel_path.components() {
        match comp {
            Component::Normal(_) => {}
            _ => return Err(AppError::PathEscape(raw_vpath.to_string())),
        }
    }

    let (root_idx, inner_rel) = split_root_prefix(roots, &norm)?;
    let normalized_vpath = to_virtual_path(roots, root_idx, inner_rel);
    if is_secret_virtual_path(&normalized_vpath, allow_secrets) {
        return Err(AppError::SecretBlocked(normalized_vpath));
    }

    let root = roots
        .get(root_idx)
        .ok_or_else(|| AppError::PathEscape(raw_vpath.to_string()))?;
    let candidate = root
        .canonical_path
        .join(inner_rel.replace('/', std::path::MAIN_SEPARATOR_STR));

    let meta = fs::symlink_metadata(&candidate)
        .map_err(|_| AppError::FileNotFound(normalized_vpath.clone()))?;
    if meta.file_type().is_symlink() {
        return Err(AppError::PathEscape(raw_vpath.to_string()));
    }
    let canon = fs::canonicalize(&candidate)
        .map_err(|_| AppError::FileNotFound(normalized_vpath.clone()))?;
    if !canon.starts_with(&root.canonical_path) {
        return Err(AppError::PathEscape(raw_vpath.to_string()));
    }
    Ok((root_idx, canon, normalized_vpath))
}

fn split_root_prefix<'a>(
    roots: &[ResolvedRoot],
    norm: &'a str,
) -> Result<(usize, &'a str), AppError> {
    if roots.len() <= 1 {
        return Ok((0, norm));
    }
    if let Some((first, rest)) = norm.split_once('/')
        && let Some(r) = roots.iter().find(|r| r.name == first)
    {
        if rest.is_empty() {
            return Err(AppError::PathEscape(norm.to_string()));
        }
        return Ok((r.index, rest));
    }
    Err(AppError::FileNotFound(norm.to_string()))
}

/// Reads UTF-8 text safely, enforcing max size and NUL-byte binary rejection, and stripping UTF-8 BOM.
pub fn read_utf8_source(path: &Path, max_bytes: u64) -> Result<String, AppError> {
    let meta = fs::metadata(path)?;
    if meta.len() > max_bytes {
        return Err(AppError::FileUnsupported(path.display().to_string()));
    }
    let bytes = fs::read(path)?;
    if bytes.len() as u64 > max_bytes || bytes.contains(&0) {
        return Err(AppError::FileUnsupported(path.display().to_string()));
    }
    let text = String::from_utf8(bytes)
        .map_err(|_| AppError::FileUnsupported(path.display().to_string()))?;
    Ok(strip_utf8_bom(&text).to_string())
}

pub fn strip_utf8_bom(text: &str) -> &str {
    text.strip_prefix('\u{FEFF}').unwrap_or(text)
}

pub fn split_source_lines(clean_text: &str) -> Vec<String> {
    if clean_text.is_empty() {
        return Vec::new();
    }
    clean_text
        .split('\n')
        .map(|l| l.strip_suffix('\r').unwrap_or(l).to_string())
        .collect()
}
