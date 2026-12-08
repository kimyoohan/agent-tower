use crate::lexer::{LexStyle, RawToken, RawTokenKind, lex_source};
use crate::parse_polyglot::{COMMON_KEYWORDS, build_occurrences, push_poly_sym};
use crate::parse_ts_go::find_matching_brace_end_line;
use codesym_core::{Language, ParsedFile, Precision, SymbolKind, SymbolRecord};
use std::collections::BTreeSet;

pub fn parse_ts_js_file(
    vpath: &str,
    lang: Language,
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
    let mut imports = BTreeSet::new();
    let mut brace_depth: usize = 0;
    let mut container_stack: Vec<(usize, String)> = Vec::new();

    let mut i = 0;
    while i < raw.len() {
        let tok = &raw[i];
        if tok.text == "{" {
            brace_depth += 1;
            i += 1;
            continue;
        }
        if tok.text == "}" {
            brace_depth = brace_depth.saturating_sub(1);
            while container_stack
                .last()
                .is_some_and(|(d, _)| brace_depth < *d)
            {
                container_stack.pop();
            }
            i += 1;
            continue;
        }
        if tok.text == "import" {
            i = scan_ts_import(&raw, i, &mut imports);
            continue;
        }
        scan_ts_declaration(
            vpath,
            lang,
            &lines,
            &raw,
            i,
            brace_depth,
            &mut container_stack,
            &mut symbols,
            &mut defs,
        );
        i += 1;
    }

    let tokens = build_occurrences(&raw, &defs, &imports);
    ParsedFile {
        path: vpath.to_string(),
        lang,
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

#[allow(clippy::too_many_arguments)]
fn scan_ts_declaration(
    vpath: &str,
    lang: Language,
    lines: &[String],
    raw: &[RawToken],
    i: usize,
    brace_depth: usize,
    container_stack: &mut Vec<(usize, String)>,
    symbols: &mut Vec<SymbolRecord>,
    defs: &mut BTreeSet<(String, usize, usize)>,
) {
    let tok = &raw[i];
    let Some(next) = raw.get(i + 1) else {
        return;
    };
    let container = container_stack.last().map(|(_, c)| c.clone());

    match tok.text.as_str() {
        "function" if next.kind == RawTokenKind::Ident => {
            let end = find_matching_brace_end_line(raw, i + 1, tok.line);
            push_poly_sym(
                vpath,
                lang,
                lines,
                next,
                SymbolKind::Function,
                end,
                container,
                symbols,
                defs,
            );
        }
        "class" | "interface" | "enum" if next.kind == RawTokenKind::Ident => {
            let kind = match tok.text.as_str() {
                "class" => SymbolKind::Class,
                "interface" => SymbolKind::Interface,
                _ => SymbolKind::Enum,
            };
            let end = find_matching_brace_end_line(raw, i + 1, tok.line);
            push_poly_sym(
                vpath, lang, lines, next, kind, end, container, symbols, defs,
            );
            container_stack.push((brace_depth + 1, next.text.clone()));
        }
        "type" if next.kind == RawTokenKind::Ident && brace_depth == 0 => {
            push_poly_sym(
                vpath,
                lang,
                lines,
                next,
                SymbolKind::Type,
                tok.line,
                None,
                symbols,
                defs,
            );
        }
        "const" | "let" | "var" if next.kind == RawTokenKind::Ident && brace_depth == 0 => {
            let is_arrow = is_ts_arrow_fn(raw, i + 2);
            let kind = if is_arrow {
                SymbolKind::Function
            } else if tok.text == "const" {
                SymbolKind::Const
            } else {
                SymbolKind::Var
            };
            let end = if is_arrow {
                find_matching_brace_end_line(raw, i + 2, tok.line)
            } else {
                tok.line
            };
            push_poly_sym(vpath, lang, lines, next, kind, end, None, symbols, defs);
        }
        _ => try_push_ts_method(
            vpath,
            lang,
            lines,
            raw,
            i,
            brace_depth,
            container_stack,
            symbols,
            defs,
        ),
    }
}

#[allow(clippy::too_many_arguments)]
fn try_push_ts_method(
    vpath: &str,
    lang: Language,
    lines: &[String],
    raw: &[RawToken],
    i: usize,
    brace_depth: usize,
    container_stack: &[(usize, String)],
    symbols: &mut Vec<SymbolRecord>,
    defs: &mut BTreeSet<(String, usize, usize)>,
) {
    let tok = &raw[i];
    let Some(next) = raw.get(i + 1) else {
        return;
    };
    let Some((c_depth, c_name)) = container_stack.last() else {
        return;
    };
    if brace_depth != *c_depth
        || tok.kind != RawTokenKind::Ident
        || next.text != "("
        || COMMON_KEYWORDS.contains(&tok.text.as_str())
        || tok.text == "constructor"
    {
        return;
    }
    let prev = if i > 0 {
        Some(raw[i - 1].text.as_str())
    } else {
        None
    };
    if !matches!(prev, Some("." | "=" | ":" | "return" | "new")) {
        let end = find_matching_brace_end_line(raw, i + 1, tok.line);
        push_poly_sym(
            vpath,
            lang,
            lines,
            tok,
            SymbolKind::Method,
            end,
            Some(c_name.clone()),
            symbols,
            defs,
        );
    }
}

fn is_ts_arrow_fn(raw: &[RawToken], start: usize) -> bool {
    for tok in raw.iter().skip(start).take(16) {
        if tok.text == ";" {
            return false;
        }
        if tok.text == "=>" {
            return true;
        }
    }
    false
}

fn scan_ts_import(raw: &[RawToken], start: usize, imports: &mut BTreeSet<String>) -> usize {
    let mut idx = start + 1;
    while let Some(tok) = raw.get(idx) {
        if tok.text == ";" || (tok.line > raw[start].line && tok.text != "," && tok.text != "}") {
            if tok.text == "from" {
                idx += 2;
            }
            break;
        }
        if tok.kind == RawTokenKind::Ident && !matches!(tok.text.as_str(), "from" | "as" | "type") {
            imports.insert(tok.text.clone());
        }
        idx += 1;
    }
    idx.max(start + 1)
}
