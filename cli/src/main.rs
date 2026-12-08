//! `agent-tower` CLI entrypoint (`init`, `register`, `doctor`, `lint`).
//! Exit codes: `0` success | `1` check/lint failed or target exists | `2` invalid input or malformed config | `3` I/O failure.

mod core;
mod io;
mod lint;

use crate::core::{
    ClientKind, ConfigScope, format_doctor_table, merge_json_mcp_config, merge_toml_mcp_config,
    render_line_diff,
};
use crate::io::{
    atomic_apply_client_config, entries_from_suite, resolve_client_config_path,
    resolve_suite_paths, run_doctor, strip_verbatim_prefix, write_init_config,
};
use crate::lint::lint_prompt_text;
use serde_json::json;
use std::env;
use std::fs;
use std::io::Read;
use std::path::PathBuf;
use std::process::ExitCode;

#[derive(Debug)]
enum CommandSpec {
    Help,
    Version,
    Init {
        dir: PathBuf,
        suite_root: Option<PathBuf>,
        as_json: bool,
    },
    Register {
        client: ClientKind,
        scope: ConfigScope,
        workspace: PathBuf,
        suite_root: Option<PathBuf>,
        config_override: Option<PathBuf>,
        apply: bool,
        as_json: bool,
    },
    Doctor {
        workspace: PathBuf,
        suite_root: Option<PathBuf>,
        as_json: bool,
    },
    Lint {
        target: String,
        strict: bool,
        as_json: bool,
    },
}

fn usage_text() -> &'static str {
    r#"agent-tower 0.2.0 — Onboarding, MCP registration, prompt-lint, and health checker

USAGE:
  agent-tower init [DIR] [--suite-root <DIR>] [--json]
  agent-tower register --client <claude-code|codex|antigravity> [--scope <user|project>] [--workspace <DIR>] [--config <FILE>] [--apply] [--json]
  agent-tower doctor [--workspace <DIR>] [--suite-root <DIR>] [--json]
  agent-tower lint <FILE|-> [--strict] [--json]

OPTIONS:
  --apply                 Backup + atomic config update (default: dry-run diff preview)
  --client <NAME>         claude-code | codex | antigravity
  --scope <SCOPE>         user (default) | project
  --config <FILE>         Explicit client config file override
  --workspace <DIR>       Target workspace root (defaults to current directory)
  --suite-root <DIR>      Path to agent-tower repository root (or AGENT_TOWER_HOME)
  --strict                Treat prompt-lint warnings as errors
  --json                  Emit machine-readable JSON output
  -h, --help / -V         Show help or version
"#
}

fn next_arg<'a>(rest: &'a [String], i: &mut usize, flag: &str) -> Result<&'a str, String> {
    *i += 1;
    rest.get(*i)
        .map(String::as_str)
        .ok_or_else(|| format!("{flag} requires a value"))
}

fn parse_cli(args: &[String]) -> Result<CommandSpec, String> {
    if args.is_empty() || matches!(args[0].as_str(), "-h" | "--help" | "help") {
        return Ok(CommandSpec::Help);
    }
    if matches!(args[0].as_str(), "-V" | "--version" | "version") {
        return Ok(CommandSpec::Version);
    }
    match args[0].as_str() {
        "init" => parse_init(&args[1..]),
        "register" => parse_register(&args[1..]),
        "doctor" => parse_doctor(&args[1..]),
        "lint" => parse_lint(&args[1..]),
        other => Err(format!(
            "unknown subcommand '{other}' (run `agent-tower --help`)"
        )),
    }
}

fn parse_init(rest: &[String]) -> Result<CommandSpec, String> {
    let (mut dir, mut suite_root, mut as_json, mut i) = (None, None, false, 0);
    while i < rest.len() {
        match rest[i].as_str() {
            "--json" => as_json = true,
            "--suite-root" => {
                suite_root = Some(PathBuf::from(next_arg(rest, &mut i, "--suite-root")?))
            }
            "-h" | "--help" => return Ok(CommandSpec::Help),
            f if f.starts_with('-') => return Err(format!("unknown flag '{f}'")),
            pos if dir.is_none() => dir = Some(PathBuf::from(pos)),
            pos => return Err(format!("unexpected positional argument '{pos}'")),
        }
        i += 1;
    }
    Ok(CommandSpec::Init {
        dir: dir.unwrap_or_else(|| PathBuf::from(".")),
        suite_root,
        as_json,
    })
}

