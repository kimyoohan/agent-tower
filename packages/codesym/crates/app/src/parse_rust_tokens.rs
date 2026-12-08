use codesym_core::{RefRole, TokenOccurrence};
use proc_macro2::{Delimiter, TokenStream, TokenTree};
use std::collections::BTreeSet;

const RUST_KEYWORDS: &[&str] = &[
    "as",
    "async",
    "await",
    "break",
    "const",
    "continue",
    "crate",
    "dyn",
    "else",
    "enum",
    "extern",
    "false",
    "fn",
    "for",
    "if",
    "impl",
    "in",
    "let",
    "loop",
    "match",
    "mod",
    "move",
    "mut",
    "pub",
    "ref",
    "return",
    "self",
    "Self",
    "static",
    "struct",
    "super",
    "trait",
    "true",
    "type",
    "uns\x61fe",
    "use",
    "where",
    "while",
];

#[derive(Clone)]
struct FlatRustTok {
    text: String,
    is_ident: bool,
    is_parens_group: bool,
    line: usize,
    col: usize,
}

pub fn extract_rust_tokens(
    clean_text: &str,
    def_positions: &BTreeSet<(String, usize, usize)>,
) -> Vec<TokenOccurrence> {
    let Ok(stream) = clean_text.parse::<TokenStream>() else {
        return Vec::new();
    };
    let mut flat = Vec::new();
    flatten_token_stream(stream, &mut flat);

    let mut out = Vec::new();
    let mut in_use_stmt = false;

    for i in 0..flat.len() {
        let cur = &flat[i];
        if cur.text == "use" && cur.is_ident {
            in_use_stmt = true;
            continue;
        }
        if cur.text == ";" {
            in_use_stmt = false;
            continue;
        }
        if !cur.is_ident {
            continue;
        }
        let clean = cur.text.strip_prefix("r#").unwrap_or(&cur.text);
        if RUST_KEYWORDS.contains(&clean) {
            continue;
        }

        let prev = if i > 0 {
            Some(flat[i - 1].text.as_str())
        } else {
            None
        };
        let next = flat.get(i + 1);
        let next2 = flat.get(i + 2);
        let role = classify_rust_role(clean, in_use_stmt, prev, next, next2);
        let is_definition = def_positions.contains(&(clean.to_string(), cur.line, cur.col));

        out.push(TokenOccurrence {
            name: clean.to_string(),
            line: cur.line,
            col: cur.col,
            role,
            is_definition,
        });
    }
    out
}

fn flatten_token_stream(stream: TokenStream, out: &mut Vec<FlatRustTok>) {
    for tt in stream {
        match tt {
            TokenTree::Ident(id) => {
                let sp = id.span().start();
                out.push(FlatRustTok {
                    text: id.to_string(),
                    is_ident: true,
                    is_parens_group: false,
                    line: sp.line.max(1),
                    col: sp.column + 1,
                });
            }
            TokenTree::Punct(p) => {
                let sp = p.span().start();
                out.push(FlatRustTok {
                    text: p.as_char().to_string(),
                    is_ident: false,
                    is_parens_group: false,
                    line: sp.line.max(1),
                    col: sp.column + 1,
                });
            }
            TokenTree::Group(g) => {
                let sp = g.span_open().start();
                let is_parens = g.delimiter() == Delimiter::Parenthesis;
                out.push(FlatRustTok {
                    text: if is_parens {
                        "(".to_string()
                    } else {
                        "{".to_string()
                    },
                    is_ident: false,
                    is_parens_group: is_parens,
                    line: sp.line.max(1),
                    col: sp.column + 1,
                });
                flatten_token_stream(g.stream(), out);
                let sp_close = g.span_close().start();
                out.push(FlatRustTok {
                    text: if is_parens {
                        ")".to_string()
                    } else {
                        "}".to_string()
                    },
                    is_ident: false,
                    is_parens_group: false,
                    line: sp_close.line.max(1),
                    col: sp_close.column + 1,
                });
            }
            TokenTree::Literal(_) => {}
        }
    }
}

fn classify_rust_role(
    name: &str,
    in_use: bool,
    prev: Option<&str>,
    next: Option<&FlatRustTok>,
    next2: Option<&FlatRustTok>,
) -> RefRole {
    if in_use {
        return RefRole::Import;
    }
    if next.is_some_and(|n| n.is_parens_group) {
        return RefRole::Call;
    }
    if next.is_some_and(|n| n.text == "!") && next2.is_some_and(|n2| n2.is_parens_group) {
        return RefRole::Call;
    }
    let starts_upper = name.chars().next().is_some_and(char::is_uppercase);
    if matches!(prev, Some(":" | ">" | "impl" | "dyn")) || starts_upper {
        return RefRole::Type;
    }
    RefRole::Ident
}
