//! I/O boundary for `agent-tower` CLI: atomic file writes, backups, process probing, and MCP stdio handshakes.

use crate::core::{
    CONFIG_FILENAME, ClientKind, ConfigScope, DoctorCheck, DoctorReport, McpServerEntry,
    build_three_servers, render_default_config, validate_rendered_config,
};
use anyhow::{Context, Result, bail};
use serde_json::{Value, json};
use std::env;
use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{SystemTime, UNIX_EPOCH};

/// Resolved paths to the three MCP server entrypoints and Python runtime.
#[derive(Debug, Clone)]
pub struct SuitePaths {
    pub python_cmd: String,
    pub tower_script: PathBuf,
    pub super_prompt_script: PathBuf,
    pub codesym_bin: PathBuf,
    pub workspace_root: PathBuf,
}

/// Resolves the current user's home directory across Windows and POSIX.
pub fn resolve_home_dir() -> Result<PathBuf> {
    for key in ["HOME", "USERPROFILE"] {
        if let Ok(val) = env::var(key)
            && !val.trim().is_empty()
        {
            return Ok(PathBuf::from(val));
        }
    }
    bail!("could not determine user home directory from HOME or USERPROFILE")
}

/// Resolves the official MCP configuration file path for a supported client.
pub fn resolve_client_config_path(
    client: ClientKind,
    scope: ConfigScope,
    workspace: &Path,
    override_path: Option<&Path>,
) -> Result<PathBuf> {
    if let Some(custom) = override_path {
        return Ok(custom.to_path_buf());
    }
    let home = resolve_home_dir()?;
    Ok(match (client, scope) {
        (ClientKind::ClaudeCode, ConfigScope::User) => home.join(".claude.json"),
        (ClientKind::ClaudeCode, ConfigScope::Project) => workspace.join(".mcp.json"),
        (ClientKind::Codex, ConfigScope::User) => home.join(".codex/config.toml"),
        (ClientKind::Codex, ConfigScope::Project) => workspace.join(".codex/config.toml"),
        (ClientKind::Antigravity, ConfigScope::User) => {
            home.join(".gemini/antigravity/mcp_config.json")
        }
        (ClientKind::Antigravity, ConfigScope::Project) => {
            workspace.join(".gemini/antigravity/mcp_config.json")
        }
    })
}

/// Writes `agent-tower.toml` without ever overwriting an existing file.
pub fn write_init_config(target_dir: &Path, suite_hint: Option<&Path>) -> Result<PathBuf> {
    fs::create_dir_all(target_dir).with_context(|| format!("create {}", target_dir.display()))?;
    let canonical_dir = fs::canonicalize(target_dir).unwrap_or_else(|_| target_dir.to_path_buf());
    let cfg_path = target_dir.join(CONFIG_FILENAME);
    if cfg_path.exists() {
        bail!(
            "{} already exists; refusing to overwrite",
            cfg_path.display()
        );
    }
    let mut body = render_default_config(&strip_verbatim_prefix(&canonical_dir));
    let suite_opt = suite_hint
        .map(PathBuf::from)
        .or_else(|| detect_suite_root(&canonical_dir).ok());
    if let Some(suite) = suite_opt {
        let suite_disp = strip_verbatim_prefix(&suite).replace('\\', "/");
        body.push_str(&format!("\n[suite]\nroot = \"{suite_disp}\"\n"));
    }
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&cfg_path)
        .with_context(|| format!("create {}", cfg_path.display()))?;
    file.write_all(body.as_bytes())
        .context("write config bytes")?;
    file.sync_all().context("flush config file")?;
    Ok(cfg_path)
}