fn parse_register(rest: &[String]) -> Result<CommandSpec, String> {
    let (mut client, mut scope, mut workspace) = (None, ConfigScope::User, PathBuf::from("."));
    let (mut suite_root, mut config_override, mut apply, mut as_json, mut i) =
        (None, None, false, false, 0);
    while i < rest.len() {
        match rest[i].as_str() {
            "--apply" => apply = true,
            "--json" => as_json = true,
            "-h" | "--help" => return Ok(CommandSpec::Help),
            "--client" => client = Some(ClientKind::parse(next_arg(rest, &mut i, "--client")?)?),
            "--scope" => scope = ConfigScope::parse(next_arg(rest, &mut i, "--scope")?)?,
            "--workspace" => workspace = PathBuf::from(next_arg(rest, &mut i, "--workspace")?),
            "--suite-root" => {
                suite_root = Some(PathBuf::from(next_arg(rest, &mut i, "--suite-root")?))
            }
            "--config" => {
                config_override = Some(PathBuf::from(next_arg(rest, &mut i, "--config")?))
            }
            other => return Err(format!("unknown option '{other}'")),
        }
        i += 1;
    }
    let Some(client) = client else {
        return Err("--client <claude-code|codex|antigravity> is required".to_string());
    };
    Ok(CommandSpec::Register {
        client,
        scope,
        workspace,
        suite_root,
        config_override,
        apply,
        as_json,
    })
}

fn parse_doctor(rest: &[String]) -> Result<CommandSpec, String> {
    let (mut workspace, mut suite_root, mut as_json, mut i) = (PathBuf::from("."), None, false, 0);
    while i < rest.len() {
        match rest[i].as_str() {
            "--json" => as_json = true,
            "-h" | "--help" => return Ok(CommandSpec::Help),
            "--workspace" => workspace = PathBuf::from(next_arg(rest, &mut i, "--workspace")?),
            "--suite-root" => {
                suite_root = Some(PathBuf::from(next_arg(rest, &mut i, "--suite-root")?))
            }
            other => return Err(format!("unknown option '{other}'")),
        }
        i += 1;
    }
    Ok(CommandSpec::Doctor {
        workspace,
        suite_root,
        as_json,
    })
}

fn parse_lint(rest: &[String]) -> Result<CommandSpec, String> {
    let (mut target, mut strict, mut as_json) = (None, false, false);
    for arg in rest {
        match arg.as_str() {
            "--strict" => strict = true,
            "--json" => as_json = true,
            "-h" | "--help" => return Ok(CommandSpec::Help),
            f if f.starts_with('-') && f != "-" => return Err(format!("unknown flag '{f}'")),
            pos => target = Some(pos.to_string()),
        }
    }
    let Some(target) = target else {
        return Err("lint requires a file path or '-' for stdin".to_string());
    };
    Ok(CommandSpec::Lint {
        target,
        strict,
        as_json,
    })
}

fn emit_error(as_json: bool, code: u8, msg: &str) -> ExitCode {
    if as_json {
        println!(
            "{}",
            json!({ "ok": false, "exit_code": code, "error": msg })
        );
    } else {
        eprintln!("error: {msg}");
    }
    ExitCode::from(code)
}

fn handle_init(dir: PathBuf, suite_root: Option<PathBuf>, as_json: bool) -> ExitCode {
    match write_init_config(&dir, suite_root.as_deref()) {
        Ok(cfg_path) => {
            let disp = strip_verbatim_prefix(&cfg_path);
            if as_json {
                println!(
                    "{}",
                    json!({ "ok": true, "config_path": disp, "version": core::CONFIG_VERSION })
                );
            } else {
                println!("Created {disp} (version {})", core::CONFIG_VERSION);
            }
            ExitCode::from(0)
        }
        Err(e) => emit_error(as_json, 1, &e.to_string()),
    }
}

