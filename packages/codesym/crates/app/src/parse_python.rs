use crate::lexer::{LexStyle, RawToken, RawTokenKind, lex_source};
use crate::parse_polyglot::{build_occurrences, push_poly_sym};
use codesym_core::{Language, ParsedFile, Precision, SymbolKind, SymbolRecord};
use std::collections::BTreeSet;

pub fn parse_python_file(
    vpath: &str,
    clean_text: &str,
    lines: Vec<String>,
    size_bytes: u64,
    mtime_secs: u64,
    content_hash: String,
) -> ParsedFile {
    let raw = lex_source(clean_text, LexStyle::Python);
    let mut symbols: Vec<SymbolRecord> = Vec::new();
    let mut defs = BTreeSet::new();
    let mut imports = BTreeSet::new();
    let mut class_stack: Vec<(usize, String, usize)> = Vec::new();

    for (idx, line) in lines.iter().enumerate() {
        let line_no = idx + 1;
        let trimmed = line.trim_start();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let indent = line.chars().take_while(|c| c.is_whitespace()).count();
        while let Some((c_indent, _, c_idx)) = class_stack.last() {
            if indent <= *c_indent {
                if let Some(sym) = symbols.get_mut(*c_idx) {
                    sym.end_line = line_no.saturating_sub(1).max(sym.line);
                }
                class_stack.pop();
            } else {
                break;
            }
        }
        collect_python_line_defs(
            vpath,
            &lines,
            line_no,
            indent,
            &raw,
            &mut class_stack,
            &mut symbols,
            &mut defs,
            &mut imports,
        );
    }
    let total_lines = lines.len().max(1);
    for (_, _, c_idx) in class_stack {
        if let Some(sym) = symbols.get_mut(c_idx) {
            sym.end_line = total_lines.max(sym.line);
        }
    }

    let tokens = build_occurrences(&raw, &defs, &imports);
    ParsedFile {
        path: vpath.to_string(),
        lang: Language::Python,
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
fn collect_python_line_defs(
    vpath: &str,
    lines: &[String],
    line_no: usize,
    indent: usize,
    raw: &[RawToken],
    class_stack: &mut Vec<(usize, String, usize)>,
    symbols: &mut Vec<SymbolRecord>,
    defs: &mut BTreeSet<(String, usize, usize)>,
    imports: &mut BTreeSet<String>,
) {
    let line_toks: Vec<&RawToken> = raw.iter().filter(|t| t.line == line_no).collect();
    let Some(first) = line_toks.first() else {
        return;
    };
    if first.text == "import" || first.text == "from" {
        for tok in line_toks.iter().skip(1) {
            if tok.kind == RawTokenKind::Ident
                && !matches!(tok.text.as_str(), "import" | "from" | "as")
            {
                imports.insert(tok.text.clone());
            }
        }
        return;
    }
    let kw_pos = if first.text == "async" { 1 } else { 0 };
    let (Some(kw), Some(name_tok)) = (line_toks.get(kw_pos), line_toks.get(kw_pos + 1)) else {
        return;
    };
    if name_tok.kind != RawTokenKind::Ident {
        return;
    }

    if kw.text == "class" {
        let end_line = compute_python_block_end(lines, line_no, indent);
        let container = class_stack.last().map(|(_, n, _)| n.clone());
        let idx = symbols.len();
        push_poly_sym(
            vpath,
            Language::Python,
            lines,
            name_tok,
            SymbolKind::Class,
            end_line,
            container,
            symbols,
            defs,
        );
        class_stack.push((indent, name_tok.text.clone(), idx));
    } else if kw.text == "def" {
        let end_line = compute_python_block_end(lines, line_no, indent);
        let container = class_stack.last().map(|(_, n, _)| n.clone());
        let kind = if container.is_some() {
            SymbolKind::Method
        } else {
            SymbolKind::Function
        };
        push_poly_sym(
            vpath,
            Language::Python,
            lines,
            name_tok,
            kind,
            end_line,
            container,
            symbols,
            defs,
        );
    }
}

fn compute_python_block_end(lines: &[String], start_line: usize, base_indent: usize) -> usize {
    let mut last_non_empty = start_line;
    for (offset, line) in lines.iter().enumerate().skip(start_line) {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let ind = line.chars().take_while(|c| c.is_whitespace()).count();
        if ind <= base_indent {
            break;
        }
        last_non_empty = offset + 1;
    }
    last_non_empty
}