/// Atomically backs up an existing client config, writes a temp file, swaps it into place, and re-validates.
pub fn atomic_apply_client_config(
    client: ClientKind,
    target_path: &Path,
    new_content: &str,
) -> Result<Option<PathBuf>> {
    validate_rendered_config(client, new_content)
        .map_err(|e| anyhow::anyhow!("pre-write check: {e}"))?;
    if let Some(parent) = target_path.parent() {
        fs::create_dir_all(parent).with_context(|| format!("create {}", parent.display()))?;
    }
    let file_name = target_path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("config");
    let backup_path = if target_path.exists() {
        let ts = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let bak = target_path.with_file_name(format!("{file_name}.bak-{ts}"));
        fs::copy(target_path, &bak).with_context(|| format!("backup {}", bak.display()))?;
        Some(bak)
    } else {
        None
    };

    let tmp_path = target_path.with_file_name(format!(".{file_name}.tmp-{}", std::process::id()));
    {
        let mut tmp_file = OpenOptions::new()
            .create(true)
            .truncate(true)
            .write(true)
            .open(&tmp_path)
            .with_context(|| format!("open temp {}", tmp_path.display()))?;
        tmp_file
            .write_all(new_content.as_bytes())
            .context("write temp config")?;
        tmp_file.sync_all().context("sync temp config")?;
    }

    if env::var("AGENT_TOWER_FAIL_BEFORE_RENAME").ok().as_deref() == Some("1") {
        bail!("simulated crash before atomic rename (AGENT_TOWER_FAIL_BEFORE_RENAME=1)");
    }

    fs::rename(&tmp_path, target_path)
        .with_context(|| format!("rename into {}", target_path.display()))?;
    let reloaded = fs::read_to_string(target_path).context("re-read written config")?;
    validate_rendered_config(client, &reloaded)
        .map_err(|e| anyhow::anyhow!("post-write check: {e}"))?;
    Ok(backup_path)
}

