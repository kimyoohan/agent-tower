mod args;

use crate::args::{CommandKind, ParsedCli, parse_cli_args};
use anyhow::{Context, Result};
use codesym_app::WorkspaceEngine;
use codesym_core::{FindOptions, OutlineSymbol, RefOptions};
use codesym_mcp::{ExecuteInput, execute_js, generate_dts, serve_stdio};
use serde::Serialize;
use std::env;
use std::fs;
use std::io::{self, Read};
use std::path::Path;
use std::process::ExitCode;

const EXIT_OK: u8 = 0;
const EXIT_EMPTY: u8 = 1;
const EXIT_INPUT_ERR: u8 = 2;
const EXIT_INTERNAL_ERR: u8 = 3;

fn main() -> ExitCode {
    let raw_args: Vec<String> = env::args().skip(1).collect();
    let cli = match parse_cli_args(&raw_args) {
        Ok(parsed) => parsed,
        Err(msg) => {
            eprintln!("입력 오류: {msg}");
            return ExitCode::from(EXIT_INPUT_ERR);
        }
    };

    match run_cli(cli) {
        Ok(code) => ExitCode::from(code),
        Err(err) => {
            eprintln!("오류: {err:#}");
            ExitCode::from(EXIT_INTERNAL_ERR)
        }
    }
}

fn run_cli(cli: ParsedCli) -> Result<u8> {
    match cli.cmd {
        CommandKind::Help => {
            print_help();
            Ok(EXIT_OK)
        }
        CommandKind::Version => {
            println!("codesym {}", env!("CARGO_PKG_VERSION"));
            Ok(EXIT_OK)
        }
        CommandKind::Api => {
            print!("{}", generate_dts());
            Ok(EXIT_OK)
        }
        CommandKind::Mcp => {
            let engine = WorkspaceEngine::start_background(&cli.roots)
                .context("MCP 백그라운드 인덱서 시작 실패")?;
            serve_stdio(engine).context("MCP stdio 서버 실행 오류")?;
            Ok(EXIT_OK)
        }
        CommandKind::Index { rebuild } => {
            let engine =
                WorkspaceEngine::build_sync(&cli.roots, rebuild).context("인덱스 빌드 실패")?;
            let status = engine.status().context("인덱스 상태 조회 실패")?;
            if cli.json_output {
                print_json(&status)?;
            } else {
                println!(
                    "files={} symbols={} cache_reused={} parse_errors={} built_at={} version={}",
                    status.files,
                    status.symbols,
                    status.cache_reused_files,
                    status.parse_errors,
                    status.built_at,
                    status.version
                );
            }
            Ok(EXIT_OK)
        }
        CommandKind::Find {
            query,
            kind,
            lang,
            path,
            exact,
            limit,
        } => {
            let engine = WorkspaceEngine::build_sync(&cli.roots, false)?;
            let opts = FindOptions {
                kind,
                lang,
                path,
                exact,
                limit,
            };
            let list = engine.find(&query, &opts)?;
            if cli.json_output {
                print_json(&list)?;
            } else {
                for s in &list {
                    println!(
                        "{}:{}:{} [{}] {} ({})",
                        s.path,
                        s.line,
                        s.col,
                        s.kind.as_str(),
                        s.name,
                        s.signature
                    );
                }
            }
            Ok(if list.is_empty() { EXIT_EMPTY } else { EXIT_OK })
        }
        CommandKind::Defs { name, lang } => {
            let engine = WorkspaceEngine::build_sync(&cli.roots, false)?;
            let list = engine.defs(&name, lang)?;
            if cli.json_output {
                print_json(&list)?;
            } else {
                for s in &list {
                    println!(
                        "{}:{}:{} [{}] {}",
                        s.path,
                        s.line,
                        s.col,
                        s.kind.as_str(),
                        s.id
                    );
                }
            }
            Ok(if list.is_empty() { EXIT_EMPTY } else { EXIT_OK })
        }
        CommandKind::Refs { name, path, limit } => {
            let engine = WorkspaceEngine::build_sync(&cli.roots, false)?;
            let list = engine.refs(&name, &RefOptions { path, limit })?;
            if cli.json_output {
                print_json(&list)?;
            } else {
                for r in &list {
                    println!(
                        "{}:{}:{} [{:?}/{:?}] {}",
                        r.path, r.line, r.col, r.role, r.confidence, r.line_text
                    );
                }
            }
            Ok(if list.is_empty() { EXIT_EMPTY } else { EXIT_OK })
        }
        CommandKind::Outline { file } => run_outline(&cli.roots, &file, cli.json_output),
        CommandKind::Exec { target, timeout_ms } => run_exec(&cli.roots, &target, timeout_ms),
    }
}

