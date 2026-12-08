//! Pure domain logic for `agent-tower` CLI (zero filesystem, network, or env I/O).

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};
use std::fmt;

pub const CONFIG_VERSION: u32 = 1;
pub const CONFIG_FILENAME: &str = "agent-tower.toml";

/// Supported MCP host clients and their configuration formats.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum ClientKind {
    ClaudeCode,
    Codex,
    Antigravity,
}

impl ClientKind {
    /// Parses `--client` argument value.
    pub fn parse(raw: &str) -> Result<Self, String> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "claude-code" | "claude" => Ok(Self::ClaudeCode),
            "codex" => Ok(Self::Codex),
            "antigravity" => Ok(Self::Antigravity),
            other => Err(format!(
                "unsupported client '{other}' (expected: claude-code | codex | antigravity)"
            )),
        }
    }

    /// Returns true if the client stores MCP settings in TOML rather than JSON.
    pub fn is_toml(self) -> bool {
        matches!(self, Self::Codex)
    }

    /// Canonical kebab-case identifier.
    pub fn as_str(self) -> &'static str {
        match self {
            Self::ClaudeCode => "claude-code",
            Self::Codex => "codex",
            Self::Antigravity => "antigravity",
        }
    }
}

impl fmt::Display for ClientKind {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Target configuration scope (`user` home config vs `project` repository config).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum ConfigScope {
    User,
    Project,
}

impl ConfigScope {
    /// Parses `--scope` argument value.
    pub fn parse(raw: &str) -> Result<Self, String> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "user" | "" => Ok(Self::User),
            "project" => Ok(Self::Project),
            other => Err(format!(
                "unsupported scope '{other}' (expected: user | project)"
            )),
        }
    }
}

/// Resolved command specification for a single MCP server entry.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct McpServerEntry {
    pub name: String,
    pub command: String,
    pub args: Vec<String>,
}

/// Doctor check outcome row.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DoctorCheck {
    pub id: String,
    pub passed: bool,
    pub version_or_tools: String,
    pub detail: String,
}

/// Complete doctor report.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DoctorReport {
    pub ok: bool,
    pub checks: Vec<DoctorCheck>,
}

/// Builds the default `agent-tower.toml` text with explicit `version = 1`.
pub fn render_default_config(workspace_display: &str) -> String {
    let escaped = workspace_display.replace('\\', "/");
    format!(
        r#"# Agent Tower workspace configuration
version = {CONFIG_VERSION}

[tower]
name = "Agent Tower"
port = 8790
local_only = true
workspace_root = "{escaped}"

[mcp.tower]
enabled = true
script = "packages/tower/mcp_server.py"

[mcp.super_prompt_iso]
enabled = true
script = "packages/super-prompt-iso/server.py"
engine = "auto"

[mcp.codesym]
enabled = true
roots = ["{escaped}"]
"#
    )
}

/// Builds the three standard MCP server definitions from resolved binary/script strings.
pub fn build_three_servers(
    python_cmd: &str,
    tower_mcp_script: &str,
    super_prompt_script: &str,
    codesym_bin: &str,
    workspace_root: &str,
) -> Vec<McpServerEntry> {
    vec![
        McpServerEntry {
            name: "tower".to_string(),
            command: python_cmd.to_string(),
            args: vec![tower_mcp_script.to_string()],
        },
        McpServerEntry {
            name: "super-prompt-iso".to_string(),
            command: python_cmd.to_string(),
            args: vec![super_prompt_script.to_string()],
        },
        McpServerEntry {
            name: "codesym".to_string(),
            command: codesym_bin.to_string(),
            args: vec![
                "mcp".to_string(),
                "--root".to_string(),
                workspace_root.to_string(),
            ],
        },
    ]
}

/// Merges MCP server entries into a JSON client config (`claude-code` or `antigravity`).
/// Fails if `existing` is non-empty and not a valid JSON object.
pub fn merge_json_mcp_config(
    existing: Option<&str>,
    servers: &[McpServerEntry],
) -> Result<String, String> {
    let mut root_map: Map<String, Value> = match existing {
        None => Map::new(),
        Some(raw) if raw.trim().is_empty() => Map::new(),
        Some(raw) => {
            let parsed: Value = serde_json::from_str(raw)
                .map_err(|e| format!("existing JSON config is malformed: {e}"))?;
            match parsed {
                Value::Object(m) => m,
                _ => return Err("existing JSON config root must be a JSON object".to_string()),
            }
        }
    };

    let mcp_entry = root_map
        .entry("mcpServers".to_string())
        .or_insert_with(|| Value::Object(Map::new()));
    let Some(mcp_obj) = mcp_entry.as_object_mut() else {
        return Err("'mcpServers' field in existing config is not a JSON object".to_string());
    };

    for srv in servers {
        mcp_obj.insert(
            srv.name.clone(),
            json!({
                "command": srv.command,
                "args": srv.args,
            }),
        );
    }

    let mut rendered = serde_json::to_string_pretty(&Value::Object(root_map))
        .map_err(|e| format!("failed to serialize JSON config: {e}"))?;
    rendered.push('\n');
    Ok(rendered)
}

