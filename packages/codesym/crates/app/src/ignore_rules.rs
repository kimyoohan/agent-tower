use crate::config::{CodesymConfig, ResolvedRoot, file_mtime_secs};
use crate::error::AppError;
use crate::security::{compile_allow_patterns, is_secret_virtual_path, to_virtual_path};
use codesym_core::Language;
use codesym_core::glob::compile_glob;
use regex::Regex;
use std::fs;
use std::path::{Path, PathBuf};
use walkdir::WalkDir;

const DEFAULT_EXCLUDED_DIRS: &[&str] = &[
    ".git",
    ".hg",
    ".svn",
    ".cargo",
    ".cache",
    "target",
    "node_modules",
    "vendor",
    "backups",
    "dist",
    "build",
    ".next",
    ".turbo",
    "__pycache__",
    ".venv",
    "venv",
];

const BINARY_EXTENSIONS: &[&str] = &[
    "exe", "dll", "so", "dylib", "pdb", "obj", "o", "a", "lib", "bin", "dat", "png", "jpg", "jpeg",
    "gif", "webp", "bmp", "ico", "mp4", "mkv", "mov", "avi", "mp3", "wav", "flac", "ogg", "zip",
    "7z", "rar", "tar", "gz", "bz2", "xz", "zst", "pdf", "woff", "woff2", "ttf", "otf", "eot",
    "sqlite", "sqlite3", "db", "pyc", "class", "wasm", "svg", "map", "log", "jsonl", "csv", "tsv",
    "lock", "json",
];

#[derive(Debug, Clone)]
pub struct DiscoveredFile {
    pub root_index: usize,
    pub abs_path: PathBuf,
    pub virtual_path: String,
    pub lang: Language,
    pub size_bytes: u64,
    pub mtime_secs: u64,
}

#[derive(Debug, Clone)]
struct IgnoreRule {
    base_rel: String,
    negated: bool,
    dir_only: bool,
    regex: Regex,
}

pub fn discover_files(
    roots: &[ResolvedRoot],
    config: &CodesymConfig,
) -> Result<Vec<DiscoveredFile>, AppError> {
    let allow_secrets = compile_allow_patterns(&config.allow_secret_patterns)?;
    let extra_rules = compile_extra_rules(&config.extra_ignore)?;
    let mut out = Vec::new();

    for root in roots {
        let mut root_files = walk_single_root(root, roots, config, &allow_secrets, &extra_rules)?;
        out.append(&mut root_files);
    }
    out.sort_by(|a, b| a.virtual_path.cmp(&b.virtual_path));
    Ok(out)
}

fn compile_extra_rules(patterns: &[String]) -> Result<Vec<IgnoreRule>, AppError> {
    let mut rules = Vec::new();
    for raw in patterns {
        if let Some(rule) = parse_ignore_line(raw, "") {
            rules.push(rule);
        }
    }
    Ok(rules)
}

fn walk_single_root(
    root: &ResolvedRoot,
    all_roots: &[ResolvedRoot],
    config: &CodesymConfig,
    allow_secrets: &[Regex],
    extra_rules: &[IgnoreRule],
) -> Result<Vec<DiscoveredFile>, AppError> {
    let mut rules: Vec<IgnoreRule> = extra_rules.to_vec();
    let mut collected = Vec::new();

    let mut it = WalkDir::new(&root.canonical_path)
        .follow_links(false)
        .into_iter();

    while let Some(entry_res) = it.next() {
        let Ok(entry) = entry_res else {
            continue;
        };
        if entry.path_is_symlink() || entry.file_type().is_symlink() {
            if entry.file_type().is_dir() {
                it.skip_current_dir();
            }
            continue;
        }

        let path = entry.path();
        let Ok(rel) = path.strip_prefix(&root.canonical_path) else {
            continue;
        };
        let rel_slash = rel.to_string_lossy().replace('\\', "/");

        if entry.file_type().is_dir() {
            if !rel_slash.is_empty()
                && should_skip_dir(entry.file_name().to_str(), &rel_slash, &rules)
            {
                it.skip_current_dir();
                continue;
            }
            load_dir_ignore_files(path, &rel_slash, &mut rules);
            continue;
        }

        if !entry.file_type().is_file() || rel_slash.is_empty() {
            continue;
        }
        if is_ignored(&rel_slash, false, &rules) {
            continue;
        }
        if let Some(df) =
            inspect_candidate_file(root, all_roots, path, &rel_slash, config, allow_secrets)
        {
            collected.push(df);
        }
    }
    Ok(collected)
}

