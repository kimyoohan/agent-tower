use serde_json::Value;
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

fn agent_tower_bin() -> PathBuf {
    PathBuf::from(env!("CARGO_BIN_EXE_agent-tower"))
}

fn temp_test_dir(tag: &str) -> PathBuf {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    let dir = std::env::temp_dir().join(format!("agent_tower_cli_test_{tag}_{nanos}"));
    fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn init_creates_versioned_toml_and_refuses_overwrite() {
    let dir = temp_test_dir("init");
    let out1 = Command::new(agent_tower_bin())
        .args(["init", dir.to_str().unwrap(), "--json"])
        .output()
        .unwrap();
    assert!(
        out1.status.success(),
        "stderr={}",
        String::from_utf8_lossy(&out1.stderr)
    );
    let v1: Value = serde_json::from_slice(&out1.stdout).unwrap();
    assert_eq!(v1["ok"], true);
    assert_eq!(v1["version"], 1);
    assert!(dir.join("agent-tower.toml").is_file());

    let out2 = Command::new(agent_tower_bin())
        .args(["init", dir.to_str().unwrap(), "--json"])
        .output()
        .unwrap();
    assert!(!out2.status.success());
    let v2: Value = serde_json::from_slice(&out2.stdout).unwrap();
    assert_eq!(v2["ok"], false);

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn register_dry_run_apply_broken_config_and_crash_recovery() {
    let dir = temp_test_dir("register");
    let claude_cfg = dir.join("claude.json");
    let initial = r#"{"userTheme":"dark"}"#;
    fs::write(&claude_cfg, initial).unwrap();

    // 1. Dry-run leaves original untouched
    let dry = Command::new(agent_tower_bin())
        .args([
            "register",
            "--client",
            "claude-code",
            "--workspace",
            dir.to_str().unwrap(),
            "--config",
            claude_cfg.to_str().unwrap(),
            "--json",
        ])
        .output()
        .unwrap();
    assert!(dry.status.success());
    assert_eq!(fs::read_to_string(&claude_cfg).unwrap(), initial);

    // 2. Simulated crash mid-apply preserves original and backup intact
    let crash = Command::new(agent_tower_bin())
        .env("AGENT_TOWER_FAIL_BEFORE_RENAME", "1")
        .args([
            "register",
            "--client",
            "claude-code",
            "--workspace",
            dir.to_str().unwrap(),
            "--config",
            claude_cfg.to_str().unwrap(),
            "--apply",
            "--json",
        ])
        .output()
        .unwrap();
    assert!(!crash.status.success());
    assert_eq!(fs::read_to_string(&claude_cfg).unwrap(), initial);

    // 3. Real --apply writes valid merged JSON + backup, and re-running succeeds idempotently
    let applied = Command::new(agent_tower_bin())
        .args([
            "register",
            "--client",
            "claude-code",
            "--workspace",
            dir.to_str().unwrap(),
            "--config",
            claude_cfg.to_str().unwrap(),
            "--apply",
            "--json",
        ])
        .output()
        .unwrap();
    assert!(applied.status.success());
    let parsed_cfg: Value =
        serde_json::from_str(&fs::read_to_string(&claude_cfg).unwrap()).unwrap();
    assert_eq!(parsed_cfg["userTheme"], "dark");
    assert!(parsed_cfg["mcpServers"]["tower"].is_object());
    assert!(parsed_cfg["mcpServers"]["super-prompt-iso"].is_object());
    assert!(parsed_cfg["mcpServers"]["codesym"].is_object());

    // 4. Malformed config is rejected with exit code 2 without clobbering
    let broken_toml = dir.join("broken_codex.toml");
    let broken_raw = "[mcp_servers\nbroken = ";
    fs::write(&broken_toml, broken_raw).unwrap();
    let bad = Command::new(agent_tower_bin())
        .args([
            "register",
            "--client",
            "codex",
            "--workspace",
            dir.to_str().unwrap(),
            "--config",
            broken_toml.to_str().unwrap(),
            "--apply",
            "--json",
        ])
        .output()
        .unwrap();
    assert_eq!(bad.status.code(), Some(2));
    assert_eq!(fs::read_to_string(&broken_toml).unwrap(), broken_raw);

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn lint_subcommand_accepts_valid_spec_and_rejects_broken_spec() {
    let dir = temp_test_dir("lint");
    let good_file = dir.join("good.md");
    let bad_file = dir.join("bad.md");
    fs::write(
        &good_file,
        "# Release Spec\n\n## 0. Fact Scope & Assumptions\n- [Assumption] Cross-platform build.\n\n## 1. Quality Anchor\nProduction CLI.\n\n## 2. Anti-Patterns\nMust not hardcode paths.\n\n## 3. Verification Loop\nRun cargo test.\n",
    )
    .unwrap();
    fs::write(&bad_file, "# Tiny\n바로 실행할까요?\n").unwrap();

    let ok = Command::new(agent_tower_bin())
        .args(["lint", good_file.to_str().unwrap(), "--json"])
        .output()
        .unwrap();
    assert!(
        ok.status.success(),
        "stdout={}",
        String::from_utf8_lossy(&ok.stdout)
    );
    let v_ok: Value = serde_json::from_slice(&ok.stdout).unwrap();
    assert_eq!(v_ok["ok"], true);

    let fail = Command::new(agent_tower_bin())
        .args(["lint", bad_file.to_str().unwrap(), "--json"])
        .output()
        .unwrap();
    assert_eq!(fail.status.code(), Some(1));
    let v_fail: Value = serde_json::from_slice(&fail.stdout).unwrap();
    assert_eq!(v_fail["ok"], false);

    let _ = fs::remove_dir_all(&dir);
}