fn run_outline(roots: &[std::path::PathBuf], file: &str, json_out: bool) -> Result<u8> {
    let engine = match WorkspaceEngine::build_sync(roots, false) {
        Ok(e) => e,
        Err(e) => {
            eprintln!("입력 오류: {e}");
            return Ok(EXIT_INPUT_ERR);
        }
    };
    let tree = match engine.outline(file) {
        Ok(t) => t,
        Err(e) => {
            eprintln!("입력 오류: {e}");
            return Ok(EXIT_INPUT_ERR);
        }
    };
    if json_out {
        print_json(&tree)?;
    } else {
        print_outline_nodes(&tree, 0);
    }
    Ok(if tree.is_empty() { EXIT_EMPTY } else { EXIT_OK })
}

fn print_outline_nodes(nodes: &[OutlineSymbol], depth: usize) {
    let indent = "  ".repeat(depth);
    for node in nodes {
        println!(
            "{indent}{} [{}] (L{}..L{})",
            node.symbol.name,
            node.symbol.kind.as_str(),
            node.symbol.line,
            node.symbol.end_line
        );
        print_outline_nodes(&node.children, depth + 1);
    }
}

fn run_exec(roots: &[std::path::PathBuf], target: &str, timeout_ms: u64) -> Result<u8> {
    let code = load_exec_source(target)?;
    let engine = WorkspaceEngine::build_sync(roots, false)?;
    let out = execute_js(&engine, ExecuteInput { code, timeout_ms });
    print_json(&out)?;
    Ok(if out.ok { EXIT_OK } else { EXIT_INPUT_ERR })
}

fn load_exec_source(target: &str) -> Result<String> {
    if target == "-" {
        let mut buf = String::new();
        io::stdin()
            .read_to_string(&mut buf)
            .context("표준 입력에서 스크립트를 읽지 못했습니다.")?;
        return Ok(buf);
    }
    let path = Path::new(target);
    if path.is_file() {
        return fs::read_to_string(path)
            .with_context(|| format!("스크립트 파일 읽기 실패: '{}'", path.display()));
    }
    Ok(target.to_string())
}

fn print_json<T: Serialize>(value: &T) -> Result<()> {
    let text = serde_json::to_string_pretty(value).context("JSON 직렬화 실패")?;
    println!("{text}");
    Ok(())
}

fn print_help() {
    println!(
        "codesym {} — 경량 다국어·Rust 코드 심볼 탐색기 (Boa JS 2-Tool Code Mode MCP)\n\n\
사용법:\n  \
  codesym find <query> [--kind <k>] [--lang <l>] [--path <p>] [--exact] [--limit <n>] [--root <dir>...] [--json]\n  \
  codesym defs <name> [--lang <l>] [--root <dir>...] [--json]\n  \
  codesym refs <name> [--path <p>] [--limit <n>] [--root <dir>...] [--json]\n  \
  codesym outline <file> [--root <dir>...] [--json]\n  \
  codesym index [--rebuild] [--root <dir>...] [--json]\n  \
  codesym api\n  \
  codesym exec <script.js | - | js_code> [--timeout-ms <ms>] [--root <dir>...]\n  \
  codesym mcp [--root <dir>...]\n\n\
종료 코드: 0 성공 | 1 결과 없음 | 2 입력 오류 | 3 내부 오류",
        env!("CARGO_PKG_VERSION")
    );
}
