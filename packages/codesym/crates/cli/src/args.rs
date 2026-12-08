use codesym_core::{Language, SymbolKind};
use std::path::PathBuf;
use std::str::FromStr;

#[derive(Debug, Clone)]
pub enum CommandKind {
    Help,
    Version,
    Api,
    Mcp,
    Index {
        rebuild: bool,
    },
    Find {
        query: String,
        kind: Option<SymbolKind>,
        lang: Option<Language>,
        path: Option<String>,
        exact: bool,
        limit: usize,
    },
    Defs {
        name: String,
        lang: Option<Language>,
    },
    Refs {
        name: String,
        path: Option<String>,
        limit: usize,
    },
    Outline {
        file: String,
    },
    Exec {
        target: String,
        timeout_ms: u64,
    },
}

#[derive(Debug, Clone)]
pub struct ParsedCli {
    pub cmd: CommandKind,
    pub roots: Vec<PathBuf>,
    pub json_output: bool,
}

pub fn parse_cli_args(raw: &[String]) -> Result<ParsedCli, String> {
    if raw.is_empty() {
        return Ok(ParsedCli {
            cmd: CommandKind::Help,
            roots: Vec::new(),
            json_output: false,
        });
    }

    let mut roots = Vec::new();
    let mut json_output = false;
    let mut rest = Vec::new();

    let mut i = 0;
    while i < raw.len() {
        match raw[i].as_str() {
            "--json" => json_output = true,
            "--root" => {
                let val = raw.get(i + 1).ok_or("--root 뒤에 경로가 필요합니다.")?;
                roots.push(PathBuf::from(val));
                i += 1;
            }
            other => rest.push(other.to_string()),
        }
        i += 1;
    }

    let Some(sub) = rest.first().map(String::as_str) else {
        return Ok(ParsedCli {
            cmd: CommandKind::Help,
            roots,
            json_output,
        });
    };

    let cmd = match sub {
        "-h" | "--help" | "help" => CommandKind::Help,
        "-V" | "--version" | "version" => CommandKind::Version,
        "api" => CommandKind::Api,
        "mcp" | "serve" => CommandKind::Mcp,
        "index" | "status" => {
            let rebuild = rest.iter().skip(1).any(|a| a == "--rebuild");
            CommandKind::Index { rebuild }
        }
        "find" => parse_find_sub(&rest[1..])?,
        "defs" => parse_defs_sub(&rest[1..])?,
        "refs" => parse_refs_sub(&rest[1..])?,
        "outline" => {
            let file = rest
                .get(1)
                .cloned()
                .ok_or("사용법: codesym outline <file> [--json]")?;
            CommandKind::Outline { file }
        }
        "exec" => parse_exec_sub(&rest[1..])?,
        unknown => {
            return Err(format!(
                "알 수 없는 명령입니다: '{unknown}'. --help로 사용법을 확인하세요."
            ));
        }
    };

    Ok(ParsedCli {
        cmd,
        roots,
        json_output,
    })
}

fn parse_find_sub(args: &[String]) -> Result<CommandKind, String> {
    let mut query: Option<String> = None;
    let mut kind = None;
    let mut lang = None;
    let mut path = None;
    let mut exact = false;
    let mut limit = 50usize;

    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--kind" => {
                let v = args.get(i + 1).ok_or("--kind 값이 필요합니다.")?;
                kind = Some(SymbolKind::from_str(v).map_err(|e| e.to_string())?);
                i += 1;
            }
            "--lang" => {
                let v = args.get(i + 1).ok_or("--lang 값이 필요합니다.")?;
                lang = Some(Language::from_str(v).map_err(|e| e.to_string())?);
                i += 1;
            }
            "--path" => {
                let v = args.get(i + 1).ok_or("--path 값이 필요합니다.")?;
                path = Some(v.clone());
                i += 1;
            }
            "--limit" => {
                let v = args.get(i + 1).ok_or("--limit 값이 필요합니다.")?;
                limit = v
                    .parse::<usize>()
                    .map_err(|_| "--limit은 양의 정수여야 합니다.")?;
                i += 1;
            }
            "--exact" => exact = true,
            flag if flag.starts_with('-') => {
                return Err(format!("find에서 지원하지 않는 옵션입니다: '{flag}'"));
            }
            positional if query.is_none() => query = Some(positional.to_string()),
            extra => return Err(format!("예상치 못한 인자입니다: '{extra}'")),
        }
        i += 1;
    }

    let query = query.ok_or("사용법: codesym find <query> [--kind <k>] [--lang <l>] [--json]")?;
    Ok(CommandKind::Find {
        query,
        kind,
        lang,
        path,
        exact,
        limit,
    })
}

fn parse_defs_sub(args: &[String]) -> Result<CommandKind, String> {
    let mut name: Option<String> = None;
    let mut lang = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--lang" => {
                let v = args.get(i + 1).ok_or("--lang 값이 필요합니다.")?;
                lang = Some(Language::from_str(v).map_err(|e| e.to_string())?);
                i += 1;
            }
            flag if flag.starts_with('-') => {
                return Err(format!("defs에서 지원하지 않는 옵션입니다: '{flag}'"));
            }
            positional if name.is_none() => name = Some(positional.to_string()),
            extra => return Err(format!("예상치 못한 인자입니다: '{extra}'")),
        }
        i += 1;
    }
    let name = name.ok_or("사용법: codesym defs <name> [--lang <l>] [--json]")?;
    Ok(CommandKind::Defs { name, lang })
}

fn parse_refs_sub(args: &[String]) -> Result<CommandKind, String> {
    let mut name: Option<String> = None;
    let mut path = None;
    let mut limit = 200usize;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--path" => {
                let v = args.get(i + 1).ok_or("--path 값이 필요합니다.")?;
                path = Some(v.clone());
                i += 1;
            }
            "--limit" => {
                let v = args.get(i + 1).ok_or("--limit 값이 필요합니다.")?;
                limit = v
                    .parse::<usize>()
                    .map_err(|_| "--limit은 양의 정수여야 합니다.")?;
                i += 1;
            }
            flag if flag.starts_with('-') => {
                return Err(format!("refs에서 지원하지 않는 옵션입니다: '{flag}'"));
            }
            positional if name.is_none() => name = Some(positional.to_string()),
            extra => return Err(format!("예상치 못한 인자입니다: '{extra}'")),
        }
        i += 1;
    }
    let name = name.ok_or("사용법: codesym refs <name> [--path <p>] [--limit <n>] [--json]")?;
    Ok(CommandKind::Refs { name, path, limit })
}

fn parse_exec_sub(args: &[String]) -> Result<CommandKind, String> {
    let mut target: Option<String> = None;
    let mut timeout_ms = 5_000u64;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--timeout-ms" => {
                let v = args.get(i + 1).ok_or("--timeout-ms 값이 필요합니다.")?;
                timeout_ms = v
                    .parse::<u64>()
                    .map_err(|_| "--timeout-ms는 숫자여야 합니다.")?;
                i += 1;
            }
            flag if flag.starts_with('-') && flag != "-" => {
                return Err(format!("exec에서 지원하지 않는 옵션입니다: '{flag}'"));
            }
            positional if target.is_none() => target = Some(positional.to_string()),
            extra => return Err(format!("예상치 못한 인자입니다: '{extra}'")),
        }
        i += 1;
    }
    let target = target.ok_or("사용법: codesym exec <script.js | - | js_code>")?;
    Ok(CommandKind::Exec { target, timeout_ms })
}