/// Strips Windows `\\?\` verbatim prefix for clean CLI and config output.
pub fn strip_verbatim_prefix(path: &Path) -> String {
    let raw = path.to_string_lossy();
    raw.strip_prefix(r"\\?\").unwrap_or(&raw).to_string()
}

fn has_tower_mcp(dir: &Path) -> bool {
    dir.join("packages/tower/mcp_server.py").is_file()
}

/// Locates the `agent-tower` monorepo root for MCP server scripts.
pub fn detect_suite_root(workspace: &Path) -> Result<PathBuf> {
    if let Ok(env_root) = env::var("AGENT_TOWER_HOME")
        && !env_root.trim().is_empty()
    {
        let p = PathBuf::from(env_root);
        if has_tower_mcp(&p) {
            return Ok(p);
        }
    }
    if let Ok(txt) = fs::read_to_string(workspace.join(CONFIG_FILENAME))
        && let Ok(val) = toml::from_str::<toml::Value>(&txt)
        && let Some(r) = val
            .get("suite")
            .and_then(|s| s.get("root"))
            .and_then(|v| v.as_str())
    {
        let p = PathBuf::from(r);
        if has_tower_mcp(&p) {
            return Ok(p);
        }
    }
    for start in [Some(workspace.to_path_buf()), env::current_exe().ok()]
        .into_iter()
        .flatten()
    {
        let mut cur: Option<&Path> = Some(start.as_path());
        while let Some(dir) = cur {
            if has_tower_mcp(dir) {
                return Ok(dir.to_path_buf());
            }
            cur = dir.parent();
        }
    }
    Ok(workspace.to_path_buf())
}

/// Resolves Python, `codesym`, and Python MCP scripts for `register` and `doctor`.
pub fn resolve_suite_paths(workspace: &Path, suite_override: Option<&Path>) -> SuitePaths {
    let ws = fs::canonicalize(workspace).unwrap_or_else(|_| workspace.to_path_buf());
    let suite = suite_override
        .map(PathBuf::from)
        .or_else(|| detect_suite_root(&ws).ok())
        .unwrap_or_else(|| ws.clone());
    SuitePaths {
        python_cmd: find_python_command(),
        tower_script: suite.join("packages/tower/mcp_server.py"),
        super_prompt_script: suite.join("packages/super-prompt-iso/server.py"),
        codesym_bin: find_codesym_binary(&suite),
        workspace_root: ws,
    }
}

fn find_python_command() -> String {
    if let Ok(custom) = env::var("AGENT_TOWER_PYTHON")
        && !custom.trim().is_empty()
    {
        return custom;
    }
    for cand in ["python3", "python"] {
        let ok = Command::new(cand)
            .arg("--version")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .map(|s| s.success())
            .unwrap_or(false);
        if ok {
            return cand.to_string();
        }
    }
    "python".to_string()
}

fn find_codesym_binary(suite_root: &Path) -> PathBuf {
    let bin = if cfg!(windows) {
        "codesym.exe"
    } else {
        "codesym"
    };
    if let Ok(custom) = env::var("AGENT_TOWER_CODESYM_BIN")
        && !custom.trim().is_empty()
    {
        let p = PathBuf::from(custom);
        if p.is_file() {
            return p;
        }
    }
    if let Ok(exe) = env::current_exe()
        && let Some(dir) = exe.parent()
        && dir.join(bin).is_file()
    {
        return dir.join(bin);
    }
    for rel in ["target/release", "target/debug", "packages/codesym/bin"] {
        let cand = suite_root.join(rel).join(bin);
        if cand.is_file() {
            return cand;
        }
    }
    PathBuf::from(bin)
}

/// Builds the 3 `McpServerEntry` specs from `SuitePaths`.
pub fn entries_from_suite(paths: &SuitePaths) -> Vec<McpServerEntry> {
    build_three_servers(
        &paths.python_cmd,
        &strip_verbatim_prefix(&paths.tower_script),
        &strip_verbatim_prefix(&paths.super_prompt_script),
        &strip_verbatim_prefix(&paths.codesym_bin),
        &strip_verbatim_prefix(&paths.workspace_root),
    )
}

/// Runs binary, version, and live MCP stdio handshake checks for `agent-tower doctor`.
pub fn run_doctor(paths: &SuitePaths) -> DoctorReport {
    let codesym_str = strip_verbatim_prefix(&paths.codesym_bin);
    let mut checks = vec![
        probe_binary_version("runtime:python", &paths.python_cmd, &["--version"]),
        probe_binary_version("binary:codesym", &codesym_str, &["--version"]),
    ];
    for srv in entries_from_suite(paths) {
        checks.push(probe_mcp_handshake(&srv));
    }
    let ok = checks.iter().all(|c| c.passed);
    DoctorReport { ok, checks }
}

fn probe_binary_version(id: &str, cmd: &str, args: &[&str]) -> DoctorCheck {
    match Command::new(cmd).args(args).output() {
        Ok(out) if out.status.success() => {
            let s_out = String::from_utf8_lossy(&out.stdout);
            let s_err = String::from_utf8_lossy(&out.stderr);
            let ver = s_out
                .lines()
                .chain(s_err.lines())
                .find(|l| !l.trim().is_empty())
                .unwrap_or("ok");
            DoctorCheck {
                id: id.to_string(),
                passed: true,
                version_or_tools: ver.trim().to_string(),
                detail: cmd.to_string(),
            }
        }
        Ok(out) => DoctorCheck {
            id: id.to_string(),
            passed: false,
            version_or_tools: format!("exit {:?}", out.status.code()),
            detail: format!("command failed: {cmd}"),
        },
        Err(e) => DoctorCheck {
            id: id.to_string(),
            passed: false,
            version_or_tools: "not found".to_string(),
            detail: format!("{cmd}: {e}"),
        },
    }
}

fn probe_mcp_handshake(srv: &McpServerEntry) -> DoctorCheck {
    let id = format!("mcp:{}", srv.name);
    let Ok(mut child) = Command::new(&srv.command)
        .args(&srv.args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
    else {
        return DoctorCheck {
            id,
            passed: false,
            version_or_tools: "spawn failed".to_string(),
            detail: srv.command.clone(),
        };
    };

    let reqs = format!(
        "{}\n{}\n{}\n",
        json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"agent-tower-doctor","version":"0.1.0"}}}),
        json!({"jsonrpc":"2.0","method":"notifications/initialized","params":{}}),
        json!({"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}),
    );
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(reqs.as_bytes());
        let _ = stdin.flush();
    }

    let mut ver = String::new();
    let mut tools_n: Option<usize> = None;
    if let Some(stdout) = child.stdout.take() {
        for line in BufReader::new(stdout).lines().take(6).flatten() {
            if let Ok(v) = serde_json::from_str::<Value>(&line) {
                if v.get("id") == Some(&json!(1)) {
                    ver = v["result"]["serverInfo"]["version"]
                        .as_str()
                        .unwrap_or("ok")
                        .to_string();
                } else if v.get("id") == Some(&json!(2)) {
                    tools_n = v["result"]["tools"].as_array().map(|a| a.len());
                    break;
                }
            }
        }
    }
    let _ = child.kill();
    let _ = child.wait();

    match tools_n {
        Some(n) if !ver.is_empty() => DoctorCheck {
            id,
            passed: true,
            version_or_tools: format!("v{ver} ({n} tools)"),
            detail: "initialize + tools/list ok".to_string(),
        },
        _ => DoctorCheck {
            id,
            passed: false,
            version_or_tools: "handshake error".to_string(),
            detail: format!("no valid JSON-RPC reply from {}", srv.command),
        },
    }
}