/// Merges MCP server entries into Codex's `config.toml` (`[mcp_servers.<name>]`).
/// Fails if `existing` is non-empty and not valid TOML.
pub fn merge_toml_mcp_config(
    existing: Option<&str>,
    servers: &[McpServerEntry],
) -> Result<String, String> {
    let mut root_table: toml::map::Map<String, toml::Value> = match existing {
        None => toml::map::Map::new(),
        Some(raw) if raw.trim().is_empty() => toml::map::Map::new(),
        Some(raw) => {
            let parsed: toml::Value = toml::from_str(raw)
                .map_err(|e| format!("existing TOML config is malformed: {e}"))?;
            match parsed {
                toml::Value::Table(t) => t,
                _ => return Err("existing TOML config root must be a table".to_string()),
            }
        }
    };

    let mcp_val = root_table
        .entry("mcp_servers".to_string())
        .or_insert_with(|| toml::Value::Table(toml::map::Map::new()));
    let Some(mcp_table) = mcp_val.as_table_mut() else {
        return Err("'mcp_servers' field in existing config is not a TOML table".to_string());
    };

    for srv in servers {
        let mut entry = toml::map::Map::new();
        entry.insert(
            "command".to_string(),
            toml::Value::String(srv.command.clone()),
        );
        entry.insert(
            "args".to_string(),
            toml::Value::Array(srv.args.iter().cloned().map(toml::Value::String).collect()),
        );
        mcp_table.insert(srv.name.clone(), toml::Value::Table(entry));
    }

    toml::to_string_pretty(&toml::Value::Table(root_table))
        .map_err(|e| format!("failed to serialize TOML config: {e}"))
}

/// Validates that a rendered config string parses back cleanly as JSON or TOML.
pub fn validate_rendered_config(client: ClientKind, content: &str) -> Result<(), String> {
    if client.is_toml() {
        let _: toml::Value = toml::from_str(content)
            .map_err(|e| format!("post-write TOML validation failed: {e}"))?;
    } else {
        let _: Value = serde_json::from_str(content)
            .map_err(|e| format!("post-write JSON validation failed: {e}"))?;
    }
    Ok(())
}

/// Renders a compact line-oriented unified diff preview between `before` and `after`.
pub fn render_line_diff(path_label: &str, before: Option<&str>, after: &str) -> String {
    let old_text = before.unwrap_or("");
    if old_text == after {
        return format!("--- {path_label}\n+++ {path_label}\n(no changes)\n");
    }
    let mut out = format!("--- {path_label} (before)\n+++ {path_label} (after)\n");
    let old_lines: Vec<&str> = old_text.lines().collect();
    let new_lines: Vec<&str> = after.lines().collect();
    for line in &old_lines {
        if !new_lines.contains(line) {
            out.push_str("- ");
            out.push_str(line);
            out.push('\n');
        }
    }
    for line in &new_lines {
        if !old_lines.contains(line) {
            out.push_str("+ ");
            out.push_str(line);
            out.push('\n');
        }
    }
    out
}

/// Formats a human-readable ASCII table for `agent-tower doctor`.
pub fn format_doctor_table(report: &DoctorReport) -> String {
    let mut lines = Vec::new();
    lines.push(format!(
        "Agent Tower Doctor: {}",
        if report.ok { "PASS" } else { "FAIL" }
    ));
    lines.push(format!(
        "{:<22} {:<8} {:<24} {}",
        "CHECK", "STATUS", "VERSION / TOOLS", "DETAIL"
    ));
    lines.push("-".repeat(86));
    for c in &report.checks {
        let st = if c.passed { "PASS" } else { "FAIL" };
        lines.push(format!(
            "{:<22} {:<8} {:<24} {}",
            c.id, st, c.version_or_tools, c.detail
        ));
    }
    lines.join("\n")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_config_contains_version_and_valid_toml() {
        let txt = render_default_config("<WORKSPACE>");
        let parsed: toml::Value = toml::from_str(&txt).unwrap();
        assert_eq!(parsed["version"].as_integer(), Some(1));
        assert_eq!(parsed["tower"]["local_only"].as_bool(), Some(true));
    }

    #[test]
    fn malformed_json_and_toml_are_rejected_without_panic() {
        let servers = build_three_servers("python", "a.py", "b.py", "codesym", ".");
        assert!(merge_json_mcp_config(Some("{broken json"), &servers).is_err());
        assert!(merge_toml_mcp_config(Some("[broken toml"), &servers).is_err());
    }

    #[test]
    fn merge_preserves_existing_keys_in_json_and_toml() {
        let servers = build_three_servers("python3", "t.py", "s.py", "codesym", "/repo");
        let j = merge_json_mcp_config(
            Some(r#"{"theme":"dark","mcpServers":{"keep":{"command":"x"}}}"#),
            &servers,
        )
        .unwrap();
        let jv: Value = serde_json::from_str(&j).unwrap();
        assert_eq!(jv["theme"], "dark");
        assert!(jv["mcpServers"]["keep"].is_object());
        assert!(jv["mcpServers"]["codesym"].is_object());

        let t = merge_toml_mcp_config(
            Some("model = \"o3\"\n[mcp_servers.keep]\ncommand = \"x\"\n"),
            &servers,
        )
        .unwrap();
        let tv: toml::Value = toml::from_str(&t).unwrap();
        assert_eq!(tv["model"].as_str(), Some("o3"));
        assert!(tv["mcp_servers"]["keep"].is_table());
        assert!(tv["mcp_servers"]["super-prompt-iso"].is_table());
    }
}
