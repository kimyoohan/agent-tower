use crate::lexer::{LexStyle, RawToken, RawTokenKind, lex_source};
use crate::parse_polyglot::{build_occurrences, push_poly_sym};
use codesym_core::{Language, ParsedFile, Precision, SymbolKind, SymbolRecord};
use std::collections::BTreeSet;

pub fn parse_go_file(
    vpath: &str,
    clean_text: &str,
    lines: Vec<String>,
    size_bytes: u64,
    mtime_secs: u64,
    content_hash: String,
) -> ParsedFile {
    let style = LexStyle::CStyle {
        single_quote_strings: true,
        backtick_strings: true,
    };
    let raw = lex_source(clean_text, style);
    let mut symbols = Vec::new();
    let mut defs = BTreeSet::new();
    let imports = BTreeSet::new();
    let mut depth: usize = 0;

    let mut i = 0;
    while i < raw.len() {
        let tok = &raw[i];
        if tok.text == "{" {
            depth += 1;
        } else if tok.text == "}" {
            depth = depth.saturating_sub(1);
        } else if depth == 0 {
            scan_go_top_level(vpath, &lines, &raw, i, &mut symbols, &mut defs);
        }
        i += 1;
    }

    let tokens = build_occurrences(&raw, &defs, &imports);
    ParsedFile {
        path: vpath.to_string(),
        lang: Language::Go,
        size_bytes,
        mtime_secs,
        content_hash,
        line_count: lines.len(),
        precision: Precision::Syntax,
        had_parse_error: false,
        imports,
        symbols,
        tokens,
        lines,
    }
}

fn scan_go_top_level(
    vpath: &str,
    lines: &[String],
    raw: &[RawToken],
    i: usize,
    symbols: &mut Vec<SymbolRecord>,
    defs: &mut BTreeSet<(String, usize, usize)>,
) {
    let tok = &raw[i];
    match tok.text.as_str() {
        "package" => {
            if let Some(name) = raw.get(i + 1)
                && name.kind == RawTokenKind::Ident
            {
                push_poly_sym(
                    vpath,
                    Language::Go,
                    lines,
                    name,
                    SymbolKind::Module,
                    tok.line,
                    None,
                    symbols,
                    defs,
                );
            }
        }
        "func" => {
            if let Some(next) = raw.get(i + 1) {
                if next.kind == RawTokenKind::Ident {
                    let end = find_matching_brace_end_line(raw, i + 1, tok.line);
                    push_poly_sym(
                        vpath,
                        Language::Go,
                        lines,
                        next,
                        SymbolKind::Function,
                        end,
                        None,
                        symbols,
                        defs,
                    );
                } else if next.text == "("
                    && let Some((recv, m_tok, after_idx)) = parse_go_receiver(raw, i + 1)
                {
                    let end = find_matching_brace_end_line(raw, after_idx, tok.line);
                    push_poly_sym(
                        vpath,
                        Language::Go,
                        lines,
                        m_tok,
                        SymbolKind::Method,
                        end,
                        Some(recv),
                        symbols,
                        defs,
                    );
                }
            }
        }
        "type" => {
            if let (Some(name), Some(kind_tok)) = (raw.get(i + 1), raw.get(i + 2))
                && name.kind == RawTokenKind::Ident
            {
                let kind = match kind_tok.text.as_str() {
                    "struct" => SymbolKind::Struct,
                    "interface" => SymbolKind::Interface,
                    _ => SymbolKind::Type,
                };
                let end = find_matching_brace_end_line(raw, i + 2, tok.line);
                push_poly_sym(
                    vpath,
                    Language::Go,
                    lines,
                    name,
                    kind,
                    end,
                    None,
                    symbols,
                    defs,
                );
            }
        }
        "const" | "var" => {
            if let Some(name) = raw.get(i + 1)
                && name.kind == RawTokenKind::Ident
            {
                let kind = if tok.text == "const" {
                    SymbolKind::Const
                } else {
                    SymbolKind::Var
                };
                push_poly_sym(
                    vpath,
                    Language::Go,
                    lines,
                    name,
                    kind,
                    tok.line,
                    None,
                    symbols,
                    defs,
                );
            }
        }
        _ => {}
    }
}

fn parse_go_receiver(raw: &[RawToken], paren_idx: usize) -> Option<(String, &RawToken, usize)> {
    let mut idx = paren_idx + 1;
    let mut last_ident = String::new();
    while let Some(t) = raw.get(idx) {
        if t.text == ")" {
            let method_tok = raw.get(idx + 1)?;
            if method_tok.kind == RawTokenKind::Ident && !last_ident.is_empty() {
                return Some((last_ident, method_tok, idx + 1));
            }
            return None;
        }
        if t.kind == RawTokenKind::Ident {
            last_ident = t.text.clone();
        }
        idx += 1;
    }
    None
}

pub fn find_matching_brace_end_line(
    raw: &[RawToken],
    start_idx: usize,
    fallback_line: usize,
) -> usize {
    let mut depth = 0usize;
    let mut opened = false;
    for tok in raw.iter().skip(start_idx) {
        if !opened && tok.text == ";" && tok.line > fallback_line {
            return fallback_line;
        }
        if tok.text == "{" {
            depth += 1;
            opened = true;
        } else if tok.text == "}" && opened {
            depth = depth.saturating_sub(1);
            if depth == 0 {
                return tok.line.max(fallback_line);
            }
        }
    }
    fallback_line
}