fn handle_register(
    client: ClientKind,
    scope: ConfigScope,
    workspace: PathBuf,
    suite_root: Option<PathBuf>,
    config_override: Option<PathBuf>,
    apply: bool,
    as_json: bool,
) -> ExitCode {
    let cfg_path =
        match resolve_client_config_path(client, scope, &workspace, config_override.as_deref()) {
            Ok(p) => p,
            Err(e) => return emit_error(as_json, 3, &e.to_string()),
        };
    let existing = if cfg_path.exists() {
        match fs::read_to_string(&cfg_path) {
            Ok(s) => Some(s),
            Err(e) => return emit_error(as_json, 3, &format!("read {}: {e}", cfg_path.display())),
        }
    } else {
        None
    };
    let servers = entries_from_suite(&resolve_suite_paths(&workspace, suite_root.as_deref()));
    let merged = if client.is_toml() {
        merge_toml_mcp_config(existing.as_deref(), &servers)
    } else {
        merge_json_mcp_config(existing.as_deref(), &servers)
    };
    let merged_text = match merged {
        Ok(t) => t,
        Err(e) => return emit_error(as_json, 2, &e),
    };
    let target_disp = strip_verbatim_prefix(&cfg_path);
    let diff = render_line_diff(&target_disp, existing.as_deref(), &merged_text);

    if !apply {
        if as_json {
            println!(
                "{}",
                json!({"ok":true,"client":client.as_str(),"target_path":target_disp,"dry_run":true,"applied":false,"diff":diff})
            );
        } else {
            print!("{diff}");
            println!("Dry-run only. Re-run with `--apply` to back up and write {target_disp}.");
        }
        return ExitCode::from(0);
    }

    match atomic_apply_client_config(client, &cfg_path, &merged_text) {
        Ok(backup) => {
            let bak = backup.as_ref().map(|p| strip_verbatim_prefix(p));
            if as_json {
                println!(
                    "{}",
                    json!({"ok":true,"client":client.as_str(),"target_path":target_disp,"dry_run":false,"applied":true,"backup_path":bak,"diff":diff})
                );
            } else {
                print!("{diff}");
                if let Some(b) = bak {
                    println!("Backed up previous config to {b}");
                }
                println!("Applied and re-verified {target_disp}");
            }
            ExitCode::from(0)
        }
        Err(e) => emit_error(as_json, 3, &e.to_string()),
    }
}

fn handle_doctor(workspace: PathBuf, suite_root: Option<PathBuf>, as_json: bool) -> ExitCode {
    let report = run_doctor(&resolve_suite_paths(&workspace, suite_root.as_deref()));
    if as_json {
        match serde_json::to_string_pretty(&report) {
            Ok(s) => println!("{s}"),
            Err(e) => return emit_error(true, 3, &e.to_string()),
        }
    } else {
        println!("{}", format_doctor_table(&report));
    }
    ExitCode::from(if report.ok { 0 } else { 1 })
}

fn handle_lint(target: String, strict: bool, as_json: bool) -> ExitCode {
    let content = if target == "-" {
        let mut buf = String::new();
        if let Err(e) = std::io::stdin().read_to_string(&mut buf) {
            return emit_error(as_json, 3, &format!("stdin read failed: {e}"));
        }
        buf
    } else {
        match fs::read_to_string(&target) {
            Ok(s) => s,
            Err(e) => return emit_error(as_json, 2, &format!("cannot read {target}: {e}")),
        }
    };
    let rep = lint_prompt_text(&content, strict);
    if as_json {
        if let Ok(s) = serde_json::to_string_pretty(&rep) {
            println!("{s}");
        }
    } else {
        println!(
            "[prompt-lint] {} | score={}/100 ({}/{}) | errors={} warnings={}",
            if rep.ok { "PASS" } else { "FAIL" },
            rep.score,
            rep.passed_rules,
            rep.total_rules,
            rep.error_count,
            rep.warning_count
        );
        for c in rep.checks.iter().filter(|c| !c.passed) {
            println!(
                "  [{}] {}: {}",
                c.severity.to_ascii_uppercase(),
                c.id,
                c.detail
            );
        }
    }
    ExitCode::from(if rep.ok { 0 } else { 1 })
}

fn main() -> ExitCode {
    let raw_args: Vec<String> = env::args().skip(1).collect();
    let wants_json = raw_args.iter().any(|a| a == "--json");
    match parse_cli(&raw_args) {
        Ok(CommandSpec::Help) => {
            print!("{}", usage_text());
            ExitCode::from(0)
        }
        Ok(CommandSpec::Version) => {
            println!("agent-tower 0.2.0");
            ExitCode::from(0)
        }
        Ok(CommandSpec::Init {
            dir,
            suite_root,
            as_json,
        }) => handle_init(dir, suite_root, as_json),
        Ok(CommandSpec::Register {
            client,
            scope,
            workspace,
            suite_root,
            config_override,
            apply,
            as_json,
        }) => handle_register(
            client,
            scope,
            workspace,
            suite_root,
            config_override,
            apply,
            as_json,
        ),
        Ok(CommandSpec::Doctor {
            workspace,
            suite_root,
            as_json,
        }) => handle_doctor(workspace, suite_root, as_json),
        Ok(CommandSpec::Lint {
            target,
            strict,
            as_json,
        }) => handle_lint(target, strict, as_json),
        Err(msg) => emit_error(wants_json, 2, &msg),
    }
}
