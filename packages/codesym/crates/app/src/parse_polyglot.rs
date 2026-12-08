use crate::lexer::{LexStyle, RawToken, RawTokenKind, lex_source};
use crate::parse_python::parse_python_file;
use crate::parse_rust::parse_rust_file;
use crate::parse_ts::parse_ts_js_file;
use crate::parse_ts_go::parse_go_file;
use codesym_core::{
    Language, ParsedFile, Precision, RefRole, SymbolId, SymbolKind, SymbolRecord, TokenOccurrence,
};
use std::collections::BTreeSet;

pub const COMMON_KEYWORDS: &[&str] = &[
    "function",
    "return",
    "const",
    "let",
    "var",
    "class",
    "interface",
    "type",
    "enum",
    "import",
    "from",
    "export",
    "default",
    "async",
    "await",
    "if",
    "else",
    "for",
    "while",
    "switch",
    "case",
    "break",
    "continue",
    "try",
    "catch",
    "finally",
    "new",
    "this",
    "super",
    "extends",
    "implements",
    "true",
    "false",
    "null",
    "undefined",
    "def",
    "elif",
    "except",
    "with",
    "as",
    "pass",
    "lambda",
    "None",
    "True",
    "False",
    "self",
    "cls",
    "func",
    "package",
    "struct",
    "go",
    "defer",
    "chan",
    "map",
    "range",
    "select",
    "nil",
];

pub fn parse_source_file(
    vpath: &str,
    lang: Language,
    clean_text: &str,
    lines: Vec<String>,
    size_bytes: u64,
    mtime_secs: u64,
    content_hash: String,
) -> ParsedFile {
    match lang {
        Language::Rust => parse_rust_file(
            vpath,
            clean_text,
            lines,
            size_bytes,
            mtime_secs,
            content_hash,
        ),
        Language::Python => parse_python_file(
            vpath,
            clean_text,
            lines,
            size_bytes,
            mtime_secs,
            content_hash,
        ),
        Language::TypeScript | Language::JavaScript => parse_ts_js_file(
            vpath,
            lang,
            clean_text,
            lines,
            size_bytes,
            mtime_secs,
            content_hash,
        ),
        Language::Go => parse_go_file(
            vpath,
            clean_text,
            lines,
            size_bytes,
            mtime_secs,
            content_hash,
        ),
        Language::Other => parse_lexical_fallback(
            vpath,
            Language::Other,
            clean_text,
            lines,
            size_bytes,
            mtime_secs,
            content_hash,
            false,
        ),
    }
}

#[allow(clippy::too_many_arguments)]
pub fn parse_lexical_fallback(
    vpath: &str,
    lang: Language,
    clean_text: &str,
    lines: Vec<String>,
    size_bytes: u64,
    mtime_secs: u64,
    content_hash: String,
    had_parse_error: bool,
) -> ParsedFile {
    let should_tokenize = lang != Language::Other || is_code_like_extension(vpath);
    let defs = BTreeSet::new();
    let imports = BTreeSet::new();
    let tokens = if should_tokenize {
        let raw = lex_source(clean_text, LexStyle::Plain);
        build_occurrences(&raw, &defs, &imports)
    } else {
        Vec::new()
    };
    ParsedFile {
        path: vpath.to_string(),
        lang,
        size_bytes,
        mtime_secs,
        content_hash,
        line_count: lines.len(),
        precision: Precision::Lexical,
        had_parse_error,
        imports,
        symbols: Vec::new(),
        tokens,
        lines,
    }
}

fn is_code_like_extension(vpath: &str) -> bool {
    let ext = vpath.rsplit('.').next().unwrap_or("");
    matches!(
        ext.to_ascii_lowercase().as_str(),
        "c" | "h"
            | "cpp"
            | "hpp"
            | "cc"
            | "cs"
            | "java"
            | "kt"
            | "swift"
            | "rb"
            | "php"
            | "sh"
            | "ps1"
            | "cmd"
            | "bat"
            | "sql"
            | "lua"
            | "zig"
            | "vue"
            | "svelte"
            | "html"
            | "css"
            | "scss"
    )
}

#[allow(clippy::too_many_arguments)]
pub fn push_poly_sym(
    vpath: &str,
    lang: Language,
    lines: &[String],
    name_tok: &RawToken,
    kind: SymbolKind,
    end_line: usize,
    container: Option<String>,
    symbols: &mut Vec<SymbolRecord>,
    defs: &mut BTreeSet<(String, usize, usize)>,
) {
    let signature = lines
        .get(name_tok.line - 1)
        .map(|l| l.trim().to_string())
        .unwrap_or_else(|| name_tok.text.clone());
    defs.insert((name_tok.text.clone(), name_tok.line, name_tok.col));
    symbols.push(SymbolRecord {
        id: SymbolId::build(lang, vpath, name_tok.line, &name_tok.text),
        name: name_tok.text.clone(),
        kind,
        lang,
        path: vpath.to_string(),
        line: name_tok.line,
        col: name_tok.col,
        end_line: end_line.max(name_tok.line),
        container,
        signature,
        precision: Precision::Syntax,
    });
}

pub fn build_occurrences(
    raw: &[RawToken],
    defs: &BTreeSet<(String, usize, usize)>,
    imports: &BTreeSet<String>,
) -> Vec<TokenOccurrence> {
    let mut out = Vec::new();
    for i in 0..raw.len() {
        let cur = &raw[i];
        if cur.kind != RawTokenKind::Ident || COMMON_KEYWORDS.contains(&cur.text.as_str()) {
            continue;
        }
        let prev = if i > 0 {
            Some(raw[i - 1].text.as_str())
        } else {
            None
        };
        let next = raw.get(i + 1).map(|t| t.text.as_str());
        let is_definition = defs.contains(&(cur.text.clone(), cur.line, cur.col));

        let role = if matches!(prev, Some("import" | "from"))
            || (imports.contains(&cur.text) && cur.line <= 5 && prev == Some("{"))
        {
            RefRole::Import
        } else if next == Some("(") {
            RefRole::Call
        } else if matches!(prev, Some(":" | "->" | "extends" | "implements")) {
            RefRole::Type
        } else {
            RefRole::Ident
        };

        out.push(TokenOccurrence {
            name: cur.text.clone(),
            line: cur.line,
            col: cur.col,
            role,
            is_definition,
        });
    }
    out
}
