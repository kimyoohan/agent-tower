#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LexStyle {
    CStyle {
        single_quote_strings: bool,
        backtick_strings: bool,
    },
    Python,
    Plain,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RawTokenKind {
    Ident,
    Punct,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RawToken {
    pub text: String,
    pub kind: RawTokenKind,
    pub line: usize,
    pub col: usize,
}

struct Cursor<'a> {
    chars: Vec<char>,
    pos: usize,
    line: usize,
    col: usize,
    _phantom: &'a (),
}

impl<'a> Cursor<'a> {
    fn new(text: &'a str) -> Self {
        Self {
            chars: text.chars().collect(),
            pos: 0,
            line: 1,
            col: 1,
            _phantom: &(),
        }
    }

    fn peek(&self, offset: usize) -> Option<char> {
        self.chars.get(self.pos + offset).copied()
    }

    fn bump(&mut self) -> Option<char> {
        let ch = self.chars.get(self.pos).copied()?;
        self.pos += 1;
        if ch == '\n' {
            self.line += 1;
            self.col = 1;
        } else if ch != '\r' {
            self.col += 1;
        }
        Some(ch)
    }

    fn starts_with(&self, pat: &[char]) -> bool {
        for (idx, expected) in pat.iter().enumerate() {
            if self.peek(idx) != Some(*expected) {
                return false;
            }
        }
        true
    }
}

pub fn lex_source(text: &str, style: LexStyle) -> Vec<RawToken> {
    let mut cur = Cursor::new(text);
    let mut out = Vec::new();

    while let Some(ch) = cur.peek(0) {
        if ch.is_whitespace() {
            cur.bump();
            continue;
        }
        if skip_comment_or_string(&mut cur, style) {
            continue;
        }
        if is_ident_start(ch) {
            if is_python_prefixed_quote(&cur, style) {
                cur.bump();
                if matches!(cur.peek(0), Some('"' | '\'')) {
                    continue;
                }
            }
            let start_line = cur.line;
            let start_col = cur.col;
            let mut ident = String::new();
            while let Some(c) = cur.peek(0) {
                if is_ident_continue(c) {
                    ident.push(c);
                    cur.bump();
                } else {
                    break;
                }
            }
            out.push(RawToken {
                text: ident,
                kind: RawTokenKind::Ident,
                line: start_line,
                col: start_col,
            });
            continue;
        }
        if ch.is_ascii_digit() {
            while let Some(c) = cur.peek(0) {
                if c.is_ascii_alphanumeric() || c == '_' || c == '.' {
                    cur.bump();
                } else {
                    break;
                }
            }
            continue;
        }
        let start_line = cur.line;
        let start_col = cur.col;
        let punct = read_punct(&mut cur);
        out.push(RawToken {
            text: punct,
            kind: RawTokenKind::Punct,
            line: start_line,
            col: start_col,
        });
    }
    out
}

fn is_python_prefixed_quote(cur: &Cursor<'_>, style: LexStyle) -> bool {
    if style != LexStyle::Python {
        return false;
    }
    let Some(c0) = cur.peek(0) else {
        return false;
    };
    let is_prefix = matches!(c0, 'r' | 'R' | 'f' | 'F' | 'b' | 'B' | 'u' | 'U');
    is_prefix && matches!(cur.peek(1), Some('"' | '\''))
}

fn skip_comment_or_string(cur: &mut Cursor<'_>, style: LexStyle) -> bool {
    match style {
        LexStyle::Python => skip_python_special(cur),
        LexStyle::CStyle {
            single_quote_strings,
            backtick_strings,
        } => skip_cstyle_special(cur, single_quote_strings, backtick_strings),
        LexStyle::Plain => skip_cstyle_special(cur, false, false),
    }
}

fn skip_python_special(cur: &mut Cursor<'_>) -> bool {
    if cur.peek(0) == Some('#') {
        skip_to_eol(cur);
        return true;
    }
    if cur.starts_with(&['"', '"', '"']) {
        skip_triple_quote(cur, '"');
        return true;
    }
    if cur.starts_with(&['\'', '\'', '\'']) {
        skip_triple_quote(cur, '\'');
        return true;
    }
    if let Some(q @ ('"' | '\'')) = cur.peek(0) {
        skip_quoted(cur, q, false);
        return true;
    }
    false
}

fn skip_cstyle_special(cur: &mut Cursor<'_>, single_quotes: bool, backticks: bool) -> bool {
    if cur.starts_with(&['/', '/']) {
        skip_to_eol(cur);
        return true;
    }
    if cur.starts_with(&['/', '*']) {
        cur.bump();
        cur.bump();
        while cur.peek(0).is_some() {
            if cur.starts_with(&['*', '/']) {
                cur.bump();
                cur.bump();
                break;
            }
            cur.bump();
        }
        return true;
    }
    if cur.peek(0) == Some('"') {
        skip_quoted(cur, '"', false);
        return true;
    }
    if single_quotes && cur.peek(0) == Some('\'') {
        skip_quoted(cur, '\'', false);
        return true;
    }
    if backticks && cur.peek(0) == Some('`') {
        skip_quoted(cur, '`', true);
        return true;
    }
    false
}

fn skip_to_eol(cur: &mut Cursor<'_>) {
    while let Some(c) = cur.bump() {
        if c == '\n' {
            break;
        }
    }
}

fn skip_triple_quote(cur: &mut Cursor<'_>, quote: char) {
    cur.bump();
    cur.bump();
    cur.bump();
    let end_pat = [quote, quote, quote];
    while let Some(c) = cur.peek(0) {
        if c == '\\' {
            cur.bump();
            cur.bump();
            continue;
        }
        if cur.starts_with(&end_pat) {
            cur.bump();
            cur.bump();
            cur.bump();
            break;
        }
        cur.bump();
    }
}

fn skip_quoted(cur: &mut Cursor<'_>, quote: char, multiline: bool) {
    cur.bump();
    while let Some(c) = cur.bump() {
        if c == '\\' {
            cur.bump();
            continue;
        }
        if c == quote || (!multiline && c == '\n') {
            break;
        }
    }
}

fn read_punct(cur: &mut Cursor<'_>) -> String {
    if cur.starts_with(&[':', ':']) || cur.starts_with(&['-', '>']) || cur.starts_with(&['=', '>'])
    {
        let a = cur.bump().unwrap_or(' ');
        let b = cur.bump().unwrap_or(' ');
        return format!("{a}{b}");
    }
    cur.bump().map(|c| c.to_string()).unwrap_or_default()
}

pub fn is_ident_start(c: char) -> bool {
    c == '_' || c == '$' || c.is_alphabetic()
}

pub fn is_ident_continue(c: char) -> bool {
    c == '_' || c == '$' || c.is_alphanumeric()
}
