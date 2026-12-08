use crate::error::CoreError;
use crate::glob::compile_glob;
use crate::index::{CodeIndex, ParsedFile};
use crate::model::{
    Confidence, FileInfo, GrepHit, Language, OutlineSymbol, Precision, RefRecord, SymbolId,
    SymbolKind, SymbolRecord,
};
use regex::Regex;

#[derive(Debug, Clone, Default)]
pub struct FileListOptions {
    pub glob: Option<String>,
    pub lang: Option<Language>,
    pub limit: usize,
}

#[derive(Debug, Clone, Default)]
pub struct FindOptions {
    pub kind: Option<SymbolKind>,
    pub lang: Option<Language>,
    pub path: Option<String>,
    pub exact: bool,
    pub limit: usize,
}

#[derive(Debug, Clone, Default)]
pub struct RefOptions {
    pub path: Option<String>,
    pub limit: usize,
}

#[derive(Debug, Clone, Default)]
pub struct GrepOptions {
    pub regex: bool,
    pub glob: Option<String>,
    pub limit: usize,
}

pub fn list_files(index: &CodeIndex, opts: &FileListOptions) -> Result<Vec<FileInfo>, CoreError> {
    let matcher = match &opts.glob {
        Some(g) if !g.trim().is_empty() => Some(compile_glob(g)?),
        _ => None,
    };
    let limit = if opts.limit == 0 { 200 } else { opts.limit };
    let mut out = Vec::new();
    for file in index.files_map().values() {
        if let Some(lang) = opts.lang
            && file.lang != lang
        {
            continue;
        }
        if let Some(rx) = &matcher
            && !rx.is_match(&file.path)
        {
            continue;
        }
        out.push(file.to_file_info());
        if out.len() >= limit {
            break;
        }
    }
    Ok(out)
}

pub fn find_symbols(index: &CodeIndex, query: &str, opts: &FindOptions) -> Vec<SymbolRecord> {
    let q = query.trim();
    let q_low = q.to_lowercase();
    let path_filter = opts.path.as_deref().map(|p| p.replace('\\', "/"));
    let limit = if opts.limit == 0 { 50 } else { opts.limit };

    let mut scored: Vec<(u32, &SymbolRecord)> = Vec::new();
    for file in index.files_map().values() {
        if let Some(lang) = opts.lang
            && file.lang != lang
        {
            continue;
        }
        if let Some(pf) = &path_filter
            && !file.path.contains(pf.as_str())
        {
            continue;
        }
        for sym in &file.symbols {
            if let Some(kind) = opts.kind
                && sym.kind != kind
            {
                continue;
            }
            if let Some(score) = score_symbol(sym, q, &q_low, opts.exact) {
                scored.push((score, sym));
            }
        }
    }

    scored.sort_by(|a, b| {
        b.0.cmp(&a.0)
            .then_with(|| a.1.path.cmp(&b.1.path))
            .then_with(|| a.1.line.cmp(&b.1.line))
    });
    scored
        .into_iter()
        .take(limit)
        .map(|(_, s)| s.clone())
        .collect()
}

fn score_symbol(sym: &SymbolRecord, q: &str, q_low: &str, exact: bool) -> Option<u32> {
    if q.is_empty() {
        return Some(10);
    }
    if sym.name == q {
        return Some(100);
    }
    if exact {
        return None;
    }
    let name_low = sym.name.to_lowercase();
    if name_low == q_low {
        Some(90)
    } else if sym.name.starts_with(q) {
        Some(75)
    } else if name_low.starts_with(q_low) {
        Some(65)
    } else if name_low.contains(q_low) {
        Some(40)
    } else if sym
        .container
        .as_ref()
        .is_some_and(|c| c.to_lowercase().contains(q_low))
    {
        Some(20)
    } else {
        None
    }
}

pub fn find_defs(index: &CodeIndex, name: &str, lang: Option<Language>) -> Vec<SymbolRecord> {
    let target = SymbolId::parse_symbol_name(name.trim());
    let Some(locs) = index.defs_for_name(target) else {
        return Vec::new();
    };
    let mut out = Vec::new();
    for (path, s_idx) in locs {
        if let Some(file) = index.get_file(path) {
            if let Some(l) = lang
                && file.lang != l
            {
                continue;
            }
            if let Some(sym) = file.symbols.get(*s_idx) {
                out.push(sym.clone());
            }
        }
    }
    out.sort_by(|a, b| a.path.cmp(&b.path).then_with(|| a.line.cmp(&b.line)));
    out
}

