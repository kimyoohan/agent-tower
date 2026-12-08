use crate::error::CoreError;
use regex::Regex;

/// Compiles a gitignore/glob-like pattern (`*`, `**`, `?`) into an anchored Regex.
/// Path separators are normalized to `/` before matching.
pub fn compile_glob(pattern: &str) -> Result<Regex, CoreError> {
    let norm = pattern.trim().replace('\\', "/");
    if norm.is_empty() {
        return Regex::new("^$").map_err(|e| CoreError::InvalidGlob {
            pattern: pattern.to_string(),
            reason: e.to_string(),
        });
    }

    let has_slash = norm.contains('/');
    let chars: Vec<char> = norm.chars().collect();
    let mut rx = String::with_capacity(chars.len() * 2 + 12);
    if has_slash {
        rx.push('^');
    } else {
        rx.push_str("(?:^|/)");
    }

    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if c == '*' {
            if i + 1 < chars.len() && chars[i + 1] == '*' {
                if i + 2 < chars.len() && chars[i + 2] == '/' {
                    rx.push_str("(?:.*/)?");
                    i += 3;
                    continue;
                }
                rx.push_str(".*");
                i += 2;
                continue;
            }
            rx.push_str("[^/]*");
        } else if c == '?' {
            rx.push_str("[^/]");
        } else {
            push_escaped(&mut rx, c);
        }
        i += 1;
    }

    rx.push('$');
    Regex::new(&rx).map_err(|e| CoreError::InvalidGlob {
        pattern: pattern.to_string(),
        reason: e.to_string(),
    })
}

fn push_escaped(out: &mut String, c: char) {
    match c {
        '.' | '+' | '(' | ')' | '|' | '^' | '$' | '{' | '}' | '[' | ']' | '\\' => {
            out.push('\\');
            out.push(c);
        }
        _ => out.push(c),
    }
}