fn should_skip_dir(dir_name: Option<&str>, rel_slash: &str, rules: &[IgnoreRule]) -> bool {
    if let Some(name) = dir_name
        && DEFAULT_EXCLUDED_DIRS
            .iter()
            .any(|d| d.eq_ignore_ascii_case(name))
    {
        return true;
    }
    is_ignored(rel_slash, true, rules)
}

fn load_dir_ignore_files(dir_path: &Path, base_rel: &str, out: &mut Vec<IgnoreRule>) {
    for fname in [".gitignore", ".ignore"] {
        let candidate = dir_path.join(fname);
        if let Ok(meta) = fs::symlink_metadata(&candidate)
            && meta.is_file()
            && !meta.file_type().is_symlink()
            && let Ok(content) = fs::read_to_string(&candidate)
        {
            for line in content.lines() {
                if let Some(rule) = parse_ignore_line(line, base_rel) {
                    out.push(rule);
                }
            }
        }
    }
}

fn parse_ignore_line(raw: &str, base_rel: &str) -> Option<IgnoreRule> {
    let trimmed = raw.trim();
    if trimmed.is_empty() || trimmed.starts_with('#') {
        return None;
    }
    let (negated, rest) = if let Some(after) = trimmed.strip_prefix('!') {
        (true, after.trim())
    } else {
        (false, trimmed)
    };
    if rest.is_empty() {
        return None;
    }
    let (dir_only, core) = if let Some(before) = rest.strip_suffix('/') {
        (true, before)
    } else {
        (false, rest)
    };
    let clean = core.strip_prefix('/').unwrap_or(core);
    let rx = compile_glob(clean).ok()?;
    Some(IgnoreRule {
        base_rel: base_rel.to_string(),
        negated,
        dir_only,
        regex: rx,
    })
}

fn is_ignored(rel_slash: &str, is_dir: bool, rules: &[IgnoreRule]) -> bool {
    let mut ignored = false;
    for rule in rules {
        if rule.dir_only && !is_dir {
            continue;
        }
        let target = if rule.base_rel.is_empty() {
            rel_slash
        } else if let Some(sub) = rel_slash.strip_prefix(&rule.base_rel) {
            sub.strip_prefix('/').unwrap_or(sub)
        } else {
            continue;
        };
        if rule.regex.is_match(target) {
            ignored = !rule.negated;
        }
    }
    ignored
}

fn inspect_candidate_file(
    root: &ResolvedRoot,
    all_roots: &[ResolvedRoot],
    abs_path: &Path,
    rel_slash: &str,
    config: &CodesymConfig,
    allow_secrets: &[Regex],
) -> Option<DiscoveredFile> {
    let ext = abs_path.extension().and_then(|e| e.to_str()).unwrap_or("");
    if BINARY_EXTENSIONS
        .iter()
        .any(|b| b.eq_ignore_ascii_case(ext))
    {
        return None;
    }
    let file_name = abs_path.file_name().and_then(|n| n.to_str()).unwrap_or("");
    if file_name.eq_ignore_ascii_case("Cargo.lock")
        || file_name.eq_ignore_ascii_case("package-lock.json")
        || file_name.eq_ignore_ascii_case("pnpm-lock.yaml")
    {
        return None;
    }

    let vpath = to_virtual_path(all_roots, root.index, rel_slash);
    if is_secret_virtual_path(&vpath, allow_secrets) {
        return None;
    }

    let meta = fs::metadata(abs_path).ok()?;
    let size_bytes = meta.len();
    if size_bytes > config.max_file_bytes {
        return None;
    }

    let lang = Language::from_extension(ext);
    let mtime_secs = file_mtime_secs(abs_path);
    Some(DiscoveredFile {
        root_index: root.index,
        abs_path: abs_path.to_path_buf(),
        virtual_path: vpath,
        lang,
        size_bytes,
        mtime_secs,
    })
}