pub fn find_refs(index: &CodeIndex, name_or_id: &str, opts: &RefOptions) -> Vec<RefRecord> {
    let target = SymbolId::parse_symbol_name(name_or_id.trim());
    let Some(locs) = index.tokens_for_name(target) else {
        return Vec::new();
    };
    let path_filter = opts.path.as_deref().map(|p| p.replace('\\', "/"));
    let limit = if opts.limit == 0 { 200 } else { opts.limit };

    let mut out = Vec::new();
    for (path, t_idx) in locs {
        if let Some(pf) = &path_filter
            && !path.contains(pf.as_str())
        {
            continue;
        }
        let Some(file) = index.get_file(path) else {
            continue;
        };
        let Some(tok) = file.tokens.get(*t_idx) else {
            continue;
        };
        if tok.is_definition {
            continue;
        }
        let confidence = classify_confidence(file, target);
        out.push(RefRecord {
            path: file.path.clone(),
            line: tok.line,
            col: tok.col,
            line_text: file.line_text(tok.line).trim_end().to_string(),
            role: tok.role,
            confidence,
        });
    }

    out.sort_by(|a, b| {
        a.confidence
            .cmp(&b.confidence)
            .then_with(|| a.path.cmp(&b.path))
            .then_with(|| a.line.cmp(&b.line))
            .then_with(|| a.col.cmp(&b.col))
    });
    out.truncate(limit);
    out
}

fn classify_confidence(file: &ParsedFile, target: &str) -> Confidence {
    if file.precision == Precision::Lexical {
        return Confidence::Low;
    }
    let has_local_def = file.symbols.iter().any(|s| s.name == target);
    if has_local_def || file.imports.contains(target) {
        Confidence::High
    } else {
        Confidence::Medium
    }
}

pub fn outline_for_path(index: &CodeIndex, path: &str) -> Vec<OutlineSymbol> {
    let norm = path.trim().replace('\\', "/");
    let Some(file) = index.get_file(&norm) else {
        return Vec::new();
    };
    let mut sorted = file.symbols.clone();
    sorted.sort_by(|a, b| {
        a.line
            .cmp(&b.line)
            .then_with(|| b.end_line.cmp(&a.end_line))
            .then_with(|| a.col.cmp(&b.col))
    });

    let mut roots: Vec<OutlineSymbol> = Vec::new();
    for sym in sorted {
        insert_outline_node(
            &mut roots,
            OutlineSymbol {
                symbol: sym,
                children: Vec::new(),
            },
        );
    }
    roots
}

fn insert_outline_node(nodes: &mut Vec<OutlineSymbol>, candidate: OutlineSymbol) {
    if let Some(last) = nodes.last_mut() {
        let within_lines = candidate.symbol.line >= last.symbol.line
            && candidate.symbol.end_line <= last.symbol.end_line
            && (candidate.symbol.line > last.symbol.line
                || candidate.symbol.end_line < last.symbol.end_line
                || is_container_kind(last.symbol.kind));
        if within_lines && is_container_kind(last.symbol.kind) {
            insert_outline_node(&mut last.children, candidate);
            return;
        }
    }
    nodes.push(candidate);
}

fn is_container_kind(kind: SymbolKind) -> bool {
    matches!(
        kind,
        SymbolKind::Struct
            | SymbolKind::Class
            | SymbolKind::Enum
            | SymbolKind::Trait
            | SymbolKind::Interface
            | SymbolKind::Module
    )
}

pub fn grep_index(
    index: &CodeIndex,
    pattern: &str,
    opts: &GrepOptions,
) -> Result<Vec<GrepHit>, CoreError> {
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
    let limit = if opts.limit == 0 { 200 } else { opts.limit };
    let mut hits = Vec::new();

    for file in index.files_map().values() {
        if let Some(gx) = &glob_rx
            && !gx.is_match(&file.path)
        {
            continue;
        }
        for (idx, line) in file.lines.iter().enumerate() {
            let byte_pos = if let Some(rx) = &pat_rx {
                rx.find(line).map(|m| m.start())
            } else {
                line.find(pattern)
            };
            if let Some(bpos) = byte_pos {
                let char_col = line[..bpos].chars().count() + 1;
                hits.push(GrepHit {
                    path: file.path.clone(),
                    line: idx + 1,
                    col: char_col,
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
